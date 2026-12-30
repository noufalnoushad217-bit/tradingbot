"""Read-only Top 4 Shadow Engines 1-Week / Daily / Monthly Virtual Capital Comparison ($100 & $200).

Promotes the top 4 engines into a live-data read-only shadow comparison (NO live/demo order execution):
  1. XAUUSDm_SESSION_RANGE_BO (SL2.0x partial_1r_be) [H1]  (MTF_PASS)
  2. XAUUSDm_SESSION_RANGE_BO (SL2.5x fixed_rr) [H1]       (MTF_PASS)
  3. USTECm_SMC_SWEEP_REV (SL2.0x fixed_rr) [M15]          (ACTIVE_SHADOW)
  4. USTECm_SMC_SWEEP_REV (SL2.0x partial_1r_be) [M15]     (ACTIVE_SHADOW)

Computes exact causal Daily (1d), Weekly (7d), and Monthly (30d) simulated trades, TP/SL counts,
and Net P&L for BOTH virtual capital allocations ($100.00 and $200.00 at 0.5% risk per trade),
saving strictly to manager/modules/research_lab/reports/top4_shadow_comparison_latest.json.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import MetaTrader5 as mt5
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT_PATH = REPO_ROOT / "manager" / "modules" / "research_lab" / "reports" / "top4_shadow_comparison_latest.json"
GST = timezone(timedelta(hours=4))
RISK_PCT = 0.005  # 0.5% risk per trade
LIVE_OR_DEMO_EXECUTION_ENABLED = False


def _ema(arr: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=np.float64)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 14) -> np.ndarray:
    tr = np.empty_like(c, dtype=np.float64)
    tr[0] = h[0] - l[0]
    for i in range(1, len(c)):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    out = np.empty_like(c, dtype=np.float64)
    out[0] = tr[0]
    alpha = 1.0 / period
    for i in range(1, len(c)):
        out[i] = alpha * tr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _prepare_rates(symbol: str, tf_name: str) -> Dict[str, Any]:
    mt5.symbol_select(symbol, True)
    si = mt5.symbol_info(symbol)
    tf_const = mt5.TIMEFRAME_H1 if tf_name == "H1" else mt5.TIMEFRAME_M15
    tf_sec = 3600 if tf_name == "H1" else 900
    max_hold = 12 if tf_name == "H1" else 48
    bars_tf = 1400 if tf_name == "H1" else 4500

    r_h1 = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 0, 1400)
    r_tf = r_h1 if tf_name == "H1" else mt5.copy_rates_from_pos(symbol, tf_const, 0, bars_tf)
    if r_h1 is None or r_tf is None or len(r_tf) < 250 or si is None:
        raise RuntimeError(f"Insufficient MT5 bars for {symbol} {tf_name}")

    t = np.array([int(r["time"]) for r in r_tf], dtype=np.int64)
    o = np.array([float(r["open"]) for r in r_tf], dtype=np.float64)
    h = np.array([float(r["high"]) for r in r_tf], dtype=np.float64)
    l = np.array([float(r["low"]) for r in r_tf], dtype=np.float64)
    c = np.array([float(r["close"]) for r in r_tf], dtype=np.float64)
    sp = np.array([float(r["spread"]) * float(si.point) for r in r_tf], dtype=np.float64)

    t60 = np.array([int(r["time"]) for r in r_h1], dtype=np.int64)
    c60 = np.array([float(r["close"]) for r in r_h1], dtype=np.float64)
    h1_idx = np.searchsorted(t60 + 3600, t + tf_sec, side="right") - 1

    hhmm_gst = np.empty(len(t), dtype=np.int32)
    day_gst = np.empty(len(t), dtype=np.int32)
    for i in range(len(t)):
        dt_g = datetime.fromtimestamp(int(t[i]), tz=timezone.utc).astimezone(GST)
        hhmm_gst[i] = dt_g.hour * 60 + dt_g.minute
        day_gst[i] = dt_g.year * 10000 + dt_g.month * 100 + dt_g.day

    # Precompute causal Asia/pre-London range (04:00 - 11:45 GST)
    asia_hi = np.full(len(t), np.nan, dtype=np.float64)
    asia_lo = np.full(len(t), np.nan, dtype=np.float64)
    cur_day, cur_hi, cur_lo, has_asia = -1, -1e18, 1e18, False
    for i in range(len(t)):
        dk, hm = int(day_gst[i]), int(hhmm_gst[i])
        if dk != cur_day:
            cur_day, cur_hi, cur_lo, has_asia = dk, -1e18, 1e18, False
        if 4 * 60 <= hm <= 11 * 60 + 45:
            cur_hi = max(cur_hi, float(h[i]))
            cur_lo = min(cur_lo, float(l[i]))
            has_asia = True
        elif has_asia:
            asia_hi[i] = cur_hi
            asia_lo[i] = cur_lo

    return {
        "symbol": symbol,
        "tf": tf_name,
        "max_hold": max_hold,
        "n": len(t),
        "t": t, "o": o, "h": h, "l": l, "c": c, "sp": sp,
        "ema20": _ema(c, 20), "ema50": _ema(c, 50), "ema200": _ema(c, 200), "atr": _atr(h, l, c, 14),
        "h1_idx": h1_idx, "c60": c60,
        "ema20_60": _ema(c60, 20), "ema50_60": _ema(c60, 50), "ema200_60": _ema(c60, 200),
        "hhmm_gst": hhmm_gst, "day_gst": day_gst,
        "asia_hi": asia_hi, "asia_lo": asia_lo,
    }


def _ceo_hybrid_ok(feat: Dict[str, Any], i: int, hi: int, is_buy: bool, is_xau: bool) -> bool:
    c_i, e20, e50, e200 = feat["c"][i], feat["ema20"][i], feat["ema50"][i], feat["ema200"][i]
    mom = c_i - feat["c"][i - 14]
    bull = (1 if c_i > e20 else 0) + (1 if e20 > e50 else 0) + (1 if e50 > e200 else 0) + (1 if mom > 0 else 0)
    bear = (1 if c_i <= e20 else 0) + (1 if e20 <= e50 else 0) + (1 if e50 <= e200 else 0) + (1 if mom < 0 else 0)
    tot = max(1, bull + bear)
    m_opp = (bear / tot) if is_buy else (bull / tot)
    m_al = (bull / tot) if is_buy else (bear / tot)
    if m_opp >= 0.70:
        return False
    if not is_xau:
        return True
    if m_al < 0.75:
        return False
    c60, e20_60, e50_60, e200_60 = feat["c60"][hi], feat["ema20_60"][hi], feat["ema50_60"][hi], feat["ema200_60"][hi]
    if is_buy and (c60 < e200_60 or e50_60 < e200_60):
        return False
    if (not is_buy) and (c60 > e200_60 or e50_60 > e200_60):
        return False
    mom60 = c60 - feat["c60"][hi - 14]
    hb = (1 if c60 > e20_60 else 0) + (1 if e20_60 > e50_60 else 0) + (1 if e50_60 > e200_60 else 0) + (1 if mom60 > 0 else 0)
    hs = (1 if c60 <= e20_60 else 0) + (1 if e20_60 <= e50_60 else 0) + (1 if e50_60 <= e200_60 else 0) + (1 if mom60 < 0 else 0)
    h_opp = (hs / max(1, hb + hs)) if is_buy else (hb / max(1, hb + hs))
    return h_opp < 0.60


def _simulate_engine(feat: Dict[str, Any], strategy: str, sl_mult: float, exit_mode: str) -> List[Dict[str, Any]]:
    is_xau = "XAU" in feat["symbol"].upper()
    n = feat["n"]
    t, o, h, l, c, sp = feat["t"], feat["o"], feat["h"], feat["l"], feat["c"], feat["sp"]
    atr, h1_idx, c60 = feat["atr"], feat["h1_idx"], feat["c60"]
    ema20_60, ema50_60, ema200_60 = feat["ema20_60"], feat["ema50_60"], feat["ema200_60"]
    hhmm_gst, day_gst = feat["hhmm_gst"], feat["day_gst"]
    asia_hi, asia_lo = feat["asia_hi"], feat["asia_lo"]
    rr, sl_floor, max_hold = 2.0, 1.25, int(feat["max_hold"])

    daily_counts: Dict[int, int] = defaultdict(int)
    trades: List[Dict[str, Any]] = []
    i = 220
    while i < n - 2:
        hi = int(h1_idx[i])
        if hi < 205:
            i += 1
            continue
        dk = int(day_gst[i + 1])
        if daily_counts[dk] >= 4:
            i += 1
            continue
        hm = int(hhmm_gst[i + 1])
        rng = h[i] - l[i]
        if rng <= 1e-9 or atr[i] <= 1e-9:
            i += 1
            continue
        body_r = abs(c[i] - o[i]) / rng
        bull, bear = c[i] > o[i], c[i] < o[i]

        d, base_sl = 0, 0.0
        if strategy == "SESSION_RANGE_BO":
            if 12 * 60 <= hm <= 21 * 60 and not np.isnan(asia_hi[i]):
                if c60[hi] > ema200_60[hi] and bull and body_r >= 0.55 and c[i - 1] <= asia_hi[i] and c[i] > asia_hi[i]:
                    d, base_sl = 1, min(l[i] - 0.15 * atr[i], c[i] - sl_floor * atr[i])
                elif c60[hi] < ema200_60[hi] and bear and body_r >= 0.55 and c[i - 1] >= asia_lo[i] and c[i] < asia_lo[i]:
                    d, base_sl = -1, max(h[i] + 0.15 * atr[i], c[i] + sl_floor * atr[i])
        elif strategy == "SMC_SWEEP_REV":
            if 12 * 60 <= hm <= 23 * 60 + 30:
                prev_lo = float(np.min(l[i - 14 : i]))
                prev_hi = float(np.max(h[i - 14 : i]))
                if ema20_60[hi] > ema50_60[hi] and bull and body_r >= 0.48 and l[i] < prev_lo and c[i] > prev_lo:
                    d, base_sl = 1, min(l[i] - 0.15 * atr[i], c[i] - sl_floor * atr[i])
                elif ema20_60[hi] < ema50_60[hi] and bear and body_r >= 0.48 and h[i] > prev_hi and c[i] < prev_hi:
                    d, base_sl = -1, max(h[i] + 0.15 * atr[i], c[i] + sl_floor * atr[i])

        if d == 0 or not _ceo_hybrid_ok(feat, i, hi, d == 1, is_xau):
            i += 1
            continue

        is_buy = d == 1
        entry_idx = i + 1
        spread = float(sp[entry_idx])
        slip = spread * 0.20
        entry_px = (o[entry_idx] + spread + slip) if is_buy else (o[entry_idx] - slip)
        base_risk = (entry_px - base_sl) if is_buy else (base_sl - entry_px)
        if base_risk <= spread * 1.5:
            i += 1
            continue

        risk = base_risk * sl_mult
        cur_sl = (entry_px - risk) if is_buy else (entry_px + risk)
        tp = (entry_px + rr * risk) if is_buy else (entry_px - rr * risk)
        be_armed, partial_banked_r, rem_weight = False, 0.0, 1.0
        outcome, exit_idx, r_mult = "TIMEOUT", min(n - 1, entry_idx + max_hold), 0.0

        for j in range(entry_idx, min(n, entry_idx + max_hold + 1)):
            sp_j = float(sp[j])
            sl_hit = (l[j] <= cur_sl) if is_buy else ((h[j] + sp_j) >= cur_sl)
            tp_hit = (h[j] >= tp) if is_buy else ((l[j] + sp_j) <= tp)
            if sl_hit:
                outcome = "BE" if be_armed else "SL"
                exit_idx = j
                rem_r = ((cur_sl - entry_px) if is_buy else (entry_px - cur_sl)) / risk if be_armed else -1.0
                r_mult = partial_banked_r + rem_weight * (rem_r - (slip / risk if not be_armed else 0.0))
                break
            if tp_hit:
                outcome = "TP"
                exit_idx = j
                r_mult = partial_banked_r + rem_weight * rr
                break
            if exit_mode == "partial_1r_be" and not be_armed:
                fav = (h[j] - entry_px) if is_buy else (entry_px - (l[j] + sp_j))
                if fav >= 1.0 * risk:
                    be_armed = True
                    cur_sl = (entry_px + spread + slip) if is_buy else (entry_px - spread - slip)
                    partial_banked_r = 0.5 * (1.0 - (slip / risk))
                    rem_weight = 0.5
        else:
            close_px = c[exit_idx] if is_buy else (c[exit_idx] + float(sp[exit_idx]))
            rem_r = ((close_px - entry_px) if is_buy else (entry_px - close_px)) / risk
            r_mult = partial_banked_r + rem_weight * rem_r

        daily_counts[dk] += 1
        trades.append({
            "entry_ts": int(t[entry_idx]),
            "exit_ts": int(t[exit_idx]),
            "entry_gst": datetime.fromtimestamp(int(t[entry_idx]), tz=timezone.utc).astimezone(GST).strftime("%Y-%m-%d %H:%M"),
            "exit_gst": datetime.fromtimestamp(int(t[exit_idx]), tz=timezone.utc).astimezone(GST).strftime("%Y-%m-%d %H:%M"),
            "side": "BUY" if is_buy else "SELL",
            "outcome": outcome,
            "r_mult": round(float(r_mult), 3),
        })
        i = exit_idx + 1

    return trades


def _bucket_stats(trades: List[Dict[str, Any]], cutoff_ts: int, capital: float) -> Dict[str, Any]:
    sub = [tr for tr in trades if tr["exit_ts"] >= cutoff_ts]
    bal = float(capital)
    tp = sl = be = to = wins = 0
    for tr in sub:
        pnl = (bal * RISK_PCT) * float(tr["r_mult"])
        bal += pnl
        if tr["outcome"] == "TP":
            tp += 1
        elif tr["outcome"] == "SL":
            sl += 1
        elif tr["outcome"] == "BE":
            be += 1
        else:
            to += 1
        if pnl > 0:
            wins += 1
    net_pnl = round(bal - capital, 2)
    return {
        "trades": len(sub),
        "tp": tp,
        "sl": sl,
        "be": be,
        "timeout": to,
        "win_rate_pct": round((wins / len(sub) * 100.0), 1) if sub else 0.0,
        "pnl_usd": net_pnl,
        "ending_balance_usd": round(bal, 2),
    }


def generate_top4_shadow_comparison() -> Dict[str, Any]:
    if not mt5.initialize():
        raise RuntimeError("MT5 initialize failed")

    now_utc = datetime.now(timezone.utc)
    now_ts = int(now_utc.timestamp())
    c_1d = now_ts - 86400
    c_7d = now_ts - 7 * 86400
    c_30d = now_ts - 30 * 86400

    xau_h1 = _prepare_rates("XAUUSDm", "H1")
    ustec_m15 = _prepare_rates("USTECm", "M15")

    specs = [
        ("XAUUSDm_SESSION_RANGE_BO (SL2.0x partial_1r_be) [H1]", "XAUUSDm", "H1", "MTF_PASS", xau_h1, "SESSION_RANGE_BO", 2.0, "partial_1r_be"),
        ("XAUUSDm_SESSION_RANGE_BO (SL2.5x fixed_rr) [H1]", "XAUUSDm", "H1", "MTF_PASS", xau_h1, "SESSION_RANGE_BO", 2.5, "fixed_rr"),
        ("USTECm_SMC_SWEEP_REV (SL2.0x fixed_rr) [M15]", "USTECm", "M15", "ACTIVE_SHADOW", ustec_m15, "SMC_SWEEP_REV", 2.0, "fixed_rr"),
        ("USTECm_SMC_SWEEP_REV (SL2.0x partial_1r_be) [M15]", "USTECm", "M15", "ACTIVE_SHADOW", ustec_m15, "SMC_SWEEP_REV", 2.0, "partial_1r_be"),
    ]

    engines_out: List[Dict[str, Any]] = []
    for idx, (name, sym, tf, badge, feat, strat, slm, exm) in enumerate(specs, start=1):
        trs = _simulate_engine(feat, strat, slm, exm)
        w7_trades = [tr for tr in trs if tr["exit_ts"] >= c_7d]
        cap_views: Dict[str, Any] = {}
        for cap in (100, 200):
            cap_views[str(cap)] = {
                "capital_usd": cap,
                "daily": _bucket_stats(trs, c_1d, float(cap)),
                "weekly": _bucket_stats(trs, c_7d, float(cap)),
                "monthly": _bucket_stats(trs, c_30d, float(cap)),
            }
        engines_out.append({
            "rank": idx,
            "name": name,
            "symbol": sym,
            "tf": tf,
            "badge": badge,
            "risk_pct_per_trade": RISK_PCT * 100.0,
            "capitals": cap_views,
            "weekly_trades_log": w7_trades[-20:],
        })

    doc = {
        "generated_at_utc": now_utc.isoformat(),
        "mode": "READ_ONLY_TOP4_SHADOW_COMPARISON",
        "live_execution_enabled": LIVE_OR_DEMO_EXECUTION_ENABLED,
        "risk_pct_per_trade": RISK_PCT * 100.0,
        "virtual_capitals_usd": [100, 200],
        "window_gst": {
            "as_of": now_utc.astimezone(GST).strftime("%Y-%m-%d %H:%M GST"),
            "week_start": (now_utc - timedelta(days=7)).astimezone(GST).strftime("%Y-%m-%d %H:%M GST"),
            "month_start": (now_utc - timedelta(days=30)).astimezone(GST).strftime("%Y-%m-%d %H:%M GST"),
        },
        "engines": engines_out,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return doc


if __name__ == "__main__":
    out = generate_top4_shadow_comparison()
    print(json.dumps({
        "generated_at_utc": out["generated_at_utc"],
        "engines": [
            {
                "name": e["name"],
                "badge": e["badge"],
                "cap100_wk": e["capitals"]["100"]["weekly"],
                "cap200_wk": e["capitals"]["200"]["weekly"],
                "cap100_mo": e["capitals"]["100"]["monthly"],
            }
            for e in out["engines"]
        ],
    }, indent=2))
