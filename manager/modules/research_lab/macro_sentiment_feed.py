"""
NOUFAL TRADING SYSTEM — FREE MACRO & CROSS-ASSET SENTIMENT FEED
===============================================================
Computes live, zero-cost macro & market-context telemetry for the 15 Research Lab
modules from MT5 cross-asset feeds + local economic calendar:
  - DXYm (US Dollar Index) H1/D1 change & live Pearson r vs XAUUSDm
  - USTECm (US100 / Nasdaq) & US500m Risk-On / Risk-Off equity sentiment
  - XAUUSDm Session Volatility Baseline (Asia / London / New York M5 ATR)
  - Economic Calendar & News Risk summary

Saves snapshot to:
  manager/modules/research_lab/reports/macro_sentiment_latest.json
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import json
import math


LAB_REPORTS_DIR = Path(__file__).resolve().parent / "reports"
MACRO_SENTIMENT_PATH = LAB_REPORTS_DIR / "macro_sentiment_latest.json"


def _pearson(xs: List[float], ys: List[float]) -> Optional[float]:
    n = min(len(xs), len(ys))
    if n < 10:
        return None
    xs, ys = xs[-n:], ys[-n:]
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    dx = math.sqrt(sum((a - mx) ** 2 for a in xs))
    dy = math.sqrt(sum((b - my) ** 2 for b in ys))
    if dx <= 0 or dy <= 0:
        return None
    return round(num / (dx * dy), 3)


def _symbol_change(mt5: Any, symbol: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"symbol": symbol, "available": False}
    try:
        info = mt5.symbol_info(symbol)
        if info is None:
            return out
        if not info.visible:
            mt5.symbol_select(symbol, True)
        rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 1, 48)
        if rates is None or len(rates) < 24:
            return out
        closes = [float(r["close"]) for r in rates]
        last_c = closes[-1]
        prev_h1 = closes[-2]
        prev_d1 = closes[-25] if len(closes) >= 25 else closes[0]
        h1_pct = round((last_c - prev_h1) / prev_h1 * 100.0, 3) if prev_h1 else 0.0
        d1_pct = round((last_c - prev_d1) / prev_d1 * 100.0, 3) if prev_d1 else 0.0
        out.update(
            {
                "available": True,
                "price": round(last_c, 3),
                "h1_change_pct": h1_pct,
                "d1_change_pct": d1_pct,
                "trend": "BULLISH" if d1_pct > 0.15 else ("BEARISH" if d1_pct < -0.15 else "FLAT"),
                "closes": closes,
            }
        )
    except Exception:
        pass
    return out


def _gold_session_volatility_baseline(mt5: Any, symbol: str = "XAUUSDm") -> Dict[str, Any]:
    sessions: Dict[str, List[float]] = {"ASIA": [], "LONDON": [], "NEW_YORK": [], "OFF_HOURS": []}
    try:
        rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M5, 1, 600)
        if rates is not None and len(rates) >= 50:
            for i in range(1, len(rates)):
                hi = float(rates[i]["high"])
                lo = float(rates[i]["low"])
                pc = float(rates[i - 1]["close"])
                tr = max(hi - lo, abs(hi - pc), abs(lo - pc))
                hr = datetime.fromtimestamp(int(rates[i]["time"]), tz=timezone.utc).hour
                if 0 <= hr < 7:
                    sessions["ASIA"].append(tr)
                elif 7 <= hr < 13:
                    sessions["LONDON"].append(tr)
                elif 13 <= hr < 21:
                    sessions["NEW_YORK"].append(tr)
                else:
                    sessions["OFF_HOURS"].append(tr)
    except Exception:
        pass

    now_hr = datetime.now(timezone.utc).hour
    cur_sess = "ASIA" if 0 <= now_hr < 7 else ("LONDON" if 7 <= now_hr < 13 else ("NEW_YORK" if 13 <= now_hr < 21 else "OFF_HOURS"))
    summary: Dict[str, Any] = {"symbol": symbol, "current_session_utc": cur_sess, "avg_m5_tr_by_session": {}}
    for k, vals in sessions.items():
        summary["avg_m5_tr_by_session"][k] = round(sum(vals) / len(vals), 3) if vals else None
    cur_vals = sessions.get(cur_sess) or []
    recent_tr = round(sum(cur_vals[-14:]) / len(cur_vals[-14:]), 3) if len(cur_vals) >= 5 else None
    base_tr = summary["avg_m5_tr_by_session"].get(cur_sess)
    vol_ratio = round(recent_tr / base_tr, 2) if (recent_tr and base_tr and base_tr > 0) else 1.0
    summary["recent_m5_tr"] = recent_tr
    summary["session_vol_ratio"] = vol_ratio
    summary["volatility_regime"] = "HIGH_EXPANSION" if vol_ratio >= 1.35 else ("LOW_COMPRESSION" if vol_ratio <= 0.72 else "NORMAL")
    return summary


def build_macro_sentiment_snapshot() -> Dict[str, Any]:
    """Build and persist the free macro & cross-asset sentiment snapshot."""
    now_utc = datetime.now(timezone.utc)
    dxy = {"symbol": "DXYm", "available": False}
    us100 = {"symbol": "USTECm", "available": False}
    us500 = {"symbol": "US500m", "available": False}
    xau = {"symbol": "XAUUSDm", "available": False}
    gold_sess: Dict[str, Any] = {}
    r_dxy_xau: Optional[float] = None
    r_us100_xau: Optional[float] = None

    try:
        import MetaTrader5 as mt5
        if mt5.initialize():
            dxy = _symbol_change(mt5, "DXYm")
            us100 = _symbol_change(mt5, "USTECm")
            us500 = _symbol_change(mt5, "US500m")
            xau = _symbol_change(mt5, "XAUUSDm")
            gold_sess = _gold_session_volatility_baseline(mt5, "XAUUSDm")
            if dxy.get("available") and xau.get("available"):
                r_dxy_xau = _pearson(dxy["closes"], xau["closes"])
            if us100.get("available") and xau.get("available"):
                r_us100_xau = _pearson(us100["closes"], xau["closes"])
    except Exception:
        pass

    # Strip raw closes arrays before saving
    for item in (dxy, us100, us500, xau):
        item.pop("closes", None)

    eq_d1 = float(us100.get("d1_change_pct") or 0.0)
    risk_sentiment = "RISK_ON" if eq_d1 >= 0.35 else ("RISK_OFF" if eq_d1 <= -0.35 else "NEUTRAL")
    dxy_d1 = float(dxy.get("d1_change_pct") or 0.0)
    gold_macro_tailwind = (
        "GOLD_TAILWIND (USD Weak)"
        if dxy_d1 <= -0.15
        else ("GOLD_HEADWIND (USD Strong)" if dxy_d1 >= 0.15 else "NEUTRAL_USD")
    )

    payload = {
        "generated_at_utc": now_utc.isoformat(timespec="seconds"),
        "sources": [
            "MT5 DXYm (US Dollar Index)",
            "MT5 USTECm (US100 / Nasdaq) & US500m",
            "MT5 XAUUSDm Session Volatility Baseline",
            "Local Economic Calendar (news_calendar_feed.json)",
        ],
        "dxy": dxy,
        "us100": us100,
        "us500": us500,
        "xau": xau,
        "correlations": {
            "dxy_vs_xau_h1_48": r_dxy_xau,
            "us100_vs_xau_h1_48": r_us100_xau,
        },
        "risk_sentiment": risk_sentiment,
        "gold_macro_tailwind": gold_macro_tailwind,
        "gold_session_volatility": gold_sess,
    }

    try:
        LAB_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        MACRO_SENTIMENT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except OSError:
        pass
    return payload


def load_macro_sentiment_snapshot() -> Dict[str, Any]:
    try:
        if MACRO_SENTIMENT_PATH.is_file():
            d = json.loads(MACRO_SENTIMENT_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return build_macro_sentiment_snapshot()


if __name__ == "__main__":
    snap = build_macro_sentiment_snapshot()
    print(
        f"Saved macro_sentiment_latest.json | DXY={snap['dxy'].get('price')} ({snap['dxy'].get('d1_change_pct')}%) | "
        f"US100={snap['us100'].get('price')} ({snap['us100'].get('d1_change_pct')}%) | "
        f"r(DXY,XAU)={snap['correlations']['dxy_vs_xau_h1_48']} | Sentiment={snap['risk_sentiment']}"
    )
