"""NOUFAL Trading Headquarters — Dashboard v2.0 Rooftop Command Deck.

Clean CSS-variable Dual-Theme (Dark/Black & Light/White) read-only command deck:
  - Top Header Bar with clickable Light/Dark Theme Toggle (persisted in localStorage)
  - Top Promoted Ticker Strip: 270005 XAUUSDm_SESSION_RANGE_BO [H1] (DRY_RUN) & Account B (473214462)
    Daily Profit, Daily SL, and Weekly P&L
  - Front Row: 3 Side-by-Side Live MT5 H1 Charts:
      1. XAUUSDm · H1 Breakout (EMA 12 & 200, Order Blocks, Liquidity)
      2. BTCUSDm · H1 Range (EMA 12 & 200, S/R & Liquidity Zones)
      3. USTECm · H1 Shadow (EMA 12 & 200, SHADOW_ONLY)
  - Bottom Section:
      - Watchlist & Symbols + Active Engines status pills (270001-270005, 270006 disabled, USTECm SHADOW_ONLY)
      - Monthly Trading P&L Calendar (color-coded daily tiles, Monthly Net, Win Rate, Profitable Days, Best Day, Max SL)
      - Risk Management & Controls box (Volatility-Aware SL Cap $10-$15, Post-Harvest 60m Cooldown ACTIVE, DEMO_ONLY)
      - Collapsed secondary drawer for Major Market Levels (kept off front ticker)
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
import json
from typing import Any, Dict, List, Tuple


GST = timezone(timedelta(hours=4))
DASHBOARD_DIR = Path(__file__).resolve().parents[1]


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
            day_hi = day_lo = pdh = pdl = None
            d1 = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_D1, 0, 2)
            if d1 is not None and len(d1) >= 2:
                prev_c = float(d1[-2]["close"])
                if prev_c > 0 and bid > 0:
                    chg_pct = round(((bid - prev_c) / prev_c) * 100.0, 2)
                pdh = f"{float(d1[-2]['high']):,.{digits}f}"
                pdl = f"{float(d1[-2]['low']):,.{digits}f}"
                day_hi = f"{float(d1[-1]['high']):,.{digits}f}"
                day_lo = f"{float(d1[-1]['low']):,.{digits}f}"
            rows.append({
                "symbol": sym,
                "bid": f"{bid:,.{digits}f}" if bid > 0 else "--",
                "spread_pts": spread_pts,
                "spread_px": f"{spread_px:.{digits}f}",
                "chg": chg_pct,
                "day_hi": day_hi or "--",
                "day_lo": day_lo or "--",
                "pdh": pdh or "--",
                "pdl": pdl or "--",
                "shadow_only": sym == "USTECm",
            })
    except Exception:
        pass
    if not rows:
        rows = [
            {"symbol": "XAUUSDm", "bid": "--", "spread_pts": 0, "spread_px": "--", "chg": 0.0, "day_hi": "--", "day_lo": "--", "pdh": "--", "pdl": "--", "shadow_only": False},
            {"symbol": "BTCUSDm", "bid": "--", "spread_pts": 0, "spread_px": "--", "chg": 0.0, "day_hi": "--", "day_lo": "--", "pdh": "--", "pdl": "--", "shadow_only": False},
            {"symbol": "USTECm", "bid": "--", "spread_pts": 0, "spread_px": "--", "chg": 0.0, "day_hi": "--", "day_lo": "--", "pdh": "--", "pdl": "--", "shadow_only": True},
        ]
    return rows


def _load_account_b_metrics_and_calendars() -> Dict[str, Any]:
    """Read-only MT5 Account B summary (daily/weekly P&L, SL counts, open positions, and monthly P&L calendar)."""
    now_utc = datetime.now(timezone.utc)
    now_gst = now_utc.astimezone(GST)
    today_str = now_gst.strftime("%Y-%m-%d")
    week_cutoff_ts = int((now_utc - timedelta(days=7)).timestamp())

    bot_magics = {270001, 270002, 270003, 270004}
    magic_names = {270001: "AMD_SMC", 270002: "SR_SHIFT", 270003: "EMA_PULL12", 270004: "TG_SIGNAL"}

    res: Dict[str, Any] = {
        "balance": 0.0,
        "equity": 0.0,
        "floating_pnl": 0.0,
        "daily_pnl": 0.0,
        "daily_sl_count": 0,
        "daily_trades": 0,
        "weekly_pnl": 0.0,
        "weekly_trades": 0,
        "open_positions": [],
        "months": {},
        "default_month_key": f"{now_gst.year:04d}-{now_gst.month:02d}",
    }

    try:
        import MetaTrader5 as mt5  # type: ignore

        if mt5.terminal_info() is None:
            mt5.initialize()
        acc = mt5.account_info()
        if acc is not None:
            res["balance"] = round(float(getattr(acc, "balance", 0.0) or 0.0), 2)
            res["equity"] = round(float(getattr(acc, "equity", 0.0) or 0.0), 2)
            res["floating_pnl"] = round(float(getattr(acc, "profit", 0.0) or 0.0), 2)

        pos_list = mt5.positions_get() or []
        for p in pos_list:
            m = int(getattr(p, "magic", 0) or 0)
            res["open_positions"].append({
                "ticket": int(getattr(p, "ticket", 0) or 0),
                "symbol": str(getattr(p, "symbol", "")),
                "side": "BUY" if int(getattr(p, "type", 0) or 0) == 0 else "SELL",
                "lot": round(float(getattr(p, "volume", 0.0) or 0.0), 2),
                "engine": magic_names.get(m, str(m)),
                "entry": float(getattr(p, "price_open", 0.0) or 0.0),
                "sl": float(getattr(p, "sl", 0.0) or 0.0),
                "tp": float(getattr(p, "tp", 0.0) or 0.0),
                "pnl": round(float(getattr(p, "profit", 0.0) or 0.0) + float(getattr(p, "swap", 0.0) or 0.0), 2),
            })

        # Pull last 75 days so both current month and previous month calendars are complete
        deals = mt5.history_deals_get(now_utc - timedelta(days=75), now_utc + timedelta(minutes=5)) or []
        by_day: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"pnl": 0.0, "trades": 0, "wins": 0, "losses": 0, "sl": 0, "max_sl": 0.0})

        for d in deals:
            m = int(getattr(d, "magic", 0) or 0)
            if m not in bot_magics or int(getattr(d, "entry", -1)) not in (1, 2):
                continue
            pnl = float(getattr(d, "profit", 0.0) or 0.0) + float(getattr(d, "swap", 0.0) or 0.0) + float(getattr(d, "commission", 0.0) or 0.0)
            dts = int(getattr(d, "time", 0) or 0)
            d_gst = datetime.fromtimestamp(dts, tz=timezone.utc).astimezone(GST)
            day_key = d_gst.strftime("%Y-%m-%d")
            cmt = str(getattr(d, "comment", "") or "").lower()
            is_sl = int(getattr(d, "reason", -1)) == 4 or "[sl" in cmt

            slot = by_day[day_key]
            slot["pnl"] = round(slot["pnl"] + pnl, 2)
            slot["trades"] += 1
            if pnl > 0:
                slot["wins"] += 1
            elif pnl < 0:
                slot["losses"] += 1
                slot["max_sl"] = min(slot["max_sl"], pnl)
            if is_sl and pnl < 0:
                slot["sl"] += 1

            if day_key == today_str:
                res["daily_pnl"] = round(res["daily_pnl"] + pnl, 2)
                res["daily_trades"] += 1
                if is_sl and pnl < 0:
                    res["daily_sl_count"] += 1
            if dts >= week_cutoff_ts:
                res["weekly_pnl"] = round(res["weekly_pnl"] + pnl, 2)
                res["weekly_trades"] += 1

        # Build current month & previous month calendar structures
        cur_y, cur_m = now_gst.year, now_gst.month
        prev_y, prev_m = (cur_y - 1, 12) if cur_m == 1 else (cur_y, cur_m - 1)
        for yr, mo in ((cur_y, cur_m), (prev_y, prev_m)):
            mkey = f"{yr:04d}-{mo:02d}"
            first_wd, num_days = calendar.monthrange(yr, mo)  # Mon=0 .. Sun=6
            days_list = []
            m_net = 0.0
            m_trades = 0
            m_wins = 0
            prof_days = 0
            best_day = 0.0
            max_sl = 0.0
            for day_num in range(1, num_days + 1):
                dk = f"{yr:04d}-{mo:02d}-{day_num:02d}"
                st = by_day.get(dk)
                if st and st["trades"] > 0:
                    dpnl = round(float(st["pnl"]), 2)
                    m_net = round(m_net + dpnl, 2)
                    m_trades += st["trades"]
                    m_wins += st["wins"]
                    if dpnl > 0:
                        prof_days += 1
                    if dpnl > best_day:
                        best_day = dpnl
                    if st["max_sl"] < max_sl:
                        max_sl = round(st["max_sl"], 2)
                    days_list.append({
                        "day": day_num,
                        "date": dk,
                        "pnl": dpnl,
                        "trades": st["trades"],
                        "sl": st["sl"],
                    })
                else:
                    days_list.append({"day": day_num, "date": dk, "pnl": None, "trades": 0, "sl": 0})
            wr = round((m_wins / m_trades * 100.0), 1) if m_trades else 0.0
            res["months"][mkey] = {
                "label": datetime(yr, mo, 1).strftime("%B %Y"),
                "first_weekday": first_wd,
                "days": days_list,
                "monthly_net": m_net,
                "trades": m_trades,
                "win_rate_pct": wr,
                "profitable_days": prof_days,
                "best_day": round(best_day, 2),
                "max_sl": round(max_sl, 2),
            }
        # If current month has 0 trades so far (e.g. Jan 1-2 holiday), default view to previous active month
        cur_key = f"{cur_y:04d}-{cur_m:02d}"
        prev_key = f"{prev_y:04d}-{prev_m:02d}"
        if res["months"].get(cur_key, {}).get("trades", 0) == 0 and res["months"].get(prev_key, {}).get("trades", 0) > 0:
            res["default_month_key"] = prev_key
    except Exception:
        pass

    return res


def _fmt_signed(val: float) -> str:
    return f"+${abs(val):,.2f}" if val >= 0 else f"-${abs(val):,.2f}"


def render() -> str:
    root = _tradingbot_root()
    status = _load_bot_status()
    watchlist = _load_watchlist_live()
    acc_b = _load_account_b_metrics_and_calendars()

    wd = _read_json_safe(root / "manager" / "watchdog_status.json")
    wd_state = str(wd.get("status") or "ARMED").upper()
    demo_only = bool(wd.get("demo_only", True))

    p270005 = _read_json_safe(root / "manager" / "mtf_session_range_worker_status.json")
    p27_mode = str(p270005.get("mode") or "DRY_RUN_LOG_ONLY").replace("_LOG_ONLY", "")
    p27_sig = str((p270005.get("signal_snapshot") or {}).get("status") or "WAIT")
    t4_doc = _read_json_safe(root / "manager" / "modules" / "research_lab" / "reports" / "top4_shadow_comparison_latest.json")
    t4_first = (t4_doc.get("engines") or [{}])[0] if isinstance(t4_doc.get("engines"), list) and t4_doc.get("engines") else {}
    t4_cap100 = ((t4_first.get("capitals") or {}).get("100") or {}) if isinstance(t4_first, dict) else {}
    p27_daily_pnl = float((t4_cap100.get("daily") or {}).get("pnl_usd") or 0.0)
    p27_daily_sl = int((t4_cap100.get("daily") or {}).get("sl") or 0)
    p27_weekly_pnl = float((t4_cap100.get("weekly") or {}).get("pnl_usd") or 0.0)
    p27_weekly_trades = int((t4_cap100.get("weekly") or {}).get("trades") or 0)

    regime_doc = _read_json_safe(root / "manager" / "modules" / "research_lab" / "reports" / "regime_router_latest.json")
    regime_banner = str(regime_doc.get("banner_text") or "REGIME: XAU CHOP · BTC CHOP")

    cal_json = json.dumps(
        {
            "months": acc_b.get("months") or {},
            "default_month_key": acc_b.get("default_month_key") or "",
        },
        default=str,
    ).replace("</", "<\\/")

    wl_rows_html = []
    for item in watchlist:
        chg = float(item.get("chg") or 0.0)
        chg_cls = "rt-pos" if chg >= 0 else "rt-neg"
        sh_tag = '<span class="rt-pill-blue">SHADOW</span>' if item.get("shadow_only") else '<span class="rt-pill-green">LIVE</span>'
        wl_rows_html.append(
            f'<div class="rt-wl-row">'
            f'<div><strong>{escape(str(item["symbol"]))}</strong> {sh_tag}<div class="rt-sub">Sprd: {escape(str(item["spread_px"]))} ({int(item["spread_pts"])} pts)</div></div>'
            f'<div style="text-align:right;"><div class="rt-price">{escape(str(item["bid"]))}</div><div class="{chg_cls}" style="font-size:11px;">{chg:+.2f}%</div></div>'
            f'</div>'
        )

    levels_drawer_html = []
    for item in watchlist:
        levels_drawer_html.append(
            f'<div class="rt-lvl-box">'
            f'<div class="rt-lvl-sym">{escape(str(item["symbol"]))}</div>'
            f'<div>Day: <strong>{escape(str(item["day_lo"]))}</strong> – <strong>{escape(str(item["day_hi"]))}</strong></div>'
            f'<div>PDH: <strong>{escape(str(item["pdh"]))}</strong> · PDL: <strong>{escape(str(item["pdl"]))}</strong></div>'
            f'</div>'
        )

    open_pos_list = acc_b.get("open_positions") or []
    if open_pos_list:
        open_pos_html = "".join(
            f'<div class="rt-pos-row">'
            f'<div><strong>{escape(str(p["symbol"]))}</strong> <span class="{"rt-pos" if p["side"] == "BUY" else "rt-neg"}">{escape(str(p["side"]))}</span> {p["lot"]:.2f}L · <span class="rt-sub">{escape(str(p["engine"]))}</span></div>'
            f'<div class="{"rt-pos" if p["pnl"] >= 0 else "rt-neg"}" style="font-weight:800;">{_fmt_signed(float(p["pnl"]))}</div>'
            f'</div>'
            for p in open_pos_list
        )
    else:
        open_pos_html = '<div class="rt-sub" style="padding:4px 0;">0 open positions on Account B (473214462).</div>'

    b_daily_cls = "rt-pos" if acc_b["daily_pnl"] >= 0 else "rt-neg"
    b_weekly_cls = "rt-pos" if acc_b["weekly_pnl"] >= 0 else "rt-neg"
    p27_d_cls = "rt-pos" if p27_daily_pnl >= 0 else "rt-neg"
    p27_w_cls = "rt-pos" if p27_weekly_pnl >= 0 else "rt-neg"

    return f"""
<style>
  :root, [data-theme="dark"] {{
    --rt-bg: #080b12;
    --rt-surface: #0f1522;
    --rt-card: #121a2b;
    --rt-card2: #0b111d;
    --rt-border: rgba(148, 163, 184, 0.16);
    --rt-border-strong: rgba(255, 140, 0, 0.35);
    --rt-text: #f1f5f9;
    --rt-muted: #94a3b8;
    --rt-orange: #ff8c00;
    --rt-green: #10b981;
    --rt-blue: #38bdf8;
    --rt-red: #ef4444;
    --rt-chart-bg: #090e18;
    --rt-grid: rgba(148, 163, 184, 0.12);
    --rt-tile-pos-bg: rgba(16, 185, 129, 0.16);
    --rt-tile-neg-bg: rgba(239, 68, 68, 0.16);
    --rt-tile-flat-bg: rgba(148, 163, 184, 0.06);
    --rt-shadow: 0 10px 30px rgba(0, 0, 0, 0.42);
  }}
  [data-theme="light"] {{
    --rt-bg: #f3f6fb;
    --rt-surface: #ffffff;
    --rt-card: #ffffff;
    --rt-card2: #f8fafc;
    --rt-border: #d8e1ee;
    --rt-border-strong: rgba(217, 119, 6, 0.45);
    --rt-text: #0f172a;
    --rt-muted: #475569;
    --rt-orange: #d97706;
    --rt-green: #059669;
    --rt-blue: #0284c7;
    --rt-red: #dc2626;
    --rt-chart-bg: #fbfdff;
    --rt-grid: rgba(15, 23, 42, 0.09);
    --rt-tile-pos-bg: rgba(5, 150, 105, 0.13);
    --rt-tile-neg-bg: rgba(220, 38, 38, 0.12);
    --rt-tile-flat-bg: #f1f5f9;
    --rt-shadow: 0 6px 20px rgba(15, 23, 42, 0.06);
  }}

  body.rooftop-classic-mode {{
    background: var(--rt-bg) !important;
    color: var(--rt-text) !important;
    transition: background 0.2s ease, color 0.2s ease;
  }}
  body.rooftop-classic-mode .page-header,
  body.rooftop-classic-mode .hero-banner,
  body.rooftop-classic-mode .app-footer {{ display: none !important; }}
  body.rooftop-classic-mode .main-content,
  body.rooftop-classic-mode .container {{
    max-width: 100% !important;
    padding: 8px 14px 14px !important;
    margin: 0 !important;
  }}

  .rt2-wrap {{
    display: flex;
    flex-direction: column;
    gap: 10px;
    color: var(--rt-text);
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
  }}

  /* Top Header Bar */
  .rt2-header {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    background: var(--rt-card);
    border: 1px solid var(--rt-border);
    border-left: 4px solid var(--rt-orange);
    border-radius: 10px;
    padding: 8px 14px;
    box-shadow: var(--rt-shadow);
  }}
  .rt2-brand {{ display: flex; align-items: center; gap: 10px; font-weight: 800; font-size: 14px; }}
  .rt2-brand span.ver {{
    font-size: 10px; padding: 2px 7px; border-radius: 999px;
    background: rgba(255, 140, 0, 0.16); color: var(--rt-orange); border: 1px solid var(--rt-border-strong);
  }}
  .rt2-controls {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
  .rt2-btn {{
    background: var(--rt-card2);
    color: var(--rt-text);
    border: 1px solid var(--rt-border);
    border-radius: 8px;
    padding: 5px 11px;
    font-size: 11.5px;
    font-weight: 700;
    cursor: pointer;
    text-decoration: none;
    transition: all 0.15s ease;
  }}
  .rt2-btn:hover {{ border-color: var(--rt-orange); color: var(--rt-orange); }}
  .rt2-theme-btn {{
    background: rgba(255, 140, 0, 0.14);
    border: 1px solid var(--rt-border-strong);
    color: var(--rt-orange);
  }}

  /* Promoted Ticker Strip */
  .rt2-ticker {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }}
  .rt2-tick-card {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    background: var(--rt-card);
    border: 1px solid var(--rt-border);
    border-radius: 10px;
    padding: 8px 14px;
    font-size: 12px;
    box-shadow: var(--rt-shadow);
  }}
  .rt2-tick-card.promoted {{ border-left: 3px solid var(--rt-orange); }}
  .rt2-tick-card.accountb {{ border-left: 3px solid var(--rt-green); }}
  .rt2-tick-stats {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }}

  /* 3-Chart Front Row */
  .rt2-charts-row {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
  }}
  .rt2-card {{
    background: var(--rt-card);
    border: 1px solid var(--rt-border);
    border-radius: 10px;
    padding: 10px 12px;
    box-shadow: var(--rt-shadow);
    display: flex;
    flex-direction: column;
    min-width: 0;
  }}
  .rt2-card-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
    padding-bottom: 6px;
    margin-bottom: 6px;
    border-bottom: 1px solid var(--rt-border);
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.4px;
    text-transform: uppercase;
    color: var(--rt-orange);
  }}
  .rt2-chart-box {{
    position: relative;
    height: 240px;
    background: var(--rt-chart-bg);
    border: 1px solid var(--rt-border);
    border-radius: 8px;
    overflow: hidden;
  }}
  .rt2-chart-box canvas {{ width: 100%; height: 100%; display: block; }}
  .rt2-chart-meta {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 10.5px;
    color: var(--rt-muted);
    margin-top: 5px;
  }}

  /* Bottom 3-Column Section */
  .rt2-bottom-grid {{
    display: grid;
    grid-template-columns: 1.05fr 1.45fr 1.05fr;
    gap: 10px;
  }}
  .rt-wl-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 8px;
    border-radius: 7px;
    background: var(--rt-card2);
    border: 1px solid var(--rt-border);
    margin-bottom: 6px;
    font-size: 12px;
  }}
  .rt-price {{ font-weight: 800; font-size: 13px; color: var(--rt-text); }}
  .rt-sub {{ font-size: 10.5px; color: var(--rt-muted); }}
  .rt-pos {{ color: var(--rt-green); font-weight: 700; }}
  .rt-neg {{ color: var(--rt-red); font-weight: 700; }}

  .rt-pill-green, .rt-pill-orange, .rt-pill-blue, .rt-pill-muted {{
    display: inline-block;
    padding: 2px 7px;
    border-radius: 999px;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.3px;
  }}
  .rt-pill-green {{ background: rgba(16, 185, 129, 0.16); color: var(--rt-green); border: 1px solid rgba(16, 185, 129, 0.4); }}
  .rt-pill-orange {{ background: rgba(255, 140, 0, 0.16); color: var(--rt-orange); border: 1px solid rgba(255, 140, 0, 0.4); }}
  .rt-pill-blue {{ background: rgba(56, 189, 248, 0.16); color: var(--rt-blue); border: 1px solid rgba(56, 189, 248, 0.4); }}
  .rt-pill-muted {{ background: var(--rt-tile-flat-bg); color: var(--rt-muted); border: 1px solid var(--rt-border); }}

  .rt2-pills-wrap {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }}

  /* Monthly P&L Calendar */
  .rt2-cal-kpis {{
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 6px;
    margin-bottom: 8px;
  }}
  .rt2-cal-kpi {{
    background: var(--rt-card2);
    border: 1px solid var(--rt-border);
    border-radius: 7px;
    padding: 5px 7px;
    text-align: center;
  }}
  .rt2-cal-kpi small {{ display: block; font-size: 9.5px; color: var(--rt-muted); text-transform: uppercase; }}
  .rt2-cal-kpi strong {{ font-size: 12px; }}
  .rt2-cal-grid {{
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 4px;
  }}
  .rt2-cal-dow {{ text-align: center; font-size: 9.5px; font-weight: 800; color: var(--rt-muted); padding: 2px 0; }}
  .rt2-cal-cell {{
    min-height: 40px;
    border-radius: 6px;
    border: 1px solid var(--rt-border);
    background: var(--rt-tile-flat-bg);
    padding: 3px 4px;
    font-size: 10px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .rt2-cal-cell.pos {{ background: var(--rt-tile-pos-bg); border-color: rgba(16, 185, 129, 0.45); }}
  .rt2-cal-cell.neg {{ background: var(--rt-tile-neg-bg); border-color: rgba(239, 68, 68, 0.45); }}
  .rt2-cal-cell .dnum {{ font-size: 9.5px; color: var(--rt-muted); font-weight: 700; }}
  .rt2-cal-cell .dpnl {{ font-size: 10px; font-weight: 800; }}

  /* Risk & Open Pos */
  .rt2-risk-item {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 8px;
    border-radius: 7px;
    background: var(--rt-card2);
    border: 1px solid var(--rt-border);
    margin-bottom: 5px;
    font-size: 11.5px;
  }}
  .rt-pos-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 5px 8px;
    border-radius: 6px;
    background: var(--rt-card2);
    border: 1px solid var(--rt-border);
    margin-bottom: 4px;
    font-size: 11.5px;
  }}

  /* Collapsed Major Market Levels Drawer */
  .rt2-drawer {{
    background: var(--rt-card);
    border: 1px solid var(--rt-border);
    border-radius: 10px;
    padding: 8px 14px;
    font-size: 12px;
  }}
  .rt2-drawer summary {{
    cursor: pointer;
    font-weight: 700;
    color: var(--rt-muted);
    user-select: none;
  }}
  .rt2-levels-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 8px;
    margin-top: 8px;
  }}
  .rt-lvl-box {{
    background: var(--rt-card2);
    border: 1px solid var(--rt-border);
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 11.5px;
  }}
  .rt-lvl-sym {{ font-weight: 800; color: var(--rt-orange); margin-bottom: 3px; }}

  @media (max-width: 1180px) {{
    .rt2-charts-row, .rt2-bottom-grid, .rt2-ticker {{ grid-template-columns: 1fr; }}
  }}
</style>

<div class="rt2-wrap" id="rtRoot" data-theme="dark">
  <!-- TOP HEADER BAR WITH DUAL THEME TOGGLE -->
  <div class="rt2-header">
    <div class="rt2-brand">
      <span style="color:var(--rt-orange);">NOUFAL TRADING HQ</span>
      <span style="color:var(--rt-muted);">|</span>
      <span>ROOFTOP COMMAND DECK</span>
      <span class="ver">v2.0</span>
      <span class="rt-pill-green">● WATCHDOG: {escape(wd_state)}</span>
      <span class="rt-pill-orange">DEMO_ONLY = {str(demo_only)}</span>
    </div>
    <div class="rt2-controls">
      <a class="rt2-btn" href="/command-deck">Command Deck</a>
      <a class="rt2-btn" href="/shadow-engines">Shadow Engines</a>
      <a class="rt2-btn" href="/research-lab">Research Lab</a>
      <a class="rt2-btn" href="/reports">Reports</a>
      <button type="button" class="rt2-btn rt2-theme-btn" id="rtThemeToggle" title="Switch Dark / Light Theme">☀ Light Mode</button>
    </div>
  </div>

  <!-- PROMOTED 270005 & ACCOUNT B TICKER STRIP -->
  <div class="rt2-ticker">
    <div class="rt2-tick-card promoted">
      <div>
        <strong style="color:var(--rt-orange);">270005</strong> · <strong>XAUUSDm_SESSION_RANGE_BO [H1]</strong>
        <span class="rt-pill-orange" style="margin-left:4px;">{escape(p27_mode)} · {escape(p27_sig)}</span>
      </div>
      <div class="rt2-tick-stats">
        <span>Daily Profit: <strong class="{p27_d_cls}">{_fmt_signed(p27_daily_pnl)}</strong></span>
        <span>Daily SL: <strong>{p27_daily_sl}</strong></span>
        <span>Weekly P&amp;L: <strong class="{p27_w_cls}">{_fmt_signed(p27_weekly_pnl)}</strong> <span class="rt-sub">({p27_weekly_trades}T)</span></span>
      </div>
    </div>
    <div class="rt2-tick-card accountb">
      <div>
        <strong style="color:var(--rt-green);">ACCOUNT B (473214462)</strong>
        <span class="rt-pill-blue" style="margin-left:4px;">BAL ${acc_b["balance"]:,.2f} · EQ ${acc_b["equity"]:,.2f}</span>
      </div>
      <div class="rt2-tick-stats">
        <span>Daily Profit: <strong class="{b_daily_cls}">{_fmt_signed(acc_b["daily_pnl"])}</strong></span>
        <span>Daily SL: <strong>{acc_b["daily_sl_count"]}</strong></span>
        <span>Weekly P&amp;L: <strong class="{b_weekly_cls}">{_fmt_signed(acc_b["weekly_pnl"])}</strong> <span class="rt-sub">({acc_b["weekly_trades"]}T)</span></span>
      </div>
    </div>
  </div>

  <!-- 3 SIDE-BY-SIDE LIVE MT5 H1 CHARTS -->
  <div class="rt2-charts-row">
    <div class="rt2-card">
      <div class="rt2-card-head">
        <span>XAUUSDm · H1 Breakout</span>
        <span style="font-size:10px;color:var(--rt-muted);">EMA 12 / 200 · OB</span>
      </div>
      <div class="rt2-chart-box"><canvas id="chartXau"></canvas></div>
      <div class="rt2-chart-meta">
        <span id="metaXau">Loading live MT5 H1…</span>
        <span><span style="color:var(--rt-blue);">━ EMA12</span> · <span style="color:var(--rt-orange);">━ EMA200</span> · OB</span>
      </div>
    </div>
    <div class="rt2-card">
      <div class="rt2-card-head">
        <span>BTCUSDm · H1 Range</span>
        <span style="font-size:10px;color:var(--rt-muted);">EMA 12 / 200 · S/R &amp; Liq</span>
      </div>
      <div class="rt2-chart-box"><canvas id="chartBtc"></canvas></div>
      <div class="rt2-chart-meta">
        <span id="metaBtc">Loading live MT5 H1…</span>
        <span><span style="color:var(--rt-blue);">━ EMA12</span> · <span style="color:var(--rt-orange);">━ EMA200</span> · BSL/SSL</span>
      </div>
    </div>
    <div class="rt2-card">
      <div class="rt2-card-head">
        <span>USTECm · H1 Shadow</span>
        <span class="rt-pill-blue">SHADOW ONLY</span>
      </div>
      <div class="rt2-chart-box"><canvas id="chartUstec"></canvas></div>
      <div class="rt2-chart-meta">
        <span id="metaUstec">Loading live MT5 H1…</span>
        <span><span style="color:var(--rt-blue);">━ EMA12</span> · <span style="color:var(--rt-orange);">━ EMA200</span></span>
      </div>
    </div>
  </div>

  <!-- BOTTOM DASHBOARD SECTION -->
  <div class="rt2-bottom-grid">
    <!-- 1. Watchlist & Active Engines -->
    <div class="rt2-card">
      <div class="rt2-card-head">
        <span>Watchlist &amp; Active Engines</span>
        <span class="rt-pill-green">6/6 LIVE</span>
      </div>
      {''.join(wl_rows_html)}
      <div class="rt-sub" style="margin-top:6px;font-weight:700;text-transform:uppercase;">Engine Status Pills</div>
      <div class="rt2-pills-wrap">
        <span class="rt-pill-green">270001 AMD_SMC · LIVE</span>
        <span class="rt-pill-green">270002 SR_SHIFT · LIVE</span>
        <span class="rt-pill-green">270003 EMA_PULL12 · LIVE</span>
        <span class="rt-pill-green">270004 TG_SIGNAL · LIVE</span>
        <span class="rt-pill-orange">270005 SR_BO H1 · DRY_RUN</span>
        <span class="rt-pill-muted">270006 · DISABLED</span>
        <span class="rt-pill-blue">USTECm · SHADOW_ONLY</span>
      </div>
    </div>

    <!-- 2. Monthly Trading P&L Calendar -->
    <div class="rt2-card">
      <div class="rt2-card-head">
        <span>Monthly Trading P&amp;L Calendar · <span id="calMonthTitle">--</span></span>
        <div id="calMonthBtns" style="display:flex;gap:4px;"></div>
      </div>
      <div class="rt2-cal-kpis" id="calKpis"></div>
      <div class="rt2-cal-grid" id="calGrid"></div>
    </div>

    <!-- 3. Risk Management & Controls + Open Positions -->
    <div class="rt2-card">
      <div class="rt2-card-head">
        <span>Risk Management &amp; Controls</span>
        <span class="rt-pill-green">PROTECTED</span>
      </div>
      <div class="rt2-risk-item"><span>Volatility-Aware SL Cap (XAU)</span><strong style="color:var(--rt-orange);">$10–$15 (ATR)</strong></div>
      <div class="rt2-risk-item"><span>Post-Harvest 60m Cooldown</span><span class="rt-pill-green">ACTIVE</span></div>
      <div class="rt2-risk-item"><span>Execution Safety Mode</span><span class="rt-pill-orange">DEMO_ONLY (Mode=0)</span></div>
      <div class="rt2-risk-item"><span>Account A (472599021)</span><span class="rt-pill-muted">READ-ONLY</span></div>
      <div class="rt2-risk-item"><span>TG_SIGNAL R:R Guard</span><strong style="color:var(--rt-blue);">&gt;= 1.5R · Chase Guard</strong></div>
      <div class="rt-sub" style="margin:6px 0 4px;font-weight:700;text-transform:uppercase;">Live Open Positions ({len(open_pos_list)})</div>
      {open_pos_html}
    </div>
  </div>

  <!-- COLLAPSED SECONDARY DRAWER FOR MAJOR MARKET LEVELS -->
  <details class="rt2-drawer">
    <summary>Major Market Levels &amp; Regime Reference (Moved off front ticker — click to expand) · {escape(regime_banner)}</summary>
    <div class="rt2-levels-grid">
      {''.join(levels_drawer_html)}
    </div>
  </details>
</div>

<script>
(function () {{
  const THEME_KEY = 'noufal_rooftop_theme';
  const rootEl = document.getElementById('rtRoot');
  const toggleBtn = document.getElementById('rtThemeToggle');
  const CAL_DATA = {cal_json};
  const CHART_CACHE = {{}};

  function applyTheme(theme) {{
    const t = (theme === 'light') ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', t);
    if (rootEl) rootEl.setAttribute('data-theme', t);
    try {{ localStorage.setItem(THEME_KEY, t); }} catch (e) {{}}
    if (toggleBtn) toggleBtn.textContent = (t === 'light') ? '🌙 Dark Mode' : '☀ Light Mode';
    redrawAllCharts();
  }}

  const savedTheme = (function () {{
    try {{ return localStorage.getItem(THEME_KEY) || 'dark'; }} catch (e) {{ return 'dark'; }}
  }})();

  if (toggleBtn) {{
    toggleBtn.addEventListener('click', function () {{
      const cur = document.documentElement.getAttribute('data-theme') || 'dark';
      applyTheme(cur === 'dark' ? 'light' : 'dark');
    }});
  }}

  function calcEma(candles, period) {{
    const out = [];
    const k = 2 / (period + 1);
    let prev = Number(candles[0].close);
    for (let i = 0; i < candles.length; i++) {{
      const c = Number(candles[i].close);
      prev = (i === 0) ? c : (c * k + prev * (1 - k));
      out.push(prev);
    }}
    return out;
  }}

  function drawChart(canvasId, metaId, data, mode) {{
    const canvas = document.getElementById(canvasId);
    const metaEl = document.getElementById(metaId);
    if (!canvas || !data || !Array.isArray(data.candles) || !data.candles.length) return;
    const candles = data.candles.slice(-68);
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const cs = getComputedStyle(rootEl);
    const bg = cs.getPropertyValue('--rt-chart-bg').trim() || '#090e18';
    const grid = cs.getPropertyValue('--rt-grid').trim() || 'rgba(148,163,184,0.12)';
    const muted = cs.getPropertyValue('--rt-muted').trim() || '#94a3b8';
    const orange = cs.getPropertyValue('--rt-orange').trim() || '#ff8c00';
    const blue = cs.getPropertyValue('--rt-blue').trim() || '#38bdf8';
    const green = cs.getPropertyValue('--rt-green').trim() || '#10b981';
    const red = cs.getPropertyValue('--rt-red').trim() || '#ef4444';

    const W = rect.width, H = rect.height;
    const padL = 8, padR = 54, padT = 12, padB = 18;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    let minP = Infinity, maxP = -Infinity;
    candles.forEach(c => {{
      if (c.low < minP) minP = c.low;
      if (c.high > maxP) maxP = c.high;
    }});
    const pad = Math.max((maxP - minP) * 0.08, 0.5);
    minP -= pad; maxP += pad;
    const toY = p => padT + ((maxP - p) / Math.max(1e-9, maxP - minP)) * plotH;

    // Horizontal grid + price labels
    ctx.strokeStyle = grid;
    ctx.lineWidth = 1;
    ctx.font = '9.5px Segoe UI, sans-serif';
    for (let g = 0; g <= 4; g++) {{
      const gy = padT + (g / 4) * plotH;
      ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(W - padR, gy); ctx.stroke();
      const pv = maxP - (g / 4) * (maxP - minP);
      ctx.fillStyle = muted;
      ctx.fillText(pv.toFixed(data.symbol && data.symbol.indexOf('XAU') !== -1 ? 1 : 0), W - padR + 4, gy + 3);
    }}

    const lastClose = candles[candles.length - 1].close;

    // Liquidity bands (BSL/SSL) for XAU & BTC
    if (mode === 'xau' || mode === 'btc') {{
      const liq = data.liquidity_heatmap || (data.market_context && data.market_context.liquidity_heatmap) || [];
      liq.slice(0, 6).forEach(z => {{
        const p = Number(z.price);
        if (!isFinite(p) || p < minP || p > maxP) return;
        const isBsl = String(z.side || '').toUpperCase().indexOf('BUY') !== -1;
        if (isBsl && p < lastClose) return;
        if (!isBsl && p > lastClose) return;
        const y = toY(p);
        ctx.fillStyle = isBsl ? 'rgba(255, 140, 0, 0.14)' : 'rgba(56, 189, 248, 0.14)';
        ctx.fillRect(padL, y - 5, plotW, 10);
        ctx.fillStyle = isBsl ? orange : blue;
        ctx.fillText((isBsl ? 'BSL ' : 'SSL ') + p.toFixed(1), padL + 4, y - 6);
      }});
    }}

    const step = plotW / Math.max(1, candles.length);

    // Order Blocks for XAU
    if (mode === 'xau') {{
      const avgRng = candles.reduce((s, c) => s + Math.max(0, c.high - c.low), 0) / Math.max(1, candles.length);
      for (let k = 2; k < candles.length - 1; k++) {{
        const c0 = candles[k - 1], c1 = candles[k];
        if (Math.abs(c1.close - c1.open) >= avgRng * 1.2) {{
          const isBullOb = c1.close > c1.open && c0.close < c0.open;
          const isBearOb = c1.close < c1.open && c0.close > c0.open;
          if (isBullOb || isBearOb) {{
            const x0 = padL + (k - 1) * step;
            const yTop = toY(c0.high), yBot = toY(c0.low);
            ctx.fillStyle = isBullOb ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)';
            ctx.fillRect(x0, yTop, (W - padR) - x0, Math.max(4, yBot - yTop));
          }}
        }}
      }}
    }}

    // Candlesticks
    const bodyW = Math.max(2, step * 0.6);
    candles.forEach((c, idx) => {{
      const x = padL + idx * step + step * 0.5;
      const bull = c.close >= c.open;
      const clr = bull ? green : red;
      ctx.strokeStyle = clr;
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(x, toY(c.high)); ctx.lineTo(x, toY(c.low)); ctx.stroke();
      const yO = toY(c.open), yC = toY(c.close);
      ctx.fillStyle = clr;
      ctx.fillRect(x - bodyW / 2, Math.min(yO, yC), bodyW, Math.max(1.5, Math.abs(yC - yO)));
    }});

    // EMA 200 & EMA 12
    const drawLine = (vals, color, lw) => {{
      ctx.strokeStyle = color; ctx.lineWidth = lw; ctx.beginPath();
      vals.forEach((v, idx) => {{
        const x = padL + idx * step + step * 0.5;
        const y = toY(Math.max(minP, Math.min(maxP, v)));
        if (idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }});
      ctx.stroke();
    }};
    drawLine(calcEma(candles, 200), orange, 1.8);
    drawLine(calcEma(candles, 12), blue, 1.5);

    if (metaEl) {{
      metaEl.textContent = 'Live H1 · Bid ' + Number(data.bid || lastClose).toFixed(2) + ' · ' + candles.length + ' bars';
    }}
  }}

  const CHARTS = [
    {{ sym: 'XAUUSDm', canvasId: 'chartXau', metaId: 'metaXau', mode: 'xau' }},
    {{ sym: 'BTCUSDm', canvasId: 'chartBtc', metaId: 'metaBtc', mode: 'btc' }},
    {{ sym: 'USTECm',  canvasId: 'chartUstec', metaId: 'metaUstec', mode: 'ustec' }}
  ];

  function redrawAllCharts() {{
    CHARTS.forEach(cfg => {{
      if (CHART_CACHE[cfg.sym]) drawChart(cfg.canvasId, cfg.metaId, CHART_CACHE[cfg.sym], cfg.mode);
    }});
  }}

  function loadAllCharts() {{
    CHARTS.forEach(cfg => {{
      fetch('/api/chart-tutor?symbol=' + encodeURIComponent(cfg.sym) + '&tf=H1')
        .then(r => r.ok ? r.json() : null)
        .then(d => {{
          if (!d) return;
          CHART_CACHE[cfg.sym] = d;
          drawChart(cfg.canvasId, cfg.metaId, d, cfg.mode);
        }})
        .catch(() => {{}});
    }});
  }}

  // Monthly P&L Calendar Renderer
  const monthsMap = CAL_DATA.months || {{}};
  const monthKeys = Object.keys(monthsMap).sort().reverse();
  let activeMonth = CAL_DATA.default_month_key || monthKeys[0] || '';

  function fmtUsd(v) {{
    const n = Number(v || 0);
    return (n >= 0 ? '+$' : '-$') + Math.abs(n).toFixed(2);
  }}

  function renderCalendar() {{
    const m = monthsMap[activeMonth];
    const titleEl = document.getElementById('calMonthTitle');
    const btnsEl = document.getElementById('calMonthBtns');
    const kpisEl = document.getElementById('calKpis');
    const gridEl = document.getElementById('calGrid');
    if (btnsEl) {{
      btnsEl.innerHTML = monthKeys.map(k => {{
        const on = k === activeMonth;
        return '<button type="button" class="rt2-btn" data-mk="' + k + '" style="padding:2px 7px;font-size:10px;' + (on ? 'border-color:var(--rt-orange);color:var(--rt-orange);' : '') + '">' + (monthsMap[k].label || k) + '</button>';
      }}).join('');
      btnsEl.querySelectorAll('button').forEach(b => b.addEventListener('click', () => {{
        activeMonth = b.getAttribute('data-mk');
        renderCalendar();
      }}));
    }}
    if (!m) {{
      if (gridEl) gridEl.innerHTML = '<div class="rt-sub">No monthly deal history available.</div>';
      return;
    }}
    if (titleEl) titleEl.textContent = m.label || activeMonth;
    if (kpisEl) {{
      const netCls = m.monthly_net >= 0 ? 'rt-pos' : 'rt-neg';
      kpisEl.innerHTML =
        '<div class="rt2-cal-kpi"><small>Monthly Net</small><strong class="' + netCls + '">' + fmtUsd(m.monthly_net) + '</strong></div>'
        + '<div class="rt2-cal-kpi"><small>Win Rate</small><strong>' + Number(m.win_rate_pct || 0).toFixed(1) + '%</strong></div>'
        + '<div class="rt2-cal-kpi"><small>Profit Days</small><strong class="rt-pos">' + (m.profitable_days || 0) + '</strong></div>'
        + '<div class="rt2-cal-kpi"><small>Best Day</small><strong class="rt-pos">' + fmtUsd(m.best_day) + '</strong></div>'
        + '<div class="rt2-cal-kpi"><small>Max SL</small><strong class="rt-neg">' + fmtUsd(m.max_sl) + '</strong></div>';
    }}
    if (gridEl) {{
      const dows = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(d => '<div class="rt2-cal-dow">' + d + '</div>').join('');
      const blanks = Array.from({{ length: m.first_weekday || 0 }}).map(() => '<div></div>').join('');
      const cells = (m.days || []).map(d => {{
        if (!d.trades) {{
          return '<div class="rt2-cal-cell"><span class="dnum">' + d.day + '</span><span class="rt-sub">--</span></div>';
        }}
        const cls = d.pnl >= 0 ? 'pos' : 'neg';
        const pcls = d.pnl >= 0 ? 'rt-pos' : 'rt-neg';
        return '<div class="rt2-cal-cell ' + cls + '" title="' + d.date + ': ' + d.trades + 'T, ' + d.sl + ' SL">'
          + '<span class="dnum">' + d.day + ' · ' + d.trades + 'T</span>'
          + '<span class="dpnl ' + pcls + '">' + fmtUsd(d.pnl) + '</span></div>';
      }}).join('');
      gridEl.innerHTML = dows + blanks + cells;
    }}
  }}

  applyTheme(savedTheme);
  renderCalendar();
  loadAllCharts();
  setInterval(loadAllCharts, 10000);
  window.addEventListener('resize', redrawAllCharts);
}})();
</script>
"""
