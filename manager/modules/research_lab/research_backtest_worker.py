"""
NOUFAL TRADING SYSTEM — DECOUPLED SHADOW / BACKGROUND BACKTEST WORKER
=====================================================================
Evaluates candidate EMA scalping & multi-strategy variants against fresh
MT5 M5/M15/H1 historical bars across XAUUSDm, BTCUSDm, and USTECm, tracking
an isolated virtual $100 shadow account per candidate engine and writing a
ranked Win-Rate / Profit-Factor / Max-DD leaderboard JSON.

SAFETY GUARANTEES:
  - MODE = "DECOUPLED_SHADOW_BACKTEST_WORKER"
  - AUTO_PROMOTION_ENABLED = False (never auto-promotes to live/demo execution)
  - LIVE_OR_DEMO_EXECUTION_ENABLED = False (zero order_send / zero modify / zero close)
  - DEMO_ONLY_ENFORCED = True
  - USES_SCORING_SYSTEM = False (pure boolean rules only)
  - NEVER touches SR_SHIFT, AMD_SMC, EMA_PULL12, TG_SIGNAL, Account A, Account B,
    Watchdog, or USTECm live execution flag.
  - NEVER calls process-global mt5.shutdown() when shutdown_on_exit=False.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from manager.modules.research_lab.strategy_discovery_sandbox import (
    _ema,
    _evaluate_candidate_signals,
    _fetch_mt5_multi_tf,
    _passes_session_filter,
    _prepare_causal_features,
    _simulate_slice,
)

MODE = "DECOUPLED_SHADOW_BACKTEST_WORKER"
AUTO_PROMOTION_ENABLED = False
LIVE_OR_DEMO_EXECUTION_ENABLED = False
DEMO_ONLY_ENFORCED = True
USES_SCORING_SYSTEM = False

MANAGER_DIR = PROJECT_ROOT / "manager"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
LEADERBOARD_REPORTS_PATH = REPORTS_DIR / "research_backtest_leaderboard.json"
LEADERBOARD_MANAGER_PATH = MANAGER_DIR / "research_backtest_leaderboard.json"

DEFAULT_SYMBOLS: Tuple[str, ...] = ("XAUUSDm", "BTCUSDm", "USTECm")
VIRTUAL_ACCOUNT_START_USD = 100.0

# Strict Out-Of-Sample Promotion Thresholds before UI "CANDIDATE_READY" badge
STRICT_PROMOTION_THRESHOLDS = {
    "min_oos_trades": 20,
    "min_oos_win_rate_pct": 40.0,
    "min_oos_profit_factor": 1.30,
    "min_oos_net_r": 0.01,
    "max_oos_drawdown_r": 6.0,
    "min_regime_floor_r": -1.5,
}

_WORKER_LOCK = threading.Lock()
_WORKER_STARTED = False


def _evaluate_ema_scalp_signals(feat: Dict[str, Any], spec: Dict[str, Any]) -> Tuple[np.ndarray, np.ndarray]:
    """Pure-rule EMA scalping signal generators (zero scoring, zero look-ahead)."""
    family = spec["family"]
    if family not in ("EMA9_21_MOMENTUM_SCALP", "EMA12_200_SCALP_M5"):
        return _evaluate_candidate_signals(feat, spec)

    n5 = feat["n5"]
    sig_dir = np.zeros(n5, dtype=np.int8)
    sig_sl = np.zeros(n5, dtype=np.float64)

    o5, h5, l5, c5 = feat["o5"], feat["h5"], feat["l5"], feat["c5"]
    atr5 = feat["atr5"]
    ema9_5 = _ema(c5, 9)
    ema12_5 = feat["ema12_5"]
    ema21_5 = _ema(c5, 21)
    ema200_5 = _ema(c5, 200)
    h1_idx = feat["h1_idx"]
    c60, ema20_60, ema50_60 = feat["c60"], feat["ema20_60"], feat["ema50_60"]
    hhmm_gst = feat["hhmm_gst"]

    sess_filter = spec["session_filter"]
    sl_atr_floor = float(spec["sl_atr_floor"])

    for i in range(220, n5 - 2):
        if not _passes_session_filter(int(hhmm_gst[i + 1]), sess_filter):
            continue
        hi = int(h1_idx[i])
        if hi < 60:
            continue
        rng = h5[i] - l5[i]
        if rng <= 1e-9 or atr5[i] <= 1e-9:
            continue
        body_ratio = abs(c5[i] - o5[i]) / rng
        bull_bar = c5[i] > o5[i]
        bear_bar = c5[i] < o5[i]
        h1_bull = (ema20_60[hi] > ema50_60[hi]) and (c60[hi] > ema50_60[hi])
        h1_bear = (ema20_60[hi] < ema50_60[hi]) and (c60[hi] < ema50_60[hi])

        if family == "EMA9_21_MOMENTUM_SCALP":
            if h1_bull and ema9_5[i] > ema21_5[i] and bull_bar and body_ratio >= 0.50:
                if l5[i] <= ema9_5[i] and c5[i] > ema9_5[i] and c5[i] > h5[i - 1]:
                    sig_dir[i] = 1
                    sig_sl[i] = min(l5[i] - 0.15 * atr5[i], c5[i] - sl_atr_floor * atr5[i])
            elif h1_bear and ema9_5[i] < ema21_5[i] and bear_bar and body_ratio >= 0.50:
                if h5[i] >= ema9_5[i] and c5[i] < ema9_5[i] and c5[i] < l5[i - 1]:
                    sig_dir[i] = -1
                    sig_sl[i] = max(h5[i] + 0.15 * atr5[i], c5[i] + sl_atr_floor * atr5[i])

        elif family == "EMA12_200_SCALP_M5":
            if h1_bull and ema12_5[i] > ema200_5[i] and bull_bar and body_ratio >= 0.52:
                if (l5[i] <= ema12_5[i] or l5[i - 1] <= ema12_5[i - 1]) and c5[i] > ema12_5[i]:
                    sig_dir[i] = 1
                    sig_sl[i] = min(min(l5[i], l5[i - 1]) - 0.15 * atr5[i], c5[i] - sl_atr_floor * atr5[i])
            elif h1_bear and ema12_5[i] < ema200_5[i] and bear_bar and body_ratio >= 0.52:
                if (h5[i] >= ema12_5[i] or h5[i - 1] >= ema12_5[i - 1]) and c5[i] < ema12_5[i]:
                    sig_dir[i] = -1
                    sig_sl[i] = max(max(h5[i], h5[i - 1]) + 0.15 * atr5[i], c5[i] + sl_atr_floor * atr5[i])

    return sig_dir, sig_sl


def _build_worker_variants() -> List[Dict[str, Any]]:
    """Candidate EMA scalping + multi-strategy variants (pure boolean rules, zero scoring)."""
    variants: List[Dict[str, Any]] = [
        # Queued Dec 25 - Jan 4 Engine-Level Candidates
        {
            "id": "CAND_EMA12_NY_ONLY_RR20_STAG",
            "family": "EMA12_200_DISPLACEMENT_PULLBACK",
            "category": "EMA_PULLBACK_QUEUE",
            "session_filter": "NY_ONLY",
            "rr": 2.0,
            "sl_atr_floor": 1.4,
            "be_trigger_r": 0.0,
            "stagnation_harvest": True,
            "rules_summary": "H1+M15 EMA12/200 + M5 EMA12 pullback >=50% displacement | NY_ONLY GST | SL>=1.4 ATR | RR 2.0 | Stagnation Harvest ON",
        },
        {
            "id": "CAND_EMA12_LONDON_NY_RR30_STAG",
            "family": "EMA12_200_DISPLACEMENT_PULLBACK",
            "category": "EMA_PULLBACK_QUEUE",
            "session_filter": "LONDON_NY",
            "rr": 3.0,
            "sl_atr_floor": 1.4,
            "be_trigger_r": 1.2,
            "stagnation_harvest": True,
            "rules_summary": "H1+M15 EMA12/200 + M5 EMA12 pullback >=50% displacement | LONDON_NY GST | SL>=1.4 ATR | RR 3.0 | BE 1.2R | Stagnation Harvest ON",
        },
        # Dedicated EMA Scalping Variants
        {
            "id": "SCALP_EMA9_21_LONDON_NY_RR18_STAG",
            "family": "EMA9_21_MOMENTUM_SCALP",
            "category": "EMA_SCALPING",
            "session_filter": "LONDON_NY",
            "rr": 1.8,
            "sl_atr_floor": 1.2,
            "be_trigger_r": 0.0,
            "stagnation_harvest": True,
            "rules_summary": "H1 EMA20/50 trend + M5 EMA9/21 aligned pullback scalp | LONDON_NY GST | SL>=1.2 ATR | RR 1.8 | Stagnation Harvest ON",
        },
        {
            "id": "SCALP_EMA9_21_NY_ONLY_RR20_STAG",
            "family": "EMA9_21_MOMENTUM_SCALP",
            "category": "EMA_SCALPING",
            "session_filter": "NY_ONLY",
            "rr": 2.0,
            "sl_atr_floor": 1.25,
            "be_trigger_r": 0.0,
            "stagnation_harvest": True,
            "rules_summary": "H1 EMA20/50 trend + M5 EMA9/21 aligned pullback scalp | NY_ONLY GST | SL>=1.25 ATR | RR 2.0 | Stagnation Harvest ON",
        },
        {
            "id": "SCALP_EMA12_200_M5_LONDON_NY_RR20_STAG",
            "family": "EMA12_200_SCALP_M5",
            "category": "EMA_SCALPING",
            "session_filter": "LONDON_NY",
            "rr": 2.0,
            "sl_atr_floor": 1.3,
            "be_trigger_r": 0.0,
            "stagnation_harvest": True,
            "rules_summary": "H1 EMA20/50 + M5 EMA12/200 pullback scalp >=52% body | LONDON_NY GST | SL>=1.3 ATR | RR 2.0 | Stagnation Harvest ON",
        },
        {
            "id": "SCALP_EMA12_200_M5_NY_ONLY_RR15_HOLD",
            "family": "EMA12_200_SCALP_M5",
            "category": "EMA_SCALPING",
            "session_filter": "NY_ONLY",
            "rr": 1.5,
            "sl_atr_floor": 1.2,
            "be_trigger_r": 0.0,
            "stagnation_harvest": False,
            "rules_summary": "H1 EMA20/50 + M5 EMA12/200 fast scalp >=52% body | NY_ONLY GST | SL>=1.2 ATR | RR 1.5",
        },
        # Multi-Strategy Variants (SMC Sweep, CHOP Mean Reversion, Volatility Squeeze, ORB)
        {
            "id": "MULTI_SWEEP12_LONDON_NY_RR25_STAG",
            "family": "SWEEP_RECLAIM_H1_TREND",
            "category": "MULTI_STRATEGY",
            "sweep_lookback": 12,
            "session_filter": "LONDON_NY",
            "rr": 2.5,
            "sl_atr_floor": 1.25,
            "be_trigger_r": 1.2,
            "stagnation_harvest": True,
            "rules_summary": "H1 EMA20/50 + 12-bar liquidity sweep & reclaim | LONDON_NY GST | RR 2.5 | BE 1.2R | Stagnation Harvest ON",
        },
        {
            "id": "MULTI_CHOP_REV_LONDON_NY_RR20_STAG",
            "family": "CHOP_SWEEP_MEAN_REVERSION",
            "category": "MULTI_STRATEGY",
            "sweep_lookback": 18,
            "session_filter": "LONDON_NY",
            "rr": 2.0,
            "sl_atr_floor": 1.25,
            "be_trigger_r": 0.0,
            "stagnation_harvest": True,
            "rules_summary": "18-bar swing sweep + >=48% rejection wick fade | LONDON_NY GST | RR 2.0 | Stagnation Harvest ON",
        },
        {
            "id": "MULTI_SQUEEZE_BRK_LONDON_NY_RR25_STAG",
            "family": "VOLATILITY_SQUEEZE_BREAKOUT",
            "category": "MULTI_STRATEGY",
            "session_filter": "LONDON_NY",
            "rr": 2.5,
            "sl_atr_floor": 1.3,
            "be_trigger_r": 1.2,
            "stagnation_harvest": True,
            "rules_summary": "6-bar ATR compression -> >=1.3x ATR expansion breakout | LONDON_NY GST | RR 2.5 | Stagnation Harvest ON",
        },
        {
            "id": "MULTI_ORB_RETEST_RR20_STAG",
            "family": "SESSION_ORB_RETEST",
            "category": "MULTI_STRATEGY",
            "session_filter": "LONDON_NY",
            "rr": 2.0,
            "sl_atr_floor": 1.25,
            "be_trigger_r": 0.0,
            "stagnation_harvest": True,
            "rules_summary": "London (12:00 GST) & NY (17:30 GST) 30m ORB + M5 retest displacement | RR 2.0 | Stagnation Harvest ON",
        },
    ]
    return variants


def run_shadow_backtest_worker(
    symbols: Tuple[str, ...] = DEFAULT_SYMBOLS,
    m5_bars: int = 5000,
    shutdown_on_exit: bool = False,
) -> Dict[str, Any]:
    """Run decoupled shadow backtest across all variants and write ranked leaderboard JSON."""
    t0 = time.time()
    datasets = _fetch_mt5_multi_tf(symbols=symbols, m5_bars=m5_bars, shutdown_on_exit=shutdown_on_exit)
    variants = _build_worker_variants()

    leaderboard: List[Dict[str, Any]] = []
    ready_count = 0

    for sym, ds in datasets.items():
        feat = _prepare_causal_features(ds)
        n5 = feat["n5"]
        warmup = 250
        split_idx = warmup + (n5 - warmup) // 2
        fixed_lot = 0.05 if "USTEC" in sym.upper() else 0.01

        for spec in variants:
            s_dir, s_sl = _evaluate_ema_scalp_signals(feat, spec)
            is_st = _simulate_slice(feat, s_dir, s_sl, warmup, split_idx, spec)
            oos_st = _simulate_slice(feat, s_dir, s_sl, split_idx, n5, spec)

            failed: List[str] = []
            if oos_st["trades"] < STRICT_PROMOTION_THRESHOLDS["min_oos_trades"]:
                failed.append(f"OOS trades {oos_st['trades']} < {STRICT_PROMOTION_THRESHOLDS['min_oos_trades']}")
            if oos_st["win_rate_pct"] < STRICT_PROMOTION_THRESHOLDS["min_oos_win_rate_pct"]:
                failed.append(f"OOS WR {oos_st['win_rate_pct']:.1f}% < {STRICT_PROMOTION_THRESHOLDS['min_oos_win_rate_pct']:.1f}%")
            if oos_st["profit_factor"] < STRICT_PROMOTION_THRESHOLDS["min_oos_profit_factor"]:
                failed.append(f"OOS PF {oos_st['profit_factor']:.2f} < {STRICT_PROMOTION_THRESHOLDS['min_oos_profit_factor']:.2f}")
            if oos_st["net_r"] < STRICT_PROMOTION_THRESHOLDS["min_oos_net_r"]:
                failed.append(f"OOS Net R {oos_st['net_r']:+.2f}R <= 0")
            if oos_st["max_drawdown_r"] > STRICT_PROMOTION_THRESHOLDS["max_oos_drawdown_r"]:
                failed.append(f"OOS Max DD {oos_st['max_drawdown_r']:.2f}R > {STRICT_PROMOTION_THRESHOLDS['max_oos_drawdown_r']:.2f}R")
            floor_r = STRICT_PROMOTION_THRESHOLDS["min_regime_floor_r"]
            if oos_st["trend_net_r"] < floor_r or oos_st["chop_net_r"] < floor_r:
                failed.append(f"Regime floor failed (TREND {oos_st['trend_net_r']:+.2f}R / CHOP {oos_st['chop_net_r']:+.2f}R)")

            passed = len(failed) == 0
            if passed:
                ready_count += 1

            leaderboard.append({
                "candidate_id": f"{sym}_{spec['id']}",
                "symbol": sym,
                "category": spec["category"],
                "family": spec["family"],
                "rules_summary": spec["rules_summary"],
                "uses_scoring_system": False,
                "live_or_demo_execution_enabled": False,
                "auto_promotion_enabled": False,
                "ui_badge": "CANDIDATE_READY" if passed else "SHADOW_ONLY",
                "promotion_gate_passed": passed,
                "failed_checks": failed,
                "cost_model": {
                    "avg_spread_points": feat["avg_spread_points"],
                    "spread_px": feat["spread_px"],
                    "slippage_px": feat["slippage_px"],
                    "tie_break": "WORST_CASE_SL_FIRST",
                },
                "virtual_shadow_account": {
                    "starting_balance_usd": VIRTUAL_ACCOUNT_START_USD,
                    "fixed_lot": fixed_lot,
                    "mixed_into_account_b": False,
                    "oos_virtual_equity_usd": oos_st["virtual_100_equity_usd"],
                    "oos_virtual_delta_usd": oos_st["virtual_100_delta_usd"],
                    "oos_virtual_delta_pct": oos_st["virtual_100_delta_pct"],
                    "oos_max_dd_usd": oos_st["virtual_100_max_dd_usd"],
                    "is_virtual_equity_usd": is_st["virtual_100_equity_usd"],
                },
                "oos_metrics": {
                    "trades": oos_st["trades"],
                    "wins": oos_st["wins"],
                    "losses": oos_st["losses"],
                    "harvests": oos_st["harvests"],
                    "win_rate_pct": oos_st["win_rate_pct"],
                    "profit_factor": oos_st["profit_factor"],
                    "net_r": oos_st["net_r"],
                    "max_drawdown_r": oos_st["max_drawdown_r"],
                    "trend_net_r": oos_st["trend_net_r"],
                    "chop_net_r": oos_st["chop_net_r"],
                    "best_session_gst": oos_st["best_session_gst"],
                },
                "is_metrics": {
                    "trades": is_st["trades"],
                    "win_rate_pct": is_st["win_rate_pct"],
                    "profit_factor": is_st["profit_factor"],
                    "net_r": is_st["net_r"],
                    "max_drawdown_r": is_st["max_drawdown_r"],
                },
            })

    # Rank: CANDIDATE_READY first, then PF * Net R / max(1, DD), then Win Rate
    leaderboard.sort(
        key=lambda x: (
            1 if x["promotion_gate_passed"] else 0,
            (x["oos_metrics"]["profit_factor"] * max(0.0, x["oos_metrics"]["net_r"])) / max(1.0, x["oos_metrics"]["max_drawdown_r"]),
            x["oos_metrics"]["net_r"],
            x["oos_metrics"]["win_rate_pct"],
        ),
        reverse=True,
    )
    for rank_i, row in enumerate(leaderboard, start=1):
        row["rank"] = rank_i

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "duration_sec": round(time.time() - t0, 2),
        "mode": MODE,
        "auto_promotion_enabled": AUTO_PROMOTION_ENABLED,
        "live_or_demo_execution_enabled": LIVE_OR_DEMO_EXECUTION_ENABLED,
        "demo_only_enforced": DEMO_ONLY_ENFORCED,
        "uses_scoring_system": USES_SCORING_SYSTEM,
        "symbols_evaluated": list(datasets.keys()),
        "promotion_thresholds": STRICT_PROMOTION_THRESHOLDS,
        "summary": {
            "total_variants_evaluated": len(leaderboard),
            "candidate_ready_count": ready_count,
            "shadow_only_count": len(leaderboard) - ready_count,
            "top_ready_candidates": [r["candidate_id"] for r in leaderboard if r["promotion_gate_passed"]][:5],
        },
        "leaderboard": leaderboard,
    }

    for out_p in (LEADERBOARD_REPORTS_PATH, LEADERBOARD_MANAGER_PATH):
        out_p.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(out_p)

    return payload


def start_research_backtest_worker_daemon(interval_sec: float = 3600.0) -> bool:
    """Start a low-priority, non-blocking background shadow backtest worker thread (idempotent)."""
    global _WORKER_STARTED
    with _WORKER_LOCK:
        if _WORKER_STARTED:
            return False
        _WORKER_STARTED = True

    def _loop() -> None:
        time.sleep(15.0)
        while True:
            try:
                run_shadow_backtest_worker(shutdown_on_exit=False)
            except Exception:
                pass
            time.sleep(max(300.0, float(interval_sec)))

    th = threading.Thread(target=_loop, name="noufal_research_backtest_worker", daemon=True)
    th.start()
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description="NOUFAL Decoupled Shadow Backtest Worker (Strictly Read-Only)")
    ap.add_argument("--loop", action="store_true", help="Run continuously in decoupled background loop")
    ap.add_argument("--interval", type=float, default=3600.0, help="Loop interval in seconds (default 3600)")
    args = ap.parse_args()

    if args.loop:
        while True:
            res = run_shadow_backtest_worker(shutdown_on_exit=False)
            print(json.dumps(res["summary"], ensure_ascii=False), flush=True)
            time.sleep(max(300.0, args.interval))
    else:
        res = run_shadow_backtest_worker(shutdown_on_exit=True)
        print(json.dumps({
            "generated_at_utc": res["generated_at_utc"],
            "duration_sec": res["duration_sec"],
            "mode": res["mode"],
            "summary": res["summary"],
            "top_5": [
                {
                    "rank": r["rank"],
                    "candidate_id": r["candidate_id"],
                    "ui_badge": r["ui_badge"],
                    "oos_metrics": r["oos_metrics"],
                    "virtual_shadow_account": r["virtual_shadow_account"],
                }
                for r in res["leaderboard"][:5]
            ],
        }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
