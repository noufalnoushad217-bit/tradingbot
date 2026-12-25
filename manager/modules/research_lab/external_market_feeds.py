"""
NOUFAL TRADING SYSTEM — EXTERNAL MARKET INTELLIGENCE COLLECTOR
==============================================================
Fetches free, multi-source external macro & sentiment intelligence with
fail-open caching and MT5 cross-asset fallback (ZERO scoring system):
  1. Cross-Asset Macro Drivers: DXY, US 10Y Treasury Yield (^TNX), VIX (^VIX),
     Gold ETF (GLD), Silver (SI=F / XAGUSDm), plus MT5 EURUSDm / USDJPYm / DXYm.
  2. Institutional Positioning (CFTC COT): Weekly Gold Futures (088691)
     Non-Commercial Long / Short / Net positioning via CFTC public JSON API.
  3. Live Gold / Macro News RSS Sentiment + Economic Calendar Actual-vs-Forecast Surprise.

Persists snapshot to:
  manager/modules/research_lab/reports/external_market_intel.json
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
MANAGER_DIR = PROJECT_ROOT / "manager"
LAB_REPORTS_DIR = Path(__file__).resolve().parent / "reports"
EXTERNAL_INTEL_PATH = LAB_REPORTS_DIR / "external_market_intel.json"
NEWS_FEED_PATH = MANAGER_DIR / "news_calendar_feed.json"

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

_YAHOO_SYMBOLS: Dict[str, str] = {
    "DXY": "DX-Y.NYB",
    "US10Y": "^TNX",
    "VIX": "^VIX",
    "GLD": "GLD",
    "SILVER": "SI=F",
}

_RSS_FEEDS: List[Tuple[str, str]] = [
    ("GoogleNews_Gold_USD", "https://news.google.com/rss/search?q=gold+price+XAUUSD+OR+US+dollar+yields&hl=en-US&gl=US&ceid=US:en"),
    ("FXStreet_News", "https://www.fxstreet.com/rss/news"),
    ("Investing_Commodities", "https://www.investing.com/rss/news_11.rss"),
]

_GOLD_BULL_KWS = (
    "gold rallies", "gold surges", "gold rises", "gold jumps", "safe haven", "safe-haven",
    "dollar falls", "dollar weakens", "dollar drops", "yields fall", "yields drop",
    "rate cut", "dovish", "geopolitical", "inflation cools", "weak jobs",
)
_GOLD_BEAR_KWS = (
    "gold falls", "gold drops", "gold slides", "gold slips", "gold tumbles",
    "dollar surges", "dollar rallies", "dollar rises", "dollar strengthens",
    "yields surge", "yields jump", "yields rise", "hawkish", "rate hike", "hot inflation",
)


def _http_get_bytes(url: str, timeout: float = 7.0) -> Optional[bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, "status", 200) == 200:
                return resp.read()
    except Exception:
        return None
    return None


def _classify_move(pct: float, surge_thresh: float = 0.50, mild_thresh: float = 0.15) -> str:
    if pct >= surge_thresh:
        return "SURGING_UP"
    if pct >= mild_thresh:
        return "UP"
    if pct <= -surge_thresh:
        return "SURGING_DOWN"
    if pct <= -mild_thresh:
        return "DOWN"
    return "FLAT"


def _fetch_yahoo_quote(ticker: str, surge_thresh: float = 0.50) -> Dict[str, Any]:
    out: Dict[str, Any] = {"ticker": ticker, "available": False, "source": "yahoo_finance"}
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?range=5d&interval=1h"
    raw = _http_get_bytes(url, timeout=6.5)
    if not raw:
        return out
    try:
        doc = json.loads(raw.decode("utf-8", "replace"))
        res = ((doc.get("chart") or {}).get("result") or [None])[0]
        if not isinstance(res, dict):
            return out
        meta = res.get("meta") or {}
        closes = [
            float(c)
            for c in (((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or [])
            if isinstance(c, (int, float)) and c > 0
        ]
        price = float(meta.get("regularMarketPrice") or (closes[-1] if closes else 0.0))
        prev_close = float(meta.get("chartPreviousClose") or meta.get("previousClose") or (closes[0] if closes else 0.0))
        if price <= 0:
            return out
        d1_pct = round((price - prev_close) / prev_close * 100.0, 3) if prev_close > 0 else 0.0
        h1_pct = round((closes[-1] - closes[-2]) / closes[-2] * 100.0, 3) if len(closes) >= 2 and closes[-2] > 0 else 0.0
        out.update(
            {
                "available": True,
                "price": round(price, 3),
                "prev_close": round(prev_close, 3),
                "d1_change_pct": d1_pct,
                "h1_change_pct": h1_pct,
                "direction": _classify_move(d1_pct, surge_thresh=surge_thresh),
            }
        )
    except Exception:
        pass
    return out


def _fetch_mt5_cross_fallbacks() -> Dict[str, Dict[str, Any]]:
    res: Dict[str, Dict[str, Any]] = {}
    try:
        import MetaTrader5 as mt5
        if not mt5.initialize():
            return res
        for label, sym in (("DXY_MT5", "DXYm"), ("SILVER_MT5", "XAGUSDm"), ("EURUSD_MT5", "EURUSDm"), ("USDJPY_MT5", "USDJPYm")):
            info = mt5.symbol_info(sym)
            if info is None:
                continue
            if not info.visible:
                mt5.symbol_select(sym, True)
            rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_H1, 1, 26)
            if rates is None or len(rates) < 10:
                continue
            last_c = float(rates[-1]["close"])
            prev_h1 = float(rates[-2]["close"])
            prev_d1 = float(rates[0]["close"])
            d1_pct = round((last_c - prev_d1) / prev_d1 * 100.0, 3) if prev_d1 else 0.0
            h1_pct = round((last_c - prev_h1) / prev_h1 * 100.0, 3) if prev_h1 else 0.0
            res[label] = {
                "symbol": sym,
                "available": True,
                "source": "mt5_fallback",
                "price": round(last_c, 4),
                "d1_change_pct": d1_pct,
                "h1_change_pct": h1_pct,
                "direction": _classify_move(d1_pct, surge_thresh=0.35),
            }
    except Exception:
        pass
    return res


def _fetch_cftc_gold_cot() -> Dict[str, Any]:
    """Fetch weekly CFTC Gold Futures (088691) Non-Commercial positioning via free public API."""
    out: Dict[str, Any] = {"available": False, "source": "cftc_public_api", "contract": "GOLD (COMEX 088691)"}
    url = (
        "https://publicreporting.cftc.gov/resource/6dca-aqww.json"
        "?cftc_contract_market_code=088691&$order=report_date_as_yyyy_mm_dd%20DESC&$limit=3"
    )
    raw = _http_get_bytes(url, timeout=8.0)
    if not raw:
        return out
    try:
        rows = json.loads(raw.decode("utf-8", "replace"))
        if not isinstance(rows, list) or not rows:
            return out
        cur = rows[0]
        prev = rows[1] if len(rows) > 1 else None
        nc_long = int(float(cur.get("noncomm_positions_long_all") or 0))
        nc_short = int(float(cur.get("noncomm_positions_short_all") or 0))
        net_pos = nc_long - nc_short
        wow_change = None
        if isinstance(prev, dict):
            p_long = int(float(prev.get("noncomm_positions_long_all") or 0))
            p_short = int(float(prev.get("noncomm_positions_short_all") or 0))
            wow_change = net_pos - (p_long - p_short)
        long_ratio = round(nc_long / max(1, nc_long + nc_short) * 100.0, 1)
        bias = (
            "INSTITUTIONAL_NET_LONG"
            if net_pos > 25000
            else ("INSTITUTIONAL_NET_SHORT" if net_pos < -25000 else "INSTITUTIONAL_NEUTRAL")
        )
        out.update(
            {
                "available": True,
                "report_date": str(cur.get("report_date_as_yyyy_mm_dd") or "")[:10],
                "noncomm_long": nc_long,
                "noncomm_short": nc_short,
                "net_positioning": net_pos,
                "wow_net_change": wow_change,
                "long_pct": long_ratio,
                "institutional_bias": bias,
            }
        )
    except Exception:
        pass
    return out


def _fetch_rss_news_catalysts() -> Dict[str, Any]:
    """Fetch free public Gold/USD macro RSS headlines and classify deterministic catalyst tone."""
    headlines: List[Dict[str, Any]] = []
    sources_ok: List[str] = []
    bull_hits = 0
    bear_hits = 0

    for src_name, url in _RSS_FEEDS:
        raw = _http_get_bytes(url, timeout=6.5)
        if not raw:
            continue
        try:
            root = ET.fromstring(raw)
            items = root.findall(".//item")[:8]
            if items:
                sources_ok.append(src_name)
            for it in items:
                title = (it.findtext("title") or "").strip()
                pub = (it.findtext("pubDate") or "").strip()
                if not title:
                    continue
                low = title.lower()
                is_bull = any(k in low for k in _GOLD_BULL_KWS)
                is_bear = any(k in low for k in _GOLD_BEAR_KWS)
                tone = "GOLD_BULLISH_CATALYST" if (is_bull and not is_bear) else ("GOLD_BEARISH_CATALYST" if (is_bear and not is_bull) else "NEUTRAL")
                if tone == "GOLD_BULLISH_CATALYST":
                    bull_hits += 1
                elif tone == "GOLD_BEARISH_CATALYST":
                    bear_hits += 1
                headlines.append({"source": src_name, "title": title[:160], "published": pub[:40], "tone": tone})
        except Exception:
            continue

    overall = (
        "GOLD_BULLISH_NEWS"
        if bull_hits >= bear_hits + 2
        else ("GOLD_BEARISH_NEWS" if bear_hits >= bull_hits + 2 else "MIXED_OR_NEUTRAL_NEWS")
    )
    return {
        "available": bool(headlines),
        "sources_fetched": sources_ok,
        "headline_count": len(headlines),
        "gold_bullish_hits": bull_hits,
        "gold_bearish_hits": bear_hits,
        "catalyst_tone": overall,
        "headlines": headlines[:10],
    }


def _evaluate_calendar_surprise(now_utc: datetime) -> Dict[str, Any]:
    """Inspect local news_calendar_feed.json for released Actual-vs-Forecast macro shocks."""
    out: Dict[str, Any] = {"available": False, "shock_state": "NONE", "recent_shock_minutes": None, "event": None}
    try:
        if not NEWS_FEED_PATH.is_file():
            return out
        doc = json.loads(NEWS_FEED_PATH.read_text(encoding="utf-8-sig"))
        events = doc.get("events") if isinstance(doc, dict) else []
        if not isinstance(events, list):
            return out
        out["available"] = True
        for ev in events:
            if not isinstance(ev, dict) or str(ev.get("impact") or "").upper() != "HIGH":
                continue
            act = ev.get("actual")
            fc = ev.get("forecast")
            if act is None or fc is None:
                continue
            try:
                act_f = float(act)
                fc_f = float(fc)
            except (TypeError, ValueError):
                continue
            diff = act_f - fc_f
            higher_usd_bull = bool(ev.get("higher_is_usd_bullish", True))
            # Determine release age in minutes
            d_str = str(ev.get("date_utc") or "").strip()
            t_str = str(ev.get("time_utc") or "").strip()
            age_min = None
            if d_str and t_str:
                try:
                    ev_dt = datetime.strptime(f"{d_str} {t_str[:5]}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
                    age_min = round((now_utc - ev_dt).total_seconds() / 60.0, 1)
                except ValueError:
                    age_min = None
            if abs(diff) >= 0.1:
                usd_bull_shock = (diff > 0 and higher_usd_bull) or (diff < 0 and not higher_usd_bull)
                out.update(
                    {
                        "shock_state": "HAWKISH_USD_SHOCK" if usd_bull_shock else "DOVISH_USD_SHOCK",
                        "actual": act_f,
                        "forecast": fc_f,
                        "surprise_diff": round(diff, 3),
                        "recent_shock_minutes": age_min,
                        "event": ev.get("title") or ev.get("event_type"),
                    }
                )
                break
    except Exception:
        pass
    return out


def collect_external_market_intel() -> Dict[str, Any]:
    """Collect, merge with MT5 fallbacks, and persist external_market_intel.json (fail-open)."""
    now_utc = datetime.now(timezone.utc)
    mt5_fb = _fetch_mt5_cross_fallbacks()

    dxy = _fetch_yahoo_quote(_YAHOO_SYMBOLS["DXY"], surge_thresh=0.35)
    if not dxy.get("available") and "DXY_MT5" in mt5_fb:
        dxy = dict(mt5_fb["DXY_MT5"])
    us10y = _fetch_yahoo_quote(_YAHOO_SYMBOLS["US10Y"], surge_thresh=1.20)
    vix = _fetch_yahoo_quote(_YAHOO_SYMBOLS["VIX"], surge_thresh=5.0)
    gld = _fetch_yahoo_quote(_YAHOO_SYMBOLS["GLD"], surge_thresh=0.60)
    silver = _fetch_yahoo_quote(_YAHOO_SYMBOLS["SILVER"], surge_thresh=0.80)
    if not silver.get("available") and "SILVER_MT5" in mt5_fb:
        silver = dict(mt5_fb["SILVER_MT5"])

    cot = _fetch_cftc_gold_cot()
    rss = _fetch_rss_news_catalysts()
    cal_surprise = _evaluate_calendar_surprise(now_utc)

    # Pure deterministic composite macro flags (ZERO scoring system)
    dxy_d1 = float(dxy.get("d1_change_pct") or 0.0) if dxy.get("available") else 0.0
    tnx_d1 = float(us10y.get("d1_change_pct") or 0.0) if us10y.get("available") else 0.0
    vix_px = float(vix.get("price") or 0.0) if vix.get("available") else 0.0

    dual_headwind_gold = bool(dxy.get("available") and us10y.get("available") and dxy_d1 >= 0.35 and tnx_d1 >= 1.20)
    dual_tailwind_gold = bool(dxy.get("available") and us10y.get("available") and dxy_d1 <= -0.35 and tnx_d1 <= -1.20)
    extreme_vix_panic = bool(vix.get("available") and vix_px >= 32.0)

    payload = {
        "generated_at_utc": now_utc.isoformat(timespec="seconds"),
        "mode": "PURE_RULE_EXTERNAL_INTEL_NO_SCORING",
        "cross_asset_drivers": {
            "DXY": dxy,
            "US10Y": us10y,
            "VIX": vix,
            "GLD": gld,
            "SILVER": silver,
            "MT5_CROSS": {k: v for k, v in mt5_fb.items() if k in {"EURUSD_MT5", "USDJPY_MT5"}},
        },
        "cftc_cot_gold": cot,
        "rss_news_sentiment": rss,
        "calendar_surprise": cal_surprise,
        "deterministic_macro_flags": {
            "dual_dxy_us10y_gold_headwind": dual_headwind_gold,
            "dual_dxy_us10y_gold_tailwind": dual_tailwind_gold,
            "extreme_vix_panic": extreme_vix_panic,
            "vix_level": vix_px if vix.get("available") else None,
            "institutional_cot_bias": cot.get("institutional_bias", "UNAVAILABLE"),
            "rss_catalyst_tone": rss.get("catalyst_tone", "UNAVAILABLE"),
            "calendar_shock_state": cal_surprise.get("shock_state", "NONE"),
        },
    }

    try:
        LAB_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        EXTERNAL_INTEL_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return payload


def load_external_market_intel() -> Dict[str, Any]:
    try:
        if EXTERNAL_INTEL_PATH.is_file():
            d = json.loads(EXTERNAL_INTEL_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return collect_external_market_intel()


if __name__ == "__main__":
    intel = collect_external_market_intel()
    drv = intel["cross_asset_drivers"]
    cot = intel["cftc_cot_gold"]
    rss = intel["rss_news_sentiment"]
    print(
        f"Saved external_market_intel.json | "
        f"DXY={drv['DXY'].get('price')} ({drv['DXY'].get('d1_change_pct')}%) | "
        f"US10Y={drv['US10Y'].get('price')} ({drv['US10Y'].get('d1_change_pct')}%) | "
        f"VIX={drv['VIX'].get('price')} | GLD={drv['GLD'].get('price')} | SILVER={drv['SILVER'].get('price')} | "
        f"COT={cot.get('institutional_bias')} ({cot.get('net_positioning')}) | "
        f"RSS={rss.get('headline_count')} headlines ({rss.get('catalyst_tone')})"
    )
