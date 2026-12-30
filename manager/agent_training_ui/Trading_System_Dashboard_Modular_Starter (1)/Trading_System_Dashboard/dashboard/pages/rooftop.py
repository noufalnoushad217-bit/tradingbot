"""NOUFAL Trading Headquarters — Classic Rooftop View (Orange + Green + Blue).

Dense 3-column read-only command overview:
  - Single Slim Top Bar (.rt-topbar) with live Watchdog, DEMO_ONLY, Daily & Total P&L
  - Left: Click-to-load MT5 Watchlist + Quick Access + Read-Only Market Regime
  - Center: Live MT5 Candlestick Chart + Integrated Liquidity Heatmap (BSL/SSL & H4/H1 S/R)
            + Bottom Split: My Rules & Boundaries | Lifetime Leaderboard (Top 1-4 Engines)
  - Right: Live Open Trades & P&L + Account B Status + Isolated USTECm Virtual $100 Shadow Card
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
import json
import math
from typing import Any, Dict, List


GST = timezone(timedelta(hours=4))
DASHBOARD_DIR = Path(__file__).resolve().parents[1]
THEME_CSS_PATH = DASHBOARD_DIR / "static" / "rooftop_theme.css"


def _tradingbot_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "manager" / "system_manager.py").is_file():
            return parent
    return here.parents[4] if len(here.parents) > 4 else here.parent


def _read_json_safe(path: Path) -> Dict[str, Any]:
    try:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _load_bot_status() -> Dict[str, Any]:
    try:
        try:
            from dashboard.services.bot_status import get_status
        except ImportError:
            from services.bot_status import get_status
        st = get_status()
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def _load_engine_boxes(status: Dict[str, Any]) -> List[Dict[str, Any]]:
    boxes = status.get("engine_boxes")
    if isinstance(boxes, list) and boxes:
        return boxes
    try:
        try:
            from dashboard.services.engine_attribution import build_engine_boxes
        except ImportError:
            from services.engine_attribution import build_engine_boxes
        return build_engine_boxes(
            status.get("positions") or [],
            status.get("trade_history") or [],
            sr_events=status.get("sr_shift_events"),
            tg_events=status.get("tg_signal_events"),
        )
    except Exception:
        return []


def _load_watchlist_live() -> List[Dict[str, Any]]:
    """Read-only MT5 live bid, spread, & D1 % change for XAUUSDm, BTCUSDm, USTECm (never calls mt5.shutdown)."""
    syms = ("XAUUSDm", "BTCUSDm", "USTECm")
    rows: List[Dict[str, Any]] = []
    try:
        import MetaTrader5 as mt5  # type: ignore

        if mt5.terminal_info() is None:
            mt5.initialize()
        for sym in syms:
            mt5.symbol_select(sym, True)
            si = mt5.symbol_info(sym)
            tk = mt5.symbol_info_tick(sym)
            if si is None or tk is None:
                continue
            bid = float(getattr(tk, "bid", 0.0) or 0.0)
            ask = float(getattr(tk, "ask", 0.0) or 0.0)
            digits = int(getattr(si, "digits", 2) or 2)
            spread_pts = int(getattr(si, "spread", 0) or 0)
            spread_px = round(max(0.0, ask - bid), digits) if (ask > 0 and bid > 0) else 0.0
            chg_pct = 0.0
            d1 = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_D1, 0, 2)
            if d1 is not None and len(d1) >= 2:
                prev_c = float(d1[-2]["close"])
                if prev_c > 0 and bid > 0:
                    chg_pct = round(((bid - prev_c) / prev_c) * 100.0, 2)
            rows.append({
                "symbol": sym,
                "bid": f"{bid:,.{digits}f}" if bid > 0 else "--",
                "spread_pts": spread_pts,
                "spread_px": f"{spread_px:.{digits}f}",
                "chg": chg_pct,
                "shadow_only": sym == "USTECm",
            })
    except Exception:
        pass
    if not rows:
        rows = [
            {"symbol": "XAUUSDm", "bid": "--", "spread_pts": 0, "spread_px": "--", "chg": 0.0, "shadow_only": False},
            {"symbol": "BTCUSDm", "bid": "--", "spread_pts": 0, "spread_px": "--", "chg": 0.0, "shadow_only": False},
            {"symbol": "USTECm", "bid": "--", "spread_pts": 0, "spread_px": "--", "chg": 0.0, "shadow_only": True},
        ]
    return rows


def _load_recent_system_logs(root: Path) -> List[Dict[str, str]]:
    """Read-only tail of recent real execution / guard / TG events for bottom-right log card."""
    items: List[Dict[str, str]] = []
    # 1. Stagnation Guard events
    sg_path = root / "manager" / "stagnation_guard_journal.jsonl"
    if sg_path.is_file():
        try:
            for ln in sg_path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()[-4:]:
                if not ln.strip():
                    continue
                r = json.loads(ln)
                ts = str(r.get("evaluated_at_utc") or "")
                act = str(r.get("action") or r.get("decision") or "GUARD")
                sym = str(r.get("symbol") or "")
                eng = str(r.get("engine") or "")
                pnl = r.get("net_pnl_usd")
                pnl_s = f" ({float(pnl):+.2f}$)" if isinstance(pnl, (int, float)) else ""
                items.append({"ts": ts, "tag": "STAG", "text": f"{eng} {sym} {act}{pnl_s}"})
        except Exception:
            pass
    # 2. Recent TG signal events
    tg_path = root / "manager" / "tg_signal_journal.jsonl"
    if tg_path.is_file():
        try:
            for ln in tg_path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()[-6:]:
                if not ln.strip():
                    continue
                r = json.loads(ln)
                ev = str(r.get("event_type") or "")
                if ev == "ignored_non_signal":
                    continue
                ts = str(r.get("logged_at") or "")
                sym = str(r.get("symbol") or "XAUUSDm")
                dr = str(r.get("direction") or "")
                items.append({"ts": ts, "tag": "TG", "text": f"{sym} {dr} · {ev}"})
        except Exception:
            pass
    items.sort(key=lambda x: x.get("ts", ""), reverse=True)
    return items[:4]


def _load_lifetime_engine_leaderboard(boxes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compute true lifetime & today P&L, trades taken, and TP hits per engine (270001-270004) on Account B (read-only)."""
    meta = {
        270001: ("AMD_SMC", "Gold / BTC"),
        270002: ("SR_SHIFT", "Gold / BTC · USTEC Shadow"),
        270003: ("EMA_PULL12", "Gold / BTC · USTEC Shadow"),
        270004: ("TG_SIGNAL", "Gold"),
    }
    totals: Dict[int, Dict[str, Any]] = {
        m: {
            "magic": m,
            "name": nm,
            "asset": ast,
            "profit": 0.0,
            "today_profit": 0.0,
            "trades": 0,
            "tp_hits": 0,
        }
        for m, (nm, ast) in meta.items()
    }
    loaded_mt5 = False
    try:
        import MetaTrader5 as mt5  # type: ignore

        if mt5.terminal_info() is None:
            mt5.initialize()
        now_utc = datetime.now(timezone.utc)
        today_gst = now_utc.astimezone(GST).date()
        today_start_utc = datetime(today_gst.year, today_gst.month, today_gst.day, 0, 0, 0, tzinfo=GST).astimezone(timezone.utc)
        end_utc = now_utc + timedelta(minutes=5)
        start_utc = end_utc - timedelta(days=180)
        deals = mt5.history_deals_get(start_utc, end_utc) or []
        for d in deals:
            m = int(getattr(d, "magic", 0) or 0)
            if m in totals and int(getattr(d, "entry", -1)) in (1, 2):
                net = float(getattr(d, "profit", 0.0) or 0.0) + float(getattr(d, "commission", 0.0) or 0.0) + float(getattr(d, "swap", 0.0) or 0.0)
                cmt = str(getattr(d, "comment", "") or "").lower()
                totals[m]["profit"] += net
                totals[m]["trades"] += 1
                if "[tp" in cmt or ("harvest" in cmt and net > 0):
                    totals[m]["tp_hits"] += 1
                d_ts = datetime.fromtimestamp(int(getattr(d, "time", 0) or 0), tz=timezone.utc)
                if d_ts >= today_start_utc:
                    totals[m]["today_profit"] += net
                loaded_mt5 = True
        for p in (mt5.positions_get() or []):
            m = int(getattr(p, "magic", 0) or 0)
            if m in totals:
                fp = float(getattr(p, "profit", 0.0) or 0.0) + float(getattr(p, "swap", 0.0) or 0.0)
                totals[m]["profit"] += fp
                totals[m]["today_profit"] += fp
                loaded_mt5 = True
    except Exception:
        pass

    if not loaded_mt5:
        for b in boxes:
            if not isinstance(b, dict):
                continue
            m = int(b.get("magic") or 0)
            if m in totals:
                totals[m]["profit"] = float(b.get("realized_pnl") or 0.0) + float(b.get("floating_pnl") or 0.0)
                totals[m]["today_profit"] = float(b.get("today_pnl") or 0.0)
                totals[m]["trades"] = int(b.get("total_trades") or 0)
                totals[m]["tp_hits"] = int(b.get("tp_hits") or 0)

    ranked = sorted(totals.values(), key=lambda x: x["profit"], reverse=True)
    return ranked


def _fmt_signed(val: float) -> str:
    if not math.isfinite(val):
        return "$0.00"
    sign = "+" if val >= 0 else "-"
    return f"{sign}${abs(val):,.2f}"


def render() -> str:
    root = _tradingbot_root()
    status = _load_bot_status()
    boxes = _load_engine_boxes(status)
    watchlist = _load_watchlist_live()

    wd = _read_json_safe(root / "manager" / "watchdog_status.json")
    wd_armed = bool(wd.get("armed"))
    wd_svc = f"{wd.get('services_running', 5)}/{wd.get('services_total', 5)}"

    regime_doc = _read_json_safe(root / "manager" / "modules" / "research_lab" / "reports" / "regime_router_latest.json")
    regime_banner = str(regime_doc.get("banner_text") or "REGIME: XAU/BTC SYNC (LOG-ONLY)")

    cand_doc = _read_json_safe(root / "manager" / "research_lab_candidates.json")
    v100 = cand_doc.get("virtual_100_tracker") if isinstance(cand_doc.get("virtual_100_tracker"), dict) else {}

    scalp_lb = _read_json_safe(root / "manager" / "research_backtest_leaderboard.json")
    scalp_sum = scalp_lb.get("summary") if isinstance(scalp_lb.get("summary"), dict) else {}
    scalp_rows = scalp_lb.get("leaderboard") if isinstance(scalp_lb.get("leaderboard"), list) else []
    if scalp_rows:
        top1 = scalp_rows[0]
        t1_vsa = top1.get("virtual_shadow_account") if isinstance(top1.get("virtual_shadow_account"), dict) else {}
        t1_eq = float(t1_vsa.get("oos_virtual_equity_usd") or 100.0)
        t1_del = float(t1_vsa.get("oos_virtual_delta_usd") or 0.0)
        t1_pos = t1_del >= 0
        t1_clr = "#10b981" if t1_pos else "#ef4444"
        t1_lbl = "PROFIT" if t1_pos else "MINUS"
        scalp_strip_html = (
            f'<div style="margin-top:5px;padding-top:4px;border-top:1px solid #1e3a5f;'
            f'display:flex;justify-content:space-between;align-items:center;font-size:10px;">'
            f'<span style="color:#94a3b8;">Scalp ($100): <b style="color:#f1f5f9;">${t1_eq:.2f}</b> '
            f'(<b style="color:{t1_clr};">{escape(_fmt_signed(t1_del))} {t1_lbl}</b>)</span>'
            f'<a href="/backtest" style="color:#38bdf8;text-decoration:none;font-weight:700;">Queue ↗</a></div>'
        )
    else:
        scalp_strip_html = ""

    # Compute real Account B Daily & Total P&L from engine_boxes (zero mixing with USTECm shadow)
    daily_pnl = sum(float(b.get("today_pnl") or 0.0) for b in boxes if isinstance(b, dict))
    total_pnl = sum(
        float(b.get("realized_pnl") or 0.0) + float(b.get("floating_pnl") or 0.0)
        for b in boxes if isinstance(b, dict)
    )
    daily_cls = "rt-pnl-pos" if daily_pnl >= 0 else "rt-pnl-neg"
    total_cls = "rt-pnl-pos" if total_pnl >= 0 else "rt-pnl-neg"

    bal = status.get("account_balance")
    eq = status.get("account_equity")
    bal_txt = f"${float(bal):,.2f}" if isinstance(bal, (int, float)) else "--"
    eq_txt = f"${float(eq):,.2f}" if isinstance(eq, (int, float)) else "--"

    # Lifetime Leaderboard (Top 1-4 Engines ranked by total lifetime profit on Account B)
    lb_rows = _load_lifetime_engine_leaderboard(boxes)
    lb_today_sum = sum(float(x.get("today_profit") or 0.0) for x in lb_rows)
    lb_life_sum = sum(float(x.get("profit") or 0.0) for x in lb_rows)
    lb_t_cls = "rt-pnl-pos" if lb_today_sum >= 0 else "rt-pnl-neg"
    lb_l_cls = "rt-pnl-pos" if lb_life_sum >= 0 else "rt-pnl-neg"

    lb_summary_html = (
        f'<div style="display:flex;justify-content:space-between;align-items:center;font-size:11px;'
        f'padding:3px 7px;margin-bottom:5px;border-radius:5px;background:#0b111e;border:1px solid #1e3a5f;">'
        f'<span>Today: <span class="{lb_t_cls}">{escape(_fmt_signed(lb_today_sum))}</span></span>'
        f'<span>Lifetime: <span class="{lb_l_cls}">{escape(_fmt_signed(lb_life_sum))}</span></span>'
        f'</div>'
    )

    lb_html_parts = [lb_summary_html]
    for idx, eng in enumerate(lb_rows[:4], start=1):
        r_cls = f"rt-rank-{idx}"
        p_cls = "rt-pnl-pos" if eng["profit"] >= 0 else "rt-pnl-neg"
        t_cls = "rt-pnl-pos" if eng["today_profit"] >= 0 else "rt-pnl-neg"
        lb_html_parts.append(
            f'<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:11.5px;'
            f'padding:4px 0;border-bottom:1px solid #1e3a5f;">'
            f'<div style="min-width:0;">'
            f'<span class="{r_cls}">#{idx}</span> <b>{escape(eng["name"])}</b> '
            f'<span style="color:#94a3b8;font-size:10.5px;">({escape(eng["asset"])})</span><br>'
            f'<span style="color:#94a3b8;font-size:10px;">{int(eng["trades"])}T · '
            f'<b style="color:#10b981;">{int(eng["tp_hits"])} TP</b> · '
            f'Today <span class="{t_cls}">{escape(_fmt_signed(eng["today_profit"]))}</span></span>'
            f'</div>'
            f'<div style="text-align:right;white-space:nowrap;">'
            f'<span class="{p_cls}">{escape(_fmt_signed(eng["profit"]))}</span>'
            f'</div></div>'
        )
    lb_html = "".join(lb_html_parts) if lb_rows else '<div style="font-size:12px;color:#94a3b8;">Awaiting engine telemetry.</div>'

    # Watchlist HTML
    wl_parts = []
    for idx, item in enumerate(watchlist):
        sym = str(item["symbol"])
        chg = float(item.get("chg") or 0.0)
        c_cls = "rt-pnl-pos" if chg >= 0 else "rt-pnl-neg"
        act_cls = " rt-watch-active" if idx == 0 else ""
        tag = ' <span style="font-size:9px;color:#ff8c00;">SHADOW</span>' if item.get("shadow_only") else ""
        wl_parts.append(
            f'<button type="button" class="rt-watch-row{act_cls}" data-sym="{escape(sym)}">'
            f'<span><b style="color:#38bdf8;">{escape(sym)}</b>{tag}</span>'
            f'<span><span style="color:#f1f5f9;">{escape(str(item["bid"]))}</span> '
            f'<span class="{c_cls}" style="font-size:11px;">({chg:+.2f}%)</span></span>'
            f'</button>'
        )
    wl_html = "".join(wl_parts)

    # Open Trades HTML (Account B live positions)
    positions = status.get("positions") if isinstance(status.get("positions"), list) else []
    if positions:
        pos_parts = []
        for p in positions:
            if not isinstance(p, dict):
                continue
            pnl = float(p.get("profit") or 0.0)
            p_cls = "rt-pnl-pos" if pnl >= 0 else "rt-pnl-neg"
            side = str(p.get("side") or p.get("type") or "").upper()
            pos_parts.append(
                f'<div style="font-size:12px;padding:6px 0;border-bottom:1px solid #1e3a5f;">'
                f'<div style="display:flex;justify-content:space-between;">'
                f'<span><b style="color:#38bdf8;">{escape(str(p.get("symbol") or "--"))}</b> '
                f'<span style="color:#ff8c00;font-weight:700;">{escape(side)}</span> '
                f'<span style="color:#94a3b8;font-size:11px;">#{escape(str(p.get("magic") or 0))}</span></span>'
                f'<span class="{p_cls}">{escape(_fmt_signed(pnl))}</span></div>'
                f'<div style="color:#94a3b8;font-size:11px;margin-top:2px;">'
                f'Entry: {escape(str(p.get("price_open") or "--"))} | '
                f'SL: {escape(str(p.get("sl") or "--"))} | '
                f'TP: {escape(str(p.get("tp") or "--"))}</div></div>'
            )
        open_trades_html = "".join(pos_parts)
    else:
        open_trades_html = '<div style="font-size:12px;color:#94a3b8;padding:4px 0;">No open positions on Account B.</div>'

    # Rules & Boundaries
    rules_list = [
        "DEMO_ONLY = True (TradeMode=0) · Live/Real Execution Blocked",
        "Account B (473214462) Primary · Account A (472599021) Read-Only",
        "Max 4 Trades/Day Per Engine · Zero Combined Daily Cap",
        "Cross-Engine Opposite-Direction Guard Active (TG_SIGNAL Exempt)",
        "Stagnation Profit-Harvest Guard Active (All 4 Magics, Profit Only)",
        "USTECm Strict Shadow Mode Only (LIVE_OR_DEMO_EXECUTION_ENABLED=False)",
    ]
    rules_html = "".join(
        f'<div style="font-size:11.5px;color:#f1f5f9;margin-bottom:5px;line-height:1.35;">'
        f'<span style="color:#ff8c00;">•</span> {escape(r)}</div>'
        for r in rules_list
    )

    # Isolated Virtual $100 Shadow Tracker HTML
    if v100.get("available"):
        v_eq = float(v100.get("virtual_equity_usd") or 100.0)
        v_del = float(v100.get("virtual_delta_usd") or 0.0)
        v_pct = float(v100.get("virtual_delta_pct") or 0.0)
        v_cls = "rt-pnl-pos" if v_del >= 0 else "rt-pnl-neg"
        v100_html = (
            f'<div style="font-size:11px;color:#94a3b8;margin-bottom:4px;">'
            f'{escape(str(v100.get("candidate_id") or "USTECm_CAND_EMA12_NY_ONLY_RR20_STAG"))}</div>'
            f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:4px 8px;font-size:12px;">'
            f'<span>Virtual Eq: <b style="color:#f1f5f9;">${v_eq:,.2f}</b></span>'
            f'<span>Delta: <span class="{v_cls}">{escape(_fmt_signed(v_del))} ({v_pct:+.1f}%)</span></span>'
            f'<span>OOS WR: <b>{float(v100.get("win_rate_pct") or 0):.1f}%</b> ({int(v100.get("oos_trades") or 0)}T)</span>'
            f'<span>Max DD: <b style="color:#ff8c00;">${float(v100.get("max_drawdown_usd") or 0):.2f}</b> ({float(v100.get("max_drawdown_r") or 0):.2f}R)</span>'
            f'</div>'
        )
    else:
        v100_html = '<div style="font-size:11.5px;color:#94a3b8;">Awaiting USTECm virtual $100 shadow snapshot.</div>'

    # Session / UTC & Spread card HTML (bottom-left)
    now_utc = datetime.now(timezone.utc)
    now_gst = now_utc.astimezone(GST)
    hhmm = now_gst.hour * 60 + now_gst.minute
    if 17 * 60 + 30 <= hhmm < 20 * 60 + 30:
        sess_lbl = "NY OPEN (17:30–20:29 GST)"
    elif 20 * 60 + 30 <= hhmm or hhmm < 60:
        sess_lbl = "NY AFTERNOON (20:30–00:59 GST)"
    elif 12 * 60 <= hhmm < 17 * 60 + 30:
        sess_lbl = "LONDON (12:00–17:29 GST)"
    elif 4 * 60 <= hhmm < 12 * 60:
        sess_lbl = "ASIA (04:00–11:59 GST)"
    else:
        sess_lbl = "OFF HOURS (01:00–03:59 GST)"
    spread_rows_html = "".join(
        f'<div style="display:flex;justify-content:space-between;font-size:11px;padding:2px 0;border-bottom:1px solid rgba(30,58,95,0.45);">'
        f'<span style="color:#38bdf8;font-weight:600;">{escape(str(w["symbol"]))}</span>'
        f'<span style="color:#f1f5f9;">{escape(str(w.get("spread_pts", 0)))} pts <span style="color:#94a3b8;">({escape(str(w.get("spread_px", "--")))})</span></span></div>'
        for w in watchlist
    )

    # Compact System / Execution Logs HTML (bottom-right)
    recent_logs = _load_recent_system_logs(root)
    if recent_logs:
        logs_html = "".join(
            f'<div style="font-size:10.5px;padding:3px 0;border-bottom:1px solid rgba(30,58,95,0.45);line-height:1.3;">'
            f'<span style="color:#ff8c00;font-weight:700;">[{escape(it["tag"])}]</span> '
            f'<span style="color:#94a3b8;">{escape(it["ts"][11:16] if len(it["ts"]) >= 16 else "--:--")}Z</span> '
            f'<span style="color:#f1f5f9;">{escape(it["text"])}</span></div>'
            for it in recent_logs
        )
    else:
        logs_html = '<div style="font-size:11px;color:#94a3b8;">No recent guard/execution events.</div>'

    try:
        theme_css = THEME_CSS_PATH.read_text(encoding="utf-8")
    except OSError:
        theme_css = ""

    wd_badge_txt = f"● WATCHDOG: {'ARMED' if wd_armed else 'STANDBY'} ({wd_svc})"

    return f"""
    <style>
    {theme_css}
    /* Cleanly override outer shell on Rooftop Classic: single slim topbar, zero duplicate header, single-viewport 1080p fit */
    html, body {{
        background: #0b111e !important;
        background-image: none !important;
        color: #f1f5f9 !important;
        margin: 0 !important;
        padding: 0 !important;
        overflow-x: hidden !important;
    }}
    header, .app-header, .topbar, .hero-header, .page-heading, .page-header, .app-footer, .site-footer, footer {{
        display: none !important;
    }}
    .app-shell, .main-container, .page-container, .main-wrap, .content, main {{
        padding: 0 !important;
        margin: 0 !important;
        max-width: 100% !important;
        width: 100% !important;
        background: #0b111e !important;
        background-image: none !important;
    }}
    #rooftopClassicApp {{
        padding: 8px 12px !important;
        max-height: 100vh;
        box-sizing: border-box;
    }}
    #rooftopClassicApp .rt-topbar {{
        padding: 6px 12px !important;
        margin-bottom: 8px !important;
    }}
    #rooftopClassicApp .rt-card {{
        padding: 8px 10px !important;
        margin-bottom: 7px !important;
    }}
    #rooftopClassicApp .rt-card-title {{
        padding-bottom: 4px !important;
        margin-bottom: 6px !important;
    }}
    #rooftopClassicApp .rt-chart-box {{
        position: relative;
        width: 100%;
        height: clamp(290px, calc(100vh - 285px), 430px);
        background: #0b111e;
        border: 1px solid #1e3a5f;
        border-radius: 6px;
        overflow: hidden;
    }}
    </style>

    <div class="stApp" id="rooftopClassicApp">
      <!-- Single Slim Top Bar -->
      <div class="rt-topbar">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <span style="color:#ff8c00;font-weight:800;font-size:15px;">NOUFAL TRADING HQ</span>
          <span style="color:#38bdf8;">|</span>
          <span style="color:#f1f5f9;font-size:13px;font-weight:600;">ROOFTOP · CLASSIC</span>
          <a href="/command-deck" style="margin-left:8px;text-decoration:none;" class="rt-badge-orange">Command Deck ↗</a>
          <a href="/research-lab-hq" style="text-decoration:none;" class="rt-badge-blue">Lab HQ ↗</a>
        </div>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
          <span class="rt-badge-green">{escape(wd_badge_txt)}</span>
          <span class="rt-badge-orange">DEMO_ONLY = True</span>
          <span class="rt-badge-blue">DAILY: <span id="rtDailyPnl" class="{daily_cls}">{escape(_fmt_signed(daily_pnl))}</span></span>
          <span class="rt-badge-blue">TOTAL: <span id="rtTotalPnl" class="{total_cls}">{escape(_fmt_signed(total_pnl))}</span></span>
        </div>
      </div>

      <!-- Main 3-Column Dense Grid -->
      <div class="rt-grid">
        <!-- LEFT: Watchlist + Quick Access + Regime -->
        <div>
          <div class="rt-card">
            <div class="rt-card-title"><span>WATCHLIST (CLICK TO LOAD)</span><span style="color:#38bdf8;font-size:10px;">MT5 LIVE</span></div>
            <div id="rtWatchlist">{wl_html}</div>
          </div>

          <div class="rt-card">
            <div class="rt-card-title"><span>MARKET REGIME</span><span style="color:#10b981;font-size:10px;">LOG-ONLY</span></div>
            <div style="font-size:11.5px;color:#38bdf8;font-weight:600;line-height:1.45;">{escape(regime_banner)}</div>
          </div>

          <div class="rt-card">
            <div class="rt-card-title"><span>QUICK ACCESS</span></div>
            <div class="rt-quick-links">
              <a class="rt-qlink rt-qlink-primary" href="/command-deck">Command Deck</a>
              <a class="rt-qlink" href="/research-lab-hq">Lab HQ</a>
              <a class="rt-qlink" href="/live-trade">Live Trade</a>
              <a class="rt-qlink" href="/engine-popup">4-Box Pop-Up</a>
              <a class="rt-qlink" href="/research-lab">Research Lab</a>
              <a class="rt-qlink" href="/backtest">Backtest</a>
              <a class="rt-qlink" href="/reports">Reports</a>
              <a class="rt-qlink" href="/settings">Settings</a>
            </div>
          </div>

          <div class="rt-card" style="margin-bottom:0;">
            <div class="rt-card-title"><span>SESSION / UTC &amp; SPREAD</span><span id="rtClockUtc" style="color:#38bdf8;font-size:10px;">{escape(now_utc.strftime("%H:%M UTC"))}</span></div>
            <div style="font-size:11px;color:#10b981;font-weight:700;margin-bottom:4px;">{escape(sess_lbl)} · {escape(now_gst.strftime("%H:%M GST"))}</div>
            {spread_rows_html}
          </div>
        </div>

        <!-- CENTER: Live Chart + Liquidity Heatmap & Bottom Split (Rules | Leaderboard) -->
        <div>
          <div class="rt-card">
            <div class="rt-card-title">
              <span id="rtChartTitle">XAUUSDm — LIVE CHART &amp; LIQUIDITY HEATMAP</span>
              <div style="display:flex;align-items:center;gap:5px;">
                <span id="rtBidAsk" style="color:#38bdf8;font-size:11px;font-weight:600;margin-right:4px;">Bid -- / Ask --</span>
                <button type="button" class="rt-tf-btn" data-tf="M1">1M</button>
                <button type="button" class="rt-tf-btn active" data-tf="M5">5M</button>
                <button type="button" class="rt-tf-btn" data-tf="M15">15M</button>
                <button type="button" class="rt-tf-btn" data-tf="H1">1H</button>
              </div>
            </div>
            <div class="rt-chart-box">
              <canvas id="rtChartCanvas" style="width:100%;height:100%;display:block;"></canvas>
              <div id="rtChartStatus" style="position:absolute;top:6px;left:10px;font-size:10px;color:#94a3b8;pointer-events:none;">Loading live MT5 candles &amp; liquidity zones...</div>
              <div style="position:absolute;top:6px;right:72px;display:flex;gap:8px;font-size:9.5px;font-weight:700;pointer-events:none;background:rgba(11,17,30,0.75);padding:2px 6px;border-radius:4px;">
                <span style="color:#38bdf8;">— EMA12</span>
                <span style="color:#ff8c00;">— EMA200</span>
                <span style="color:#ff8c00;">■ BSL/OB-</span>
                <span style="color:#38bdf8;">■ SSL</span>
                <span style="color:#10b981;">■ FVG+/OB+</span>
                <span style="color:#ef4444;">■ FVG-</span>
              </div>
            </div>
          </div>

          <div class="rt-center-split">
            <div class="rt-card" style="margin-bottom:0;">
              <div class="rt-card-title"><span>MY RULES &amp; BOUNDARIES</span></div>
              {rules_html}
            </div>
            <div class="rt-card" style="margin-bottom:0;">
              <div class="rt-card-title"><span>LIFETIME LEADERBOARD (TOP ENGINES)</span><span style="color:#38bdf8;font-size:10px;">LIFETIME</span></div>
              {lb_html}
            </div>
          </div>
        </div>

        <!-- RIGHT: Live Open Trades + Risk Guard & Telemetry + Isolated USTECm Virtual $100 -->
        <div>
          <div class="rt-card">
            <div class="rt-card-title"><span>LIVE OPEN TRADES &amp; P&amp;L</span><span id="rtFloatTicker" style="color:#10b981;font-size:10.5px;">LIVE TICKER</span></div>
            <div id="rtOpenTradesBody">{open_trades_html}</div>
          </div>

          <div class="rt-card">
            <div class="rt-card-title"><span>RISK GUARD &amp; TELEMETRY</span><span style="color:#38bdf8;font-size:10px;">ACCT B · 473214462</span></div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;font-size:12px;">
              <div><span style="color:#94a3b8;font-size:10.5px;display:block;">Balance</span><b id="rtBalVal" style="color:#f1f5f9;">{escape(bal_txt)}</b></div>
              <div><span style="color:#94a3b8;font-size:10.5px;display:block;">Equity</span><b id="rtEqVal" style="color:#10b981;">{escape(eq_txt)}</b></div>
            </div>
            <div style="font-size:11px;color:#f1f5f9;margin-top:6px;padding-top:6px;border-top:1px solid #1e3a5f;line-height:1.5;">
              <div><span style="color:#10b981;">●</span> Opposite-Dir Guard: <b>ACTIVE</b> <span style="color:#94a3b8;">(TG Exempt)</span></div>
              <div><span style="color:#10b981;">●</span> Stagnation Harvest: <b>ACTIVE</b> <span style="color:#94a3b8;">(All 4 Magics)</span></div>
              <div><span style="color:#38bdf8;">●</span> Daily Cap: <b>4/Engine</b> <span style="color:#94a3b8;">(No Combined Cap)</span></div>
              <div style="color:#94a3b8;font-size:10.5px;margin-top:2px;">Account A (472599021): <span style="color:#ff8c00;font-weight:600;">READ-ONLY MONITOR</span></div>
            </div>
          </div>

          <div class="rt-card" style="border-color:rgba(16,185,129,0.45);">
            <div class="rt-card-title">
              <span style="color:#10b981;">USTECm VIRTUAL $100</span>
              <span style="color:#ff8c00;font-size:9.5px;">SHADOW · NO EXEC</span>
            </div>
            {v100_html}
            {scalp_strip_html}
          </div>

          <div class="rt-card" style="margin-bottom:0;">
            <div class="rt-card-title"><span>SYSTEM &amp; EXECUTION LOGS</span><span style="color:#38bdf8;font-size:10px;">RECENT</span></div>
            {logs_html}
          </div>
        </div>
      </div>
    </div>

    <script>
    (function () {{
      var activeSym = 'XAUUSDm';
      var activeTf = 'M5';
      var canvas = document.getElementById('rtChartCanvas');
      var ctx = canvas ? canvas.getContext('2d') : null;
      var lastData = null;

      function drawChart(data) {{
        if (!canvas || !ctx) return;
        var rect = canvas.getBoundingClientRect();
        var dpr = window.devicePixelRatio || 1;
        canvas.width = Math.max(300, Math.floor(rect.width * dpr));
        canvas.height = Math.max(200, Math.floor(rect.height * dpr));
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        var W = rect.width, H = rect.height;

        ctx.fillStyle = '#0b111e';
        ctx.fillRect(0, 0, W, H);

        var candles = (data && Array.isArray(data.candles)) ? data.candles : [];
        if (!candles.length) {{
          ctx.fillStyle = '#94a3b8';
          ctx.font = '12px Segoe UI, sans-serif';
          ctx.fillText('Awaiting live MT5 OHLC candles for ' + activeSym + ' (' + activeTf + ')...', 16, H / 2);
          return;
        }}

        var padL = 12, padR = 66, padT = 22, padB = 22;
        var plotW = W - padL - padR, plotH = H - padT - padB;
        var minP = Infinity, maxP = -Infinity;
        candles.forEach(function (c) {{
          if (c.low < minP) minP = c.low;
          if (c.high > maxP) maxP = c.high;
        }});
        var rng = (maxP - minP) || 1;
        minP -= rng * 0.08;
        maxP += rng * 0.08;
        var toY = function (p) {{ return padT + (1 - (p - minP) / (maxP - minP)) * plotH; }};

        // Subtle grid
        ctx.strokeStyle = 'rgba(30, 58, 95, 0.45)';
        ctx.lineWidth = 1;
        for (var g = 0; g <= 4; g++) {{
          var gy = padT + (g / 4) * plotH;
          ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(W - padR, gy); ctx.stroke();
          var pv = maxP - (g / 4) * (maxP - minP);
          ctx.fillStyle = '#94a3b8';
          ctx.font = '10px Segoe UI, sans-serif';
          ctx.fillText(pv.toFixed(activeSym.indexOf('XAU') !== -1 ? 2 : 1), W - padR + 5, gy + 3);
        }}

        // 1) Subtle semi-transparent horizontal liquidity heatmap bands behind candles (BSL/SSL)
        var liq = (data.liquidity_heatmap || (data.market_context && data.market_context.liquidity_heatmap) || []);
        var lastClosePx = candles[candles.length - 1].close;
        var drawnBsl = 0;
        var drawnSsl = 0;
        liq.slice(0, 8).forEach(function (z) {{
          var p = Number(z.price);
          if (!isFinite(p) || p < minP || p > maxP) return;
          var isBsl = String(z.side || '').toUpperCase().indexOf('BUY') !== -1;
          if (isBsl && p < lastClosePx) return;
          if (!isBsl && p > lastClosePx) return;
          var y = toY(p);
          ctx.fillStyle = isBsl ? 'rgba(255, 140, 0, 0.16)' : 'rgba(56, 189, 248, 0.16)';
          ctx.fillRect(padL, y - 6, plotW, 12);
          ctx.fillStyle = isBsl ? '#ff8c00' : '#38bdf8';
          ctx.font = 'bold 9.5px Segoe UI, sans-serif';
          ctx.fillText((isBsl ? 'BSL Pool ' : 'SSL Pool ') + p.toFixed(1), padL + 6, y - 7);
          if (isBsl) drawnBsl++; else drawnSsl++;
        }});
        // Fallback: if external H4/D1 BSL or SSL pools lie outside visible candle range (e.g. 5M/1M/USTECm),
        // render estimated intraday swing BSL (above price) & SSL (below price) independently
        if ((drawnBsl === 0 || drawnSsl === 0) && candles.length >= 12) {{
          var swingHi = -Infinity, swingLo = Infinity;
          for (var s = 0; s < candles.length - 2; s++) {{
            if (candles[s].high > swingHi) swingHi = candles[s].high;
            if (candles[s].low < swingLo) swingLo = candles[s].low;
          }}
          if (drawnBsl === 0 && isFinite(swingHi) && swingHi >= lastClosePx && swingHi >= minP && swingHi <= maxP) {{
            var yB = toY(swingHi);
            ctx.fillStyle = 'rgba(255, 140, 0, 0.16)';
            ctx.fillRect(padL, yB - 6, plotW, 12);
            ctx.fillStyle = '#ff8c00';
            ctx.font = 'bold 9.5px Segoe UI, sans-serif';
            ctx.fillText('BSL Pool ' + swingHi.toFixed(1), padL + 6, yB + 3);
          }}
          if (drawnSsl === 0 && isFinite(swingLo) && swingLo <= lastClosePx && swingLo >= minP && swingLo <= maxP) {{
            var yS = toY(swingLo);
            ctx.fillStyle = 'rgba(56, 189, 248, 0.16)';
            ctx.fillRect(padL, yS - 6, plotW, 12);
            ctx.fillStyle = '#38bdf8';
            ctx.font = 'bold 9.5px Segoe UI, sans-serif';
            ctx.fillText('SSL Pool ' + swingLo.toFixed(1), padL + 6, yS + 3);
          }}
        }}

        // 2) Active (unmitigated) script-detected Fair Value Gaps (FVG) & Order Blocks (OB) behind candles
        var step = plotW / Math.max(1, candles.length);
        var fvgs = [];
        var obs = [];
        var avgRng = candles.reduce(function (s, c) {{ return s + Math.max(0, c.high - c.low); }}, 0) / Math.max(1, candles.length);
        for (var k = 2; k < candles.length; k++) {{
          var c0 = candles[k - 2], c1 = candles[k - 1], c2 = candles[k];
          if (c0.high < c2.low) {{
            var fLo = c0.high, fHi = c2.low, filled = false;
            for (var m = k + 1; m < candles.length; m++) {{ if (candles[m].low <= fLo) {{ filled = true; break; }} }}
            if (!filled) fvgs.push({{ idx: k - 1, lo: fLo, hi: fHi, bull: true }});
          }} else if (c0.low > c2.high) {{
            var fLo2 = c2.high, fHi2 = c0.low, filled2 = false;
            for (var m2 = k + 1; m2 < candles.length; m2++) {{ if (candles[m2].high >= fHi2) {{ filled2 = true; break; }} }}
            if (!filled2) fvgs.push({{ idx: k - 1, lo: fLo2, hi: fHi2, bull: false }});
          }}
          var body1 = Math.abs(c1.close - c1.open);
          if (body1 >= avgRng * 1.15) {{
            if (c1.close > c1.open && c0.close < c0.open) {{
              var obBroken = false;
              for (var b = k; b < candles.length; b++) {{ if (candles[b].close < c0.low) {{ obBroken = true; break; }} }}
              if (!obBroken) obs.push({{ idx: k - 2, lo: c0.low, hi: c0.high, bull: true }});
            }} else if (c1.close < c1.open && c0.close > c0.open) {{
              var obBroken2 = false;
              for (var b2 = k; b2 < candles.length; b2++) {{ if (candles[b2].close > c0.high) {{ obBroken2 = true; break; }} }}
              if (!obBroken2) obs.push({{ idx: k - 2, lo: c0.low, hi: c0.high, bull: false }});
            }}
          }}
        }}
        fvgs.slice(-3).forEach(function (f) {{
          var x0 = padL + f.idx * step;
          var yTop = toY(Math.min(maxP, f.hi)), yBot = toY(Math.max(minP, f.lo));
          ctx.fillStyle = f.bull ? 'rgba(16, 185, 129, 0.12)' : 'rgba(239, 68, 68, 0.12)';
          ctx.fillRect(x0, yTop, (W - padR) - x0, Math.max(3, yBot - yTop));
          ctx.fillStyle = f.bull ? '#10b981' : '#ef4444';
          ctx.font = '9px Segoe UI, sans-serif';
          ctx.fillText(f.bull ? 'FVG+' : 'FVG-', x0 + 4, yTop + 9);
        }});
        obs.slice(-2).forEach(function (ob) {{
          var x0 = padL + ob.idx * step;
          var yTop = toY(Math.min(maxP, ob.hi)), yBot = toY(Math.max(minP, ob.lo));
          ctx.fillStyle = ob.bull ? 'rgba(16, 185, 129, 0.15)' : 'rgba(255, 140, 0, 0.15)';
          ctx.fillRect(x0, yTop, (W - padR) - x0, Math.max(4, yBot - yTop));
          ctx.fillStyle = ob.bull ? '#10b981' : '#ff8c00';
          ctx.font = 'bold 9px Segoe UI, sans-serif';
          ctx.fillText(ob.bull ? 'OB+' : 'OB-', x0 + 4, yBot - 3);
        }});

        // Candlesticks
        var bw = Math.max(2, Math.min(9, step * 0.64));
        candles.forEach(function (c, idx) {{
          var x = padL + idx * step + step * 0.5;
          var up = c.close >= c.open;
          var col = up ? '#10b981' : '#ef4444';
          ctx.strokeStyle = col;
          ctx.fillStyle = col;
          ctx.beginPath();
          ctx.moveTo(x, toY(c.high));
          ctx.lineTo(x, toY(c.low));
          ctx.stroke();
          var y1 = toY(c.open), y2 = toY(c.close);
          ctx.fillRect(x - bw / 2, Math.min(y1, y2), bw, Math.max(1.5, Math.abs(y2 - y1)));
        }});

        // 3) EMA 12 (cyan/blue #38bdf8) & EMA 200 (orange #ff8c00) computed from live MT5 OHLC series
        function calcEma(arr, period) {{
          var out = [];
          var k = 2 / (period + 1);
          var prev = arr[0].close;
          for (var e = 0; e < arr.length; e++) {{
            prev = (e === 0) ? arr[e].close : (arr[e].close * k + prev * (1 - k));
            out.push(prev);
          }}
          return out;
        }}
        function drawEmaLine(vals, color, width) {{
          ctx.strokeStyle = color;
          ctx.lineWidth = width;
          ctx.beginPath();
          for (var e = 0; e < vals.length; e++) {{
            var x = padL + e * step + step * 0.5;
            var y = toY(Math.max(minP, Math.min(maxP, vals[e])));
            if (e === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          }}
          ctx.stroke();
        }}
        drawEmaLine(calcEma(candles, 200), '#ff8c00', 1.8);
        drawEmaLine(calcEma(candles, 12), '#38bdf8', 1.5);

        // Live Bid line
        var lastC = candles[candles.length - 1];
        var livePx = Number(data.bid || (lastC && lastC.close));
        if (isFinite(livePx) && livePx >= minP && livePx <= maxP) {{
          var ly = toY(livePx);
          ctx.strokeStyle = '#38bdf8';
          ctx.setLineDash([3, 3]);
          ctx.beginPath(); ctx.moveTo(padL, ly); ctx.lineTo(W - padR, ly); ctx.stroke();
          ctx.setLineDash([]);
          ctx.fillStyle = '#38bdf8';
          ctx.fillRect(W - padR + 2, ly - 8, 60, 16);
          ctx.fillStyle = '#0b111e';
          ctx.font = 'bold 10px Segoe UI, sans-serif';
          ctx.fillText(livePx.toFixed(activeSym.indexOf('XAU') !== -1 ? 2 : 1), W - padR + 5, ly + 3);
        }}
      }}

      function loadChart() {{
        var tEl = document.getElementById('rtChartTitle');
        if (tEl) tEl.textContent = activeSym + ' — LIVE CHART & LIQUIDITY HEATMAP (' + activeTf + ')';
        fetch('/api/chart-tutor?symbol=' + encodeURIComponent(activeSym) + '&tf=' + encodeURIComponent(activeTf))
          .then(function (r) {{ return r.ok ? r.json() : null; }})
          .then(function (d) {{
            if (!d) return;
            lastData = d;
            var stEl = document.getElementById('rtChartStatus');
            if (stEl) stEl.textContent = '● LIVE MT5 · ' + activeSym + ' · ' + activeTf + ' · ' + ((d.candles || []).length) + ' bars';
            var baEl = document.getElementById('rtBidAsk');
            if (baEl && d.bid != null) baEl.textContent = 'Bid ' + d.bid + (d.ask != null ? (' / Ask ' + d.ask) : '');
            drawChart(d);
          }})
          .catch(function () {{}});
      }}

      document.querySelectorAll('.rt-watch-row').forEach(function (btn) {{
        btn.addEventListener('click', function () {{
          activeSym = this.getAttribute('data-sym') || 'XAUUSDm';
          document.querySelectorAll('.rt-watch-row').forEach(function (b) {{
            b.classList.toggle('rt-watch-active', b === btn);
          }});
          loadChart();
        }});
      }});

      document.querySelectorAll('.rt-tf-btn').forEach(function (btn) {{
        btn.addEventListener('click', function () {{
          activeTf = this.getAttribute('data-tf') || 'M5';
          document.querySelectorAll('.rt-tf-btn').forEach(function (b) {{
            b.classList.toggle('active', b === btn);
          }});
          loadChart();
        }});
      }});

      function fmtSigned(v) {{
        var n = Number(v);
        if (!isFinite(n)) return '$0.00';
        return (n >= 0 ? '+$' : '-$') + Math.abs(n).toFixed(2);
      }}
      function escJs(s) {{
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {{
          return {{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c];
        }});
      }}
      function pollLiveTicker() {{
        fetch('/api/command-deck')
          .then(function (r) {{ return r.ok ? r.json() : null; }})
          .then(function (d) {{
            if (!d) return;
            var acc = d.account || {{}};
            var balEl = document.getElementById('rtBalVal');
            var eqEl = document.getElementById('rtEqVal');
            if (balEl && acc.balance != null) balEl.textContent = '$' + Number(acc.balance).toLocaleString(undefined, {{minimumFractionDigits:2, maximumFractionDigits:2}});
            if (eqEl && acc.equity != null) eqEl.textContent = '$' + Number(acc.equity).toLocaleString(undefined, {{minimumFractionDigits:2, maximumFractionDigits:2}});
            var fp = Number(acc.floating_profit || 0);
            var ftEl = document.getElementById('rtFloatTicker');
            if (ftEl) {{
              ftEl.textContent = 'FLOAT: ' + fmtSigned(fp);
              ftEl.style.color = fp >= 0 ? '#10b981' : '#ef4444';
            }}
            var body = document.getElementById('rtOpenTradesBody');
            var pos = Array.isArray(d.positions) ? d.positions : [];
            if (body) {{
              if (!pos.length) {{
                body.innerHTML = '<div style="font-size:12px;color:#94a3b8;padding:4px 0;">No open positions on Account B.</div>';
              }} else {{
                body.innerHTML = pos.map(function (p) {{
                  var pnl = Number(p.profit || 0);
                  var cls = pnl >= 0 ? 'rt-pnl-pos' : 'rt-pnl-neg';
                  return '<div style="font-size:12px;padding:6px 0;border-bottom:1px solid #1e3a5f;">'
                    + '<div style="display:flex;justify-content:space-between;">'
                    + '<span><b style="color:#38bdf8;">' + escJs(p.symbol || '--') + '</b> '
                    + '<span style="color:#ff8c00;font-weight:700;">' + escJs(p.side || '') + '</span> '
                    + '<span style="color:#94a3b8;font-size:11px;">#' + escJs(p.magic || 0) + '</span></span>'
                    + '<span class="' + cls + '">' + fmtSigned(pnl) + '</span></div>'
                    + '<div style="color:#94a3b8;font-size:11px;margin-top:2px;">Entry: ' + escJs(p.price_open || '--')
                    + ' | SL: ' + escJs(p.sl || '--') + ' | TP: ' + escJs(p.tp || '--') + '</div></div>';
                }}).join('');
              }}
            }}
          }})
          .catch(function () {{}});
      }}

      window.addEventListener('resize', function () {{ if (lastData) drawChart(lastData); }});
      loadChart();
      pollLiveTicker();
      setInterval(loadChart, 5000);
      setInterval(pollLiveTicker, 5000);
    }})();
    </script>
    """
