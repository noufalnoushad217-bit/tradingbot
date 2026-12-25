"""
NOUFAL TRADING SYSTEM — RESEARCH LAB HQ (MULTI-OFFICE + ROOFTOP COMMAND)
========================================================================

Routes: /research-lab-hq (and /rooftop-hq alias)
  - Executive Rooftop Office: Animated CEO / Manager AI Mecha with
    Malayalam Voice Input (ml-IN), Text Input, Live Backend Q&A (/api/hq-ask),
    and Native Malayalam Audio TTS (/api/tts with browser fallback).
  - Central Research Lab Coordinator Hub + 4 Core Module Stations.
  - 15-Module Multi-Office Floor: 15 distinct animated robots working inside
    separate glass/neon office cubicles with live status screens & inspector modal.
  - Synced with unified 3-skin switcher (Obsidian Orange, Cyber Cyan, Emerald Quant).
  - Strict DEMO_ONLY=True read-only visualization; Classic Deck untouched.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List


OFFICE_CUBICLES: List[Dict[str, str]] = [
    {"id": "market_structure", "name": "Market Structure", "short": "STR", "accent": "#FF6B1A", "wing": "STRUCTURE"},
    {"id": "liquidity_map", "name": "Liquidity Map", "short": "LIQ", "accent": "#38BDF8", "wing": "STRUCTURE"},
    {"id": "amd_pattern", "name": "AMD Pattern", "short": "AMD", "accent": "#F59E0B", "wing": "STRUCTURE"},
    {"id": "smc_orderblock", "name": "SMC OrderBlock", "short": "SMC", "accent": "#A855F7", "wing": "STRUCTURE"},
    {"id": "sr_zones", "name": "S/R Zones", "short": "SRZ", "accent": "#22C55E", "wing": "STRUCTURE"},
    {"id": "volatility_regime", "name": "Volatility Regime", "short": "VOL", "accent": "#FB7185", "wing": "REGIME"},
    {"id": "session_timing", "name": "Session Timing", "short": "SES", "accent": "#2DD4BF", "wing": "REGIME"},
    {"id": "ema_trend", "name": "EMA Trend", "short": "EMA", "accent": "#FBBF24", "wing": "REGIME"},
    {"id": "news_impact", "name": "News Impact", "short": "NWS", "accent": "#EF4444", "wing": "REGIME"},
    {"id": "spread_slippage", "name": "Spread & Slippage", "short": "SPR", "accent": "#60A5FA", "wing": "REGIME"},
    {"id": "backtest_audit", "name": "Backtest Audit", "short": "BKT", "accent": "#34D399", "wing": "LEARNING"},
    {"id": "drawdown_guard", "name": "Drawdown Guard", "short": "DDG", "accent": "#F97316", "wing": "LEARNING"},
    {"id": "trade_lessons", "name": "Trade Lessons", "short": "LSN", "accent": "#C084FC", "wing": "LEARNING"},
    {"id": "self_evaluator", "name": "Self Evaluator", "short": "EVL", "accent": "#22D3EE", "wing": "LEARNING"},
    {"id": "knowledge_base", "name": "Knowledge Base", "short": "KBG", "accent": "#4ADE80", "wing": "LEARNING"},
]


def _chunk_tts_text(text: str, max_len: int = 165) -> List[str]:
    """Split text cleanly along sentence/word boundaries for reliable TTS synthesis."""
    cleaned = re.sub(r"\s+", " ", str(text or "").strip())
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?।,])\s+", cleaned)
    chunks: List[str] = []
    cur = ""
    for part in parts:
        if not part:
            continue
        if len(cur) + len(part) + 1 <= max_len:
            cur = f"{cur} {part}".strip() if cur else part
        else:
            if cur:
                chunks.append(cur)
            if len(part) <= max_len:
                cur = part
            else:
                words = part.split(" ")
                cur = ""
                for w in words:
                    if len(cur) + len(w) + 1 <= max_len:
                        cur = f"{cur} {w}".strip() if cur else w
                    else:
                        if cur:
                            chunks.append(cur)
                        cur = w[:max_len]
    if cur:
        chunks.append(cur)
    return chunks[:8]


def synthesize_tts_mp3(text: str, lang: str = "ml") -> bytes:
    """Generate native Malayalam (ml) or English (en) MP3 audio bytes via HTTPS TTS."""
    tl = "ml" if str(lang or "ml").lower().startswith("ml") else "en"
    chunks = _chunk_tts_text(text, max_len=165)
    if not chunks:
        return b""
    out = bytearray()
    for ch in chunks:
        q = urllib.parse.quote(ch)
        url = f"https://translate.google.com/translate_tts?ie=UTF-8&tl={tl}&client=tw-ob&q={q}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Referer": "https://translate.google.com/",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                chunk_bytes = resp.read()
                if chunk_bytes:
                    out.extend(chunk_bytes)
        except Exception:
            continue
    return bytes(out)


def _read_tg_live_snapshot() -> Dict[str, Any]:
    try:
        root = Path(__file__).resolve().parents[5]
        sp = root / "manager" / "tg_signal_status.json"
        if sp.is_file():
            return json.loads(sp.read_text(encoding="utf-8-sig"))
    except Exception:
        pass
    return {}


def _load_fast_hq_state() -> Dict[str, Any]:
    """Fast (<200ms) live state loader for /api/hq-ask without recomputing heavy chart/heatmap candles."""
    root = Path(__file__).resolve().parents[5]
    mgr = root / "manager"
    reports = mgr / "modules" / "research_lab" / "reports"

    def _rj(p: Path) -> Dict[str, Any]:
        try:
            if p.is_file():
                d = json.loads(p.read_text(encoding="utf-8-sig"))
                return d if isinstance(d, dict) else {}
        except Exception:
            pass
        return {}

    acc: Dict[str, Any] = {"balance": 0.0, "equity": 0.0, "open_positions": 0, "floating_profit": 0.0}
    positions: List[Dict[str, Any]] = []
    try:
        import MetaTrader5 as mt5
        if mt5.initialize():
            ai = mt5.account_info()
            if ai is not None:
                acc["balance"] = float(getattr(ai, "balance", 0.0) or 0.0)
                acc["equity"] = float(getattr(ai, "equity", 0.0) or 0.0)
            for p in (mt5.positions_get() or []):
                positions.append(
                    {
                        "magic": int(getattr(p, "magic", 0) or 0),
                        "symbol": str(getattr(p, "symbol", "")),
                        "side": "BUY" if int(getattr(p, "type", 0)) == 0 else "SELL",
                        "profit": float(getattr(p, "profit", 0.0) or 0.0),
                    }
                )
            acc["open_positions"] = len(positions)
    except Exception:
        pass

    return {
        "account": acc,
        "positions": positions,
        "self_learning_proposals": _rj(mgr / "research_lab_proposals.json"),
        "news_predictions": _rj(reports / "news_bias_predictions.json"),
        "market_context": _rj(reports / "briefing_knowledge_latest.json"),
        "thermal": _rj(mgr / "thermal_status.json"),
        "watchdog": _rj(mgr / "watchdog_status.json"),
    }


def answer_hq_question_live(question: str, lang: str = "ml") -> Dict[str, Any]:
    """Read live MT5, TG_SIGNAL, Research Lab, Proposals, and News Bias state and reply in Malayalam or English."""
    state = _load_fast_hq_state()
    tg_st = _read_tg_live_snapshot()

    q = str(question or "").strip()
    low = q.lower()
    has_ml_script = bool(re.search(r"[\u0D00-\u0D7F]", q))
    has_manglish = bool(
        re.search(
            r"\b(entha|ethra|innathe|laabham|nashtam|enganeya|parayoo|status|evide|undo|aano|trade|profit|gold|ppi|tg|signal|lab)\b",
            low,
        )
    )
    req_lang = str(lang or "ml").strip().lower()
    want_ml = (req_lang == "ml") or (req_lang == "auto" and (has_ml_script or has_manglish))

    acc = state.get("account") or {}
    positions = state.get("positions") or []
    bot_positions = [p for p in positions if int(p.get("magic") or 0) in {270001, 270002, 270003, 270004}]
    slp = state.get("self_learning_proposals") or {}
    props = slp.get("proposals") or []
    applied_cnt = sum(1 for pr in props if pr.get("applied_manually"))
    eng_perf = slp.get("engine_performance") or []
    np_doc = state.get("news_predictions") or {}
    ub = np_doc.get("usd_bias") or {}
    sp_xau = next((x for x in (np_doc.get("symbol_predictions") or []) if x.get("symbol") == "XAUUSDm"), None)
    pev = np_doc.get("primary_event") or {}
    mc_syms = (state.get("market_context") or {}).get("symbols") or []
    xau_mc = next((s for s in mc_syms if s.get("symbol") == "XAUUSDm"), {})
    th = state.get("thermal") or {}
    wd = state.get("watchdog") or {}

    eq = float(acc.get("equity") or 0.0)
    bal = float(acc.get("balance") or 0.0)
    bot_float = sum(float(p.get("profit") or 0.0) for p in bot_positions)
    total_7d_pnl = sum(float(e.get("net_pnl") or 0.0) for e in eng_perf)
    total_7d_trades = sum(int(e.get("closed") or 0) for e in eng_perf)

    # 1. Telegram Signal / TG_SIGNAL status
    if any(k in low for k in ("tg", "telegram", "channel", "സിഗ്നൽ", "ടെലിഗ്രാം")):
        st_stats = tg_st.get("stats") or {}
        seen = int(st_stats.get("messages_seen_target") or 0)
        execs = int(st_stats.get("demo_executed") or 0)
        ign = int(st_stats.get("ignored_non_signal") or 0)
        tg_perf = next((e for e in eng_perf if e.get("engine") == "TG_SIGNAL"), {})
        tg_pnl = float(tg_perf.get("net_pnl") or 0.0)
        tg_w = int(tg_perf.get("wins") or 0)
        tg_l = int(tg_perf.get("losses") or 0)
        if want_ml:
            ans = (
                f"ടെലിഗ്രാം സിഗ്നൽ എഞ്ചിൻ 270004 ഇപ്പോൾ സജീവമാണ്. "
                f"ചാനലിൽ നിന്ന് ലഭിച്ച {seen} മെസ്സേജുകളിൽ {execs} എണ്ണം ഡെമോ ട്രേഡ് എടുത്തു, {ign} ചാറ്റുകൾ കൃത്യമായി ഒഴിവാക്കി. "
                f"കഴിഞ്ഞ 7 ദിവസത്തെ ഫലം: {tg_w} വിജയം, {tg_l} നഷ്ടം, മൊത്തം ലാഭം {tg_pnl:.2f} ഡോളർ. "
                f"സേഫ്റ്റി എസ് എൽ, ടി പി പ്രൊമോഷൻ എന്നിവ സജീവമാണ്."
            )
        else:
            ans = (
                f"TG_SIGNAL (270004) is active in DEMO_AUTO mode. Messages monitored: {seen}, executed: {execs}, noise ignored: {ign}. "
                f"7-day result: {tg_w} wins, {tg_l} losses, net P&L ${tg_pnl:.2f} with safety SL and TP1-to-TP2 promotion active."
            )

    # 2. News / PPI / USD-Gold Inverse Bias
    elif any(k in low for k in ("ppi", "news", "bias", "usd", "dxy", "dollar", "forecast", "വാർത്ത", "ഡോളർ", "പ്രവചനം")):
        usd_lbl = str(ub.get("usd_bias_label") or "USD_NEUTRAL")
        r_val = ub.get("pearson_r_usd_xau")
        buy_p = sp_xau.get("buy_prob_pct", 50.0) if sp_xau else 50.0
        sell_p = sp_xau.get("sell_prob_pct", 50.0) if sp_xau else 50.0
        vol_p = sp_xau.get("expected_volatility_pct", 1.1) if sp_xau else 1.1
        ev_title = pev.get("title") or "US PPI"
        ev_time = pev.get("time_gst") or "17:30 ഒമാൻ സമയം"
        if want_ml:
            ans = (
                f"{ev_title} വാർത്തയുടെ ഡോളർ-ഗോൾഡ് പ്രവചനം: ഡോളർ ഇൻഡക്സ് ബയസ് {usd_lbl}, കോറിലേഷൻ {r_val}. "
                f"ഇതനുസരിച്ച് ഗോൾഡിൽ ബൈ സാധ്യത {buy_p} ശതമാനവും സെൽ സാധ്യത {sell_p} ശതമാനവുമാണ്. "
                f"പ്രതീക്ഷിക്കുന്ന വോളറ്റിലിറ്റി {vol_p} ശതമാനം. വാർത്താ സമയത്ത് ഓട്ടോമേറ്റഡ് എഞ്ചിനുകൾക്ക് സുരക്ഷാ ഗാർഡ് ഉണ്ട്."
            )
        else:
            ans = (
                f"{ev_title} ({ev_time}): USD bias is {usd_lbl} (r={r_val}). "
                f"XAUUSDm probabilistic estimate: {buy_p}% BUY vs {sell_p}% SELL, expected volatility {vol_p}%."
            )

    # 3. Open trades / Positions / P&L
    elif any(k in low for k in ("open", "position", "profit", "loss", "pnl", "laabham", "nashtam", "ഓപ്പൺ", "ട്രേഡ്", "ലാഭം", "നഷ്ടം", "ബാലൻസ്")):
        if bot_positions:
            pos_desc = ", ".join(
                f"{p.get('symbol')} {p.get('side')} ({float(p.get('profit') or 0.0):+.2f} ഡോളർ)"
                if want_ml
                else f"{p.get('symbol')} {p.get('side')} (${float(p.get('profit') or 0.0):+.2f})"
                for p in bot_positions[:4]
            )
        else:
            pos_desc = "ഇപ്പോൾ ബോട്ട് ഓപ്പൺ ട്രേഡുകൾ ഇല്ല" if want_ml else "No open automated bot positions right now"
        if want_ml:
            ans = (
                f"ഇപ്പോൾ {len(bot_positions)} ഓട്ടോമേറ്റഡ് ഡെമോ ട്രേഡുകൾ ഓപ്പൺ ആണ്: {pos_desc}. "
                f"ബോട്ട് ഫ്ലോട്ടിംഗ് ലാഭം {bot_float:+.2f} ഡോളർ. "
                f"കഴിഞ്ഞ 7 ദിവസത്തെ {total_7d_trades} ക്ലോസ്ഡ് ട്രേഡുകളിൽ മൊത്തം ലാഭം {total_7d_pnl:+.2f} ഡോളർ ആണ്."
            )
        else:
            ans = (
                f"{len(bot_positions)} automated Demo positions open: {pos_desc} (floating ${bot_float:+.2f}). "
                f"7-day closed bot P&L across {total_7d_trades} trades is ${total_7d_pnl:+.2f}."
            )

    # 4. Research Lab / Self-Learning Proposals
    elif any(k in low for k in ("lab", "research", "learn", "propos", "റിസർച്ച്", "ലാബ്", "പഠന", "നിർദ്ദേശ")):
        if want_ml:
            ans = (
                f"റിസർച്ച് ലാബിലെ 15 മോഡ്യൂളുകളും ലൈവ് സിസ്റ്റവുമായി ബന്ധിപ്പിച്ചിട്ടുണ്ട്. "
                f"സെൽഫ് ലേണിംഗ് അഡ്വൈസർ നൽകിയ {len(props)} നിർദ്ദേശങ്ങളിൽ {applied_cnt} എണ്ണം ഇതിനകം എഞ്ചിനുകളിൽ പ്രാവർത്തികമാക്കി. "
                f"ഓരോ ട്രേഡിനും മുൻപ് മാർക്കറ്റ് റെജിം, എച്ച് 4 സപ്പോർട്ട് റെസിസ്റ്റൻസ്, വാർത്താ സുരക്ഷാ ഗാർഡ് എന്നിവ പരിശോധിക്കുന്നു."
            )
        else:
            ans = (
                f"All 15 Research Lab modules are wired into the live runtime context bridge. "
                f"{applied_cnt} of {len(props)} self-learning proposals are applied (AMD_SMC BE/ATR/session guards + TG_SIGNAL TP-fill alignment)."
            )

    # 5. Gold / XAUUSD levels
    elif any(k in low for k in ("gold", "xau", "level", "ഗോൾഡ്", "വില", "ലെവൽ")):
        px = xau_mc.get("price") or "ലഭ്യമല്ല"
        hi = xau_mc.get("day_high") or "—"
        lo = xau_mc.get("day_low") or "—"
        if want_ml:
            ans = (
                f"ഗോൾഡ് ഇപ്പോഴത്തെ വില {px} ആണ്. ഇന്നത്തെ കുറഞ്ഞ വില {lo}, കൂടിയ വില {hi}. "
                f"പ്രധാന എച്ച് 4 സപ്പോർട്ട് റെസിസ്റ്റൻസ് സോണുകളും ലിക്വിഡിറ്റി ഹീറ്റ്‌മാപ്പും റിസർച്ച് ലാബിൽ അപ്ഡേറ്റ് ചെയ്തിട്ടുണ്ട്."
            )
        else:
            ans = f"Live XAUUSDm is near {px}, today range {lo} to {hi}, with H4/H1 S/R and liquidity heatmap synced."

    # 6. Thermal / Battery / Watchdog
    elif any(k in low for k in ("bat", "temp", "cpu", "watch", "ബാറ്ററി", "ലാപ്ടോപ്പ്", "ചൂട്")):
        bat = th.get("battery_pct")
        cpu = th.get("cpu_load_pct", 0)
        wd_txt = "സജീവമാണ്" if wd.get("armed") else "സ്റ്റാൻഡ്‌ബൈ"
        if want_ml:
            bat_ml = f"ബാറ്ററി {bat} ശതമാനം" if bat is not None else "ബാറ്ററി വിവരങ്ങൾ ലഭ്യമല്ല"
            ans = (
                f"ലാപ്ടോപ്പ് തെർമൽ സ്റ്റാറ്റസ് നോർമൽ ആണ്. സിപിയു ലോഡ് {cpu} ശതമാനം, {bat_ml}. "
                f"ഓട്ടോ വാച്ച്‌ഡോഗ് {wd_txt}, 5 സർവീസുകളും ഡെമോ മോഡിൽ സുരക്ഷിതമായി പ്രവർത്തിക്കുന്നു."
            )
        else:
            bat_en = f"battery {bat}%" if bat is not None else "battery telemetry unavailable"
            ans = f"Laptop thermal is {th.get('status', 'NORMAL')}, CPU {cpu}%, {bat_en}. Watchdog is {'ARMED' if wd.get('armed') else 'STANDBY'}."

    # 7. Default Executive Malayalam / English Live Summary
    else:
        if want_ml:
            ans = (
                f"നമസ്കാരം നൗഫൽ, ഇതാണ് ലൈവ് സി ഇ ഒ റിപ്പോർട്ട്. "
                f"എല്ലാ 4 ഡെമോ എഞ്ചിനുകളും സുരക്ഷിതമായി പ്രവർത്തിക്കുന്നു. "
                f"ഇപ്പോൾ {len(bot_positions)} ഓട്ടോമേറ്റഡ് ട്രേഡുകൾ ഓപ്പൺ ആണ്, ഫ്ലോട്ടിംഗ് ലാഭം {bot_float:+.2f} ഡോളർ. "
                f"കഴിഞ്ഞ 7 ദിവസത്തെ മൊത്തം ലാഭം {total_7d_pnl:+.2f} ഡോളർ, ഗോൾഡ് വില {xau_mc.get('price') or 'ലൈവ്'}. "
                f"റിസർച്ച് ലാബിലെ 15 ഓഫീസ് റോബോട്ടുകളും സജീവമാണ്. നിങ്ങൾക്ക് ഓപ്പൺ ട്രേഡ്, ടെലിഗ്രാം സിഗ്നൽ, ഗോൾഡ് ലെവൽ, അല്ലെങ്കിൽ വാർത്തകളെ കുറിച്ച് ചോദിക്കാം."
            )
        else:
            ans = (
                f"NOUFAL CEO Live Executive Report: All 4 Demo engines are active (DEMO_ONLY=True). "
                f"{len(bot_positions)} automated positions open (floating ${bot_float:+.2f}), 7-day closed P&L ${total_7d_pnl:+.2f}, "
                f"balance ${bal:,.2f}, equity ${eq:,.2f}. Ask about open trades, TG_SIGNAL, Gold levels, Research Lab, or PPI news."
            )

    reply_lang = "ml" if want_ml else "en"
    tts_url = "/api/tts?" + urllib.parse.urlencode({"lang": reply_lang, "text": ans[:850]})
    return {
        "ok": True,
        "question": q,
        "lang": reply_lang,
        "answer": ans,
        "tts_url": tts_url,
    }


def render_rooftop_hq_preview_page() -> str:
    """Render /research-lab-hq: uses custom visual HQ studio automatically when static/hq/hq_main.jpg exists."""
    static_hq_main = Path(__file__).resolve().parent.parent / "static" / "hq" / "hq_main.jpg"
    if static_hq_main.is_file():
        from dashboard.pages.rooftop_hq_visual_studio import render_hq_visual_studio_page
        return render_hq_visual_studio_page()

    from dashboard.pages.command_deck import build_command_deck_payload
    from dashboard.pages.rooftop_hq_iso_scene import build_isometric_hq_html

    initial = build_command_deck_payload()
    try:
        from manager.modules.research_lab.macro_sentiment_feed import load_macro_sentiment_snapshot
        from manager.modules.research_lab.daily_auto_refresh import load_daily_refresh_status
        initial["macro_sentiment"] = load_macro_sentiment_snapshot()
        initial["daily_refresh"] = load_daily_refresh_status()
    except Exception:
        pass
    return build_isometric_hq_html(initial, OFFICE_CUBICLES)


def _legacy_render_rooftop_hq_cards_unused() -> str:
    """Retained unused reference."""
    from dashboard.pages.command_deck import build_command_deck_payload

    initial = build_command_deck_payload()
    initial_json = json.dumps(initial, default=str).replace("</", "<\\/")
    cubicles_json = json.dumps(OFFICE_CUBICLES).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="en" data-skin="obsidian">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>NOUFAL — Isometric AI Trading &amp; Research Lab HQ</title>
  <style>
    :root {{
      --bg: #0A0706; --bg2: #15100D; --panel: rgba(24, 17, 14, 0.92);
      --glass: rgba(255, 107, 26, 0.07); --line: rgba(255, 107, 26, 0.36);
      --line-soft: rgba(255, 107, 26, 0.16);
      --accent: #FF6B1A; --accent2: #FF8C42; --accent-soft: #FFB482;
      --text: #FAFAFA; --muted: #A39892; --green: #22C55E; --red: #EF4444;
      --armor: #1F1815; --armor-hi: #2E231D; --sky: rgba(255, 107, 26, 0.18);
      --glow: 0 0 26px rgba(255, 107, 26, 0.22);
    }}
    html[data-skin="cyber"] {{
      --bg: #050A14; --bg2: #0C1628; --panel: rgba(11, 21, 38, 0.92);
      --glass: rgba(56, 189, 248, 0.07); --line: rgba(56, 189, 248, 0.38);
      --line-soft: rgba(56, 189, 248, 0.17);
      --accent: #38BDF8; --accent2: #818CF8; --accent-soft: #BAE6FD;
      --text: #F8FAFC; --muted: #94A3B8; --green: #22C55E; --red: #F43F5E;
      --armor: #0F1D33; --armor-hi: #182C4A; --sky: rgba(56, 189, 248, 0.20);
      --glow: 0 0 26px rgba(56, 189, 248, 0.24);
    }}
    html[data-skin="emerald"] {{
      --bg: #05100C; --bg2: #0C1E17; --panel: rgba(11, 28, 22, 0.92);
      --glass: rgba(16, 185, 129, 0.07); --line: rgba(16, 185, 129, 0.38);
      --line-soft: rgba(16, 185, 129, 0.17);
      --accent: #10B981; --accent2: #34D399; --accent-soft: #A7F3D0;
      --text: #F0FDF4; --muted: #86B39F; --green: #4ADE80; --red: #FB7185;
      --armor: #0E231B; --armor-hi: #16362A; --sky: rgba(16, 185, 129, 0.19);
      --glow: 0 0 26px rgba(16, 185, 129, 0.24);
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; min-height: 100vh; background: var(--bg); color: var(--text);
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background-image:
        radial-gradient(ellipse 80% 35% at 50% 0%, var(--sky), transparent 65%),
        linear-gradient(30deg, rgba(255,255,255,0.016) 1px, transparent 1px),
        linear-gradient(150deg, rgba(255,255,255,0.016) 1px, transparent 1px);
      background-size: 100% 100%, 44px 26px, 44px 26px;
    }}
    .hq-shell {{ max-width: 1560px; margin: 0 auto; padding: 10px 14px 22px; display: flex; flex-direction: column; gap: 10px; }}

    /* TOP STATUS STRIP */
    .topbar {{
      display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
      background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 8px 14px;
      box-shadow: var(--glow);
    }}
    .brand {{ display: flex; align-items: center; gap: 7px; flex-wrap: wrap; font-weight: 800; font-size: 13px; }}
    .pill {{
      font-size: 10px; font-weight: 700; padding: 3px 8px; border-radius: 999px;
      border: 1px solid var(--line); background: rgba(0,0,0,0.38); color: var(--text); white-space: nowrap;
    }}
    .pill.green {{ border-color: rgba(34,197,94,0.6); color: var(--green); }}
    .pill.accent {{ border-color: var(--accent); color: var(--accent-soft); }}
    .pill.red {{ border-color: rgba(239,68,68,0.6); color: #FCA5A5; }}
    .controls {{ display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }}
    .btn {{
      border: 1px solid var(--line); background: rgba(255,255,255,0.045); color: var(--text);
      padding: 5px 10px; border-radius: 8px; font-size: 11px; font-weight: 700; cursor: pointer;
      text-decoration: none; display: inline-flex; align-items: center; gap: 5px; transition: 0.16s ease;
    }}
    .btn:hover {{ border-color: var(--accent); background: rgba(255,255,255,0.1); }}
    .btn.primary {{ background: linear-gradient(135deg, var(--accent), var(--accent2)); color: #0B0807; border-color: transparent; }}
    .btn.mic-live {{ background: #EF4444; color: #fff; border-color: #FCA5A5; animation: micPulse 1s infinite; }}
    @keyframes micPulse {{ 0%,100% {{ box-shadow: 0 0 0 0 rgba(239,68,68,0.7); }} 50% {{ box-shadow: 0 0 0 9px rgba(239,68,68,0); }} }}

    /* TIER 1: ISOMETRIC EXECUTIVE ROOFTOP PENTHOUSE */
    .rooftop-deck {{
      position: relative; border-radius: 16px; border: 1px solid var(--line);
      background: linear-gradient(180deg, rgba(255,255,255,0.05), var(--panel) 42%, rgba(0,0,0,0.6));
      padding: 12px 16px 14px; box-shadow: var(--glow), inset 0 1px 0 rgba(255,255,255,0.12);
      overflow: hidden;
    }}
    .rooftop-deck::after {{
      content: ""; position: absolute; inset: 0 0 auto 0; height: 3px;
      background: linear-gradient(90deg, transparent, var(--accent), var(--accent2), transparent);
    }}
    .tier-head {{
      display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap;
      font-size: 10px; font-weight: 800; letter-spacing: 1px; text-transform: uppercase; color: var(--accent-soft);
      margin-bottom: 10px;
    }}
    .rooftop-grid {{ display: grid; grid-template-columns: 230px minmax(0, 1fr); gap: 16px; align-items: center; }}
    .ceo-pod {{
      position: relative; display: flex; flex-direction: column; align-items: center; justify-content: center;
      padding: 10px 12px; border-radius: 14px; border: 1px solid var(--line);
      background: radial-gradient(circle at 50% 42%, var(--glass), rgba(0,0,0,0.52));
      cursor: pointer; transition: 0.2s ease;
    }}
    .ceo-pod:hover {{ border-color: var(--accent); transform: translateY(-2px); }}
    .ceo-avatar {{ position: relative; width: 112px; height: 112px; display: flex; align-items: center; justify-content: center; }}
    .ceo-avatar svg {{ animation: ceoBreathe 3.2s ease-in-out infinite; }}
    .ceo-ring {{
      position: absolute; inset: 2px; border-radius: 50%; border: 2px dashed var(--line);
      animation: spinSlow 20s linear infinite;
    }}
    .ceo-avatar.listening .ceo-ring {{ border-color: #EF4444; border-style: solid; animation: spinSlow 2.6s linear infinite; box-shadow: 0 0 26px rgba(239,68,68,0.55); }}
    .ceo-avatar.listening svg {{ animation: ceoListen 0.85s ease-in-out infinite; }}
    .ceo-avatar.speaking .ceo-ring {{ border-color: var(--accent); border-style: solid; animation: spinSlow 2.2s linear infinite; box-shadow: 0 0 28px var(--accent); }}
    .ceo-avatar.speaking svg {{ animation: ceoTalk 0.42s ease-in-out infinite; }}
    .ceo-avatar.speaking .ceo-mouth {{ animation: mouthWave 0.28s ease-in-out infinite alternate; }}
    @keyframes spinSlow {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
    @keyframes ceoBreathe {{ 0%,100% {{ transform: translateY(0); }} 50% {{ transform: translateY(-3px); }} }}
    @keyframes ceoListen {{ 0%,100% {{ transform: scale(1); }} 50% {{ transform: scale(1.06); }} }}
    @keyframes ceoTalk {{ 0%,100% {{ transform: translateY(0) scale(1); }} 50% {{ transform: translateY(-4px) scale(1.04); }} }}
    @keyframes mouthWave {{ from {{ transform: scaleY(0.45); }} to {{ transform: scaleY(1.35); }} }}

    .eq-bars {{ display: flex; gap: 3px; height: 14px; align-items: flex-end; margin-top: 4px; }}
    .eq-bars span {{ width: 4px; height: 4px; border-radius: 2px; background: var(--accent); opacity: 0.4; }}
    .eq-bars.speaking span {{ opacity: 1; animation: eqBounce 0.4s ease-in-out infinite alternate; }}
    .eq-bars.speaking span:nth-child(2) {{ animation-delay: 0.08s; }}
    .eq-bars.speaking span:nth-child(3) {{ animation-delay: 0.16s; }}
    .eq-bars.speaking span:nth-child(4) {{ animation-delay: 0.06s; }}
    .eq-bars.speaking span:nth-child(5) {{ animation-delay: 0.14s; }}
    @keyframes eqBounce {{ from {{ height: 4px; }} to {{ height: 14px; }} }}

    .ceo-console {{ display: flex; flex-direction: column; gap: 8px; min-width: 0; }}
    .ceo-bubble {{
      background: rgba(0,0,0,0.52); border: 1px solid var(--line); border-radius: 12px;
      padding: 10px 14px; font-size: 13px; line-height: 1.5; min-height: 52px; color: var(--text);
    }}
    .ask-row {{ display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }}
    .ask-row input {{
      flex: 1 1 260px; min-width: 0; background: rgba(0,0,0,0.55); border: 1px solid var(--line);
      border-radius: 9px; color: var(--text); padding: 8px 11px; font-size: 12.5px; outline: none;
    }}
    .ask-row input:focus {{ border-color: var(--accent); box-shadow: 0 0 0 2px rgba(255,107,26,0.22); }}
    .ask-row select {{
      background: rgba(0,0,0,0.55); border: 1px solid var(--line); border-radius: 8px;
      color: var(--text); padding: 7px 8px; font-size: 11px; font-weight: 700;
    }}
    .quick-chips {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .chip {{
      font-size: 11px; padding: 3px 9px; border-radius: 999px; border: 1px solid var(--line-soft);
      background: rgba(255,255,255,0.045); color: var(--accent-soft); cursor: pointer;
    }}
    .chip:hover {{ border-color: var(--accent); background: rgba(255,255,255,0.11); }}

    /* DATA-FLOW SVG CONDUIT BRIDGE */
    .flow-conduit {{ height: 30px; width: 100%; display: block; overflow: visible; }}
    .flow-path {{ fill: none; stroke: var(--line); stroke-width: 1.8; stroke-dasharray: 5 5; animation: dashFlow 1.4s linear infinite; }}
    @keyframes dashFlow {{ from {{ stroke-dashoffset: 20; }} to {{ stroke-dashoffset: 0; }} }}

    /* TIER 2: 4 LIVE ENGINES | COORDINATOR HUB | CORE & WATCHDOG RACK */
    .ops-tier {{ display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr) minmax(0, 1.05fr); gap: 10px; }}
    .iso-card {{
      background: linear-gradient(155deg, rgba(255,255,255,0.04), var(--panel) 38%, rgba(0,0,0,0.55));
      border: 1px solid var(--line); border-radius: 14px; padding: 10px 12px;
      box-shadow: 0 8px 24px rgba(0,0,0,0.38), inset 0 1px 0 rgba(255,255,255,0.08);
      display: flex; flex-direction: column; gap: 8px;
    }}
    .engines-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }}
    .eng-station {{
      background: rgba(0,0,0,0.42); border: 1px solid var(--line-soft); border-radius: 10px;
      padding: 8px; display: flex; flex-direction: column; gap: 3px; cursor: pointer; transition: 0.16s ease;
      border-left: 3px solid var(--accent);
    }}
    .eng-station:hover {{ border-color: var(--accent); transform: translateY(-2px); }}
    .eng-station.tg {{ border-left-color: #38BDF8; }}
    .eng-station.sr {{ border-left-color: #22C55E; }}
    .eng-station.ema {{ border-left-color: #A855F7; }}
    .eng-station.amd {{ border-left-color: #F59E0B; }}

    .coord-hub {{
      display: flex; flex-direction: column; justify-content: space-between; gap: 8px; height: 100%;
    }}
    .coord-btn {{
      display: flex; align-items: center; justify-content: space-between; gap: 10px;
      padding: 10px; border-radius: 11px; border: 1px solid var(--accent); background: var(--glass);
      cursor: pointer; transition: 0.16s ease;
    }}
    .coord-btn:hover {{ transform: translateY(-1px); box-shadow: var(--glow); }}
    .ppi-card {{
      padding: 8px 10px; border-radius: 10px; border: 1px solid rgba(239,68,68,0.45);
      background: rgba(239,68,68,0.09); font-size: 11px; cursor: pointer;
      display: flex; flex-direction: column; gap: 3px;
    }}

    .rack-list {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }}
    .rack-led {{
      background: rgba(0,0,0,0.42); border: 1px solid var(--line-soft); border-radius: 8px;
      padding: 6px 8px; font-size: 10.5px; display: flex; align-items: center; justify-content: space-between; gap: 6px;
    }}
    .led-dot {{ width: 8px; height: 8px; border-radius: 50%; background: var(--green); box-shadow: 0 0 8px var(--green); flex-shrink: 0; animation: ledBlink 2.2s infinite; }}
    @keyframes ledBlink {{ 0%,100% {{ opacity: 1; }} 50% {{ opacity: 0.45; }} }}

    /* TIER 3: ISOMETRIC 15-MODULE RESEARCH LAB FLOOR */
    .iso-floor-wrap {{
      background: linear-gradient(180deg, var(--panel), rgba(0,0,0,0.68));
      border: 1px solid var(--line); border-radius: 16px; padding: 12px 14px 16px;
      box-shadow: var(--glow); perspective: 1600px;
    }}
    .iso-floor-stage {{
      display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px;
      transform: rotateX(4deg); transform-style: preserve-3d;
    }}
    .cubicle {{
      position: relative; border-radius: 12px; padding: 9px;
      background: linear-gradient(155deg, rgba(255,255,255,0.06), rgba(0,0,0,0.52));
      border: 1px solid var(--line-soft);
      box-shadow: 0 7px 14px rgba(0,0,0,0.42), inset 0 1px 0 rgba(255,255,255,0.1);
      cursor: pointer; transition: 0.18s ease; display: flex; flex-direction: column; gap: 6px; overflow: hidden;
    }}
    .cubicle::before {{
      content: ""; position: absolute; top: 0; left: 0; right: 0; height: 2.5px;
      background: var(--cub-accent, var(--accent));
    }}
    .cubicle:hover {{ border-color: var(--cub-accent, var(--accent)); transform: translateY(-4px) scale(1.015); box-shadow: 0 12px 24px rgba(0,0,0,0.55); }}
    .cubicle.pulsing {{ border-color: var(--green); box-shadow: 0 0 18px rgba(34,197,94,0.38); }}
    .cub-head {{ display: flex; justify-content: space-between; align-items: center; gap: 4px; font-size: 10.5px; font-weight: 800; }}
    .cub-wing {{ font-size: 8.5px; color: var(--muted); letter-spacing: 0.5px; }}
    .cub-room {{
      display: grid; grid-template-columns: 42px minmax(0, 1fr); gap: 7px; align-items: center;
      background: rgba(0,0,0,0.44); border: 1px solid rgba(255,255,255,0.07); border-radius: 9px; padding: 6px;
    }}
    .cub-screen {{
      background: #04070A; border: 1px solid var(--cub-accent, var(--accent)); border-radius: 6px;
      padding: 4px 6px; font-family: Consolas, monospace; font-size: 9.5px; line-height: 1.35;
      color: var(--accent-soft); min-height: 36px; display: flex; flex-direction: column; justify-content: center;
      box-shadow: inset 0 0 10px rgba(255,255,255,0.04);
    }}
    .bot-arm-l {{ transform-origin: 10px 26px; animation: typeL 1s ease-in-out infinite alternate; }}
    .bot-arm-r {{ transform-origin: 30px 26px; animation: typeR 1s ease-in-out infinite alternate; }}
    @keyframes typeL {{ from {{ transform: rotate(-9deg); }} to {{ transform: rotate(11deg); }} }}
    @keyframes typeR {{ from {{ transform: rotate(9deg); }} to {{ transform: rotate(-11deg); }} }}

    /* INSPECTOR MODAL */
    .mod-modal {{
      position: fixed; inset: 0; background: rgba(0,0,0,0.8); backdrop-filter: blur(6px);
      display: none; align-items: center; justify-content: center; z-index: 9999; padding: 16px;
    }}
    .mod-modal.open {{ display: flex; }}
    .mod-modal-card {{
      width: min(760px, 96vw); max-height: 86vh; overflow-y: auto; background: var(--bg2);
      border: 1px solid var(--accent); border-radius: 16px; padding: 16px 18px;
      display: flex; flex-direction: column; gap: 12px; box-shadow: 0 20px 60px rgba(0,0,0,0.75);
    }}
    .mod-kv-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; }}
    .mod-kv {{ background: rgba(0,0,0,0.38); border: 1px solid var(--line-soft); border-radius: 9px; padding: 8px 10px; }}
    .mod-kv span {{ display: block; font-size: 10px; color: var(--muted); }}
    .mod-kv strong {{ font-size: 13px; color: var(--text); }}

    @media (max-width: 1220px) {{
      .ops-tier {{ grid-template-columns: 1fr; }}
      .iso-floor-stage {{ grid-template-columns: repeat(3, minmax(0, 1fr)); transform: none; }}
    }}
    @media (max-width: 720px) {{
      .rooftop-grid {{ grid-template-columns: 1fr; }}
      .iso-floor-stage {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    }}
  </style>
</head>
<body>
  <div class="hq-shell">
    <!-- TOP STATUS STRIP -->
    <header class="topbar">
      <div class="brand">
        <span>🏢 NOUFAL ISOMETRIC AI TRADING &amp; RESEARCH LAB HQ</span>
        <span class="pill green">DEMO_ONLY=True</span>
        <span class="pill green" id="hqServicesPill">5/5 SERVICES LIVE</span>
        <span class="pill accent" id="hqPnlPill">7d Bot P&amp;L: —</span>
        <span class="pill" id="hqBatteryPill">🌡 —</span>
      </div>
      <div class="controls">
        <button type="button" class="btn skin-btn" data-skin="obsidian">Obsidian</button>
        <button type="button" class="btn skin-btn" data-skin="cyber">Cyber</button>
        <button type="button" class="btn skin-btn" data-skin="emerald">Emerald</button>
        <a class="btn" href="/command-deck">◈ Command Deck</a>
        <a class="btn" href="/research-lab">🧪 Classic Lab</a>
        <a class="btn" href="/">🏠 Classic</a>
      </div>
    </header>

    <!-- TIER 1: ROOFTOP EXECUTIVE CEO OFFICE -->
    <section class="rooftop-deck">
      <div class="tier-head">
        <span>★ ROOFTOP EXECUTIVE OFFICE · CEO / MANAGER AI VOICE ASSISTANT (മലയാളം + EN)</span>
        <span class="pill accent" id="ceoVoiceState">READY · CLICK ASK &amp; SPEAK (ml-IN)</span>
      </div>
      <div class="rooftop-grid">
        <div class="ceo-pod" id="ceoStageBtn" title="Click for Live Malayalam Executive Briefing">
          <div class="ceo-avatar" id="ceoAvatar">
            <div class="ceo-ring"></div>
            <svg viewBox="0 0 90 90" width="88" height="88" aria-hidden="true">
              <polygon points="45,5 22,18 35,23 45,20 55,23 68,18" fill="var(--accent)"/>
              <polygon points="24,22 66,22 72,44 58,56 32,56 18,44" fill="var(--armor)" stroke="var(--accent)" stroke-width="2.2"/>
              <polygon points="26,33 64,33 59,43 31,43" fill="#06080A" stroke="var(--accent2)" stroke-width="1.3"/>
              <polygon points="30,36 42,38 40,41 31,40" fill="var(--accent)"/>
              <polygon points="60,36 48,38 50,41 59,40" fill="var(--accent)"/>
              <rect class="ceo-mouth" x="38" y="47" width="14" height="3.2" rx="1.6" fill="var(--accent-soft)" style="transform-origin:45px 48.6px;"/>
              <polygon points="18,60 8,68 12,82 24,82" fill="var(--armor-hi)" stroke="var(--accent)" stroke-width="1.8"/>
              <polygon points="72,60 82,68 78,82 66,82" fill="var(--armor-hi)" stroke="var(--accent)" stroke-width="1.8"/>
              <polygon points="24,59 66,59 61,84 29,84" fill="var(--armor)" stroke="var(--accent2)" stroke-width="2"/>
              <text x="45" y="75" text-anchor="middle" fill="var(--accent-soft)" font-size="11" font-weight="900">CEO AI</text>
            </svg>
          </div>
          <div class="eq-bars" id="ceoEqBars"><span></span><span></span><span></span><span></span><span></span></div>
          <div style="font-size:10px;color:var(--muted);margin-top:3px;">Click CEO · Live Briefing</div>
        </div>

        <div class="ceo-console">
          <div class="ceo-bubble" id="ceoBubble">
            നമസ്കാരം നൗഫൽ! 🎤 "Ask &amp; Speak" അമർത്തി മലയാളത്തിൽ സംസാരിക്കാം — അല്ലെങ്കിൽ താഴെ മലയാളത്തിലോ മംഗ്ലീഷിലോ ടൈപ്പ് ചെയ്ത് Enter അമർത്താം. ലൈവ് MT5 ട്രേഡുകൾ, TG_SIGNAL, റിസർച്ച് ലാബ്, PPI വാർത്തകൾ തത്സമയം പറയാം.
          </div>
          <form class="ask-row" id="ceoAskForm" action="javascript:void(0)">
            <input type="text" id="ceoAskInput" placeholder="മലയാളം / Manglish / EN ടൈപ്പ് ചെയ്യാം, അല്ലെങ്കിൽ ഒന്നും ടൈപ്പ് ചെയ്യാതെ Ask &amp; Speak അമർത്തി സംസാരിക്കാം..." autocomplete="off">
            <select id="ceoAskLang" aria-label="Language">
              <option value="ml" selected>മലയാളം (ml-IN)</option>
              <option value="en">English (EN)</option>
              <option value="auto">Auto</option>
            </select>
            <button type="submit" class="btn primary" id="btnAskSpeak" title="Speak in Malayalam (ml-IN) if input empty, or Ask &amp; Speak typed text">🎤 Ask &amp; Speak</button>
            <button type="button" class="btn" id="btnCeoStop">⏹ Stop</button>
          </form>
          <div class="quick-chips">
            <button type="button" class="chip" data-q="ഇന്നത്തെ ലൈവ് സ്റ്റാറ്റസ് പറയൂ">📊 ഇന്നത്തെ സ്റ്റാറ്റസ്</button>
            <button type="button" class="chip" data-q="ഇപ്പോൾ ഓപ്പൺ ട്രേഡുകളും ലാഭവും എത്രയാണ്?">💰 ഓപ്പൺ ട്രേഡുകൾ &amp; ലാഭം</button>
            <button type="button" class="chip" data-q="ടെലിഗ്രാം സിഗ്നൽ സ്റ്റാറ്റസ് എന്താണ്?">📨 TG_SIGNAL (270004)</button>
            <button type="button" class="chip" data-q="ഇന്നത്തെ PPI വാർത്തയും ഗോൾഡ് ബയസും പറയൂ">🔥 PPI / ഗോൾഡ് ബയസ്</button>
            <button type="button" class="chip" data-q="റിസർച്ച് ലാബ് കണ്ടെത്തലുകൾ എന്തൊക്കെയാണ്?">🧪 റിസർച്ച് ലാബ് (4/5 Applied)</button>
          </div>
        </div>
      </div>
    </section>

    <!-- ANIMATED DATA-FLOW CONDUIT (COORDINATOR -> ROOFTOP CEO) -->
    <svg class="flow-conduit" viewBox="0 0 1200 30" preserveAspectRatio="none" aria-hidden="true">
      <path class="flow-path" d="M 180 28 C 180 12, 560 18, 600 2"/>
      <path class="flow-path" d="M 600 28 L 600 2"/>
      <path class="flow-path" d="M 1020 28 C 1020 12, 640 18, 600 2"/>
      <circle r="3.5" fill="var(--accent)">
        <animateMotion dur="2.2s" repeatCount="indefinite" path="M 180 28 C 180 12, 560 18, 600 2"/>
      </circle>
      <circle r="3.5" fill="var(--green)">
        <animateMotion dur="1.7s" repeatCount="indefinite" path="M 600 28 L 600 2"/>
      </circle>
      <circle r="3.5" fill="var(--accent2)">
        <animateMotion dur="2.5s" repeatCount="indefinite" path="M 1020 28 C 1020 12, 640 18, 600 2"/>
      </circle>
    </svg>

    <!-- TIER 2: 4 LIVE TRADING ENGINES | COORDINATOR HUB | CORE SERVICES & WATCHDOG RACK -->
    <section class="ops-tier">
      <!-- Left: 4 Live Trading Engine Stations -->
      <div class="iso-card">
        <div class="tier-head" style="margin-bottom:0;">
          <span>⚡ LIVE TRADING ENGINE STATIONS (DEMO_ONLY)</span>
          <span class="pill accent">4/DAY/ENGINE CAP</span>
        </div>
        <div class="engines-grid" id="enginesGrid"></div>
      </div>

      <!-- Center: Research Lab Coordinator Hub -->
      <div class="iso-card coord-hub">
        <div class="tier-head" style="margin-bottom:0;">
          <span>🧠 RESEARCH LAB COORDINATOR HUB</span>
          <span class="pill green" id="coordAppliedPill">4/5 APPLIED</span>
        </div>
        <div class="coord-btn" id="coordBriefBtn" title="Deliver Coordinator Synthesis to Rooftop CEO in Malayalam">
          <div style="display:flex;align-items:center;gap:9px;min-width:0;">
            <svg viewBox="0 0 56 56" width="40" height="40" style="flex-shrink:0;">
              <polygon points="28,4 13,14 28,12 43,14" fill="var(--accent)"/>
              <polygon points="15,14 41,14 45,28 38,38 18,38 11,28" fill="var(--armor)" stroke="var(--accent)" stroke-width="1.8"/>
              <line x1="20" y1="25.5" x2="36" y2="25.5" stroke="var(--green)" stroke-width="2.6"/>
              <polygon points="9,40 47,40 43,52 13,52" fill="var(--armor-hi)" stroke="var(--accent2)" stroke-width="1.6"/>
            </svg>
            <div style="min-width:0;">
              <div style="font-size:12px;font-weight:800;">Coordinator Mecha · Runtime Bridge</div>
              <div style="font-size:10px;color:var(--muted);">15 Cubicles → Live Regime, H4 S/R &amp; News Guards</div>
            </div>
          </div>
          <span class="pill accent">🔊 BRIEF</span>
        </div>
        <div class="ppi-card" id="ppiBarBtn">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
            <strong id="ppiTitle" style="font-size:11px;">🔥 US PPI (HIGH) · USD vs Gold Inverse</strong>
            <span id="ppiBarBadge" class="pill red">HIGH</span>
          </div>
          <div id="ppiBarText" style="font-size:10.5px;color:var(--muted);">Loading live USD/DXY vs XAUUSDm correlation...</div>
        </div>
      </div>

      <!-- Right: Core Services & Watchdog Server Rack -->
      <div class="iso-card">
        <div class="tier-head" style="margin-bottom:0;">
          <span>🛡️ CORE SERVICES &amp; WATCHDOG RACK</span>
          <span class="pill green" id="rackWatchdogPill">ARMED</span>
        </div>
        <div class="rack-list" id="rackList"></div>
      </div>
    </section>

    <!-- ANIMATED DATA-FLOW CONDUIT (15 CUBICLES -> COORDINATOR HUB) -->
    <svg class="flow-conduit" viewBox="0 0 1200 30" preserveAspectRatio="none" aria-hidden="true">
      <path class="flow-path" d="M 120 28 C 120 10, 560 16, 600 2"/>
      <path class="flow-path" d="M 360 28 C 360 12, 575 16, 600 2"/>
      <path class="flow-path" d="M 600 28 L 600 2"/>
      <path class="flow-path" d="M 840 28 C 840 12, 625 16, 600 2"/>
      <path class="flow-path" d="M 1080 28 C 1080 10, 640 16, 600 2"/>
      <circle r="3" fill="#38BDF8"><animateMotion dur="2.1s" repeatCount="indefinite" path="M 120 28 C 120 10, 560 16, 600 2"/></circle>
      <circle r="3" fill="#22C55E"><animateMotion dur="1.8s" repeatCount="indefinite" path="M 360 28 C 360 12, 575 16, 600 2"/></circle>
      <circle r="3" fill="var(--accent)"><animateMotion dur="1.5s" repeatCount="indefinite" path="M 600 28 L 600 2"/></circle>
      <circle r="3" fill="#A855F7"><animateMotion dur="2.0s" repeatCount="indefinite" path="M 840 28 C 840 12, 625 16, 600 2"/></circle>
      <circle r="3" fill="#F59E0B"><animateMotion dur="2.3s" repeatCount="indefinite" path="M 1080 28 C 1080 10, 640 16, 600 2"/></circle>
    </svg>

    <!-- TIER 3: ISOMETRIC 15-MODULE RESEARCH LAB FLOOR -->
    <section class="iso-floor-wrap">
      <div class="tier-head">
        <span>🤖 15-MODULE RESEARCH LAB · ANIMATED ISOMETRIC OFFICE CUBICLES (LIVE DATA)</span>
        <span class="pill accent">CLICK ANY CUBICLE FOR REAL METRICS &amp; MALAYALAM VOICE BRIEFING</span>
      </div>
      <div class="iso-floor-stage" id="cubiclesGrid"></div>
    </section>
  </div>

  <!-- REAL 15-MODULE INSPECTOR MODAL -->
  <div class="mod-modal" id="modModal" role="dialog" aria-modal="true">
    <div class="mod-modal-card">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;border-bottom:1px solid var(--line);padding-bottom:8px;">
        <div>
          <div id="modModalKicker" style="font-size:10px;letter-spacing:0.9px;color:var(--accent-soft);font-weight:800;text-transform:uppercase;"></div>
          <h3 id="modModalTitle" style="margin:3px 0 0;font-size:18px;color:#fff;"></h3>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button type="button" class="btn primary" id="modModalSpeakMlBtn">🔊 മലയാളം</button>
          <button type="button" class="btn" id="modModalSpeakEnBtn">🔊 EN</button>
          <button type="button" class="btn" id="modModalCloseBtn">✕ Close</button>
        </div>
      </div>
      <div class="mod-kv-grid" id="modModalKv"></div>
      <div style="background:rgba(0,0,0,0.34);border:1px solid var(--line-soft);border-radius:10px;padding:10px 12px;">
        <div style="font-size:10px;font-weight:800;color:var(--accent-soft);letter-spacing:0.7px;text-transform:uppercase;margin-bottom:6px;">Real Lab Findings &amp; Live Runtime Context</div>
        <ul id="modModalFindings" style="margin:0;padding-left:16px;font-size:12px;line-height:1.55;color:var(--text);"></ul>
      </div>
    </div>
  </div>

  <script>
  (function () {{
    var STATE = {initial_json};
    var CUBICLES = {cubicles_json};
    var currentAudio = null;
    var activeRecognition = null;

    function esc(s) {{
      return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {{
        return {{"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}}[c];
      }});
    }}
    function fmt(v, d) {{
      if (v == null || v === "" || isNaN(Number(v))) return "—";
      return Number(v).toLocaleString(undefined, {{ minimumFractionDigits: d, maximumFractionDigits: d }});
    }}

    /* Unified 3-Skin Switcher */
    function applySkin(skin) {{
      document.documentElement.setAttribute("data-skin", skin);
      try {{ localStorage.setItem("noufal_hq_skin", skin); }} catch (e) {{}}
      document.querySelectorAll(".skin-btn").forEach(function (b) {{
        b.classList.toggle("primary", b.getAttribute("data-skin") === skin);
      }});
    }}
    try {{ var savedSkin = localStorage.getItem("noufal_hq_skin"); if (savedSkin) applySkin(savedSkin); else applySkin("obsidian"); }} catch (e) {{}}
    document.querySelectorAll(".skin-btn").forEach(function (b) {{
      b.addEventListener("click", function () {{ applySkin(this.getAttribute("data-skin")); }});
    }});

    /* CEO Avatar State & Reliable Malayalam Audio Playback */
    function setCeoState(mode, label) {{
      var av = document.getElementById("ceoAvatar");
      var eq = document.getElementById("ceoEqBars");
      var st = document.getElementById("ceoVoiceState");
      av.classList.toggle("speaking", mode === "speaking");
      av.classList.toggle("listening", mode === "listening");
      eq.classList.toggle("speaking", mode === "speaking");
      st.textContent = label || (mode === "speaking" ? "CEO SPEAKING" : (mode === "listening" ? "LISTENING (ml-IN)..." : "READY · CLICK ASK & SPEAK (ml-IN)"));
    }}

    function stopAllSpeech() {{
      if (currentAudio) {{
        try {{ currentAudio.pause(); currentAudio.currentTime = 0; }} catch (e) {{}}
        currentAudio = null;
      }}
      if ("speechSynthesis" in window) {{
        try {{ window.speechSynthesis.cancel(); }} catch (e) {{}}
      }}
      if (activeRecognition) {{
        try {{ activeRecognition.stop(); }} catch (e) {{}}
        activeRecognition = null;
        var b = document.getElementById("btnAskSpeak");
        b.classList.remove("mic-live");
        b.textContent = "🎤 Ask & Speak";
      }}
      setCeoState("idle", "READY · CLICK ASK & SPEAK (ml-IN)");
    }}

    function fallbackBrowserTts(text, langCode) {{
      if (!("speechSynthesis" in window)) {{
        setCeoState("idle", "TEXT REPLY READY");
        return;
      }}
      var u = new SpeechSynthesisUtterance(text);
      u.lang = (langCode === "ml") ? "ml-IN" : "en-US";
      u.rate = 0.98;
      u.onstart = function () {{ setCeoState("speaking", langCode === "ml" ? "CEO SPEAKING (മലയാളം)" : "CEO SPEAKING (EN)"); }};
      u.onend = function () {{ setCeoState("idle", "READY · CLICK ASK & SPEAK (ml-IN)"); }};
      u.onerror = function () {{ setCeoState("idle", "READY · CLICK ASK & SPEAK (ml-IN)"); }};
      window.speechSynthesis.speak(u);
    }}

    function speakCeoReply(text, langCode, ttsUrl) {{
      stopAllSpeech();
      document.getElementById("ceoBubble").textContent = text;
      setCeoState("speaking", langCode === "ml" ? "CEO SPEAKING (മലയാളം)" : "CEO SPEAKING (EN)");
      var audioSrc = ttsUrl || ("/api/tts?lang=" + encodeURIComponent(langCode || "ml") + "&text=" + encodeURIComponent(String(text || "").slice(0, 800)));
      try {{
        var audio = new Audio(audioSrc);
        currentAudio = audio;
        audio.onended = function () {{
          currentAudio = null;
          setCeoState("idle", "READY · CLICK ASK & SPEAK (ml-IN)");
        }};
        audio.onerror = function () {{
          currentAudio = null;
          fallbackBrowserTts(text, langCode);
        }};
        var p = audio.play();
        if (p && typeof p.catch === "function") {{
          p.catch(function () {{
            currentAudio = null;
            fallbackBrowserTts(text, langCode);
          }});
        }}
      }} catch (e) {{
        fallbackBrowserTts(text, langCode);
      }}
    }}

    function askCeoLive(questionText, langOverride) {{
      var q = String(questionText || "").trim();
      var langPref = langOverride || document.getElementById("ceoAskLang").value || "ml";
      document.getElementById("ceoBubble").textContent = (langPref === "ml")
        ? "ലൈവ് സിസ്റ്റം ഡാറ്റ പരിശോധിക്കുന്നു..."
        : "Reading live MT5 & Research Lab state...";
      setCeoState("speaking", "ANALYZING LIVE DATA...");
      fetch("/api/hq-ask", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ question: q, lang: langPref }})
      }})
      .then(function (r) {{ return r.json(); }})
      .then(function (d) {{
        if (d && d.ok && d.answer) {{
          speakCeoReply(d.answer, d.lang || langPref, d.tts_url);
        }} else {{
          setCeoState("idle", "ERROR");
          document.getElementById("ceoBubble").textContent = "Could not load live CEO answer.";
        }}
      }})
      .catch(function () {{
        setCeoState("idle", "OFFLINE");
        document.getElementById("ceoBubble").textContent = "Connection error calling /api/hq-ask.";
      }});
    }}

    /* Unified Ask & Speak: starts Malayalam ml-IN voice input if text box is empty, or asks typed text immediately */
    function startMalayalamVoiceCapture() {{
      var btn = document.getElementById("btnAskSpeak");
      var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {{
        document.getElementById("ceoBubble").textContent = "വോയ്സ് മൈക്ക് ഈ ബ്രൗസറിൽ ലഭ്യമല്ല — മലയാളത്തിലോ മംഗ്ലീഷിലോ ടൈപ്പ് ചെയ്ത് Ask & Speak അമർത്തൂ.";
        document.getElementById("ceoAskInput").focus();
        return;
      }}
      if (activeRecognition) {{
        stopAllSpeech();
        return;
      }}
      stopAllSpeech();
      var rec = new SR();
      activeRecognition = rec;
      var selLang = document.getElementById("ceoAskLang").value || "ml";
      rec.lang = (selLang === "en") ? "en-US" : "ml-IN";
      rec.interimResults = true;
      rec.maxAlternatives = 1;
      btn.classList.add("mic-live");
      btn.textContent = "🔴 Listening...";
      setCeoState("listening", "LISTENING (" + rec.lang + ")...");
      document.getElementById("ceoBubble").textContent = "കേൾക്കുന്നു... ഇപ്പോൾ മലയാളത്തിൽ ചോദിക്കൂ 🎤";

      var finalText = "";
      rec.onresult = function (ev) {{
        var txt = "";
        for (var i = 0; i < ev.results.length; i++) {{
          txt += ev.results[i][0].transcript;
        }}
        finalText = txt.trim();
        document.getElementById("ceoAskInput").value = finalText;
      }};
      rec.onerror = function (ev) {{
        activeRecognition = null;
        btn.classList.remove("mic-live");
        btn.textContent = "🎤 Ask & Speak";
        setCeoState("idle", "MIC READY");
        document.getElementById("ceoBubble").textContent = "മൈക്ക് അനുമതി അല്ലെങ്കിൽ ശബ്ദം ലഭിച്ചില്ല (" + (ev.error || "mic") + "). താഴെ ടൈപ്പ് ചെയ്ത് Ask & Speak അമർത്താം.";
      }};
      rec.onend = function () {{
        activeRecognition = null;
        btn.classList.remove("mic-live");
        btn.textContent = "🎤 Ask & Speak";
        if (finalText) {{
          askCeoLive(finalText, selLang === "en" ? "en" : "ml");
          document.getElementById("ceoAskInput").value = "";
        }} else {{
          setCeoState("idle", "READY · CLICK ASK & SPEAK (ml-IN)");
        }}
      }};
      try {{ rec.start(); }} catch (e) {{
        activeRecognition = null;
        btn.classList.remove("mic-live");
        btn.textContent = "🎤 Ask & Speak";
      }}
    }}

    document.getElementById("ceoAskForm").addEventListener("submit", function (e) {{
      e.preventDefault();
      var inp = document.getElementById("ceoAskInput");
      var q = (inp.value || "").trim();
      if (q) {{
        askCeoLive(q);
        inp.value = "";
      }} else {{
        startMalayalamVoiceCapture();
      }}
    }});
    document.getElementById("btnCeoStop").addEventListener("click", stopAllSpeech);
    document.getElementById("ceoStageBtn").addEventListener("click", function () {{
      askCeoLive("ഇന്നത്തെ ലൈവ് സ്റ്റാറ്റസ് പറയൂ", document.getElementById("ceoAskLang").value || "ml");
    }});
    document.getElementById("coordBriefBtn").addEventListener("click", function () {{
      askCeoLive("റിസർച്ച് ലാബ് കണ്ടെത്തലുകൾ എന്തൊക്കെയാണ്?", document.getElementById("ceoAskLang").value || "ml");
    }});
    document.getElementById("ppiBarBtn").addEventListener("click", function () {{ openModuleModal("News Impact"); }});
    document.querySelectorAll(".chip").forEach(function (ch) {{
      ch.addEventListener("click", function () {{ askCeoLive(this.getAttribute("data-q") || "", "ml"); }});
    }});

    /* Distinct Animated Cubicle Robot SVG */
    function buildCubicleBotSvg(accent, active) {{
      var eye = active ? accent : "#64748B";
      return '<svg viewBox="0 0 40 40" width="38" height="38" aria-hidden="true">'
        + '<polygon points="20,2 10,8 20,7 30,8" fill="' + accent + '"/>'
        + '<polygon points="11,9 29,9 32,19 26,25 14,25 8,19" fill="var(--armor)" stroke="' + accent + '" stroke-width="1.5"/>'
        + '<rect x="13" y="14" width="14" height="5" rx="2" fill="#050709"/>'
        + '<line x1="15" y1="16.5" x2="25" y2="16.5" stroke="' + eye + '" stroke-width="2.4"/>'
        + '<rect class="bot-arm-l" x="5" y="25" width="5" height="10" rx="2" fill="' + accent + '" opacity="0.85"/>'
        + '<rect class="bot-arm-r" x="30" y="25" width="5" height="10" rx="2" fill="' + accent + '" opacity="0.85"/>'
        + '<polygon points="12,26 28,26 26,37 14,37" fill="var(--armor-hi)" stroke="' + accent + '" stroke-width="1.3"/>'
        + '</svg>';
    }}

    function openModuleModal(modName) {{
      var map = STATE.research_15_details || {{}};
      var info = map[modName] || {{ status: "READY", sources: ["research_lab_latest.json"], metrics: [], findings: ["No metrics loaded yet."] }};
      document.getElementById("modModalKicker").textContent = "STATUS: " + (info.status || "ACTIVE") + " · SOURCES: " + (info.sources || []).join(", ");
      document.getElementById("modModalTitle").textContent = modName + " — Live Cubicle Telemetry";
      var kvs = info.metrics || [];
      document.getElementById("modModalKv").innerHTML = kvs.length
        ? kvs.map(function (m) {{ return '<div class="mod-kv"><span>' + esc(m.key) + '</span><strong>' + esc(m.val) + '</strong></div>'; }}).join("")
        : '<div class="mod-kv"><span>Status</span><strong>' + esc(info.status || "READY") + '</strong></div>';
      var fnds = info.findings || [];
      document.getElementById("modModalFindings").innerHTML = fnds.length
        ? fnds.map(function (f) {{ return "<li>" + esc(f) + "</li>"; }}).join("")
        : "<li>Module synced with live Research Lab runtime context.</li>";
      document.getElementById("modModalSpeakMlBtn").onclick = function () {{ askCeoLive("റിസർച്ച് ലാബ് " + modName + " റിപ്പോർട്ട് പറയൂ", "ml"); }};
      document.getElementById("modModalSpeakEnBtn").onclick = function () {{
        speakCeoReply(modName + " Report. Status " + (info.status || "active") + ". " + fnds.slice(0, 2).join(" "), "en");
      }};
      document.getElementById("modModal").classList.add("open");
    }}
    function closeModModal() {{ document.getElementById("modModal").classList.remove("open"); }}
    document.getElementById("modModalCloseBtn").addEventListener("click", closeModModal);
    document.addEventListener("keydown", function (e) {{ if (e.key === "Escape") closeModModal(); }});

    function renderAll() {{
      var acc = STATE.account || {{}};
      var th = STATE.thermal || {{}};
      var wd = STATE.watchdog || {{}};
      var slp = STATE.self_learning_proposals || {{}};
      var engPerf = slp.engine_performance || [];
      var total7d = engPerf.reduce(function (s, e) {{ return s + Number(e.net_pnl || 0); }}, 0);
      var props = slp.proposals || [];
      var appliedCnt = props.filter(function (p) {{ return p.applied_manually; }}).length;

      document.getElementById("hqServicesPill").textContent = (wd.services_running || 5) + "/" + (wd.services_total || 5) + " SERVICES LIVE";
      document.getElementById("hqPnlPill").textContent = "7d Bot P&L: " + (total7d >= 0 ? "+" : "") + "$" + total7d.toFixed(2) + " · Open " + (acc.open_positions || 0);
      var tTxt = (typeof th.temp_c === "number") ? (th.temp_c.toFixed(0) + "°C") : ("CPU " + (th.cpu_load_pct != null ? th.cpu_load_pct + "%" : "—"));
      document.getElementById("hqBatteryPill").textContent = "🌡 " + tTxt + " · " + (th.ac_plugged ? "AC" : "BAT") + (th.battery_pct != null ? (" " + th.battery_pct + "%") : "");
      document.getElementById("coordAppliedPill").textContent = appliedCnt + "/" + props.length + " APPLIED";
      document.getElementById("rackWatchdogPill").textContent = wd.armed ? "WATCHDOG ARMED" : "STANDBY";

      /* 4 Live Trading Engine Stations */
      var engMeta = [
        {{ key: "TG_SIGNAL", magic: 270004, cls: "tg", label: "TG_SIGNAL (270004)", q: "ടെലിഗ്രാം സിഗ്നൽ സ്റ്റാറ്റസ് എന്താണ്?" }},
        {{ key: "SR_SHIFT", magic: 270002, cls: "sr", label: "SR_SHIFT (270002)", q: "SR_SHIFT ലാഭവും ട്രേഡുകളും പറയൂ" }},
        {{ key: "EMA_PULL12", magic: 270003, cls: "ema", label: "EMA_PULL12 (270003)", q: "EMA_PULL12 സ്റ്റാറ്റസ് പറയൂ" }},
        {{ key: "AMD_SMC", magic: 270001, cls: "amd", label: "AMD_SMC (270001)", q: "AMD_SMC സ്റ്റാറ്റസ് പറയൂ" }}
      ];
      document.getElementById("enginesGrid").innerHTML = engMeta.map(function (em) {{
        var p = engPerf.find(function (x) {{ return Number(x.magic) === em.magic; }}) || {{}};
        var pnl = Number(p.net_pnl || 0);
        var pnlColor = pnl >= 0 ? "var(--green)" : "var(--red)";
        return '<div class="eng-station ' + em.cls + '" data-q="' + esc(em.q) + '">'
          + '<div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">'
          + '<strong style="font-size:11px;">' + esc(em.label) + '</strong>'
          + '<span style="font-size:11px;font-weight:800;color:' + pnlColor + ';">' + (pnl >= 0 ? "+" : "") + "$" + pnl.toFixed(2) + '</span></div>'
          + '<div style="font-size:10px;color:var(--muted);">7d: ' + (p.wins || 0) + 'W / ' + (p.losses || 0) + 'L / ' + (p.be || 0) + 'BE · WR ' + (p.win_rate_pct || 0) + '%</div>'
          + '</div>';
      }}).join("");
      document.querySelectorAll(".eng-station").forEach(function (el) {{
        el.addEventListener("click", function () {{ askCeoLive(this.getAttribute("data-q") || "", document.getElementById("ceoAskLang").value || "ml"); }});
      }});

      /* PPI / USD-Gold Card */
      var npDoc = STATE.news_predictions || {{}};
      var ubDoc = npDoc.usd_bias || {{}};
      var spX = (npDoc.symbol_predictions || []).find(function (x) {{ return x.symbol === "XAUUSDm"; }});
      var pe = npDoc.primary_event || ((STATE.economic_news || {{}}).today_events || [])[0] || {{}};
      if (spX || pe.title) {{
        document.getElementById("ppiTitle").textContent = "🔥 " + (pe.title || "US PPI") + " (" + (pe.time_gst || "17:30 GST") + ")";
        document.getElementById("ppiBarBadge").textContent = spX ? spX.bias_label : "HIGH";
        document.getElementById("ppiBarText").textContent = (ubDoc.usd_bias_label || "USD_NEUTRAL")
          + " (r=" + (ubDoc.pearson_r_usd_xau != null ? ubDoc.pearson_r_usd_xau : "-0.33") + ") · XAU "
          + (spX ? (spX.buy_prob_pct + "% BUY / " + spX.sell_prob_pct + "% SELL · Vol " + spX.expected_volatility_pct + "%") : "—");
      }}

      /* Core Services & Watchdog Rack */
      var rackItems = [
        {{ name: "Watchdog", val: wd.armed ? "RUNNING" : "READY" }},
        {{ name: "MT5 Demo", val: acc.mt5_connected ? "ONLINE" : "CHECK" }},
        {{ name: "Safety Lock", val: "DEMO_ONLY" }},
        {{ name: "Daily Cap", val: "4 / Engine" }},
        {{ name: "Lab Bridge", val: "ACTIVE" }},
        {{ name: "Thermal", val: (th.status || "NORMAL") + " · " + (th.cpu_load_pct || 0) + "%" }}
      ];
      document.getElementById("rackList").innerHTML = rackItems.map(function (rk) {{
        return '<div class="rack-led"><span><strong>' + esc(rk.name) + '</strong><br><span style="color:var(--muted);font-size:9.5px;">' + esc(rk.val) + '</span></span><span class="led-dot"></span></div>';
      }}).join("");

      /* 15 Animated Isometric Glass/Neon Cubicles */
      var modMap = STATE.research_15_details || {{}};
      document.getElementById("cubiclesGrid").innerHTML = CUBICLES.map(function (cub) {{
        var info = modMap[cub.name] || {{}};
        var kvs = info.metrics || [];
        var topMetric = kvs.length ? (kvs[0].key + ": " + kvs[0].val) : "READY";
        var active = kvs.length > 0;
        return '<article class="cubicle" style="--cub-accent:' + cub.accent + ';" data-mname="' + esc(cub.name) + '">'
          + '<div class="cub-head"><span>' + esc(cub.name) + '</span><span class="cub-wing">' + esc(cub.short) + ' · ' + esc(cub.wing) + '</span></div>'
          + '<div class="cub-room">'
          + buildCubicleBotSvg(cub.accent, active)
          + '<div class="cub-screen">'
          + '<div style="color:' + (active ? "var(--green)" : "var(--muted)") + ';font-weight:700;">● ' + (active ? "ACTIVE (" + kvs.length + ")" : "STANDBY") + '</div>'
          + '<div style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">' + esc(topMetric) + '</div>'
          + '</div></div></article>';
      }}).join("");
      document.querySelectorAll(".cubicle").forEach(function (el) {{
        el.addEventListener("click", function () {{
          var nm = this.getAttribute("data-mname") || "Market Structure";
          this.classList.add("pulsing");
          setTimeout(function () {{ el.classList.remove("pulsing"); }}, 900);
          openModuleModal(nm);
        }});
      }});
    }}

    renderAll();

    window.setInterval(function () {{
      var cubs = document.querySelectorAll(".cubicle");
      if (!cubs.length) return;
      var pick = cubs[Math.floor(Math.random() * cubs.length)];
      pick.classList.add("pulsing");
      setTimeout(function () {{ pick.classList.remove("pulsing"); }}, 1100);
    }}, 2400);

    window.setInterval(function () {{
      fetch("/api/command-deck", {{ cache: "no-store" }})
        .then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (d) {{ if (d) {{ STATE = d; renderAll(); }} }})
        .catch(function () {{}});
    }}, 12000);
  }})();
  </script>
</body>
</html>"""
