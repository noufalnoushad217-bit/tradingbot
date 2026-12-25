"""
NOUFAL TRADING SYSTEM — USTECm (NASDAQ-100) STRICT BACKTEST / LOG_ONLY_SHADOW
==============================================================================
Strictly read-only historical backtest / shadow evaluation for USTECm across:
  - EMA_PULL12 (EMAPull12Engine)
  - SR_SHIFT   (SRStructureShiftEngine)
  - AMD_SMC    (AMDEngine + SMCEngine)

SAFETY GUARANTEES:
  - MODE = "STRICT_BACKTEST_LOG_ONLY_SHADOW"
  - LIVE_OR_DEMO_EXECUTION_ENABLED = False
  - NEVER places, modifies, or closes MT5 orders
  - NEVER touches system_manager.py, execution_engine.py, or live routing
  - Zero look-ahead (causal bar-by-bar slice, non-overlapping trade exit advance)
  - Realistic Exness USTECm spread (live avg) + slippage buffer
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

MODE = "STRICT_BACKTEST_LOG_ONLY_SHADOW"
LIVE_OR_DEMO_EXECUTION_ENABLED = False

REPORTS_DIR = Path(__file__).resolve().parent / "reports"
LATEST_JSON = REPORTS_DIR / "ustec_shadow_backtest_latest.json"
TRADES_CSV = REPORTS_DIR / "ustec_shadow_backtest_trades.csv"

GST = timezone(timedelta(hours=4))
DEFAULT_SYMBOL = "USTECm"


def _session_bucket_gst(ts_utc: datetime) -> str:
    """Classify timestamp into Oman GST (UTC+4) session windows (highlighting NY Open)."""
    dt_g = ts_utc.astimezone(GST)
    hhmm = dt_g.hour * 60 + dt_g.minute
    if 17 * 60 + 30 <= hhmm < 20 * 60 + 30:
        return "NY_OPEN_GST (17:30-20:29)"
    if 20 * 60 + 30 <= hhmm or hhmm < 1 * 60:
        return "NY_AFTERNOON_GST (20:30-00:59)"
    if 12 * 60 <= hhmm < 17 * 60 + 30:
        return "LONDON_GST (12:00-17:29)"
    if 4 * 60 <= hhmm < 12 * 60:
        return "ASIA_GST (04:00-11:59)"
    return "OFF_HOURS_GST (01:00-03:59)"


def _is_ny_shadow_window_gst(ts_utc: datetime) -> bool:
    """Return True if timestamp falls inside 17:30–23:30 Oman GST (UTC+4)."""
    dt_g = ts_utc.astimezone(GST)
    hhmm = dt_g.hour * 60 + dt_g.minute
    return (17 * 60 + 30) <= hhmm <= (23 * 60 + 30)


def load_ustec_shadow_latest() -> Dict[str, Any]:
    """Read latest isolated USTECm shadow backtest JSON strictly read-only."""
    try:
        if LATEST_JSON.is_file():
            data = json.loads(LATEST_JSON.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {
        "mode": MODE,
        "live_or_demo_execution_enabled": False,
        "demo_only_enforced": True,
        "engines": {},
        "ny_session_comparison": {},
    }


def _fetch_ustec_specs_and_m5(
    symbol: str = DEFAULT_SYMBOL,
    bars_count: int = 5000,
    shutdown_on_exit: bool = False,
) -> Tuple[Dict[str, Any], pd.DataFrame]:
    """Read-only MT5 market data fetch for USTECm. Never places/modifies/closes orders.
    Never calls process-global mt5.shutdown() when shutdown_on_exit=False (safe for shared threads).
    """
    import MetaTrader5 as mt5  # type: ignore

    if mt5.terminal_info() is None:
        if not mt5.initialize():
            raise RuntimeError(f"MT5 init failed: {mt5.last_error()}")
    try:
        mt5.symbol_select(symbol, True)
        si = mt5.symbol_info(symbol)
        if si is None:
            raise RuntimeError(f"Symbol {symbol} unavailable on Exness MT5")
        tk = mt5.symbol_info_tick(symbol)
        m5 = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M5, 0, bars_count)
        m15 = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M15, 0, 2000)
        h1 = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 0, 1000)
        if m5 is None or len(m5) < 400:
            raise RuntimeError(f"Insufficient M5 history for {symbol}: {0 if m5 is None else len(m5)}")

        avg_sp_pts = sum(int(b["spread"]) for b in m5[-500:]) / min(500, len(m5))
        specs = {
            "symbol": symbol,
            "visible": bool(si.visible),
            "digits": int(si.digits),
            "point": float(si.point),
            "tick_size": float(si.trade_tick_size),
            "tick_value": float(si.trade_tick_value),
            "contract_size": float(si.trade_contract_size),
            "min_lot": float(si.volume_min),
            "lot_step": float(si.volume_step),
            "max_lot": float(si.volume_max),
            "stops_level": int(si.trade_stops_level),
            "live_spread_points": int(si.spread),
            "avg_spread_points_500": round(avg_sp_pts, 1),
            "typical_spread_index_pts": round(avg_sp_pts * float(si.point), 3),
            "usd_per_index_pt_at_min_lot": round(float(si.volume_min) * float(si.trade_contract_size), 4),
            "bid": float(getattr(tk, "bid", 0.0) or 0.0) if tk else None,
            "ask": float(getattr(tk, "ask", 0.0) or 0.0) if tk else None,
            "bars_available": {
                "M5": len(m5),
                "M15": 0 if m15 is None else len(m15),
                "H1": 0 if h1 is None else len(h1),
            },
        }

        df = pd.DataFrame(m5)
        df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
        if "tick_volume" in df.columns and "volume" not in df.columns:
            df["volume"] = df["tick_volume"]
        df = df[["time", "open", "high", "low", "close", "tick_volume", "spread"]].copy()
        df["volume"] = df["tick_volume"]
        return specs, df
    finally:
        if shutdown_on_exit:
            mt5.shutdown()


def _simulate_trade(
    df: pd.DataFrame,
    entry_idx: int,
    direction: str,
    sl: float,
    tp: float,
    spread_cost: float,
    slippage: float,
    be_trigger_r: float = 0.0,
    max_hold_bars: int = 120,
) -> Dict[str, Any]:
    """Causal non-overlapping forward simulation from entry_idx (next bar open)."""
    is_buy = direction == "BUY"
    bar_open = float(df.iloc[entry_idx]["open"])
    entry_px = bar_open + (spread_cost + slippage) if is_buy else bar_open - slippage
    risk = (entry_px - sl) if is_buy else (sl - entry_px)
    if risk <= 0:
        return {"valid": False}
    reward = (tp - entry_px) if is_buy else (entry_px - tp)
    if reward <= 0:
        return {"valid": False}
    rr = reward / risk

    cur_sl = sl
    be_armed = False
    outcome = "TIMEOUT"
    exit_idx = min(len(df) - 1, entry_idx + max_hold_bars)
    exit_px = float(df.iloc[exit_idx]["close"])
    r_mult = 0.0

    for j in range(entry_idx, min(len(df), entry_idx + max_hold_bars + 1)):
        hi = float(df.iloc[j]["high"])
        lo = float(df.iloc[j]["low"])
        if is_buy:
            sl_hit = lo <= cur_sl
            tp_hit = hi >= tp
        else:
            sl_hit = (hi + spread_cost) >= cur_sl
            tp_hit = (lo + spread_cost) <= tp

        if sl_hit and tp_hit:
            outcome = "AMBIGUOUS"
            exit_idx = j
            exit_px = cur_sl
            r_mult = 0.0 if be_armed else -1.0
            break
        if sl_hit:
            outcome = "BE" if be_armed else "SL"
            exit_idx = j
            exit_px = cur_sl
            r_mult = 0.05 if be_armed else -1.0
            break
        if tp_hit:
            outcome = "TP"
            exit_idx = j
            exit_px = tp
            r_mult = rr
            break

        if be_trigger_r > 0 and not be_armed:
            fav = (hi - entry_px) if is_buy else (entry_px - (lo + spread_cost))
            if fav >= be_trigger_r * risk:
                be_armed = True
                cur_sl = entry_px + (0.05 * risk if is_buy else -0.05 * risk)

    if outcome == "TIMEOUT":
        diff = (exit_px - entry_px) if is_buy else (entry_px - (exit_px + spread_cost))
        r_mult = diff / risk

    ts_utc = df.iloc[entry_idx]["time"].to_pydatetime()
    return {
        "valid": True,
        "entry_idx": entry_idx,
        "exit_idx": exit_idx,
        "entry_time_utc": ts_utc.isoformat(),
        "entry_time_gst": ts_utc.astimezone(GST).strftime("%Y-%m-%d %H:%M GST"),
        "session_gst": _session_bucket_gst(ts_utc),
        "direction": direction,
        "entry": round(entry_px, 2),
        "sl": round(sl, 2),
        "tp": round(tp, 2),
        "risk_pts": round(risk, 2),
        "rr": round(rr, 2),
        "outcome": outcome,
        "r_mult": round(r_mult, 3),
        "conservative_r": round(-1.0 if outcome == "AMBIGUOUS" else r_mult, 3),
    }


def _summarize_trades(
    engine_name: str,
    trades: List[Dict[str, Any]],
    usd_per_pt_min_lot: float,
    trading_days: float,
) -> Dict[str, Any]:
    tp_c = sum(1 for t in trades if t["outcome"] == "TP")
    sl_c = sum(1 for t in trades if t["outcome"] == "SL")
    be_c = sum(1 for t in trades if t["outcome"] == "BE")
    amb_c = sum(1 for t in trades if t["outcome"] == "AMBIGUOUS")
    to_c = sum(1 for t in trades if t["outcome"] == "TIMEOUT")
    decided = tp_c + sl_c + amb_c
    wr = round((tp_c / decided) * 100.0, 1) if decided > 0 else 0.0

    net_r = round(sum(t["r_mult"] for t in trades), 2)
    cons_r = round(sum(t["conservative_r"] for t in trades), 2)
    est_usd = round(sum(t["r_mult"] * t["risk_pts"] * usd_per_pt_min_lot for t in trades), 2)

    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    for t in trades:
        eq += t["conservative_r"]
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd

    # Session breakdown (Oman GST)
    sess_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for t in trades:
        sess_map[t["session_gst"]].append(t)
    sessions = {}
    best_session = None
    best_sess_r = -1e9
    for sname, srows in sorted(sess_map.items()):
        stp = sum(1 for x in srows if x["outcome"] == "TP")
        ssl = sum(1 for x in srows if x["outcome"] in ("SL", "AMBIGUOUS"))
        sr = round(sum(x["conservative_r"] for x in srows), 2)
        swr = round((stp / (stp + ssl)) * 100.0, 1) if (stp + ssl) > 0 else 0.0
        sessions[sname] = {"trades": len(srows), "tp": stp, "sl": ssl, "win_rate_pct": swr, "net_r": sr}
        if len(srows) >= 2 and sr > best_sess_r:
            best_sess_r = sr
            best_session = sname

    return {
        "engine": engine_name,
        "total_trades": len(trades),
        "trades_per_day": round(len(trades) / max(1.0, trading_days), 2),
        "tp": tp_c,
        "sl": sl_c,
        "be": be_c,
        "ambiguous": amb_c,
        "timeout": to_c,
        "win_rate_pct": wr,
        "net_r": net_r,
        "conservative_r": cons_r,
        "max_drawdown_r": round(max_dd, 2),
        "est_net_usd_at_min_lot_005": est_usd,
        "best_session_gst": best_session or "N/A",
        "session_breakdown_gst": sessions,
    }


def run_ustec_shadow_backtest(
    symbol: str = DEFAULT_SYMBOL,
    bars_count: int = 5000,
    shutdown_on_exit: bool = False,
) -> Dict[str, Any]:
    from manager.modules.amd_engine import AMDEngine
    from manager.modules.ema_pull12_engine import EMAPull12Engine
    from manager.modules.smc_engine import SMCEngine
    from manager.modules.sr_structure_shift_engine import SRStructureShiftEngine

    specs, df = _fetch_ustec_specs_and_m5(
        symbol=symbol,
        bars_count=bars_count,
        shutdown_on_exit=shutdown_on_exit,
    )
    spread_cost = float(specs["typical_spread_index_pts"])
    slippage = round(spread_cost * 0.2, 3)
    usd_per_pt = float(specs["usd_per_index_pt_at_min_lot"])
    trading_days = max(1.0, float(df["time"].dt.date.nunique()))

    warmup = 2500  # >= 208 completed H1 bars so H1 EMA200 & H1 S/R zones are fully warmed up
    all_trades_rows: List[Dict[str, Any]] = []
    engine_summaries: Dict[str, Any] = {}
    trading_days = max(1.0, float(df.iloc[warmup:]["time"].dt.date.nunique()))

    # 1. EMA_PULL12 (needs >= 205 completed H1 bars -> ~2500 M5 bars)
    ema_eng = EMAPull12Engine()
    ema_trades: List[Dict[str, Any]] = []
    i = warmup
    while i < len(df) - 2:
        win = df.iloc[max(0, i - 2550) : i + 1]
        rep = ema_eng.analyze(win, symbol=symbol)
        if getattr(rep, "valid", False) and getattr(rep, "direction", None) in ("BUY", "SELL"):
            sl = float(getattr(rep, "stop_loss", 0.0) or 0.0)
            tp = float(getattr(rep, "take_profit", 0.0) or getattr(rep, "target", 0.0) or 0.0)
            be_r = float(getattr(rep, "be_trigger_r", 0.0) or 0.0)
            sim = _simulate_trade(df, i + 1, str(rep.direction), sl, tp, spread_cost, slippage, be_trigger_r=be_r)
            if sim.get("valid"):
                sim["engine"] = "EMA_PULL12"
                sim["variant"] = "UNFILTERED"
                sim["profile"] = str(getattr(rep, "profile", ""))
                ema_trades.append(sim)
                all_trades_rows.append(sim)
                i = int(sim["exit_idx"]) + 1
                continue
        i += 1
    engine_summaries["EMA_PULL12"] = _summarize_trades("EMA_PULL12", ema_trades, usd_per_pt, trading_days)

    # 1b. EMA_PULL12 — NY-Session-Only Shadow Comparison (17:30–23:30 Oman GST)
    ema_ny_trades: List[Dict[str, Any]] = []
    i = warmup
    while i < len(df) - 2:
        entry_ts = df.iloc[i + 1]["time"].to_pydatetime()
        if not _is_ny_shadow_window_gst(entry_ts):
            i += 1
            continue
        win = df.iloc[max(0, i - 2550) : i + 1]
        rep = ema_eng.analyze(win, symbol=symbol)
        if getattr(rep, "valid", False) and getattr(rep, "direction", None) in ("BUY", "SELL"):
            sl = float(getattr(rep, "stop_loss", 0.0) or 0.0)
            tp = float(getattr(rep, "take_profit", 0.0) or getattr(rep, "target", 0.0) or 0.0)
            be_r = float(getattr(rep, "be_trigger_r", 0.0) or 0.0)
            sim = _simulate_trade(df, i + 1, str(rep.direction), sl, tp, spread_cost, slippage, be_trigger_r=be_r)
            if sim.get("valid"):
                sim["engine"] = "EMA_PULL12"
                sim["variant"] = "NY_1730_2330_GST"
                sim["profile"] = str(getattr(rep, "profile", ""))
                ema_ny_trades.append(sim)
                all_trades_rows.append(sim)
                i = int(sim["exit_idx"]) + 1
                continue
        i += 1
    ema_ny_summary = _summarize_trades("EMA_PULL12_NY_ONLY", ema_ny_trades, usd_per_pt, trading_days)

    # 2. SR_SHIFT (needs >= 60 completed H1 bars -> ~900 M5 bars)
    sr_eng = SRStructureShiftEngine()
    sr_trades: List[Dict[str, Any]] = []
    i = warmup
    while i < len(df) - 2:
        win = df.iloc[max(0, i - 950) : i + 1]
        rep = sr_eng.analyze(win, symbol=symbol)
        if getattr(rep, "valid", False) and getattr(rep, "direction", None) in ("BUY", "SELL"):
            sl = float(getattr(rep, "stop_loss", 0.0) or 0.0)
            tp = float(getattr(rep, "take_profit", 0.0) or getattr(rep, "target", 0.0) or 0.0)
            be_r = float(getattr(rep, "be_trigger_r", 0.0) or 0.0)
            sim = _simulate_trade(df, i + 1, str(rep.direction), sl, tp, spread_cost, slippage, be_trigger_r=be_r)
            if sim.get("valid"):
                sim["engine"] = "SR_SHIFT"
                sim["variant"] = "UNFILTERED"
                sim["profile"] = str(getattr(rep, "profile", ""))
                sr_trades.append(sim)
                all_trades_rows.append(sim)
                i = int(sim["exit_idx"]) + 1
                continue
        i += 1
    engine_summaries["SR_SHIFT"] = _summarize_trades("SR_SHIFT", sr_trades, usd_per_pt, trading_days)

    # 2b. SR_SHIFT — NY-Session-Only Shadow Comparison (17:30–23:30 Oman GST)
    sr_ny_trades: List[Dict[str, Any]] = []
    i = warmup
    while i < len(df) - 2:
        entry_ts = df.iloc[i + 1]["time"].to_pydatetime()
        if not _is_ny_shadow_window_gst(entry_ts):
            i += 1
            continue
        win = df.iloc[max(0, i - 950) : i + 1]
        rep = sr_eng.analyze(win, symbol=symbol)
        if getattr(rep, "valid", False) and getattr(rep, "direction", None) in ("BUY", "SELL"):
            sl = float(getattr(rep, "stop_loss", 0.0) or 0.0)
            tp = float(getattr(rep, "take_profit", 0.0) or getattr(rep, "target", 0.0) or 0.0)
            be_r = float(getattr(rep, "be_trigger_r", 0.0) or 0.0)
            sim = _simulate_trade(df, i + 1, str(rep.direction), sl, tp, spread_cost, slippage, be_trigger_r=be_r)
            if sim.get("valid"):
                sim["engine"] = "SR_SHIFT"
                sim["variant"] = "NY_1730_2330_GST"
                sim["profile"] = str(getattr(rep, "profile", ""))
                sr_ny_trades.append(sim)
                all_trades_rows.append(sim)
                i = int(sim["exit_idx"]) + 1
                continue
        i += 1
    sr_ny_summary = _summarize_trades("SR_SHIFT_NY_ONLY", sr_ny_trades, usd_per_pt, trading_days)

    # 3. AMD_SMC (AMD + SMC pure-rule + M5 ATR floor & BE=1.25R matching live overrides)
    amd_eng = AMDEngine()
    smc_eng = SMCEngine()
    amd_trades: List[Dict[str, Any]] = []
    i = warmup
    while i < len(df) - 2:
        win = df.iloc[max(0, i - 260) : i + 1]
        rep_amd = amd_eng.analyze(win, symbol=symbol, update_cooldown=False)
        chosen = None
        if getattr(rep_amd, "valid", False) and getattr(rep_amd, "direction", None) in ("BUY", "SELL"):
            chosen = ("AMD", rep_amd)
        else:
            rep_smc = smc_eng.analyze(win, symbol=symbol)
            if getattr(rep_smc, "valid", False) and getattr(rep_smc, "direction", None) in ("BUY", "SELL"):
                chosen = ("SMC", rep_smc)
        if chosen is not None:
            sub_name, rep = chosen
            sl = float(getattr(rep, "stop_loss", 0.0) or 0.0)
            tp = float(getattr(rep, "take_profit", 0.0) or getattr(rep, "target", 0.0) or 0.0)
            sim = _simulate_trade(df, i + 1, str(rep.direction), sl, tp, spread_cost, slippage, be_trigger_r=1.25)
            if sim.get("valid"):
                sim["engine"] = "AMD_SMC"
                sim["variant"] = "UNFILTERED"
                sim["profile"] = sub_name
                amd_trades.append(sim)
                all_trades_rows.append(sim)
                i = int(sim["exit_idx"]) + 1
                continue
        i += 1
    engine_summaries["AMD_SMC"] = _summarize_trades("AMD_SMC", amd_trades, usd_per_pt, trading_days)

    ny_comparison = {
        "window_gst": "17:30-23:30 Oman GST",
        "SR_SHIFT": {
            "unfiltered": {
                "trades": engine_summaries["SR_SHIFT"]["total_trades"],
                "win_rate_pct": engine_summaries["SR_SHIFT"]["win_rate_pct"],
                "net_r": engine_summaries["SR_SHIFT"]["net_r"],
                "max_drawdown_r": engine_summaries["SR_SHIFT"]["max_drawdown_r"],
            },
            "ny_only": {
                "trades": sr_ny_summary["total_trades"],
                "tp": sr_ny_summary["tp"],
                "sl": sr_ny_summary["sl"],
                "be": sr_ny_summary["be"],
                "win_rate_pct": sr_ny_summary["win_rate_pct"],
                "net_r": sr_ny_summary["net_r"],
                "conservative_r": sr_ny_summary["conservative_r"],
                "max_drawdown_r": sr_ny_summary["max_drawdown_r"],
                "est_net_usd_at_min_lot_005": sr_ny_summary["est_net_usd_at_min_lot_005"],
            },
        },
        "EMA_PULL12": {
            "unfiltered": {
                "trades": engine_summaries["EMA_PULL12"]["total_trades"],
                "win_rate_pct": engine_summaries["EMA_PULL12"]["win_rate_pct"],
                "net_r": engine_summaries["EMA_PULL12"]["net_r"],
                "max_drawdown_r": engine_summaries["EMA_PULL12"]["max_drawdown_r"],
            },
            "ny_only": {
                "trades": ema_ny_summary["total_trades"],
                "tp": ema_ny_summary["tp"],
                "sl": ema_ny_summary["sl"],
                "be": ema_ny_summary["be"],
                "win_rate_pct": ema_ny_summary["win_rate_pct"],
                "net_r": ema_ny_summary["net_r"],
                "conservative_r": ema_ny_summary["conservative_r"],
                "max_drawdown_r": ema_ny_summary["max_drawdown_r"],
                "est_net_usd_at_min_lot_005": ema_ny_summary["est_net_usd_at_min_lot_005"],
            },
        },
    }

    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": MODE,
        "live_or_demo_execution_enabled": LIVE_OR_DEMO_EXECUTION_ENABLED,
        "demo_only_enforced": True,
        "symbol_specs": specs,
        "backtest_window": {
            "start_utc": df.iloc[warmup]["time"].to_pydatetime().isoformat(),
            "end_utc": df.iloc[-1]["time"].to_pydatetime().isoformat(),
            "m5_bars_evaluated": len(df) - warmup,
            "trading_days": int(trading_days),
            "spread_assumed_idx_pts": spread_cost,
            "slippage_assumed_idx_pts": slippage,
            "zero_lookahead": True,
            "non_overlapping_positions": True,
        },
        "engines": engine_summaries,
        "ny_session_comparison": ny_comparison,
    }

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    LATEST_JSON.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    if all_trades_rows:
        fieldnames = [
            "engine", "variant", "profile", "entry_time_utc", "entry_time_gst", "session_gst",
            "direction", "entry", "sl", "tp", "risk_pts", "rr", "outcome", "r_mult", "conservative_r",
        ]
        with TRADES_CSV.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
            w.writeheader()
            w.writerows(all_trades_rows)

    return result


if __name__ == "__main__":
    out = run_ustec_shadow_backtest(shutdown_on_exit=True)
    print(json.dumps(out, indent=2, ensure_ascii=False))
