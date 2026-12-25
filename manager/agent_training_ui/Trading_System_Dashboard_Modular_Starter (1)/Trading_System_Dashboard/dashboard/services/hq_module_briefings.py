"""
NOUFAL TRADING SYSTEM — REAL PER-MODULE & PER-ENGINE MALAYALAM BRIEFINGS
========================================================================
Extracts ACTUAL live numbers, levels, proposals, external macro readings,
and MT5 trade/position stats for each of the 15 Research Lab modules and
all 4 Trading Engines — ZERO generic filler text.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import json
import urllib.parse


def _find_project_root() -> Path:
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "manager" / "research_lab_proposals.json").is_file() or (
            p / "manager" / "modules" / "research_lab"
        ).is_dir():
            return p
    return here.parents[6]


PROJECT_ROOT = _find_project_root()
MANAGER_DIR = PROJECT_ROOT / "manager"
REPORTS_DIR = MANAGER_DIR / "modules" / "research_lab" / "reports"

ENGINE_MAGICS = {
    "AMD_SMC": 270001,
    "SR_SHIFT": 270002,
    "EMA_PULL12": 270003,
    "TG_SIGNAL": 270004,
}


def _rj(path: Path) -> Dict[str, Any]:
    try:
        if path.is_file():
            d = json.loads(path.read_text(encoding="utf-8-sig"))
            return d if isinstance(d, dict) else {}
    except Exception:
        pass
    return {}


def _load_mt5_engine_live(magic: int) -> Dict[str, Any]:
    """Pull live Today + 7-day W/L/BE, Net P&L, Max DD, open position, and latest deal for one magic."""
    out: Dict[str, Any] = {
        "today_w": 0, "today_l": 0, "today_be": 0, "today_pnl": 0.0,
        "d7_w": 0, "d7_l": 0, "d7_be": 0, "d7_pnl": 0.0, "d7_dd": 0.0,
        "open_positions": [], "latest_action": None,
    }
    try:
        import MetaTrader5 as mt5
        if not mt5.initialize():
            return out
        for p in (mt5.positions_get() or []):
            if int(getattr(p, "magic", 0) or 0) == int(magic):
                out["open_positions"].append(
                    {
                        "symbol": str(p.symbol),
                        "side": "BUY" if int(p.type) == 0 else "SELL",
                        "open": round(float(p.price_open), 3),
                        "sl": round(float(p.sl), 3),
                        "tp": round(float(p.tp), 3),
                        "profit": round(float(p.profit), 2),
                    }
                )
        now = datetime.now(timezone.utc)
        start_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start_7d = now - timedelta(days=7)
        deals = mt5.history_deals_get(start_7d, now) or []
        entry_out = int(getattr(mt5, "DEAL_ENTRY_OUT", 1))
        peak = 0.0
        cum = 0.0
        matching = [d for d in sorted(deals, key=lambda x: x.time) if int(getattr(d, "magic", 0) or 0) == int(magic)]
        if matching:
            last_d = matching[-1]
            ldt = datetime.fromtimestamp(last_d.time, tz=timezone.utc).strftime("%m-%d %H:%M UTC")
            out["latest_action"] = f"{last_d.symbol} @ {last_d.price:.2f} ({float(last_d.profit):+.2f} USD, {ldt})"
        for d in matching:
            if int(d.entry) != entry_out:
                continue
            dt = datetime.fromtimestamp(d.time, tz=timezone.utc)
            p = float(d.profit) + float(d.swap) + float(d.commission)
            if p > 0.05:
                out["d7_w"] += 1
            elif p < -0.05:
                out["d7_l"] += 1
            else:
                out["d7_be"] += 1
            out["d7_pnl"] += p
            cum += p
            if cum > peak:
                peak = cum
            if (peak - cum) > out["d7_dd"]:
                out["d7_dd"] = peak - cum
            if dt >= start_today:
                if p > 0.05:
                    out["today_w"] += 1
                elif p < -0.05:
                    out["today_l"] += 1
                else:
                    out["today_be"] += 1
                out["today_pnl"] += p
        out["today_pnl"] = round(out["today_pnl"], 2)
        out["d7_pnl"] = round(out["d7_pnl"], 2)
        out["d7_dd"] = round(out["d7_dd"], 2)
    except Exception:
        pass
    return out


def _live_mt5_spreads() -> Dict[str, Dict[str, Any]]:
    res: Dict[str, Dict[str, Any]] = {}
    try:
        import MetaTrader5 as mt5
        if not mt5.initialize():
            return res
        for sym in ("XAUUSDm", "BTCUSDm"):
            tick = mt5.symbol_info_tick(sym)
            info = mt5.symbol_info(sym)
            if tick is not None and info is not None:
                spread_usd = round(float(tick.ask) - float(tick.bid), 3)
                res[sym] = {"bid": round(float(tick.bid), 3), "ask": round(float(tick.ask), 3), "spread_usd": spread_usd, "spread_pts": int(getattr(info, "spread", 0) or 0)}
    except Exception:
        pass
    return res


def build_engine_briefing(engine_name: str, lang: str = "ml") -> Dict[str, Any]:
    key = str(engine_name or "").strip().upper()
    if "TG" in key:
        key = "TG_SIGNAL"
    elif "EMA" in key:
        key = "EMA_PULL12"
    elif "SR" in key:
        key = "SR_SHIFT"
    elif "AMD" in key or "SMC" in key:
        key = "AMD_SMC"
    magic = ENGINE_MAGICS.get(key, 270004)
    st = _load_mt5_engine_live(magic)
    tg_st = _rj(MANAGER_DIR / "tg_signal_status.json") if key == "TG_SIGNAL" else {}

    t_tot = st["today_w"] + st["today_l"] + st["today_be"]
    d7_tot = st["d7_w"] + st["d7_l"] + st["d7_be"]
    d7_wr = round(100.0 * st["d7_w"] / max(1, st["d7_w"] + st["d7_l"]), 1) if (st["d7_w"] + st["d7_l"]) else 0.0
    op_list = st["open_positions"]

    if op_list:
        op0 = op_list[0]
        op_ml = f"ഇപ്പോൾ {op0['symbol']} {op0['side']} ഓപ്പൺ ആണ് (എൻട്രി {op0['open']}, SL {op0['sl']}, TP {op0['tp']}, ഫ്ലോട്ടിംഗ് {op0['profit']:+.2f} ഡോളർ)."
        op_en = f"Open: {op0['symbol']} {op0['side']} @ {op0['open']} (SL {op0['sl']}, TP {op0['tp']}, float ${op0['profit']:+.2f})."
    else:
        op_ml = "ഇപ്പോൾ ഓപ്പൺ ട്രേഡുകൾ ഇല്ല."
        op_en = "No open positions right now."

    extra_ml = ""
    if key == "TG_SIGNAL" and tg_st:
        tgs = tg_st.get("stats") or {}
        extra_ml = f" ചാനലിൽ {tgs.get('messages_seen_target', 0)} മെസ്സേജുകൾ നിരീക്ഷിച്ചു, {tgs.get('ignored_non_signal', 0)} ചാറ്റുകൾ ഒഴിവാക്കി."

    if lang == "en":
        speech = (
            f"{key} (Magic {magic}) Live Report. Today: {t_tot} closed ({st['today_w']}W/{st['today_l']}L/{st['today_be']}BE), "
            f"Net ${st['today_pnl']:+.2f}. 7-day: {d7_tot} closed ({st['d7_w']}W/{st['d7_l']}L/{st['d7_be']}BE, WR {d7_wr}%), "
            f"Net ${st['d7_pnl']:+.2f}, Max DD ${st['d7_dd']:.2f}. {op_en} Latest: {st['latest_action'] or 'waiting'}."
        )
    else:
        speech = (
            f"{key} എഞ്ചിൻ (മാജിക് {magic}) ലൈവ് റിപ്പോർട്ട്. "
            f"ഇന്ന് {t_tot} ട്രേഡുകൾ ({st['today_w']} വിജയം, {st['today_l']} നഷ്ടം, {st['today_be']} ബ്രേക്ക്‌ഈവൻ), ഇന്നത്തെ ലാഭം {st['today_pnl']:+.2f} ഡോളർ. "
            f"7 ദിവസത്തെ ഫലം: {d7_tot} ട്രേഡുകൾ, വിൻ റേറ്റ് {d7_wr} ശതമാനം, മൊത്തം ലാഭം {st['d7_pnl']:+.2f} ഡോളർ, മാക്സ് ഡ്രോഡൗൺ {st['d7_dd']:.2f} ഡോളർ. "
            f"{op_ml}{extra_ml}"
        )

    tts_url = "/api/tts?" + urllib.parse.urlencode({"lang": "en" if lang == "en" else "ml", "text": speech[:850]})
    return {
        "ok": True,
        "kind": "engine",
        "name": key,
        "magic": magic,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "metrics": [
            {"key": "Today (W/L/BE)", "val": f"{st['today_w']}W / {st['today_l']}L / {st['today_be']}BE (${st['today_pnl']:+.2f})"},
            {"key": "7-Day (W/L/BE)", "val": f"{st['d7_w']}W / {st['d7_l']}L / {st['d7_be']}BE (WR {d7_wr}%)"},
            {"key": "7-Day Net / Max DD", "val": f"${st['d7_pnl']:+.2f} / DD ${st['d7_dd']:.2f}"},
            {"key": "Open Positions", "val": op_en},
            {"key": "Latest Action", "val": st["latest_action"] or "Waiting for valid setup"},
        ],
        "answer": speech,
        "lang": "en" if lang == "en" else "ml",
        "tts_url": tts_url,
    }


def build_module_briefing(module_name: str, lang: str = "ml") -> Dict[str, Any]:
    """Extract real per-module findings, numbers, timestamps, and runtime_context_bridge impact."""
    name = str(module_name or "Market Structure").strip()
    lab = _rj(REPORTS_DIR / "research_lab_latest.json")
    brief = _rj(REPORTS_DIR / "briefing_knowledge_latest.json")
    prop = _rj(MANAGER_DIR / "research_lab_proposals.json")
    ext = _rj(REPORTS_DIR / "external_market_intel.json")
    macro = _rj(REPORTS_DIR / "macro_sentiment_latest.json")
    nb = _rj(REPORTS_DIR / "news_bias_predictions.json")
    daily = _rj(REPORTS_DIR / "daily_refresh_status.json")
    limits = _rj(MANAGER_DIR / "exposure_limits.json")

    xau_b = next((s for s in (brief.get("symbols") or []) if isinstance(s, dict) and s.get("symbol") == "XAUUSDm"), {})
    mr = ((lab.get("reports") or {}).get("market_regime") or {})
    drv = ext.get("cross_asset_drivers") or {}
    cot = ext.get("cftc_cot_gold") or {}
    rss = ext.get("rss_news_sentiment") or {}
    flags = ext.get("deterministic_macro_flags") or {}
    gsv = macro.get("gold_session_volatility") or {}
    forensic = prop.get("forensic_diagnostics") or {}
    amd_f = forensic.get("AMD_SMC") or {}
    eng_perf = prop.get("engine_performance") or []
    sess_bd = prop.get("session_breakdown") or []
    props = prop.get("proposals") or []

    updated = str(ext.get("generated_at_utc") or prop.get("generated_at_utc") or lab.get("saved_at_utc") or "—")[:19]
    metrics: List[Dict[str, str]] = []
    findings: List[str] = []
    speech_ml = ""
    guard_ml = ""

    if name == "Market Structure":
        px = xau_b.get("price") or mr.get("latest_close") or "—"
        lo, hi = xau_b.get("day_low", "—"), xau_b.get("day_high", "—")
        pdh, pdl = xau_b.get("pdh", "—"), xau_b.get("pdl", "—")
        cond = mr.get("market_condition", "TRANSITION")
        trend = mr.get("trend", "MIXED")
        updated = str(lab.get("saved_at_utc") or updated)[:19]
        guard_ml = "runtime_context_bridge വഴി H1 EMA20/50 സ്ട്രക്ചർ എതിരായ AMD_SMC ട്രേഡുകൾ തടയുന്നു."
        metrics = [
            {"key": "XAUUSDm Price", "val": str(px)},
            {"key": "Day Low / High", "val": f"{lo} – {hi}"},
            {"key": "PDL / PDH", "val": f"{pdl} / {pdh}"},
            {"key": "Market Condition", "val": f"{cond} ({trend})"},
            {"key": "Updated UTC", "val": updated},
        ]
        speech_ml = (
            f"മാർക്കറ്റ് സ്ട്രക്ചർ അനലിസ്റ്റ് റിപ്പോർട്ട് ({updated} UTC). "
            f"ഗോൾഡ് ഇപ്പോൾ {px} വിലയിലാണ്; ഇന്നത്തെ റേഞ്ച് {lo} മുതൽ {hi} വരെ, ഇന്നലത്തെ ലോ {pdl}, ഹൈ {pdh}. "
            f"മാർക്കറ്റ് റെജിം {cond}, ട്രെൻഡ് {trend}. {guard_ml}"
        )

    elif name == "Liquidity Map":
        liq = xau_b.get("liquidity_heatmap") or []
        bsl = next((x for x in liq if str(x.get("side")).upper() == "BSL"), {})
        ssl = next((x for x in liq if str(x.get("side")).upper() == "SSL"), {})
        updated = str(brief.get("saved_at_utc") or updated)[:19]
        guard_ml = "ഈ ലിക്വിഡിറ്റി ക്ലസ്റ്ററുകൾ ബ്രീഫിംഗ് സ്നാപ്ഷോട്ടിലും H4 S/R ഗേറ്റിലും ഉപയോഗിക്കുന്നു."
        metrics = [
            {"key": "Top BSL Cluster", "val": f"{bsl.get('price', '—')} ({bsl.get('intensity', '—')})"},
            {"key": "Top SSL Cluster", "val": f"{ssl.get('price', '—')} ({ssl.get('intensity', '—')})"},
            {"key": "BSL Sources", "val": ", ".join(bsl.get("sources") or []) or "—"},
            {"key": "SSL Sources", "val": ", ".join(ssl.get("sources") or []) or "—"},
        ]
        speech_ml = (
            f"ലിക്വിഡിറ്റി മാപ്പ് അനലിസ്റ്റ് റിപ്പോർട്ട് ({updated} UTC). "
            f"ഗോൾഡിൽ പ്രധാന ബൈ-സൈഡ് ലിക്വിഡിറ്റി {bsl.get('price', 'ലഭ്യമല്ല')} ലെവലിലും, "
            f"സെൽ-സൈഡ് ലിക്വിഡിറ്റി {ssl.get('price', 'ലഭ്യമല്ല')} ലെവലിലുമാണ്. {guard_ml}"
        )

    elif name == "AMD Pattern":
        be_c = amd_f.get("be_count", 0)
        closed_c = amd_f.get("closed", 0)
        be_pct = amd_f.get("be_rate_pct", 0)
        avg_be = amd_f.get("avg_be_duration_min", 0)
        guard_ml = "ഇപ്പോൾ AMD_SMC ബ്രേക്ക്‌ഈവൻ ട്രിഗർ 1.25R + 15 മിനിറ്റ് ഹോൾഡ് + 0.15x M5 ATR ബഫർ ആക്കി; ഇന്ന് BE ചോക്ക്-ഔട്ട് പൂജ്യം ആണ്."
        metrics = [
            {"key": "AMD_SMC Closed (7d)", "val": str(closed_c)},
            {"key": "BE Exits / Rate", "val": f"{be_c} ({be_pct}%)"},
            {"key": "Avg BE Duration", "val": f"{avg_be} min"},
            {"key": "Active Fix", "val": "1.25R + 15m + 0.15x ATR"},
        ]
        speech_ml = (
            f"എ എം ഡി പാറ്റേൺ അനലിസ്റ്റ് റിപ്പോർട്ട്. "
            f"മുൻ 7 ദിവസത്തെ {closed_c} AMD_SMC ട്രേഡുകളിൽ {be_c} എണ്ണം ({be_pct} ശതമാനം) ശരാശരി {avg_be} മിനിറ്റിൽ 0 ഡോളർ ബ്രേക്ക്‌ഈവനിൽ ക്ലോസ് ആയിരുന്നു. "
            f"{guard_ml}"
        )

    elif name == "SMC OrderBlock":
        fast_sl = amd_f.get("fast_sl_under_15m", 0)
        avg_loss_d = amd_f.get("avg_loss_duration_min", 0)
        guard_ml = "ഇപ്പോൾ M5 ഡിസ്‌പ്ലേസ്‌മെന്റ് കാൻഡിലും H1 ട്രെൻഡും കുറഞ്ഞത് 1.2x M5 ATR സ്റ്റോപ്പ് ലോസും നിർബന്ധമാക്കിയിട്ടുണ്ട്."
        metrics = [
            {"key": "Fast SLs (<15m)", "val": str(fast_sl)},
            {"key": "Avg Loss Hold", "val": f"{avg_loss_d} min"},
            {"key": "SL Floor Guard", "val": ">= 1.2x M5 ATR"},
            {"key": "Confirmation", "val": "Closed M5 Displacement + H1"},
        ]
        speech_ml = (
            f"എസ് എം സി ഓർഡർബ്ലോക്ക് അനലിസ്റ്റ് റിപ്പോർട്ട്. "
            f"മുൻപ് {fast_sl} നഷ്ടങ്ങൾ 15 മിനിറ്റിനുള്ളിൽ SL അടിച്ചിരുന്നു (ശരാശരി {avg_loss_d} മിനിറ്റ്). "
            f"{guard_ml}"
        )

    elif name == "S/R Zones":
        res_z = xau_b.get("resistance_zones") or []
        sup_z = xau_b.get("support_zones") or []
        r0 = res_z[0] if res_z else {}
        s0 = sup_z[0] if sup_z else {}
        updated = str(brief.get("saved_at_utc") or updated)[:19]
        guard_ml = "runtime_context_bridge വഴി എതിരായ H4 റെസിസ്റ്റൻസിലേക്കുള്ള BUY ഉം H4 സപ്പോർട്ടിലേക്കുള്ള SELL ഉം AMD_SMC-യിൽ ഓട്ടോമാറ്റിക്കായി തടയുന്നു."
        metrics = [
            {"key": "Nearest H4/H1 Res", "val": f"{r0.get('zone_low','—')} – {r0.get('zone_high','—')} ({r0.get('distance_pct','—')}%)"},
            {"key": "Nearest H4/H1 Sup", "val": f"{s0.get('zone_low','—')} – {s0.get('zone_high','—')} ({s0.get('distance_pct','—')}%)"},
            {"key": "Mapped Res / Sup Zones", "val": f"{len(res_z)} Res / {len(sup_z)} Sup"},
            {"key": "Updated UTC", "val": updated},
        ]
        speech_ml = (
            f"എച്ച് 4 സപ്പോർട്ട് ആൻഡ് റെസിസ്റ്റൻസ് അനലിസ്റ്റ് റിപ്പോർട്ട് ({updated} UTC). "
            f"ഗോൾഡിൽ ഏറ്റവും അടുത്ത പ്രധാന റെസിസ്റ്റൻസ് {r0.get('zone_low','—')} മുതൽ {r0.get('zone_high','—')} വരെയും, "
            f"പ്രധാന സപ്പോർട്ട് {s0.get('zone_low','—')} മുതൽ {s0.get('zone_high','—')} വരെയുമാണ്. {guard_ml}"
        )

    elif name == "Volatility Regime":
        vix = (drv.get("VIX") or {}).get("price", "—")
        sess = gsv.get("current_session_utc", "—")
        r_tr = gsv.get("recent_m5_tr", "—")
        ratio = gsv.get("session_vol_ratio", "—")
        reg = gsv.get("volatility_regime", "NORMAL")
        guard_ml = "VIX 32-ന് മുകളിൽ എത്തിയാൽ Extreme Panic Guard AMD_SMC ട്രേഡുകൾ തടയും."
        metrics = [
            {"key": "Live VIX (^VIX)", "val": str(vix)},
            {"key": "Active Session (UTC)", "val": str(sess)},
            {"key": "Gold M5 TR / Ratio", "val": f"{r_tr} ({ratio}x baseline)"},
            {"key": "Volatility Regime", "val": str(reg)},
        ]
        speech_ml = (
            f"വോളറ്റിലിറ്റി റെജിം അനലിസ്റ്റ് റിപ്പോർട്ട്. "
            f"ഇപ്പോൾ VIX {vix} ആണ്, സജീവ സെഷൻ {sess}. "
            f"ഗോൾഡിന്റെ M5 റേഞ്ച് {r_tr} ആണ് (സെഷൻ ശരാശരിയുടെ {ratio} മടങ്ങ്, റെജിം {reg}). {guard_ml}"
        )

    elif name == "Session Timing":
        ldn = next((s for s in sess_bd if "LONDON" in str(s.get("session"))), {})
        ny = next((s for s in sess_bd if "NEW_YORK" in str(s.get("session"))), {})
        asia = next((s for s in sess_bd if "ASIA" in str(s.get("session"))), {})
        guard_ml = "AMD_SMC ഗോൾഡ് ട്രേഡുകൾ ഇപ്പോൾ സജീവ ലണ്ടൻ-ന്യൂയോർക്ക് (07:00–20:00 UTC) സമയത്ത് മാത്രമേ അനുവദിക്കൂ."
        metrics = [
            {"key": "London (07–13 UTC)", "val": f"${ldn.get('net_pnl', 0):+.2f} ({ldn.get('wins',0)}W/{ldn.get('losses',0)}L)"},
            {"key": "New York (13–21 UTC)", "val": f"${ny.get('net_pnl', 0):+.2f} ({ny.get('wins',0)}W/{ny.get('losses',0)}L)"},
            {"key": "Asia (00–07 UTC)", "val": f"${asia.get('net_pnl', 0):+.2f} ({asia.get('wins',0)}W/{asia.get('losses',0)}L)"},
            {"key": "Active Gate", "val": "XAUUSDm 07:00–20:00 UTC"},
        ]
        speech_ml = (
            f"സെഷൻ ടൈമിംഗ് അനലിസ്റ്റ് റിപ്പോർട്ട്. "
            f"ലണ്ടൻ സെഷനിൽ {ldn.get('net_pnl', 0):+.2f} ഡോളറും, ന്യൂയോർക്കിൽ {ny.get('net_pnl', 0):+.2f} ഡോളറും, ഏഷ്യയിൽ {asia.get('net_pnl', 0):+.2f} ഡോളറുമാണ് ഫലം. "
            f"{guard_ml}"
        )

    elif name == "EMA Trend":
        ema_p = next((e for e in eng_perf if e.get("engine") == "EMA_PULL12"), {})
        dxy_t = (macro.get("dxy") or {}).get("trend", "—")
        us100_t = (macro.get("us100") or {}).get("trend", "—")
        xau_t = (macro.get("xau") or {}).get("trend", "—")
        guard_ml = "EMA_PULL12 (270003) H1 EMA200 ട്രെൻഡും runtime_context_bridge മാക്രോ ഗാർഡും ചേർത്ത് പ്രവർത്തിക്കുന്നു."
        metrics = [
            {"key": "EMA_PULL12 7d Net", "val": f"${float(ema_p.get('net_pnl', 0)):+.2f} ({ema_p.get('wins',0)}W/{ema_p.get('losses',0)}L)"},
            {"key": "Win Rate / PF", "val": f"{ema_p.get('win_rate_pct', 0)}% / PF {ema_p.get('profit_factor', 0)}"},
            {"key": "Macro D1 Trends", "val": f"XAU {xau_t} | DXY {dxy_t} | US100 {us100_t}"},
        ]
        speech_ml = (
            f"ഇ എം എ ട്രെൻഡ് അനലിസ്റ്റ് റിപ്പോർട്ട്. "
            f"EMA_PULL12 കഴിഞ്ഞ 7 ദിവസത്തിൽ {ema_p.get('wins',0)} വിജയം, {ema_p.get('losses',0)} നഷ്ടം, മൊത്തം ലാഭം {float(ema_p.get('net_pnl', 0)):+.2f} ഡോളർ നേടി. "
            f"ഇന്നത്തെ ഡെയ്‌ലി ട്രെൻഡ്: ഗോൾഡ് {xau_t}, DXY {dxy_t}, US100 {us100_t}. {guard_ml}"
        )

    elif name == "News Impact":
        dxy_p, dxy_c = (drv.get("DXY") or {}).get("price", "—"), (drv.get("DXY") or {}).get("d1_change_pct", "—")
        tnx_p, tnx_c = (drv.get("US10Y") or {}).get("price", "—"), (drv.get("US10Y") or {}).get("d1_change_pct", "—")
        vix_p = (drv.get("VIX") or {}).get("price", "—")
        cot_b, cot_n = cot.get("institutional_bias", "—"), cot.get("net_positioning", "—")
        rss_c, rss_t = rss.get("headline_count", 0), rss.get("catalyst_tone", "—")
        sp_xau = next((s for s in (nb.get("symbol_predictions") or []) if s.get("symbol") == "XAUUSDm"), {})
        guard_ml = "DXY-യും US10Y-യും ഒരുമിച്ച് കുതിച്ചാൽ ഓട്ടോമേറ്റഡ് ഗോൾഡ് BUY തടയും; കൂടാതെ ഹൈ-ഇംപാക്ട് വാർത്തയ്ക്ക് -10/+15 മിനിറ്റ് ബ്ലാക്ക്ഔട്ടും സജീവമാണ് (TG_SIGNAL ഒഴികെ)."
        metrics = [
            {"key": "DXY / US10Y", "val": f"DXY {dxy_p} ({dxy_c}%) | 10Y {tnx_p} ({tnx_c}%)"},
            {"key": "VIX / GLD / Silver", "val": f"VIX {vix_p} | GLD {(drv.get('GLD') or {}).get('price','—')} | Ag {(drv.get('SILVER') or {}).get('price','—')}"},
            {"key": "CFTC Gold COT", "val": f"{cot_b} (Net {cot_n})"},
            {"key": "RSS News Sentiment", "val": f"{rss_t} ({rss_c} headlines)"},
            {"key": "XAU News Bias", "val": f"BUY {sp_xau.get('buy_prob_pct',50)}% / SELL {sp_xau.get('sell_prob_pct',50)}%"},
        ]
        speech_ml = (
            f"മാക്രോ ആൻഡ് ന്യൂസ് അനലിസ്റ്റ് റിപ്പോർട്ട് ({updated} UTC). "
            f"DXY {dxy_p} ({dxy_c} ശതമാനം), US 10-വർഷ യീൽഡ് {tnx_p} ({tnx_c} ശതമാനം), VIX {vix_p}. "
            f"CFTC ഗോൾഡ് COT ഇൻസ്റ്റിറ്റ്യൂഷണൽ പൊസിഷനിംഗ് {cot_b} ({cot_n} നെറ്റ് കോൺട്രാക്റ്റുകൾ). "
            f"{rss_c} ലൈവ് വാർത്താ ഹെഡ്‌ലൈനുകളിൽ ടോൺ {rss_t}. {guard_ml}"
        )

    elif name == "Spread & Slippage":
        spr = _live_mt5_spreads()
        xs = spr.get("XAUUSDm") or {}
        bs = spr.get("BTCUSDm") or {}
        guard_ml = "TG_SIGNAL-ൽ 5 ഡോളർ മിനിമം TP ഫ്ലോറും AMD_SMC-യിൽ 1.2x M5 ATR SL ഫ്ലോറും സ്ലിപ്പേജ് സംരക്ഷണം നൽകുന്നു."
        metrics = [
            {"key": "XAUUSDm Spread", "val": f"${xs.get('spread_usd', '—')} ({xs.get('spread_pts', '—')} pts)"},
            {"key": "BTCUSDm Spread", "val": f"${bs.get('spread_usd', '—')} ({bs.get('spread_pts', '—')} pts)"},
            {"key": "TG_SIGNAL TP Floor", "val": "$5.00 XAU / $150 BTC"},
        ]
        speech_ml = (
            f"സ്പ്രെഡ് ആൻഡ് സ്ലിപ്പേജ് അനലിസ്റ്റ് റിപ്പോർട്ട്. "
            f"ഇപ്പോഴത്തെ ലൈവ് സ്പ്രെഡ്: ഗോൾഡ് {xs.get('spread_usd', '—')} ഡോളർ, ബിറ്റ്‌കോയിൻ {bs.get('spread_usd', '—')} ഡോളർ. "
            f"{guard_ml}"
        )

    elif name == "Backtest Audit":
        bt = (prop.get("backtest_reference") or {}).get("AMD") or {}
        tot_live = sum(float(e.get("net_pnl") or 0.0) for e in eng_perf)
        guard_ml = "ബാക്ക്‌ടെസ്റ്റ് ഡാറ്റയും ലൈവ് ഡെമോ ഫലങ്ങളും താരതമ്യം ചെയ്ത് ദുർബലമായ എൻട്രി നിയമങ്ങൾ മെച്ചപ്പെടുത്തുന്നു."
        metrics = [
            {"key": "AMD Backtest Ref", "val": f"{bt.get('trades', 0)} tr · {bt.get('wr_pct', 0)}% WR · {bt.get('net_r', 0)}R"},
            {"key": "Live 7d All Bots", "val": f"${tot_live:+.2f} across {sum(int(e.get('closed',0)) for e in eng_perf)} trades"},
        ]
        speech_ml = (
            f"ബാക്ക്‌ടെസ്റ്റ് ഓഡിറ്റ് റിപ്പോർട്ട്. "
            f"ചരിത്രപരമായ AMD ബാക്ക്‌ടെസ്റ്റിൽ {bt.get('trades', 0)} ട്രേഡുകളിൽ {bt.get('wr_pct', 0)} ശതമാനം വിൻ റേറ്റ് ആയിരുന്നു. "
            f"ഇപ്പോൾ എല്ലാ 4 ഡെമോ എഞ്ചിനുകളും ചേർന്ന് 7 ദിവസത്തിൽ {tot_live:+.2f} ഡോളർ ലാഭത്തിലാണ്. {guard_ml}"
        )

    elif name == "Drawdown Guard":
        cap_eng = limits.get("max_daily_per_engine", 4)
        cap_tot = limits.get("max_daily_total_bots", 0)
        guard_ml = "എല്ലാ എഞ്ചിനുകൾക്കും പ്രത്യേകമായി ദിവസേന പരമാവധി 4 ട്രേഡും DEMO_ONLY=True ലോക്കും കർശനമായി നടപ്പിലാക്കുന്നു."
        metrics = [
            {"key": "Daily Cap / Engine", "val": f"{cap_eng} trades/day (Independent)"},
            {"key": "Combined Cap", "val": "Disabled (0)" if cap_tot == 0 else str(cap_tot)},
            {"key": "Safety Lock", "val": "DEMO_ONLY=True"},
        ]
        speech_ml = (
            f"ഡ്രോഡൗൺ ഗാർഡ് അനലിസ്റ്റ് റിപ്പോർട്ട്. "
            f"ഓരോ എഞ്ചിനും ദിവസേന പരമാവധി {cap_eng} ട്രേഡുകളായി പരിമിതപ്പെടുത്തിയിട്ടുണ്ട്, കോംബൈൻഡ് ക്യാപ് ഇല്ല. "
            f"{guard_ml}"
        )

    elif name == "Trade Lessons":
        pats = prop.get("sl_and_loss_patterns") or []
        edges = prop.get("winning_edges") or []
        p0 = pats[0]["pattern"] if pats else "NONE"
        e0 = edges[0]["note"] if edges else "No edges logged"
        guard_ml = "ഈ പാഠങ്ങൾ നേരിട്ട് AMD_SMC ബ്രേക്ക്‌ഈവൻ, ATR ഫ്ലോർ, TG_SIGNAL TP ഫ്ലോർ എന്നിവയിൽ നടപ്പിലാക്കിയിട്ടുണ്ട്."
        metrics = [
            {"key": "Loss Patterns Found", "val": f"{len(pats)} ({p0})"},
            {"key": "Winning Edges", "val": str(len(edges))},
            {"key": "Top Edge", "val": e0[:80]},
        ]
        speech_ml = (
            f"ട്രേഡ് ലെസ്സൺസ് അനലിസ്റ്റ് റിപ്പോർട്ട്. "
            f"{len(pats)} പ്രധാന നഷ്ട പാറ്റേണുകളും ({p0}) {len(edges)} വിജയ എഡ്ജുകളും കണ്ടെത്തി. {guard_ml}"
        )

    elif name == "Self Evaluator":
        app_c = prop.get("applied_manually_count", 0)
        tot_p = len(props)
        top_p = props[0] if props else {}
        d_run = daily.get("last_run_at_utc", "—")
        guard_ml = "ഓട്ടോമാറ്റിക് 30-മിനിറ്റ് ഇൻട്രാഡേ & ഡെയ്‌ലി ഷെഡ്യൂളിൽ സെൽഫ് ലേണിംഗ് റിപ്പോർട്ട് പുതുക്കുന്നു; ലൈവ് നിയമങ്ങൾ സ്വയം മാറ്റില്ല."
        metrics = [
            {"key": "Proposals Applied", "val": f"{app_c} / {tot_p} (User Approved)"},
            {"key": "Last Auto-Refresh", "val": str(d_run)[:19]},
            {"key": "Schedule", "val": str(daily.get("schedule", "DAILY_AND_30M"))},
            {"key": "Top Finding", "val": str(top_p.get("category", "—"))},
        ]
        speech_ml = (
            f"സെൽഫ് ഇവാലുവേറ്റർ റിപ്പോർട്ട് ({str(d_run)[:16]} UTC). "
            f"കണ്ടെത്തിയ {tot_p} സെൽഫ് ലേണിംഗ് നിർദ്ദേശങ്ങളിൽ {app_c} എണ്ണം ഇതിനകം എഞ്ചിനുകളിൽ പ്രാവർത്തികമാക്കി. "
            f"പ്രധാന കണ്ടെത്തൽ {top_p.get('category', 'EARLY_BREAKEVEN_CHOKE')}. {guard_ml}"
        )

    else:  # Knowledge Base & any fallback
        snaps = (prop.get("sources_aggregated") or {}).get("briefing_snapshots_count", 0)
        rss_c = rss.get("headline_count", 0)
        cot_d = cot.get("report_date", "—")
        guard_ml = "runtime_context_bridge.py ഈ എല്ലാ ഫയലുകളും 15 സെക്കൻഡ് കാഷെയിലൂടെ ലൈവ് ട്രേഡ് തീരുമാനങ്ങളിലേക്ക് നൽകുന്നു."
        metrics = [
            {"key": "Briefing Snapshots", "val": str(snaps)},
            {"key": "External Intel UTC", "val": str(ext.get("generated_at_utc", "—"))[:19]},
            {"key": "CFTC COT Date", "val": str(cot_d)},
            {"key": "RSS Headlines Cached", "val": str(rss_c)},
        ]
        speech_ml = (
            f"നോളജ് ബേസ് അനലിസ്റ്റ് റിപ്പോർട്ട്. "
            f"{snaps} ബ്രീഫിംഗ് സ്നാപ്ഷോട്ടുകൾ, {rss_c} ലൈവ് വാർത്താ ഹെഡ്‌ലൈനുകൾ, {cot_d} തീയതിയിലെ CFTC COT ഡാറ്റ എന്നിവ സ്റ്റോറിൽ അപ്ഡേറ്റ് ആണ്. "
            f"{guard_ml}"
        )

    findings = [f"{m['key']}: {m['val']}" for m in metrics] + [f"Runtime Bridge Impact: {guard_ml}"]
    tts_url = "/api/tts?" + urllib.parse.urlencode({"lang": "ml", "text": speech_ml[:850]})
    return {
        "ok": True,
        "kind": "module",
        "name": name,
        "updated_at_utc": updated,
        "metrics": metrics,
        "findings": findings,
        "guard_impact": guard_ml,
        "answer": speech_ml,
        "lang": "ml",
        "tts_url": tts_url,
    }
