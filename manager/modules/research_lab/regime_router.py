"""
NOUFAL TRADING SYSTEM — READ-ONLY REGIME ROUTER (LOG-ONLY SHADOW MODE)
======================================================================
Pure rule-based (ZERO scoring system) market regime classifier using:
  1. ATR / Range Ratio (D1 range vs 6-day average, D1 body/range ratio,
     H1 ATR(6)/ATR(24) expansion ratio, and H1 directional flip chop check)
  2. H1 & H4 Structure (EMA20 vs EMA50 alignment on both H1 and H4)

Tags each symbol (XAUUSDm, BTCUSDm) as TREND vs CHOP and logs which engine
(AMD_SMC 270001, EMA_PULL12 270003, SR_SHIFT 270002, TG_SIGNAL 270004)
matches best.

STRICT SAFETY:
  - Read-only / Log-only shadow mode (AUTO_MUTATE_WEIGHTS_OR_CAPS = False)
  - NEVER places/modifies/closes MT5 orders
  - NEVER modifies exposure_limits.json, Watchdog, DEMO_ONLY=True, or engine configs
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MODE = "LOG_ONLY_SHADOW"
AUTO_MUTATE_WEIGHTS_OR_CAPS = False

REPORTS_DIR = Path(__file__).resolve().parent / "reports"
LATEST_PATH = REPORTS_DIR / "regime_router_latest.json"
LOG_PATH = REPORTS_DIR / "regime_router_log.jsonl"
EXTERNAL_INTEL_PATH = REPORTS_DIR / "external_market_intel.json"
DASHBOARD_STATIC_HQ_REGIME_PATH = (
    Path(__file__).resolve().parents[2]
    / "agent_training_ui"
    / "Trading_System_Dashboard_Modular_Starter (1)"
    / "Trading_System_Dashboard"
    / "dashboard"
    / "static"
    / "hq"
    / "regime_router_latest.json"
)

DEFAULT_SYMBOLS = ("XAUUSDm", "BTCUSDm")


def _load_external_shock_flags() -> Dict[str, Any]:
    try:
        if EXTERNAL_INTEL_PATH.is_file():
            data = json.loads(EXTERNAL_INTEL_PATH.read_text(encoding="utf-8", errors="ignore"))
            flags = data.get("deterministic_macro_flags")
            if isinstance(flags, dict):
                return flags
    except Exception:
        pass
    return {}


def _ema_series(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    alpha = 2.0 / (period + 1.0)
    out = [float(values[0])]
    for v in values[1:]:
        out.append(alpha * float(v) + (1.0 - alpha) * out[-1])
    return out


def _avg_true_range(bars: List[Dict[str, float]], period: int) -> float:
    if len(bars) < 2:
        return 0.0
    trs: List[float] = []
    for i in range(1, len(bars)):
        hi = float(bars[i]["high"])
        lo = float(bars[i]["low"])
        prev_c = float(bars[i - 1]["close"])
        tr = max(hi - lo, abs(hi - prev_c), abs(lo - prev_c))
        trs.append(tr)
    window = trs[-period:] if len(trs) >= period else trs
    return sum(window) / len(window) if window else 0.0


def _classify_tf_structure(bars: List[Dict[str, float]]) -> Tuple[str, Dict[str, float]]:
    """Pure-rule EMA20/EMA50 structure classification (no scoring)."""
    closes = [float(b["close"]) for b in bars]
    if len(closes) < 55:
        return "MIXED", {"close": closes[-1] if closes else 0.0, "ema20": 0.0, "ema50": 0.0}
    ema20 = _ema_series(closes, 20)[-1]
    ema50 = _ema_series(closes, 50)[-1]
    last_c = closes[-1]

    if last_c > ema20 > ema50:
        state = "BULLISH"
    elif last_c < ema20 < ema50:
        state = "BEARISH"
    else:
        state = "MIXED"

    return state, {
        "close": round(last_c, 3),
        "ema20": round(ema20, 3),
        "ema50": round(ema50, 3),
    }


def _recommend_engines(symbol: str, regime: str, direction: str) -> Dict[str, Any]:
    """Deterministic engine-fit mapping (advisory/log-only; does not alter caps or weights)."""
    if regime == "NEWS/SPIKE":
        return {
            "best_match": ["WAIT / PROTECTION"],
            "short_tag": "WAIT/PROTECTION",
            "secondary": [],
            "always_independent": ["TG_SIGNAL (270004)"],
            "caution": ["AMD_SMC (270001)", "EMA_PULL12 (270003)", "SR_SHIFT (270002)"],
            "rationale": (
                f"{symbol} is in NEWS/SPIKE shock volatility; automated entries should wait/protect "
                "until post-news spread and H1 ATR normalize."
            ),
        }

    sym = symbol.upper()
    if regime == "TREND":
        if "BTC" in sym:
            return {
                "best_match": ["EMA_PULL12 (270003)", "AMD_SMC (270001)"],
                "short_tag": "AMD_SMC/EMA",
                "secondary": ["SR_SHIFT (270002)"],
                "always_independent": ["TG_SIGNAL (270004)"],
                "caution": [],
                "rationale": (
                    f"{symbol} is in a confirmed {direction} TREND (H1 & H4 aligned with healthy range/body expansion); "
                    "trend-pullback (EMA_PULL12) and displacement/structure (AMD_SMC) fit best."
                ),
            }
        return {
            "best_match": ["AMD_SMC (270001)", "EMA_PULL12 (270003)"],
            "short_tag": "AMD_SMC/EMA",
            "secondary": ["SR_SHIFT (270002)"],
            "always_independent": ["TG_SIGNAL (270004)"],
            "caution": [],
            "rationale": (
                f"{symbol} is in a confirmed {direction} TREND (H1 & H4 aligned with healthy range/body expansion); "
                "momentum/structure continuation engines (AMD_SMC, EMA_PULL12) fit best."
            ),
        }

    # CHOP / Sideways regime
    return {
        "best_match": ["SR_SHIFT (270002)", "TG_SIGNAL (270004)"],
        "short_tag": "SR_SHIFT/TG",
        "secondary": [],
        "always_independent": ["TG_SIGNAL (270004)"],
        "caution": ["EMA_PULL12 (270003)", "AMD_SMC (270001)"],
        "rationale": (
            f"{symbol} is in CHOP / compressed or conflicting HTF structure; "
            "pure S/R zone + structure-shift reactions (SR_SHIFT) and TG_SIGNAL fit best, while trend-continuation "
            "engines (EMA_PULL12, AMD_SMC) face higher whipsaw risk."
        ),
    }


def evaluate_symbol_regime(
    symbol: str,
    d1_bars: List[Dict[str, float]],
    h1_bars: List[Dict[str, float]],
    h4_bars: List[Dict[str, float]],
) -> Dict[str, Any]:
    """Evaluate TREND vs CHOP deterministically from D1, H1, and H4 OHLC bars."""
    if len(d1_bars) < 3 or len(h1_bars) < 30 or len(h4_bars) < 55:
        return {
            "symbol": symbol,
            "regime": "CHOP",
            "direction": "NEUTRAL",
            "error": "Insufficient historical bars for regime evaluation",
            "engine_routing": _recommend_engines(symbol, "CHOP", "NEUTRAL"),
        }

    # 1. D1 Range & Body Ratios
    today = d1_bars[-1]
    prev_days = d1_bars[-7:-1] if len(d1_bars) >= 7 else d1_bars[:-1]
    d1_range = max(0.0, float(today["high"]) - float(today["low"]))
    d1_body = abs(float(today["close"]) - float(today["open"]))
    avg_prev_d1_range = (
        sum(max(0.0, float(b["high"]) - float(b["low"])) for b in prev_days) / len(prev_days)
        if prev_days
        else 0.0
    )
    d1_range_ratio = (d1_range / avg_prev_d1_range) if avg_prev_d1_range > 0 else 0.0
    d1_body_ratio = (d1_body / d1_range) if d1_range > 0 else 0.0

    # 2. H1 ATR Expansion Ratio & Directional Flip Ratio (last 12 H1 bars)
    h1_atr_fast = _avg_true_range(h1_bars, 6)
    h1_atr_slow = _avg_true_range(h1_bars, 24)
    h1_atr_ratio = (h1_atr_fast / h1_atr_slow) if h1_atr_slow > 0 else 0.0

    recent_h1 = h1_bars[-12:]
    dirs = [1 if float(b["close"]) >= float(b["open"]) else -1 for b in recent_h1]
    flips = sum(1 for i in range(1, len(dirs)) if dirs[i] != dirs[i - 1])
    h1_flip_ratio = flips / max(1, len(dirs) - 1)

    # 3. H1 & H4 Structure
    h1_struct, h1_vals = _classify_tf_structure(h1_bars)
    h4_struct, h4_vals = _classify_tf_structure(h4_bars)
    htf_aligned = (h1_struct == h4_struct) and (h1_struct in {"BULLISH", "BEARISH"})

    # 4. Pure Deterministic Rule Gate (ZERO scoring system)
    ext_flags = _load_external_shock_flags()
    shock_state = str(ext_flags.get("calendar_shock_state") or "NONE").upper()
    extreme_vix = bool(ext_flags.get("extreme_vix_panic", False))
    news_or_spike = (
        shock_state not in {"", "NONE"}
        or (extreme_vix and "XAU" in symbol.upper())
        or h1_atr_ratio >= 1.85
    )

    failed_trend_rules: List[str] = []
    if news_or_spike:
        failed_trend_rules.append(
            f"NEWS_OR_SPIKE_PROTECTION (shock={shock_state}, extreme_vix={extreme_vix}, h1_atr_ratio={h1_atr_ratio:.2f})"
        )
    if not htf_aligned:
        failed_trend_rules.append(f"HTF_NOT_ALIGNED (H1={h1_struct}, H4={h4_struct})")
    if not (d1_range_ratio >= 0.70 or h1_atr_ratio >= 1.05):
        failed_trend_rules.append(
            f"RANGE_ATR_COMPRESSED (d1_range_ratio={d1_range_ratio:.2f} < 0.70 & h1_atr_ratio={h1_atr_ratio:.2f} < 1.05)"
        )
    if d1_body_ratio < 0.35:
        failed_trend_rules.append(f"WICK_HEAVY_D1 (d1_body_ratio={d1_body_ratio:.2f} < 0.35)")
    if h1_flip_ratio > 0.55:
        failed_trend_rules.append(f"H1_CHOP_FLIPS (flip_ratio={h1_flip_ratio:.2f} > 0.55)")

    regime = "NEWS/SPIKE" if news_or_spike else ("TREND" if not failed_trend_rules else "CHOP")
    direction = h1_struct if htf_aligned else ("BULLISH" if h4_struct == "BULLISH" else "BEARISH" if h4_struct == "BEARISH" else "NEUTRAL")

    return {
        "symbol": symbol,
        "regime": regime,
        "direction": direction,
        "htf_aligned": htf_aligned,
        "metrics": {
            "d1_range": round(d1_range, 3),
            "avg_6d_range": round(avg_prev_d1_range, 3),
            "d1_range_ratio": round(d1_range_ratio, 3),
            "d1_body_ratio": round(d1_body_ratio, 3),
            "h1_atr_6": round(h1_atr_fast, 3),
            "h1_atr_24": round(h1_atr_slow, 3),
            "h1_atr_ratio": round(h1_atr_ratio, 3),
            "h1_flips_12bars": flips,
            "h1_flip_ratio": round(h1_flip_ratio, 3),
            "h1_structure": h1_struct,
            "h4_structure": h4_struct,
            "h1_levels": h1_vals,
            "h4_levels": h4_vals,
        },
        "failed_trend_rules": failed_trend_rules,
        "engine_routing": _recommend_engines(symbol, regime, direction),
    }


def _fetch_mt5_bars(symbol: str) -> Tuple[List[Dict[str, float]], List[Dict[str, float]], List[Dict[str, float]]]:
    import MetaTrader5 as mt5  # type: ignore

    def _to_dicts(rates: Any) -> List[Dict[str, float]]:
        if rates is None:
            return []
        return [
            {
                "time": float(r["time"]),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
            }
            for r in rates
        ]

    d1 = _to_dicts(mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_D1, 0, 10))
    h1 = _to_dicts(mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 0, 90))
    h4 = _to_dicts(mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H4, 0, 90))
    return d1, h1, h4


def run_regime_router_check(
    symbols: Tuple[str, ...] = DEFAULT_SYMBOLS,
    write_logs: bool = True,
    shutdown_on_exit: bool = False,
) -> Dict[str, Any]:
    """Run read-only regime evaluation via MT5 and persist shadow snapshot + JSONL log."""
    import MetaTrader5 as mt5  # type: ignore

    now_utc = datetime.now(timezone.utc).isoformat()
    payload: Dict[str, Any] = {
        "generated_at_utc": now_utc,
        "mode": MODE,
        "auto_mutate_weights_or_caps": AUTO_MUTATE_WEIGHTS_OR_CAPS,
        "demo_only_enforced": True,
        "symbols": {},
        "error": None,
    }

    if mt5.terminal_info() is None and not mt5.initialize():
        payload["error"] = f"MT5 initialize failed: {mt5.last_error()}"
        return payload

    try:
        acc = mt5.account_info()
        if acc is not None:
            payload["mt5_server"] = str(getattr(acc, "server", ""))
            payload["mt5_trade_mode"] = int(getattr(acc, "trade_mode", -1))

        for sym in symbols:
            d1, h1, h4 = _fetch_mt5_bars(sym)
            payload["symbols"][sym] = evaluate_symbol_regime(sym, d1, h1, h4)
    finally:
        if shutdown_on_exit:
            mt5.shutdown()

    parts: List[str] = []
    for sym, info in payload["symbols"].items():
        short_sym = sym.replace("USDm", "").replace("USD", "")
        reg = str(info.get("regime") or "CHOP")
        tag = str((info.get("engine_routing") or {}).get("short_tag") or "SR_SHIFT/TG")
        parts.append(f"{short_sym} {reg} ({tag})")
    payload["banner_text"] = "REGIME: " + " • ".join(parts) if parts else "REGIME: UNAVAILABLE"

    if write_logs:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, indent=2, ensure_ascii=False)
        LATEST_PATH.write_text(serialized, encoding="utf-8")
        try:
            DASHBOARD_STATIC_HQ_REGIME_PATH.parent.mkdir(parents=True, exist_ok=True)
            DASHBOARD_STATIC_HQ_REGIME_PATH.write_text(serialized, encoding="utf-8")
        except OSError:
            pass
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")

    return payload


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only Regime Router check (TREND vs CHOP, log-only shadow mode)."
    )
    parser.add_argument(
        "--symbols",
        nargs="+",
        default=list(DEFAULT_SYMBOLS),
        help="Symbols to evaluate (default: XAUUSDm BTCUSDm)",
    )
    parser.add_argument(
        "--no-log",
        action="store_true",
        help="Print result without writing JSON/JSONL logs",
    )
    args = parser.parse_args()

    res = run_regime_router_check(
        symbols=tuple(args.symbols),
        write_logs=not args.no_log,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if not res.get("error") else 1


if __name__ == "__main__":
    raise SystemExit(main())
