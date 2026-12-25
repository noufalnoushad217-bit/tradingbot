"""
NOUFAL TRADING SYSTEM — AUTONOMOUS STRATEGY DISCOVERY & MUTATION SANDBOX
=========================================================================
Isolated, read-only Research Lab sandbox that autonomously designs, combines,
and mutates pure rule-based trading strategy candidates (ZERO scoring system)
across XAUUSDm, BTCUSDm, and USTECm using fresh MT5 M5/M15/H1 history, recent
journal outcomes, and regime_router states.

SAFETY GUARANTEES:
  - MODE = "ISOLATED_SHADOW_DISCOVERY_SANDBOX"
  - AUTO_DEPLOY_ENABLED = False
  - LIVE_OR_DEMO_EXECUTION_ENABLED = False
  - USES_SCORING_SYSTEM = False
  - NEVER places, modifies, or closes MT5 orders
  - NEVER modifies live engines (270001-270004), system_manager.py, or DEMO_ONLY=True
  - NEVER calls process-global mt5.shutdown() when shutdown_on_exit=False
  - Zero look-ahead (strictly completed HTF bars, causal next-bar open entry,
    realistic Exness spread + slippage, worst-case SL-first tie-breaking)
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

MODE = "ISOLATED_SHADOW_DISCOVERY_SANDBOX"
AUTO_DEPLOY_ENABLED = False
LIVE_OR_DEMO_EXECUTION_ENABLED = False
USES_SCORING_SYSTEM = False

MANAGER_DIR = PROJECT_ROOT / "manager"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
CANDIDATES_MANAGER_PATH = MANAGER_DIR / "research_lab_candidates.json"
CANDIDATES_REPORTS_PATH = REPORTS_DIR / "research_lab_candidates.json"
REGIME_ROUTER_PATH = REPORTS_DIR / "regime_router_latest.json"
STAGNATION_JOURNAL_PATH = MANAGER_DIR / "stagnation_guard_journal.jsonl"

GST = timezone(timedelta(hours=4))
DEFAULT_SYMBOLS = ("XAUUSDm", "BTCUSDm", "USTECm")

# Strict Promotion Gate Thresholds (Out-Of-Sample)
PROMOTION_GATE = {
    "min_oos_trades": 20,
    "min_oos_net_r": 0.01,
    "min_oos_profit_factor": 1.30,
    "max_oos_drawdown_r": 6.0,
    "min_regime_floor_r": -1.5,  # Neither CHOP nor TREND may bleed below -1.5R OOS
    "must_beat_baseline": True,
}


def _read_json_safe(path: Path) -> Dict[str, Any]:
    try:
        if path.is_file():
            d = json.loads(path.read_text(encoding="utf-8-sig"))
            return d if isinstance(d, dict) else {}
    except Exception:
        pass
    return {}


def _read_stagnation_context() -> Dict[str, Any]:
    harvests = 0
    harvest_usd = 0.0
    advisories = 0
    if STAGNATION_JOURNAL_PATH.is_file():
        try:
            for line in STAGNATION_JOURNAL_PATH.read_text(encoding="utf-8-sig", errors="ignore").splitlines()[-200:]:
                if not line.strip():
                    continue
                rec = json.loads(line)
                act = str(rec.get("action") or "")
                if act == "HARVEST_CLOSED":
                    harvests += 1
                    harvest_usd += float(rec.get("net_pnl_usd") or 0.0)
                elif act == "ADVISORY_LOGGED":
                    advisories += 1
        except Exception:
            pass
    return {
        "recent_harvests": harvests,
        "recent_harvest_usd": round(harvest_usd, 2),
        "recent_advisories": advisories,
    }


def _ema(arr: np.ndarray, period: int) -> np.ndarray:
    out = np.empty_like(arr, dtype=np.float64)
    if len(arr) == 0:
        return out
    alpha = 2.0 / (period + 1.0)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    out = np.empty(n, dtype=np.float64)
    out[0] = tr[0]
    alpha = 1.0 / period
    for i in range(1, n):
        out[i] = alpha * tr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _session_bucket_gst(ts_sec: int) -> str:
    dt_g = datetime.fromtimestamp(int(ts_sec), tz=timezone.utc).astimezone(GST)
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


def _passes_session_filter(hhmm_gst: int, session_filter: str) -> bool:
    if session_filter == "ALL_ACTIVE":
        return not (60 <= hhmm_gst < 240)  # skip 01:00-04:00 GST dead hours
    if session_filter == "LONDON_NY":
        return (12 * 60) <= hhmm_gst <= (23 * 60 + 30)
    if session_filter == "NY_ONLY":
        return (17 * 60 + 30) <= hhmm_gst <= (23 * 60 + 30)
    if session_filter == "LONDON_ONLY":
        return (12 * 60) <= hhmm_gst < (17 * 60 + 30)
    return True


def _fetch_mt5_multi_tf(
    symbols: Tuple[str, ...] = DEFAULT_SYMBOLS,
    m5_bars: int = 5000,
    shutdown_on_exit: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Strictly read-only MT5 M5/M15/H1 fetch. Never places/modifies/closes orders."""
    import MetaTrader5 as mt5  # type: ignore

    if mt5.terminal_info() is None:
        if not mt5.initialize():
            raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")

    datasets: Dict[str, Dict[str, Any]] = {}
    try:
        for sym in symbols:
            mt5.symbol_select(sym, True)
            si = mt5.symbol_info(sym)
            if si is None:
                continue
            r_m5 = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_M5, 1, m5_bars)
            r_m15 = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_M15, 1, 2000)
            r_h1 = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_H1, 1, 1000)
            if r_m5 is None or len(r_m5) < 1200 or r_m15 is None or len(r_m15) < 300 or r_h1 is None or len(r_h1) < 220:
                continue

            point = float(si.point)
            avg_sp_pts = float(np.mean([int(b["spread"]) for b in r_m5[-500:]]))
            spread_px = round(avg_sp_pts * point, int(si.digits) + 1)
            slippage_px = round(spread_px * 0.20, int(si.digits) + 1)

            datasets[sym] = {
                "symbol": sym,
                "digits": int(si.digits),
                "point": point,
                "min_lot": float(si.volume_min),
                "avg_spread_points": round(avg_sp_pts, 1),
                "spread_px": spread_px,
                "slippage_px": slippage_px,
                "m5": r_m5,
                "m15": r_m15,
                "h1": r_h1,
            }
    finally:
        if shutdown_on_exit:
            mt5.shutdown()
    return datasets


def _prepare_causal_features(ds: Dict[str, Any]) -> Dict[str, Any]:
    """Precompute strictly causal (zero-look-ahead) M5, M15, and H1 feature arrays."""
    m5 = ds["m5"]
    m15 = ds["m15"]
    h1 = ds["h1"]

    t5 = np.array([int(r["time"]) for r in m5], dtype=np.int64)
    o5 = np.array([float(r["open"]) for r in m5], dtype=np.float64)
    h5 = np.array([float(r["high"]) for r in m5], dtype=np.float64)
    l5 = np.array([float(r["low"]) for r in m5], dtype=np.float64)
    c5 = np.array([float(r["close"]) for r in m5], dtype=np.float64)
    n5 = len(t5)

    ema12_5 = _ema(c5, 12)
    ema50_5 = _ema(c5, 50)
    atr5 = _atr(h5, l5, c5, 14)

    # M15 completed bars
    t15 = np.array([int(r["time"]) for r in m15], dtype=np.int64)
    c15 = np.array([float(r["close"]) for r in m15], dtype=np.float64)
    ema12_15 = _ema(c15, 12)
    ema50_15 = _ema(c15, 50)
    ema200_15 = _ema(c15, 200)
    # Causal map: last M15 bar whose close time (t15 + 900) <= t5 + 300
    m15_idx = np.searchsorted(t15 + 900, t5 + 300, side="right") - 1

    # H1 completed bars
    t60 = np.array([int(r["time"]) for r in h1], dtype=np.int64)
    o60 = np.array([float(r["open"]) for r in h1], dtype=np.float64)
    h60 = np.array([float(r["high"]) for r in h1], dtype=np.float64)
    l60 = np.array([float(r["low"]) for r in h1], dtype=np.float64)
    c60 = np.array([float(r["close"]) for r in h1], dtype=np.float64)
    ema12_60 = _ema(c60, 12)
    ema20_60 = _ema(c60, 20)
    ema50_60 = _ema(c60, 50)
    ema200_60 = _ema(c60, 200)
    atr60 = _atr(h60, l60, c60, 14)
    h1_idx = np.searchsorted(t60 + 3600, t5 + 300, side="right") - 1

    # Causal H1 regime array (TREND vs CHOP) per H1 bar
    h1_is_trend = np.zeros(len(t60), dtype=np.bool_)
    h1_dir_sign = np.sign(c60 - o60)
    for k in range(25, len(t60)):
        flips = 0
        valid_pairs = 0
        for j in range(k - 11, k + 1):
            if h1_dir_sign[j] != 0 and h1_dir_sign[j - 1] != 0:
                valid_pairs += 1
                if h1_dir_sign[j] != h1_dir_sign[j - 1]:
                    flips += 1
        flip_ratio = (flips / valid_pairs) if valid_pairs > 0 else 1.0
        sep = abs(ema20_60[k] - ema50_60[k]) / max(atr60[k], 1e-9)
        if flip_ratio <= 0.55 and sep >= 0.35:
            h1_is_trend[k] = True

    # Oman GST minute-of-day for each M5 bar
    hhmm_gst = np.empty(n5, dtype=np.int32)
    day_key_gst = np.empty(n5, dtype=np.int32)
    for i in range(n5):
        dt_g = datetime.fromtimestamp(int(t5[i]), tz=timezone.utc).astimezone(GST)
        hhmm_gst[i] = dt_g.hour * 60 + dt_g.minute
        day_key_gst[i] = dt_g.year * 10000 + dt_g.month * 100 + dt_g.day

    # Precompute causal London (12:00-12:25 GST) & NY (17:30-17:55 GST) 30-min Opening Ranges
    orb_hi = np.full(n5, np.nan, dtype=np.float64)
    orb_lo = np.full(n5, np.nan, dtype=np.float64)
    orb_active = np.zeros(n5, dtype=np.bool_)
    cur_day = -1
    lon_h = lon_l = ny_h = ny_l = np.nan
    for i in range(n5):
        dk = int(day_key_gst[i])
        hm = int(hhmm_gst[i])
        if dk != cur_day:
            cur_day = dk
            lon_h = lon_l = ny_h = ny_l = np.nan
        # Build London ORB during 12:00..12:25 GST (6 M5 bars)
        if 12 * 60 <= hm < 12 * 60 + 30:
            lon_h = h5[i] if math.isnan(lon_h) else max(lon_h, h5[i])
            lon_l = l5[i] if math.isnan(lon_l) else min(lon_l, l5[i])
        elif 12 * 60 + 30 <= hm < 15 * 60 + 30 and not math.isnan(lon_h):
            orb_hi[i] = lon_h
            orb_lo[i] = lon_l
            orb_active[i] = True
        # Build NY ORB during 17:30..17:55 GST (6 M5 bars)
        if 17 * 60 + 30 <= hm < 18 * 60:
            ny_h = h5[i] if math.isnan(ny_h) else max(ny_h, h5[i])
            ny_l = l5[i] if math.isnan(ny_l) else min(ny_l, l5[i])
        elif 18 * 60 <= hm < 21 * 60 and not math.isnan(ny_h):
            orb_hi[i] = ny_h
            orb_lo[i] = ny_l
            orb_active[i] = True

    return {
        "symbol": ds["symbol"],
        "spread_px": ds["spread_px"],
        "slippage_px": ds["slippage_px"],
        "avg_spread_points": ds["avg_spread_points"],
        "usd_per_pt_fixed_lot": 0.05 if "USTEC" in ds["symbol"].upper() else (0.01 if "BTC" in ds["symbol"].upper() else 1.0),
        "n5": n5,
        "t5": t5, "o5": o5, "h5": h5, "l5": l5, "c5": c5,
        "ema12_5": ema12_5, "ema50_5": ema50_5, "atr5": atr5,
        "m15_idx": m15_idx, "c15": c15, "ema12_15": ema12_15, "ema50_15": ema50_15, "ema200_15": ema200_15,
        "h1_idx": h1_idx, "c60": c60, "ema12_60": ema12_60, "ema20_60": ema20_60,
        "ema50_60": ema50_60, "ema200_60": ema200_60, "atr60": atr60, "h1_is_trend": h1_is_trend,
        "hhmm_gst": hhmm_gst,
        "orb_hi": orb_hi, "orb_lo": orb_lo, "orb_active": orb_active,
    }


def _evaluate_candidate_signals(feat: Dict[str, Any], spec: Dict[str, Any]) -> Tuple[np.ndarray, np.ndarray]:
    """Generate pure-rule boolean signal array (dir: +1 BUY / -1 SELL / 0 NONE) and SL price array."""
    n5 = feat["n5"]
    sig_dir = np.zeros(n5, dtype=np.int8)
    sig_sl = np.zeros(n5, dtype=np.float64)

    o5, h5, l5, c5 = feat["o5"], feat["h5"], feat["l5"], feat["c5"]
    ema12_5, atr5 = feat["ema12_5"], feat["atr5"]
    m15_idx, c15, ema12_15, ema200_15 = feat["m15_idx"], feat["c15"], feat["ema12_15"], feat["ema200_15"]
    h1_idx, c60, ema12_60, ema20_60, ema50_60, ema200_60 = (
        feat["h1_idx"], feat["c60"], feat["ema12_60"], feat["ema20_60"], feat["ema50_60"], feat["ema200_60"]
    )
    hhmm_gst = feat["hhmm_gst"]
    h1_is_trend = feat["h1_is_trend"]
    orb_hi, orb_lo, orb_active = feat["orb_hi"], feat["orb_lo"], feat["orb_active"]

    family = spec["family"]
    sess_filter = spec["session_filter"]
    sl_atr_floor = float(spec["sl_atr_floor"])
    regime_gate = spec.get("regime_gate", "ANY")

    start_bar = 220
    for i in range(start_bar, n5 - 2):
        if not _passes_session_filter(int(hhmm_gst[i + 1]), sess_filter):
            continue
        mi = int(m15_idx[i])
        hi = int(h1_idx[i])
        if mi < 205 or hi < 205:
            continue

        is_tr = bool(h1_is_trend[hi])
        if regime_gate == "TREND_ONLY" and not is_tr:
            continue
        if regime_gate == "CHOP_ONLY" and is_tr:
            continue

        rng = h5[i] - l5[i]
        if rng <= 1e-9 or atr5[i] <= 1e-9:
            continue
        body = abs(c5[i] - o5[i])
        body_ratio = body / rng
        bull_bar = c5[i] > o5[i]
        bear_bar = c5[i] < o5[i]

        h1_bull = (ema20_60[hi] > ema50_60[hi]) and (c60[hi] > ema50_60[hi])
        h1_bear = (ema20_60[hi] < ema50_60[hi]) and (c60[hi] < ema50_60[hi])

        if family == "SWEEP_RECLAIM_H1_TREND":
            lb = int(spec.get("sweep_lookback", 16))
            prev_lo = float(np.min(l5[i - lb : i]))
            prev_hi = float(np.max(h5[i - lb : i]))
            if h1_bull and bull_bar and body_ratio >= 0.45 and l5[i] < prev_lo and c5[i] > prev_lo:
                sl = min(l5[i] - 0.15 * atr5[i], c5[i] - sl_atr_floor * atr5[i])
                sig_dir[i] = 1
                sig_sl[i] = sl
            elif h1_bear and bear_bar and body_ratio >= 0.45 and h5[i] > prev_hi and c5[i] < prev_hi:
                sl = max(h5[i] + 0.15 * atr5[i], c5[i] + sl_atr_floor * atr5[i])
                sig_dir[i] = -1
                sig_sl[i] = sl

        elif family == "EMA12_200_DISPLACEMENT_PULLBACK":
            h1_ema_bull = ema12_60[hi] > ema200_60[hi]
            h1_ema_bear = ema12_60[hi] < ema200_60[hi]
            m15_ema_bull = ema12_15[mi] > ema200_15[mi]
            m15_ema_bear = ema12_15[mi] < ema200_15[mi]
            if h1_ema_bull and m15_ema_bull and bull_bar and body_ratio >= 0.50:
                touched = (l5[i] <= ema12_5[i]) or (l5[i - 1] <= ema12_5[i - 1])
                if touched and c5[i] > ema12_5[i] and c5[i] > h5[i - 1]:
                    sl = min(min(l5[i], l5[i - 1]) - 0.15 * atr5[i], c5[i] - sl_atr_floor * atr5[i])
                    sig_dir[i] = 1
                    sig_sl[i] = sl
            elif h1_ema_bear and m15_ema_bear and bear_bar and body_ratio >= 0.50:
                touched = (h5[i] >= ema12_5[i]) or (h5[i - 1] >= ema12_5[i - 1])
                if touched and c5[i] < ema12_5[i] and c5[i] < l5[i - 1]:
                    sl = max(max(h5[i], h5[i - 1]) + 0.15 * atr5[i], c5[i] + sl_atr_floor * atr5[i])
                    sig_dir[i] = -1
                    sig_sl[i] = sl

        elif family == "CHOP_SWEEP_MEAN_REVERSION":
            lb = int(spec.get("sweep_lookback", 18))
            prev_lo = float(np.min(l5[i - lb : i]))
            prev_hi = float(np.max(h5[i - lb : i]))
            lower_wick = (min(o5[i], c5[i]) - l5[i]) / rng
            upper_wick = (h5[i] - max(o5[i], c5[i])) / rng
            if l5[i] < prev_lo and c5[i] > prev_lo and lower_wick >= 0.48:
                sl = min(l5[i] - 0.20 * atr5[i], c5[i] - sl_atr_floor * atr5[i])
                sig_dir[i] = 1
                sig_sl[i] = sl
            elif h5[i] > prev_hi and c5[i] < prev_hi and upper_wick >= 0.48:
                sl = max(h5[i] + 0.20 * atr5[i], c5[i] + sl_atr_floor * atr5[i])
                sig_dir[i] = -1
                sig_sl[i] = sl

        elif family == "VOLATILITY_SQUEEZE_BREAKOUT":
            sq_hi = float(np.max(h5[i - 6 : i]))
            sq_lo = float(np.min(l5[i - 6 : i]))
            is_squeezed = (sq_hi - sq_lo) <= (2.5 * atr5[i])
            brk_hi = float(np.max(h5[i - 12 : i]))
            brk_lo = float(np.min(l5[i - 12 : i]))
            if is_squeezed and rng >= 1.30 * atr5[i] and body_ratio >= 0.55:
                if h1_bull and bull_bar and c5[i] > brk_hi:
                    sl = min(l5[i] - 0.10 * atr5[i], c5[i] - sl_atr_floor * atr5[i])
                    sig_dir[i] = 1
                    sig_sl[i] = sl
                elif h1_bear and bear_bar and c5[i] < brk_lo:
                    sl = max(h5[i] + 0.10 * atr5[i], c5[i] + sl_atr_floor * atr5[i])
                    sig_dir[i] = -1
                    sig_sl[i] = sl

        elif family == "SESSION_ORB_RETEST":
            if not orb_active[i]:
                continue
            ohi = orb_hi[i]
            olo = orb_lo[i]
            if h1_bull and bull_bar and body_ratio >= 0.50 and l5[i] <= ohi and c5[i] > ohi and c5[i - 1] >= olo:
                sl = min(l5[i] - 0.15 * atr5[i], c5[i] - sl_atr_floor * atr5[i])
                sig_dir[i] = 1
                sig_sl[i] = sl
            elif h1_bear and bear_bar and body_ratio >= 0.50 and h5[i] >= olo and c5[i] < olo and c5[i - 1] <= ohi:
                sl = max(h5[i] + 0.15 * atr5[i], c5[i] + sl_atr_floor * atr5[i])
                sig_dir[i] = -1
                sig_sl[i] = sl

    return sig_dir, sig_sl


def _simulate_slice(
    feat: Dict[str, Any],
    sig_dir: np.ndarray,
    sig_sl: np.ndarray,
    start_idx: int,
    end_idx: int,
    spec: Dict[str, Any],
) -> Dict[str, Any]:
    """Causal non-overlapping simulation on [start_idx, end_idx) with realistic spread+slippage."""
    o5, h5, l5, c5, t5 = feat["o5"], feat["h5"], feat["l5"], feat["c5"], feat["t5"]
    m15_idx, c15, ema12_15 = feat["m15_idx"], feat["c15"], feat["ema12_15"]
    h1_idx, h1_is_trend = feat["h1_idx"], feat["h1_is_trend"]
    spread = float(feat["spread_px"])
    slippage = float(feat["slippage_px"])

    rr = float(spec["rr"])
    be_r = float(spec.get("be_trigger_r", 0.0))
    use_stag = bool(spec.get("stagnation_harvest", False))
    stag_bars = 21 if "BTC" in feat["symbol"].upper() else 15  # 105m BTC / 75m XAU & USTEC
    max_hold = 120

    trades: List[Dict[str, Any]] = []
    i = start_idx
    while i < end_idx - 2:
        d = int(sig_dir[i])
        if d == 0:
            i += 1
            continue
        is_buy = d == 1
        entry_idx = i + 1
        bar_open = o5[entry_idx]
        entry_px = (bar_open + spread + slippage) if is_buy else (bar_open - slippage)
        sl = float(sig_sl[i])
        risk = (entry_px - sl) if is_buy else (sl - entry_px)
        if risk <= spread * 1.5:
            i += 1
            continue
        tp = (entry_px + rr * risk) if is_buy else (entry_px - rr * risk)

        cur_sl = sl
        be_armed = False
        outcome = "TIMEOUT"
        exit_idx = min(end_idx - 1, entry_idx + max_hold)
        r_mult = 0.0

        for j in range(entry_idx, min(end_idx, entry_idx + max_hold + 1)):
            hi_j = h5[j]
            lo_j = l5[j]
            if is_buy:
                sl_hit = lo_j <= cur_sl
                tp_hit = hi_j >= tp
            else:
                sl_hit = (hi_j + spread) >= cur_sl
                tp_hit = (lo_j + spread) <= tp

            if sl_hit and tp_hit:
                outcome = "SL"  # Conservative worst-case tie-break
                exit_idx = j
                r_mult = 0.05 if be_armed else -1.0
                break
            if sl_hit:
                outcome = "BE" if be_armed else "SL"
                exit_idx = j
                r_mult = 0.05 if be_armed else -1.0
                break
            if tp_hit:
                outcome = "TP"
                exit_idx = j
                r_mult = rr
                break

            if be_r > 0 and not be_armed:
                fav = (hi_j - entry_px) if is_buy else (entry_px - (lo_j + spread))
                if fav >= be_r * risk:
                    be_armed = True
                    cur_sl = entry_px + (0.05 * risk if is_buy else -0.05 * risk)

            # Causal Stagnation Profit-Harvest Guard mirror
            if use_stag and (j - entry_idx) >= stag_bars:
                cur_px = c5[j] if is_buy else (c5[j] + spread)
                cur_move = (cur_px - entry_px) if is_buy else (entry_px - cur_px)
                cur_r = cur_move / risk
                tp_prog = cur_r / rr
                if 0.15 < cur_r and tp_prog < 0.45:
                    mj = int(m15_idx[j])
                    opp_m15 = (c15[mj] < ema12_15[mj]) if is_buy else (c15[mj] > ema12_15[mj])
                    if opp_m15:
                        outcome = "HARVEST"
                        exit_idx = j
                        r_mult = cur_r - (slippage / risk)
                        break

        if outcome == "TIMEOUT":
            ex_px = c5[exit_idx]
            diff = (ex_px - entry_px) if is_buy else (entry_px - (ex_px + spread))
            r_mult = diff / risk

        hi_entry = int(h1_idx[i])
        reg = "TREND" if bool(h1_is_trend[hi_entry]) else "CHOP"
        usd_per_pt = float(feat.get("usd_per_pt_fixed_lot", 0.05))
        pnl_usd = round(float(r_mult) * float(risk) * usd_per_pt, 2)
        trades.append({
            "outcome": outcome,
            "r_mult": round(float(r_mult), 3),
            "pnl_usd": pnl_usd,
            "regime": reg,
            "session_gst": _session_bucket_gst(int(t5[entry_idx])),
        })
        i = exit_idx + 1

    n_tr = len(trades)
    wins = sum(1 for t in trades if t["r_mult"] > 0.05)
    losses = sum(1 for t in trades if t["r_mult"] < -0.05)
    harvests = sum(1 for t in trades if t["outcome"] == "HARVEST")
    wr = round((wins / max(1, wins + losses)) * 100.0, 1) if (wins + losses) > 0 else 0.0
    gross_win = sum(t["r_mult"] for t in trades if t["r_mult"] > 0)
    gross_loss = abs(sum(t["r_mult"] for t in trades if t["r_mult"] < 0))
    pf = round(gross_win / gross_loss, 2) if gross_loss > 1e-6 else (9.99 if gross_win > 0 else 0.0)
    net_r = round(sum(t["r_mult"] for t in trades), 2)

    eq = peak = max_dd = 0.0
    v_start = 100.0
    v_eq = v_start
    v_peak = v_start
    v_max_dd_usd = 0.0
    for t in trades:
        eq += t["r_mult"]
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd
        v_eq += t["pnl_usd"]
        if v_eq > v_peak:
            v_peak = v_eq
        v_dd = v_peak - v_eq
        if v_dd > v_max_dd_usd:
            v_max_dd_usd = v_dd

    v_eq = round(v_eq, 2)
    v_delta = round(v_eq - v_start, 2)
    v_delta_pct = round((v_delta / v_start) * 100.0, 2)
    v_max_dd_usd = round(v_max_dd_usd, 2)
    v_max_dd_pct = round((v_max_dd_usd / v_start) * 100.0, 2)

    trend_r = round(sum(t["r_mult"] for t in trades if t["regime"] == "TREND"), 2)
    trend_n = sum(1 for t in trades if t["regime"] == "TREND")
    chop_r = round(sum(t["r_mult"] for t in trades if t["regime"] == "CHOP"), 2)
    chop_n = sum(1 for t in trades if t["regime"] == "CHOP")

    sess_r: Dict[str, float] = defaultdict(float)
    sess_n: Dict[str, int] = defaultdict(int)
    for t in trades:
        sess_r[t["session_gst"]] += t["r_mult"]
        sess_n[t["session_gst"]] += 1
    best_sess = "N/A"
    if sess_r:
        ranked = sorted(sess_r.items(), key=lambda kv: kv[1], reverse=True)
        best_sess = f"{ranked[0][0]} ({ranked[0][1]:+.2f}R / {sess_n[ranked[0][0]]}T)"

    return {
        "trades": n_tr,
        "wins": wins,
        "losses": losses,
        "harvests": harvests,
        "win_rate_pct": wr,
        "profit_factor": pf,
        "net_r": net_r,
        "max_drawdown_r": round(max_dd, 2),
        "virtual_100_equity_usd": v_eq,
        "virtual_100_delta_usd": v_delta,
        "virtual_100_delta_pct": v_delta_pct,
        "virtual_100_max_dd_usd": v_max_dd_usd,
        "virtual_100_max_dd_pct": v_max_dd_pct,
        "trend_trades": trend_n,
        "trend_net_r": trend_r,
        "chop_trades": chop_n,
        "chop_net_r": chop_r,
        "best_session_gst": best_sess,
    }


def _build_mutation_catalog() -> List[Dict[str, Any]]:
    """Generate clean, non-scoring pure-rule candidate strategies & mutations."""
    specs: List[Dict[str, Any]] = []
    # Baseline (must beat this per symbol)
    specs.append({
        "id": "BASE_EMA12_200_ALL_RR25",
        "is_baseline": True,
        "family": "EMA12_200_DISPLACEMENT_PULLBACK",
        "session_filter": "ALL_ACTIVE",
        "rr": 2.5,
        "sl_atr_floor": 1.3,
        "be_trigger_r": 0.0,
        "stagnation_harvest": False,
        "regime_gate": "ANY",
        "rules_summary": "Baseline: H1+M15 EMA12/200 aligned + M5 EMA12 touch + >=50% displacement close | ALL_ACTIVE | SL>=1.3 ATR | RR 2.5",
    })

    # Family 1: EMA12/200 Displacement Pullback mutations (session + stagnation harvest + RR)
    for sess in ("LONDON_NY", "NY_ONLY"):
        for stag in (False, True):
            for rr in (2.0, 3.0):
                specs.append({
                    "id": f"CAND_EMA12_{sess}_RR{int(rr*10)}_{'STAG' if stag else 'HOLD'}",
                    "family": "EMA12_200_DISPLACEMENT_PULLBACK",
                    "session_filter": sess,
                    "rr": rr,
                    "sl_atr_floor": 1.4,
                    "be_trigger_r": 1.2 if rr >= 3.0 else 0.0,
                    "stagnation_harvest": stag,
                    "regime_gate": "ANY",
                    "rules_summary": f"H1+M15 EMA12/200 trend + M5 EMA12 pullback & >=50% displacement reclaim | {sess} GST | SL>=1.4 ATR | RR {rr}" + (" | Stagnation Profit-Harvest ON" if stag else ""),
                })

    # Family 2: Sweep + Reclaim in H1 Trend (SMC/PO3 liquidity sweep)
    for lb in (12, 18):
        for sess in ("ALL_ACTIVE", "LONDON_NY", "NY_ONLY"):
            for stag in (False, True):
                specs.append({
                    "id": f"CAND_SWEEP{lb}_{sess}_{'STAG' if stag else 'HOLD'}",
                    "family": "SWEEP_RECLAIM_H1_TREND",
                    "sweep_lookback": lb,
                    "session_filter": sess,
                    "rr": 2.5,
                    "sl_atr_floor": 1.25,
                    "be_trigger_r": 1.2,
                    "stagnation_harvest": stag,
                    "regime_gate": "ANY",
                    "rules_summary": f"H1 EMA20/50 trend + M5 {lb}-bar liquidity sweep & >=45% displacement reclaim | {sess} GST | SL>=1.25 ATR | RR 2.5 | BE 1.2R" + (" | Stagnation Harvest ON" if stag else ""),
                })

    # Family 3: CHOP Sweep Mean-Reversion (counter-sweep wick rejection)
    for sess in ("ALL_ACTIVE", "LONDON_NY"):
        for stag in (False, True):
            for rr in (2.0, 2.5):
                specs.append({
                    "id": f"CAND_CHOP_REV_{sess}_RR{int(rr*10)}_{'STAG' if stag else 'HOLD'}",
                    "family": "CHOP_SWEEP_MEAN_REVERSION",
                    "sweep_lookback": 18,
                    "session_filter": sess,
                    "rr": rr,
                    "sl_atr_floor": 1.25,
                    "be_trigger_r": 0.0,
                    "stagnation_harvest": stag,
                    "regime_gate": "ANY",
                    "rules_summary": f"18-bar swing sweep + >=48% rejection wick close back inside range | {sess} GST | SL>=1.25 ATR | RR {rr}" + (" | Stagnation Harvest ON" if stag else ""),
                })

    # Family 4: Volatility Squeeze Expansion Breakout
    for sess in ("LONDON_NY", "NY_ONLY"):
        for stag in (False, True):
            specs.append({
                "id": f"CAND_SQUEEZE_BRK_{sess}_{'STAG' if stag else 'HOLD'}",
                "family": "VOLATILITY_SQUEEZE_BREAKOUT",
                "session_filter": sess,
                "rr": 2.5,
                "sl_atr_floor": 1.3,
                "be_trigger_r": 1.2,
                "stagnation_harvest": stag,
                "regime_gate": "ANY",
                "rules_summary": f"6-bar ATR compression squeeze -> >=1.3x ATR expansion bar breaking 12-bar range with H1 EMA20/50 trend | {sess} GST | RR 2.5" + (" | Stagnation Harvest ON" if stag else ""),
            })

    # Family 5: Session Opening Range Breakout + Retest (London 12:00 / NY 17:30 GST)
    for stag in (False, True):
        for rr in (2.0, 2.5):
            specs.append({
                "id": f"CAND_ORB_RETEST_RR{int(rr*10)}_{'STAG' if stag else 'HOLD'}",
                "family": "SESSION_ORB_RETEST",
                "session_filter": "LONDON_NY",
                "rr": rr,
                "sl_atr_floor": 1.25,
                "be_trigger_r": 0.0,
                "stagnation_harvest": stag,
                "regime_gate": "ANY",
                "rules_summary": f"London (12:00 GST) & NY (17:30 GST) 30m Opening Range Breakout + M5 retest displacement in H1 trend | RR {rr}" + (" | Stagnation Harvest ON" if stag else ""),
            })

    return specs


def run_strategy_discovery_sandbox(
    symbols: Tuple[str, ...] = DEFAULT_SYMBOLS,
    m5_bars: int = 5000,
    shutdown_on_exit: bool = False,
) -> Dict[str, Any]:
    """Run autonomous pure-rule strategy discovery & mutation in isolated shadow sandbox."""
    datasets = _fetch_mt5_multi_tf(symbols=symbols, m5_bars=m5_bars, shutdown_on_exit=shutdown_on_exit)
    regime_doc = _read_json_safe(REGIME_ROUTER_PATH)
    stag_ctx = _read_stagnation_context()
    catalog = _build_mutation_catalog()

    all_candidates: List[Dict[str, Any]] = []
    ready_candidates: List[Dict[str, Any]] = []
    baselines_by_symbol: Dict[str, Any] = {}

    for sym, ds in datasets.items():
        feat = _prepare_causal_features(ds)
        n5 = feat["n5"]
        warmup = 250
        split_idx = warmup + (n5 - warmup) // 2  # Strict 50% IS / 50% OOS chronological split

        # Evaluate baseline first
        base_spec = catalog[0]
        b_dir, b_sl = _evaluate_candidate_signals(feat, base_spec)
        b_is = _simulate_slice(feat, b_dir, b_sl, warmup, split_idx, base_spec)
        b_oos = _simulate_slice(feat, b_dir, b_sl, split_idx, n5, base_spec)
        base_oos_r = float(b_oos["net_r"])
        baselines_by_symbol[sym] = {
            "id": base_spec["id"],
            "spread_px": feat["spread_px"],
            "slippage_px": feat["slippage_px"],
            "is_stats": b_is,
            "oos_stats": b_oos,
        }

        # Evaluate all mutated candidates
        for spec in catalog[1:]:
            s_dir, s_sl = _evaluate_candidate_signals(feat, spec)
            is_st = _simulate_slice(feat, s_dir, s_sl, warmup, split_idx, spec)
            oos_st = _simulate_slice(feat, s_dir, s_sl, split_idx, n5, spec)

            gate_failures: List[str] = []
            if oos_st["trades"] < PROMOTION_GATE["min_oos_trades"]:
                gate_failures.append(f"OOS trades {oos_st['trades']} < {PROMOTION_GATE['min_oos_trades']}")
            if oos_st["net_r"] < PROMOTION_GATE["min_oos_net_r"]:
                gate_failures.append(f"OOS Net R {oos_st['net_r']:+.2f}R <= 0")
            if oos_st["net_r"] <= base_oos_r:
                gate_failures.append(f"Did not beat baseline ({oos_st['net_r']:+.2f}R <= {base_oos_r:+.2f}R)")
            if oos_st["profit_factor"] < PROMOTION_GATE["min_oos_profit_factor"]:
                gate_failures.append(f"OOS PF {oos_st['profit_factor']:.2f} < {PROMOTION_GATE['min_oos_profit_factor']:.2f}")
            if oos_st["max_drawdown_r"] > PROMOTION_GATE["max_oos_drawdown_r"]:
                gate_failures.append(f"OOS Max DD {oos_st['max_drawdown_r']:.2f}R > {PROMOTION_GATE['max_oos_drawdown_r']:.2f}R")
            floor_r = PROMOTION_GATE["min_regime_floor_r"]
            if oos_st["trend_net_r"] < floor_r or oos_st["chop_net_r"] < floor_r:
                gate_failures.append(
                    f"Regime instability (TREND {oos_st['trend_net_r']:+.2f}R, CHOP {oos_st['chop_net_r']:+.2f}R < {floor_r:+.1f}R)"
                )

            passed = len(gate_failures) == 0
            dual_pos = (oos_st["trend_net_r"] >= 0.0 and oos_st["chop_net_r"] >= 0.0)
            entry = {
                "candidate_id": f"{sym}_{spec['id']}",
                "symbol": sym,
                "family": spec["family"],
                "session_filter": spec["session_filter"],
                "rr": spec["rr"],
                "stagnation_harvest": bool(spec.get("stagnation_harvest")),
                "rules_summary": spec["rules_summary"],
                "uses_scoring_system": False,
                "status": "READY_FOR_DEMO_REVIEW" if passed else "REJECTED_BY_GATE",
                "promotion_gate_passed": passed,
                "dual_regime_positive": dual_pos,
                "beats_baseline": oos_st["net_r"] > base_oos_r,
                "baseline_oos_net_r": base_oos_r,
                "gate_failures": gate_failures,
                "in_sample": is_st,
                "out_of_sample": oos_st,
            }
            all_candidates.append(entry)
            if passed:
                ready_candidates.append(entry)

    # Sort winning candidates by OOS Net R / Max DD quality (pure deterministic sort)
    ready_candidates.sort(
        key=lambda c: (
            1 if c["dual_regime_positive"] else 0,
            c["out_of_sample"]["net_r"] / max(0.5, c["out_of_sample"]["max_drawdown_r"]),
            c["out_of_sample"]["net_r"],
        ),
        reverse=True,
    )
    all_candidates.sort(
        key=lambda c: (
            1 if c["promotion_gate_passed"] else 0,
            c["out_of_sample"]["net_r"],
        ),
        reverse=True,
    )

    top_promoted = ready_candidates[:2]

    # Dedicated isolated Virtual $100 Shadow Tracker (fixed 0.05 lot, strictly LOG_ONLY)
    pinned_id = "USTECm_CAND_EMA12_NY_ONLY_RR20_STAG"
    pinned_cand = next((c for c in all_candidates if c.get("candidate_id") == pinned_id), None)
    if pinned_cand is None and top_promoted:
        pinned_cand = top_promoted[0]
    virtual_100_tracker: Dict[str, Any] = {
        "candidate_id": pinned_id,
        "symbol": "USTECm",
        "mode": "SHADOW_ONLY_LOG_ONLY",
        "live_or_demo_execution_enabled": False,
        "mixed_into_account_b": False,
        "starting_balance_usd": 100.0,
        "fixed_lot": 0.05,
        "available": False,
    }
    if pinned_cand is not None:
        oos = pinned_cand.get("out_of_sample") or {}
        ins = pinned_cand.get("in_sample") or {}
        virtual_100_tracker.update({
            "candidate_id": pinned_cand.get("candidate_id", pinned_id),
            "symbol": pinned_cand.get("symbol", "USTECm"),
            "status": pinned_cand.get("status", "READY_FOR_DEMO_REVIEW"),
            "available": True,
            "rules_summary": pinned_cand.get("rules_summary", ""),
            "oos_trades": oos.get("trades", 0),
            "oos_wins": oos.get("wins", 0),
            "oos_losses": oos.get("losses", 0),
            "oos_harvests": oos.get("harvests", 0),
            "win_rate_pct": oos.get("win_rate_pct", 0.0),
            "profit_factor": oos.get("profit_factor", 0.0),
            "net_r": oos.get("net_r", 0.0),
            "virtual_equity_usd": oos.get("virtual_100_equity_usd", 100.0),
            "virtual_delta_usd": oos.get("virtual_100_delta_usd", 0.0),
            "virtual_delta_pct": oos.get("virtual_100_delta_pct", 0.0),
            "max_drawdown_r": oos.get("max_drawdown_r", 0.0),
            "max_drawdown_usd": oos.get("virtual_100_max_dd_usd", 0.0),
            "max_drawdown_pct": oos.get("virtual_100_max_dd_pct", 0.0),
            "trend_net_r": oos.get("trend_net_r", 0.0),
            "chop_net_r": oos.get("chop_net_r", 0.0),
            "best_session_gst": oos.get("best_session_gst", "N/A"),
            "in_sample_equity_usd": ins.get("virtual_100_equity_usd", 100.0),
            "in_sample_delta_usd": ins.get("virtual_100_delta_usd", 0.0),
            "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": MODE,
        "auto_deploy_enabled": AUTO_DEPLOY_ENABLED,
        "live_or_demo_execution_enabled": LIVE_OR_DEMO_EXECUTION_ENABLED,
        "demo_only_enforced": True,
        "uses_scoring_system": USES_SCORING_SYSTEM,
        "symbols_evaluated": list(datasets.keys()),
        "promotion_gate_thresholds": PROMOTION_GATE,
        "context_inputs": {
            "regime_router_banner": regime_doc.get("banner_text"),
            "regime_router_at": regime_doc.get("generated_at_utc"),
            "stagnation_journal_context": stag_ctx,
        },
        "summary": {
            "total_candidates_tested": len(all_candidates),
            "promoted_ready_count": len(ready_candidates),
            "rejected_count": len(all_candidates) - len(ready_candidates),
            "top_promoted_ids": [c["candidate_id"] for c in top_promoted],
        },
        "virtual_100_tracker": virtual_100_tracker,
        "baselines_by_symbol": baselines_by_symbol,
        "top_candidates_ready_for_demo_review": top_promoted,
        "all_candidates": all_candidates,
    }

    for out_path in (CANDIDATES_MANAGER_PATH, CANDIDATES_REPORTS_PATH):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(out_path)

    return report


if __name__ == "__main__":
    res = run_strategy_discovery_sandbox(shutdown_on_exit=True)
    print(json.dumps({
        "generated_at_utc": res["generated_at_utc"],
        "mode": res["mode"],
        "summary": res["summary"],
        "top_candidates_ready_for_demo_review": res["top_candidates_ready_for_demo_review"],
    }, indent=2, ensure_ascii=False))
