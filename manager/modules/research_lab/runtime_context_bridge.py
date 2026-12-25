"""
NOUFAL TRADING SYSTEM — RESEARCH LAB RUNTIME CONTEXT BRIDGE
===========================================================

Pure-rule (ZERO scoring system) bridge that feeds actionable Research Lab
artifacts directly into live automated engines via SystemManager:
  1. manager/modules/research_lab/reports/research_lab_latest.json (market regime)
  2. manager/briefing_knowledge_latest.json (H4/H1 S/R zones & key levels)
  3. manager/news_calendar_feed.json & news_bias_predictions.json (high-impact news window + strong USD/Gold macro bias)
  4. manager/research_lab_proposals.json (explicitly user-approved applied proposals)

Safety guarantees:
  - ZERO scoring system: strict deterministic boolean/threshold rules only.
  - Fail-open on missing/stale files so a Research Lab disk hiccup never crashes trading.
  - Never touches TG_SIGNAL (270004), daily trade caps, or DEMO_ONLY=True.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import json
import time


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
MANAGER_DIR = PROJECT_ROOT / "manager"
LAB_REPORTS_DIR = Path(__file__).resolve().parent / "reports"

RESEARCH_LAB_LATEST_PATH = LAB_REPORTS_DIR / "research_lab_latest.json"
NEWS_PREDICTIONS_PATH = LAB_REPORTS_DIR / "news_bias_predictions.json"
BRIEFING_KNOWLEDGE_PATH = LAB_REPORTS_DIR / "briefing_knowledge_latest.json"
EXTERNAL_INTEL_PATH = LAB_REPORTS_DIR / "external_market_intel.json"
NEWS_FEED_PATH = MANAGER_DIR / "news_calendar_feed.json"
PROPOSALS_PATH = MANAGER_DIR / "research_lab_proposals.json"

_CACHE_TTL_SECONDS = 15.0
_FILE_CACHE: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}


def _read_json_cached(path: Path) -> Optional[Dict[str, Any]]:
    key = str(path)
    now_m = time.monotonic()
    cached = _FILE_CACHE.get(key)
    if cached is not None and (now_m - cached[0]) < _CACHE_TTL_SECONDS:
        return cached[1]
    data: Optional[Dict[str, Any]] = None
    try:
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                data = loaded
    except Exception:
        data = None
    _FILE_CACHE[key] = (now_m, data)
    return data


def _parse_iso_utc(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def get_applied_proposal_ids() -> Set[str]:
    """Return IDs of proposals explicitly marked applied_manually=True in research_lab_proposals.json."""
    doc = _read_json_cached(PROPOSALS_PATH)
    if not isinstance(doc, dict):
        return set()
    applied: Set[str] = set()
    for pr in (doc.get("proposals") or []):
        if isinstance(pr, dict) and pr.get("applied_manually") is True and pr.get("id"):
            applied.add(str(pr["id"]))
    return applied


def _extract_h4_sr_from_briefing(bk_doc: Optional[Dict[str, Any]], symbol: str) -> Tuple[List[float], List[float]]:
    resistances: List[float] = []
    supports: List[float] = []
    if not isinstance(bk_doc, dict):
        return resistances, supports
    sym_up = str(symbol or "").strip().upper()
    sym_entry = None
    syms = bk_doc.get("symbols")
    if isinstance(syms, list):
        for item in syms:
            if isinstance(item, dict) and str(item.get("symbol", "")).upper() == sym_up:
                sym_entry = item
                break
    elif isinstance(syms, dict):
        for k, item in syms.items():
            if str(k).upper() == sym_up and isinstance(item, dict):
                sym_entry = item
                break
    if not isinstance(sym_entry, dict):
        return resistances, supports

    for z in (sym_entry.get("resistance_zones") or []):
        if isinstance(z, dict):
            tf = str(z.get("timeframe") or "").upper()
            if not tf or "H4" in tf:
                for fld in ("zone_low", "zone_high", "level"):
                    val = z.get(fld)
                    if isinstance(val, (int, float)) and val > 0:
                        resistances.append(float(val))
    for z in (sym_entry.get("support_zones") or []):
        if isinstance(z, dict):
            tf = str(z.get("timeframe") or "").upper()
            if not tf or "H4" in tf:
                for fld in ("zone_low", "zone_high", "level"):
                    val = z.get(fld)
                    if isinstance(val, (int, float)) and val > 0:
                        supports.append(float(val))
    return resistances, supports


def load_research_lab_runtime_context(
    symbol: str,
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Load consolidated, live Research Lab context for a trading symbol (pure data, zero scoring)."""
    now = now_utc or datetime.now(timezone.utc)
    sym_up = str(symbol or "").strip().upper()

    rl_doc = _read_json_cached(RESEARCH_LAB_LATEST_PATH)
    bk_doc = _read_json_cached(BRIEFING_KNOWLEDGE_PATH)
    np_doc = _read_json_cached(NEWS_PREDICTIONS_PATH)
    nf_doc = _read_json_cached(NEWS_FEED_PATH)
    ext_doc = _read_json_cached(EXTERNAL_INTEL_PATH)
    applied_ids = sorted(get_applied_proposal_ids())

    # 1. Market Regime from research_lab_latest.json (fresh within 18 hours)
    regime_info: Dict[str, Any] = {"available": False, "fresh": False}
    if isinstance(rl_doc, dict):
        saved_dt = _parse_iso_utc(rl_doc.get("saved_at_utc"))
        age_h = ((now - saved_dt).total_seconds() / 3600.0) if saved_dt else 999.0
        mr = (rl_doc.get("reports") or {}).get("market_regime") or {}
        if isinstance(mr, dict) and mr.get("status") == "completed":
            mr_sym = str(mr.get("symbol") or rl_doc.get("symbol") or "").upper()
            regime_info = {
                "available": True,
                "fresh": age_h <= 18.0,
                "age_hours": round(age_h, 2),
                "symbol_match": (not mr_sym or mr_sym == sym_up),
                "market_condition": str(mr.get("market_condition") or "UNKNOWN").upper(),
                "trend": str(mr.get("trend") or "UNKNOWN").upper(),
                "volatility": str(mr.get("volatility_state") or mr.get("volatility") or "NORMAL").upper(),
                "saved_at_utc": rl_doc.get("saved_at_utc"),
            }

    # 2. H4 S/R Zones from briefing_knowledge_latest.json
    h4_res, h4_sup = _extract_h4_sr_from_briefing(bk_doc, symbol)

    # 3. High-Impact News Blackout Window (-10m / +15m around scheduled UTC release)
    active_news_window: Optional[Dict[str, Any]] = None
    events_list: List[Dict[str, Any]] = []
    if isinstance(nf_doc, dict) and isinstance(nf_doc.get("events"), list):
        events_list = [e for e in nf_doc["events"] if isinstance(e, dict)]
    elif isinstance(np_doc, dict) and isinstance(np_doc.get("all_events"), list):
        events_list = [e for e in np_doc["all_events"] if isinstance(e, dict)]

    for ev in events_list:
        if str(ev.get("impact") or "").upper() != "HIGH":
            continue
        d_str = str(ev.get("date_utc") or "").strip()
        t_str = str(ev.get("time_utc") or "").strip()
        if not (d_str and t_str):
            continue
        try:
            ev_dt = datetime.strptime(f"{d_str} {t_str[:5]}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        delta_min = (now - ev_dt).total_seconds() / 60.0
        # Blackout window: 10 minutes before release through 15 minutes after release
        if -10.0 <= delta_min <= 15.0:
            active_news_window = {
                "event_id": ev.get("id") or ev.get("event_type"),
                "title": ev.get("title") or ev.get("event_type") or "HIGH_IMPACT_NEWS",
                "time_utc": t_str,
                "delta_min": round(delta_min, 1),
            }
            break

    # 4. USD vs Gold Macro Bias from news_bias_predictions.json (fresh within 24 hours)
    macro_bias: Dict[str, Any] = {"available": False, "fresh": False}
    if isinstance(np_doc, dict):
        gen_dt = _parse_iso_utc(np_doc.get("generated_at_utc"))
        age_h = ((now - gen_dt).total_seconds() / 3600.0) if gen_dt else 999.0
        ub = np_doc.get("usd_bias") or {}
        sym_pred = None
        for sp in (np_doc.get("symbol_predictions") or []):
            if isinstance(sp, dict) and str(sp.get("symbol") or "").upper() == sym_up:
                sym_pred = sp
                break
        if isinstance(sym_pred, dict):
            macro_bias = {
                "available": True,
                "fresh": age_h <= 24.0,
                "usd_bias_label": str(ub.get("usd_bias_label") or "USD_NEUTRAL").upper(),
                "usd_bull_prob_pct": float(ub.get("usd_bull_prob_pct") or 50.0),
                "usd_bear_prob_pct": float(ub.get("usd_bear_prob_pct") or 50.0),
                "pearson_r_usd_xau": ub.get("pearson_r_usd_xau"),
                "symbol_bias_label": str(sym_pred.get("bias_label") or "NEUTRAL_TWO_WAY").upper(),
                "buy_prob_pct": float(sym_pred.get("buy_prob_pct") or 50.0),
                "sell_prob_pct": float(sym_pred.get("sell_prob_pct") or 50.0),
                "expected_volatility_pct": float(sym_pred.get("expected_volatility_pct") or 0.0),
            }

    # 5. External Multi-Source Macro Intel (DXY, US10Y, VIX, CFTC COT, RSS, Calendar Surprise)
    ext_summary: Dict[str, Any] = {"available": False, "fresh": False}
    if isinstance(ext_doc, dict):
        ext_dt = _parse_iso_utc(ext_doc.get("generated_at_utc"))
        ext_age_h = ((now - ext_dt).total_seconds() / 3600.0) if ext_dt else 999.0
        ext_summary = {
            "available": True,
            "fresh": ext_age_h <= 4.0,
            "age_hours": round(ext_age_h, 2),
            "flags": dict(ext_doc.get("deterministic_macro_flags") or {}),
            "calendar_surprise": dict(ext_doc.get("calendar_surprise") or {}),
            "cftc_cot_bias": (ext_doc.get("cftc_cot_gold") or {}).get("institutional_bias"),
            "rss_catalyst_tone": (ext_doc.get("rss_news_sentiment") or {}).get("catalyst_tone"),
        }

    return {
        "symbol": symbol,
        "evaluated_at_utc": now.isoformat(timespec="seconds"),
        "applied_proposal_ids": applied_ids,
        "market_regime": regime_info,
        "h4_resistance_levels": h4_res,
        "h4_support_levels": h4_sup,
        "active_news_window": active_news_window,
        "macro_bias": macro_bias,
        "external_intel": ext_summary,
    }


def evaluate_lab_trade_guards(
    *,
    symbol: str,
    direction: str,
    price: float,
    m5_atr: float,
    source_engine: str,
    now_utc: Optional[datetime] = None,
) -> Tuple[Optional[str], Dict[str, Any]]:
    """
    Evaluate pure-rule Research Lab runtime guards for automated engines.
    Returns (block_reason_or_None, lab_context_dict).
    Never applies a scoring system and never blocks TG_SIGNAL (270004).
    """
    ctx = load_research_lab_runtime_context(symbol, now_utc=now_utc)
    eng = str(source_engine or "").strip().upper()
    dir_up = str(direction or "").strip().upper()

    if eng == "TG_SIGNAL" or dir_up not in {"BUY", "SELL"}:
        return None, ctx

    # Guard 1: High-Impact USD News Release Window (-10m to +15m)
    nw = ctx.get("active_news_window")
    if isinstance(nw, dict):
        reason = (
            f"Research Lab News Guard: {eng} {symbol} {dir_up} paused during HIGH-impact "
            f"{nw.get('title')} release window ({nw.get('delta_min')}m vs {nw.get('time_utc')} UTC)."
        )
        ctx["guard_decision"] = "BLOCKED_NEWS_WINDOW"
        return reason, ctx

    # Guard 2: Strong USD/Gold Inverse Macro Bias Guard (>= 65% strong consensus only)
    mb = ctx.get("macro_bias") or {}
    if mb.get("available") and mb.get("fresh") and "XAU" in str(symbol or "").upper():
        usd_lbl = str(mb.get("usd_bias_label") or "")
        buy_p = float(mb.get("buy_prob_pct") or 50.0)
        sell_p = float(mb.get("sell_prob_pct") or 50.0)
        if dir_up == "BUY" and sell_p >= 65.0 and "BULLISH" in usd_lbl:
            reason = (
                f"Research Lab USD/Gold Macro Guard: {eng} BUY on {symbol} blocked against "
                f"strong {usd_lbl} / Gold {sell_p:.1f}% SELL bias."
            )
            ctx["guard_decision"] = "BLOCKED_STRONG_MACRO_BIAS"
            return reason, ctx
        if dir_up == "SELL" and buy_p >= 65.0 and "BEARISH" in usd_lbl:
            reason = (
                f"Research Lab USD/Gold Macro Guard: {eng} SELL on {symbol} blocked against "
                f"strong {usd_lbl} / Gold {buy_p:.1f}% BUY bias."
            )
            ctx["guard_decision"] = "BLOCKED_STRONG_MACRO_BIAS"
            return reason, ctx

    # Guard 3: Extreme/Chaotic Volatility Regime Guard (AMD_SMC only)
    mr = ctx.get("market_regime") or {}
    if eng in {"AMD", "SMC"} and mr.get("available") and mr.get("fresh") and mr.get("symbol_match"):
        vol_state = str(mr.get("volatility") or "")
        cond = str(mr.get("market_condition") or "")
        if any(tag in vol_state for tag in ("EXTREME", "CHAOTIC")) or any(tag in cond for tag in ("EXTREME", "CHAOTIC")):
            reason = (
                f"Research Lab Regime Guard: {eng} {symbol} {dir_up} blocked in "
                f"{cond}/{vol_state} regime."
            )
            ctx["guard_decision"] = "BLOCKED_EXTREME_REGIME"
            return reason, ctx

    # Guard 4: Opposing H4 S/R Zone Gate from briefing_knowledge_latest.json (AMD_SMC)
    if eng in {"AMD", "SMC"} and price > 0:
        sr_buf = max(0.8 * max(m5_atr, 0.0), price * 0.0012)
        if dir_up == "BUY":
            overhead = [r for r in (ctx.get("h4_resistance_levels") or []) if price <= r <= price + sr_buf]
            if overhead:
                reason = (
                    f"Research Lab H4 S/R Guard: {eng} BUY on {symbol} blocked directly into "
                    f"briefing H4 resistance @ {min(overhead):.2f} (price={price:.2f})."
                )
                ctx["guard_decision"] = "BLOCKED_H4_RESISTANCE"
                return reason, ctx
        elif dir_up == "SELL":
            underfoot = [s for s in (ctx.get("h4_support_levels") or []) if price - sr_buf <= s <= price]
            if underfoot:
                reason = (
                    f"Research Lab H4 S/R Guard: {eng} SELL on {symbol} blocked directly into "
                    f"briefing H4 support @ {max(underfoot):.2f} (price={price:.2f})."
                )
                ctx["guard_decision"] = "BLOCKED_H4_SUPPORT"
                return reason, ctx

    # Guard 5 (External Macro Surge Confirmation — ZERO scoring):
    # On Gold (XAUUSDm), block automated BUY if BOTH DXY (>=+0.35%) & US10Y (>=+1.20%) surge against Gold;
    # block automated SELL if BOTH DXY (<=-0.35%) & US10Y (<=-1.20%) plunge in favor of Gold.
    ext = ctx.get("external_intel") or {}
    if ext.get("available") and ext.get("fresh"):
        flags = ext.get("flags") or {}
        if "XAU" in str(symbol or "").upper():
            if dir_up == "BUY" and flags.get("dual_dxy_us10y_gold_headwind") is True:
                reason = (
                    f"External Macro Guard: {eng} BUY on {symbol} blocked — "
                    "DXY & US10Y Treasury yields are BOTH surging strongly against Gold."
                )
                ctx["guard_decision"] = "BLOCKED_DUAL_DXY_US10Y_HEADWIND"
                return reason, ctx
            if dir_up == "SELL" and flags.get("dual_dxy_us10y_gold_tailwind") is True:
                reason = (
                    f"External Macro Guard: {eng} SELL on {symbol} blocked — "
                    "DXY & US10Y Treasury yields are BOTH plunging strongly in favor of Gold."
                )
                ctx["guard_decision"] = "BLOCKED_DUAL_DXY_US10Y_TAILWIND"
                return reason, ctx

            # Guard 6 (Post-News Actual-vs-Forecast Shock Guard — 45m post-release window)
            cs = ext.get("calendar_surprise") or {}
            shock = str(cs.get("shock_state") or "NONE")
            age_m = cs.get("recent_shock_minutes")
            if isinstance(age_m, (int, float)) and 0.0 <= float(age_m) <= 45.0:
                if dir_up == "BUY" and shock == "HAWKISH_USD_SHOCK":
                    reason = (
                        f"External News Shock Guard: {eng} BUY on {symbol} blocked within "
                        f"{age_m}m of HAWKISH_USD_SHOCK ({cs.get('event')})."
                    )
                    ctx["guard_decision"] = "BLOCKED_HAWKISH_NEWS_SHOCK"
                    return reason, ctx
                if dir_up == "SELL" and shock == "DOVISH_USD_SHOCK":
                    reason = (
                        f"External News Shock Guard: {eng} SELL on {symbol} blocked within "
                        f"{age_m}m of DOVISH_USD_SHOCK ({cs.get('event')})."
                    )
                    ctx["guard_decision"] = "BLOCKED_DOVISH_NEWS_SHOCK"
                    return reason, ctx

        # Guard 7 (Extreme VIX Panic Guard — AMD_SMC only)
        if eng in {"AMD", "SMC"} and flags.get("extreme_vix_panic") is True:
            reason = (
                f"External VIX Panic Guard: {eng} {symbol} {dir_up} blocked "
                f"(VIX={flags.get('vix_level')} >= 32.0 extreme panic)."
            )
            ctx["guard_decision"] = "BLOCKED_EXTREME_VIX"
            return reason, ctx

    ctx["guard_decision"] = "PASS"
    return None, ctx
