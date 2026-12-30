from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, urlencode
from pathlib import Path
from html import escape
import importlib
import json
import sys
import mimetypes
import os
import secrets
import subprocess
import time
import uuid
from datetime import datetime, timezone


# ============================================================
# NOUFAL TRADING HEADQUARTERS
# MODULAR DASHBOARD APPLICATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

TRADINGBOT_DIR = None
CONTROL_TOKEN = secrets.token_urlsafe(32)


# ------------------------------------------------------------
# Locate the main tradingbot project directory
# ------------------------------------------------------------

for parent in BASE_DIR.parents:
    if (
        parent
        / "manager"
        / "modules"
        / "research_lab"
        / "research_coordinator.py"
    ).is_file():
        TRADINGBOT_DIR = parent
        break


# ------------------------------------------------------------
# Add project paths to Python's import path
# ------------------------------------------------------------

for folder in (PROJECT_DIR, TRADINGBOT_DIR):
    if folder is not None and str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


# ------------------------------------------------------------
# Dashboard page registry
# Each page remains a separate module
# ------------------------------------------------------------

PAGES = {
    "rooftop": (
        "Rooftop",
        "dashboard.pages.rooftop",
    ),
    "global-markets": (
        "Global Markets",
        "dashboard.pages.global_markets",
    ),
    "command-center": (
        "Command Center",
        "dashboard.pages.command_center",
    ),
    "research-lab": (
        "Research Lab",
        "dashboard.pages.research_lab",
    ),
    "backtest": (
        "Backtest",
        "dashboard.pages.backtest",
    ),
    "live-trade": (
        "Live Trade",
        "dashboard.pages.live_trade",
    ),
    "reports": (
        "Reports",
        "dashboard.pages.reports",
    ),
    "settings": (
        "Settings",
        "dashboard.pages.settings",
    ),
}


# ------------------------------------------------------------
# Pages that should automatically refresh
# ------------------------------------------------------------

AUTO_REFRESH_PAGES = {
    "global-markets",
    "command-center",
    "research-lab",
    "live-trade",
}

AUTO_REFRESH_SECONDS = 5

AUTO_REFRESH_INTERVALS = {
    "research-lab": 30,
    "live-trade": 15,
}


# ------------------------------------------------------------
# Render the selected dashboard page
# ------------------------------------------------------------

def render_page(slug, query=None):

    if slug not in PAGES:
        slug = "rooftop"

    title, module_name = PAGES[slug]

    rooftop_labels = {
        "rooftop": "Rooftop",
        "global-markets": "Global Markets",
        "command-center": "Command Center",
        "research-lab": "Research Lab",
        "backtest": "Backtest",
        "live-trade": "Live Trade",
        "reports": "Reports",
        "settings": "Settings",
    }
    is_rooftop = slug == "rooftop"
    if is_rooftop:
        title = "Rooftop"
    html_lang = "en"
    document_title = f"NOUFAL Trading Headquarters — {escape(title)}"
    brand_title = "NOUFAL TRADING"
    brand_subtitle = "AI RESEARCH &amp; TRADING HEADQUARTERS"
    badge_text = "DEMO TRADING · CEO APPROVAL REQUIRED"
    eyebrow_text = "NOUFAL · TRADING HEADQUARTERS"
    page_description = "Demo trading, analysis, and reports. Orders require verified Demo mode and CEO approval."
    footer_text = (
        "NOUFAL TRADING HEADQUARTERS · ACTIVE CODE: MODULAR-DASHBOARD · BUILD 2026-11-12-A "
        "· Demo-only orders · CEO approval required"
    )
    try:

        # Import the requested page module.
        # The module's render() function runs on each request.

        module = importlib.import_module(module_name)

        # ----------------------------------------------------
        # Research Lab manual run action
        # ----------------------------------------------------

        if (
            slug == "research-lab"
            and query
            and query.get("action") == ["run"]
        ):

            runner = getattr(
                module,
                "run_research",
                None,
            )

            if not callable(runner):
                raise RuntimeError(
                    "Research page has no run_research() action."
                )

            module.LAST_ACTION_RESULT = runner()

        # ----------------------------------------------------
        # Render the selected page
        # ----------------------------------------------------

        if slug == "live-trade":
            control = (query.get("control") or [""])[0] if query else ""
            control_message = control if control else ""
            body = module.render(
                control_token=CONTROL_TOKEN,
                control_message=control_message,
            )
        elif slug == "research-lab":
            try:
                body = module.render(control_token=CONTROL_TOKEN)
            except TypeError:
                body = module.render()
        else:
            body = module.render()

    except Exception as exc:

        body = f"""
        <section class="panel">

            <h2 class="panel-title">
                Page Loading Error
            </h2>

            <p class="page-description">
                The requested dashboard page could not be rendered.
            </p>

            <pre>{escape(str(exc))}</pre>

        </section>
        """

    # --------------------------------------------------------
    # Build navigation links
    # --------------------------------------------------------

    nav = [
        '<a class="nav-command-deck-btn" href="/command-deck" title="Open Obsidian 3D Command Deck">&#9672; Command Deck</a>'
    ]

    for key, (label, _) in PAGES.items():

        active = "active" if key == slug else ""
        display_label = rooftop_labels.get(key, label) if is_rooftop else label

        nav.append(
            f'<a class="{active}" href="/{key}">'
            f'{escape(display_label)}</a>'
        )

    # --------------------------------------------------------
    # Load dashboard CSS
    # --------------------------------------------------------

    css_path = BASE_DIR / "static" / "dashboard.css"

    try:
        css = css_path.read_text(encoding="utf-8")

    except OSError:
        css = ""

    # --------------------------------------------------------
    # Configure automatic page refresh
    #
    # Only Global Markets and Command Center refresh.
    # Other pages are unaffected.
    # --------------------------------------------------------

    auto_refresh_script = ""

    if slug in AUTO_REFRESH_PAGES:
        reload_action = (
            "if (window.location.search.indexOf('action=run') !== -1) { "
            "window.location.replace(window.location.pathname); "
            "} else { window.location.reload(); }"
            if slug == "research-lab"
            else "window.location.reload();"
        )

        auto_refresh_script = f"""
        <script>
        (function () {{

            const refreshDelay =
                {AUTO_REFRESH_INTERVALS.get(slug, AUTO_REFRESH_SECONDS) * 1000};

            window.setTimeout(function () {{

                {reload_action}

            }}, refreshDelay);

        }})();
        </script>
        """

    # --------------------------------------------------------
    # Build complete HTML page
    # --------------------------------------------------------

    try:
        from dashboard.pages.live_trade import render_tg_live_alert_widget
        tg_alert_html = render_tg_live_alert_widget()
    except Exception:
        tg_alert_html = ""

    watchdog_armed = False
    watchdog_tip = "Auto-Start & Network Watchdog status file not found yet."
    if TRADINGBOT_DIR is not None:
        wd_path = TRADINGBOT_DIR / "manager" / "watchdog_status.json"
        try:
            if wd_path.is_file():
                wd_data = json.loads(wd_path.read_text(encoding="utf-8-sig"))
                ts_raw = str(wd_data.get("updated_at_utc") or "")
                fresh = False
                if ts_raw:
                    dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                    age_s = (datetime.now(timezone.utc) - dt).total_seconds()
                    fresh = age_s <= 120
                watchdog_armed = bool(wd_data.get("armed")) and (fresh or bool(wd_data.get("autostart_registered")))
                svcs_up = wd_data.get("services_running", 0)
                svcs_tot = wd_data.get("services_total", 5)
                task_nm = wd_data.get("task_name") or "NOUFAL_Trading_Watchdog"
                watchdog_tip = (
                    f"Task: {task_nm} · Services: {svcs_up}/{svcs_tot} · "
                    f"Network: {'ONLINE' if wd_data.get('network_online') else 'OFFLINE'} · "
                    f"Updated: {ts_raw}"
                )
        except Exception:
            watchdog_armed = False

    watchdog_label = "Auto-Start &amp; Network Watchdog: ARMED" if watchdog_armed else "Auto-Start &amp; Network Watchdog: STANDBY"
    watchdog_cls = "watchdog-badge watchdog-armed" if watchdog_armed else "watchdog-badge watchdog-standby"

    thermal_status = "NORMAL"
    thermal_label = "🌡 Thermal: NORMAL"
    thermal_cls = "watchdog-badge watchdog-armed"
    thermal_tip = "Laptop Thermal & Power Monitor (Pause >= 88°C / Resume <= 75°C)"
    if TRADINGBOT_DIR is not None:
        th_path = TRADINGBOT_DIR / "manager" / "thermal_status.json"
        try:
            if th_path.is_file():
                th_data = json.loads(th_path.read_text(encoding="utf-8-sig"))
                thermal_status = str(th_data.get("status") or "NORMAL").upper()
                t_val = th_data.get("temp_c")
                cpu_val = th_data.get("cpu_load_pct")
                bat_val = th_data.get("battery_pct")
                ac_flag = th_data.get("ac_plugged", True)
                chg_state = th_data.get("charging_state", "AC")
                try:
                    from dashboard.pages.command_deck import _read_live_windows_power
                    lp = _read_live_windows_power()
                    if lp.get("live_power_ok"):
                        bat_val = lp.get("battery_pct")
                        ac_flag = bool(lp.get("ac_plugged"))
                        chg_state = str(lp.get("charging_state") or chg_state)
                except Exception:
                    pass
                t_txt = f"{float(t_val):.1f}°C" if isinstance(t_val, (int, float)) else (f"CPU {cpu_val}%" if cpu_val is not None else "CPU —")
                pwr_txt = f"{'AC' if ac_flag else 'BAT'}{f' {bat_val}%' if bat_val is not None else ''}"
                icon = "🔥" if thermal_status == "THERMAL_PAUSED" else "🌡"
                thermal_label = f"{icon} {t_txt} · {pwr_txt} · {thermal_status}"
                thermal_cls = (
                    "watchdog-badge watchdog-danger" if thermal_status == "THERMAL_PAUSED"
                    else ("watchdog-badge watchdog-standby" if thermal_status == "WARM" else "watchdog-badge watchdog-armed")
                )
                thermal_tip = (
                    f"Sensor: {th_data.get('sensor_source', 'CPU_LOAD_FALLBACK')} · "
                    f"CPU: {cpu_val}% · Power: {chg_state} · "
                    f"Auto-Pause >= 88°C / Resume <= 75°C"
                )
        except Exception:
            pass

    page_heading_html = (
        ""
        if is_rooftop
        else f"""
            <!-- Page heading -->

            <div class="page-heading">

                <div>

                    <div class="eyebrow">
                        {eyebrow_text}
                    </div>

                    <h1 class="page-title">
                        {escape(title)}
                    </h1>

                    <p class="page-description">
                        {page_description}
                    </p>

                </div>

            </div>
"""
    )

    body_cls = ' class="rooftop-classic-mode"' if is_rooftop else ""
    footer_html = "" if is_rooftop else f'<footer class="app-footer">{footer_text}</footer>'

    return f"""<!doctype html>

<html lang="{html_lang}" data-skin="obsidian">

<head>

    <meta charset="utf-8">

    <meta
        name="viewport"
        content="width=device-width, initial-scale=1"
    >

    <meta
        name="theme-color"
        content="#0D0A09"
    >
    <meta name="apple-mobile-web-app-capable" content="yes">
    <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
    <meta name="apple-mobile-web-app-title" content="NOUFAL">
    <link rel="manifest" href="/manifest.json">
    <link rel="icon" type="image/svg+xml" href="/static/icon-noufal.svg">

    <meta
        http-equiv="Cache-Control"
        content="no-cache, no-store, must-revalidate"
    >

    <title>{document_title}</title>

    <style>
        {css}
    </style>

    {auto_refresh_script}

</head>


<body>

<div class="app-shell">


    <!-- ================================================ -->
    <!-- TOP HEADER                                       -->
    <!-- ================================================ -->

    <header class="topbar">

        <div class="brand">

            <div class="brand-symbol">
                N
            </div>

            <div>

                <h2 class="brand-title">
                    {brand_title}
                </h2>

                <div class="brand-subtitle">
                    {brand_subtitle}
                </div>

            </div>

        </div>


        <!-- Navigation -->

        <nav class="nav-links">

            {''.join(nav)}

        </nav>


        <!-- Safety status -->

        <div class="header-status-group">

            <div class="skin-dots" role="group" aria-label="Theme Switcher" title="Switch Dashboard Theme (Obsidian / Cyber Cyan / Emerald)">
                <button type="button" class="skin-dot active" data-skin="obsidian" style="background:#FF6B1A;" title="Obsidian Orange"></button>
                <button type="button" class="skin-dot" data-skin="cyan" style="background:#00E5FF;" title="Cyber Cyan"></button>
                <button type="button" class="skin-dot" data-skin="emerald" style="background:#10B981;" title="Emerald Quant"></button>
            </div>

            <div class="{thermal_cls}" title="{escape(thermal_tip)}">
                {escape(thermal_label)}
            </div>

            <div class="{watchdog_cls}" title="{escape(watchdog_tip)}">
                <span class="watchdog-dot"></span>
                {watchdog_label}
            </div>

            <div class="connection-badge">

                <span class="connection-dot"></span>

                {badge_text}

            </div>

        </div>

    </header>



    <!-- ================================================ -->
    <!-- MAIN CONTENT                                      -->
    <!-- ================================================ -->

    <main class="main-container">

        <section class="page-container">

            {page_heading_html}

            <!-- Selected page content -->

            {body}


        </section>

    </main>



    <!-- ================================================ -->
    <!-- FOOTER                                           -->
    <!-- ================================================ -->

    {footer_html}


</div>
{tg_alert_html}

<script>
(function () {{
    function applySkin(s) {{
        var sk = (s === 'cyan' || s === 'emerald') ? s : 'obsidian';
        document.documentElement.setAttribute('data-skin', sk);
        try {{ localStorage.setItem('noufal_hq_skin', sk); }} catch (e) {{}}
        document.querySelectorAll('.skin-dot').forEach(function (b) {{
            b.classList.toggle('active', b.getAttribute('data-skin') === sk);
        }});
    }}
    try {{ var sv = localStorage.getItem('noufal_hq_skin'); if (sv) applySkin(sv); }} catch (e) {{}}
    document.querySelectorAll('.skin-dot').forEach(function (b) {{
        b.addEventListener('click', function () {{ applySkin(this.getAttribute('data-skin')); }});
    }});
}})();
</script>

</body>

</html>
"""


# ============================================================
# HTTP REQUEST HANDLER
# ============================================================

_HQ_MODULE_ALIASES = {
    "news impact": "News Impact",
    "news impact & usd-gold": "News Impact",
    "sentiment engine": "News Impact",
    "market regime": "Market Structure",
    "market structure": "Market Structure",
    "liquidity & order flow": "Liquidity Map",
    "liquidity map": "Liquidity Map",
    "structure & s/r": "S/R Zones",
    "structure & s/r zones": "S/R Zones",
    "s/r zones": "S/R Zones",
    "volatility predictor": "Volatility Regime",
    "volatility regime": "Volatility Regime",
    "amd cycle analyst": "AMD Pattern",
    "amd research": "AMD Pattern",
    "amd pattern": "AMD Pattern",
    "smc structure analyst": "SMC OrderBlock",
    "smc research": "SMC OrderBlock",
    "smc orderblock": "SMC OrderBlock",
    "macro calendar": "Session Timing",
    "macro calendar & session": "Session Timing",
    "session timing": "Session Timing",
    "ema trend": "EMA Trend",
    "self-learning advisor": "Self Evaluator",
    "self evaluator": "Self Evaluator",
    "risk & exposure": "Drawdown Guard",
    "risk & exposure guard": "Drawdown Guard",
    "drawdown guard": "Drawdown Guard",
    "strategy optimizer": "Trade Lessons",
    "trade lessons": "Trade Lessons",
    "execution auditor": "Spread & Slippage",
    "spread & slippage": "Spread & Slippage",
    "backtest & simulation": "Backtest Audit",
    "execution & backtest audit": "Backtest Audit",
    "backtest audit": "Backtest Audit",
}


def _resolve_hq_module_alias(raw_name):
    """Map HQ display labels (e.g. '01. News Impact', 'CORE SERVICES & WATCHDOG')
    to backend module names. Returns (name, is_watchdog). Unknown names pass through."""
    import re as _re
    text = str(raw_name or "").strip()
    key = _re.sub(r"^\s*\d{1,2}\s*[.)-]\s*", "", text).strip().lower()
    if "watchdog" in key or "core services" in key:
        return text, True
    return _HQ_MODULE_ALIASES.get(key, text), False


def _extract_host(raw_host):
    """Parse IPv4, hostname, or bracketed IPv6 Host header safely."""
    text = str(raw_host or "").strip()
    if not text:
        return ""
    try:
        parsed = urlparse(f"http://{text}")
        if parsed.hostname:
            return parsed.hostname.lower()
    except ValueError:
        pass
    if text.startswith("["):
        end = text.find("]")
        if end != -1:
            return text[1:end].lower()
    return text.split(":", 1)[0].lower()


class Handler(BaseHTTPRequestHandler):

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/news-feed":
            host = _extract_host(self.headers.get("Host", ""))
            if host not in {"127.0.0.1", "localhost", "::1"}:
                self.send_error(403, "Local dashboard controls only")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw_body = self.rfile.read(min(max(length, 0), 8192)).decode("utf-8", "replace") if length > 0 else ""
            ctype = str(self.headers.get("Content-Type") or "").lower()
            is_json = "application/json" in ctype
            if is_json:
                try:
                    req_obj = json.loads(raw_body) if raw_body.strip() else {}
                except ValueError:
                    req_obj = {}
            else:
                form = parse_qs(raw_body)
                req_obj = {k: (v[0] if v else "") for k, v in form.items()}
            try:
                from manager.modules.research_lab.news_research import upsert_news_calendar_event
                pred = upsert_news_calendar_event(
                    event_id=req_obj.get("event_id", ""),
                    event_type=req_obj.get("event_type", "PPI"),
                    title=req_obj.get("title", ""),
                    date_utc=req_obj.get("date_utc", ""),
                    time_gst=req_obj.get("time_gst", "17:30 GST (Oman UTC+4)"),
                    previous=req_obj.get("previous"),
                    forecast=req_obj.get("forecast"),
                    actual=req_obj.get("actual"),
                    impact=req_obj.get("impact", "HIGH"),
                )
                if is_json:
                    data = json.dumps({"ok": True, "news_predictions": pred}, default=str).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_response(303)
                    self.send_header("Location", "/research-lab")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
            except Exception as exc:
                self.send_error(500, f"News feed update error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/api/hq-module-report":
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw_body = self.rfile.read(min(max(length, 0), 4096)).decode("utf-8", "replace") if length > 0 else "{}"
            try:
                req_obj = json.loads(raw_body) if raw_body.strip() else {}
            except ValueError:
                req_obj = {}
            raw_kind = str(req_obj.get("kind") or "").strip().lower()
            name = str(req_obj.get("name") or req_obj.get("module") or "").strip()
            engine_keys = {
                "TG_SIGNAL", "SR_SHIFT", "EMA_PULL12", "AMD_SMC",
                "270001", "270002", "270003", "270004",
            }
            kind = raw_kind if raw_kind else ("engine" if name.upper() in engine_keys else "module")
            lang = str(req_obj.get("lang") or "ml").strip().lower()
            if kind != "engine":
                name, is_watchdog = _resolve_hq_module_alias(name)
                if is_watchdog:
                    kind = "watchdog"
            try:
                from dashboard.services.hq_module_briefings import (
                    build_engine_briefing,
                    build_module_briefing,
                )
                if kind == "watchdog":
                    from dashboard.pages.rooftop_hq_preview import answer_hq_question_live
                    res_obj = answer_hq_question_live(
                        "ലാപ്ടോപ്പ് ബാറ്ററിയും വാച്ച്ഡോഗ് സ്റ്റാറ്റസും പറയൂ", lang=lang
                    )
                elif kind == "engine":
                    res_obj = build_engine_briefing(name, lang=lang)
                else:
                    res_obj = build_module_briefing(name, lang=lang)
                if isinstance(res_obj, dict) and "summary" not in res_obj:
                    res_obj = dict(res_obj)
                    res_obj["summary"] = res_obj.get("answer") or res_obj.get("spoken_text") or ""
                data = json.dumps(res_obj, ensure_ascii=False, default=str).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"HQ module report error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/api/hq-ask":
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw_body = self.rfile.read(min(max(length, 0), 16384)).decode("utf-8", "replace") if length > 0 else "{}"
            try:
                req_obj = json.loads(raw_body) if raw_body.strip() else {}
            except ValueError:
                req_obj = {}
            question = str(req_obj.get("question") or "").strip()
            lang = str(req_obj.get("lang") or "auto").strip().lower()
            voice = str(req_obj.get("voice") or "").strip() or None
            history = req_obj.get("history") if isinstance(req_obj.get("history"), list) else None
            try:
                from dashboard.pages.rooftop_hq_preview import answer_hq_question_live
                res_obj = answer_hq_question_live(question, lang=lang, history=history, voice=voice)
                data = json.dumps(res_obj, ensure_ascii=False, default=str).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"HQ Ask error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/api/briefing-sync":
            host = _extract_host(self.headers.get("Host", ""))
            if host not in {"127.0.0.1", "localhost", "::1"}:
                self.send_error(403, "Local dashboard controls only")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw_body = self.rfile.read(min(max(length, 0), 4096)).decode("utf-8", "replace") if length > 0 else "{}"
            try:
                req_obj = json.loads(raw_body) if raw_body.strip() else {}
            except ValueError:
                req_obj = {}
            trigger = str(req_obj.get("trigger") or "spoken")
            try:
                from dashboard.pages.command_deck import sync_spoken_briefing_to_research_lab
                meta = sync_spoken_briefing_to_research_lab(trigger=trigger)
                data = json.dumps({"ok": True, "briefing_knowledge": meta}, default=str).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"Briefing sync error: {type(exc).__name__}: {exc}")
            return

        if parsed.path not in {"/live-trade/action", "/research-lab/action"}:
            self.send_error(404)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > 8192:
            self.send_error(400, "Invalid form submission")
            return

        host = _extract_host(self.headers.get("Host", ""))
        if host not in {"127.0.0.1", "localhost", "::1"}:
            self.send_error(403, "Local dashboard controls only")
            return
        origin = self.headers.get("Origin")
        if origin:
            origin_url = urlparse(origin)
            if (origin_url.hostname or "").lower() not in {"127.0.0.1", "localhost", "::1"}:
                self.send_error(403, "Dashboard form origin did not match")
                return

        form = parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
        if (form.get("token") or [""])[0] != CONTROL_TOKEN:
            self.send_error(403, "Dashboard form expired; refresh and try again")
            return

        if parsed.path == "/research-lab/action":
            action = (form.get("action") or [""])[0]
            if action != "run":
                self.send_error(400, "Unsupported research action")
                return
            try:
                module = importlib.import_module("dashboard.pages.research_lab")
                runner = getattr(module, "run_research", None)
                if not callable(runner):
                    raise RuntimeError("Research page has no run_research() action.")
                module.LAST_ACTION_RESULT = runner()
            except Exception as exc:
                self.send_error(500, f"Research run failed: {type(exc).__name__}: {exc}")
                return
            self.send_response(303)
            self.send_header("Location", "/research-lab")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        action = (form.get("action") or [""])[0]
        if action not in {"start", "stop"}:
            self.send_error(400, "Unsupported runner action")
            return

        try:
            from dashboard.services.runner_control import (
                request_runner_stop,
                start_demo_runner,
            )
            ok, message = (
                start_demo_runner() if action == "start"
                else request_runner_stop()
            )
        except Exception as exc:
            ok = False
            message = f"Runner control failed: {type(exc).__name__}: {exc}"

        self.send_response(303)
        self.send_header("Location", "/live-trade?" + urlencode({"control": message}))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):

        parsed = urlparse(self.path)

        slug = parsed.path.strip("/") or "rooftop"

        query = parse_qs(parsed.query)

        # Redirect GET /research-lab?action=run after executing once so auto-refresh cannot loop.
        if slug == "research-lab" and query.get("action") == ["run"]:
            try:
                module = importlib.import_module("dashboard.pages.research_lab")
                runner = getattr(module, "run_research", None)
                if callable(runner):
                    module.LAST_ACTION_RESULT = runner()
            except Exception:
                pass
            self.send_response(303)
            self.send_header("Location", "/research-lab")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        # ----------------------------------------------------
        # Ignore favicon requests
        # ----------------------------------------------------

        if slug == "favicon.ico":

            self.send_response(204)

            self.end_headers()

            return

        # ----------------------------------------------------
        # External 4-Engine Pop-Up Window (read-only, auto-refresh)
        # ----------------------------------------------------

        if parsed.path == "/manifest.json":
            mp = BASE_DIR / "static" / "manifest.json"
            if mp.is_file():
                data = mp.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/manifest+json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(data)
                return

        if parsed.path == "/sw.js":
            sp = BASE_DIR / "static" / "sw.js"
            if sp.is_file():
                data = sp.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Service-Worker-Allowed", "/")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(data)
                return

        if parsed.path == "/api/tts":
            text_q = (query.get("text") or [""])[0].strip()
            lang_q = (query.get("lang") or ["ml"])[0].strip().lower()
            voice_q = (query.get("voice") or [""])[0].strip() or None
            if lang_q not in {"ml", "en"}:
                lang_q = "ml"
            if not text_q:
                self.send_error(400, "Missing text parameter")
                return
            try:
                from dashboard.pages.rooftop_hq_preview import synthesize_tts_mp3
                audio_bytes = synthesize_tts_mp3(text_q[:950], lang=lang_q, voice=voice_q)
                if not audio_bytes:
                    self.send_error(503, "TTS audio backend temporarily unavailable")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Content-Length", str(len(audio_bytes)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(audio_bytes)
            except Exception as exc:
                self.send_error(500, f"TTS error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/hq-studio":
            try:
                studio_html = BASE_DIR / "static" / "hq" / "hq_studio_view.html"
                if studio_html.is_file():
                    data = studio_html.read_bytes()
                else:
                    from dashboard.pages.rooftop_hq_visual_studio import render_hq_visual_studio_page
                    data = render_hq_visual_studio_page().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"HQ Studio error: {type(exc).__name__}: {exc}")
            return

        if parsed.path in {"/rooftop-hq", "/research-lab-hq"}:
            try:
                studio_html = BASE_DIR / "static" / "hq" / "hq_studio_view.html"
                if parsed.path == "/research-lab-hq" and studio_html.is_file():
                    # Serve the standalone center-baby animated HQ studio view directly.
                    data = studio_html.read_bytes()
                else:
                    # /rooftop-hq (or missing studio file) keeps the previous template.
                    from dashboard.pages.rooftop_hq_preview import render_rooftop_hq_preview_page
                    data = render_rooftop_hq_preview_page().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"Rooftop HQ preview error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/mobile":
            try:
                from dashboard.pages.mobile_app import render_mobile_app_page
                data = render_mobile_app_page().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"Mobile app error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/api/chart-tutor":
            try:
                import json as _json
                from dashboard.pages.command_deck import build_chart_tutor_payload
                sym = (query.get("symbol") or ["XAUUSDm"])[0]
                tf = (query.get("tf") or ["M5"])[0]
                data = _json.dumps(build_chart_tutor_payload(sym, tf), default=str).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"Chart tutor API error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/api/command-deck":
            try:
                import json as _json
                from dashboard.pages.command_deck import build_command_deck_payload
                data = _json.dumps(build_command_deck_payload(), default=str).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"Command deck API error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/command-deck":
            try:
                from dashboard.pages.command_deck import render_command_deck_page
                html_doc = render_command_deck_page()
                data = html_doc.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"Command deck error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/shadow-engines":
            try:
                from dashboard.pages.shadow_engines import render_shadow_engines_page
                html_doc = render_shadow_engines_page()
                data = html_doc.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"Shadow engines page error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/api/tg-alerts":
            try:
                import json as _json
                from dashboard.services.bot_status import _read_tg_signal_state
                tg_status, tg_events = _read_tg_signal_state(limit=10)
                payload = {
                    "status": tg_status,
                    "latest_event": tg_events[-1] if tg_events else None,
                    "recent_events": tg_events,
                }
                data = _json.dumps(payload, default=str).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"TG alerts API error: {type(exc).__name__}: {exc}")
            return

        if parsed.path == "/engine-popup":
            try:
                from dashboard.pages.live_trade import render_external_popup_page
                html_doc = render_external_popup_page()
                data = html_doc.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except Exception as exc:
                self.send_error(500, f"Engine popup error: {type(exc).__name__}: {exc}")
            return

        # ----------------------------------------------------
        # Queue a chart-only request for the optional MQL5 bridge
        # ----------------------------------------------------

        if parsed.path == "/open-chart":
            symbol = (query.get("symbol") or [""])[0]
            allowed = {"XAUUSDm": "Gold", "BTCUSDm": "Bitcoin"}
            if symbol not in allowed:
                self.send_error(400, "Unsupported chart symbol")
                return
            appdata = os.environ.get("APPDATA")
            if not appdata:
                self.send_error(503, "Windows app-data folder is unavailable")
                return
            common = Path(appdata) / "MetaQuotes" / "Terminal" / "Common" / "Files"
            request_id = uuid.uuid4().hex
            command = common / "NOUFAL_chart_command.csv"
            temporary = command.with_name(f"{command.stem}.{request_id}.tmp")
            label = allowed[symbol]
            try:
                common.mkdir(parents=True, exist_ok=True)
                temporary.write_text(f"{request_id},{symbol},{int(time.time())}\n", encoding="ascii")
                temporary.replace(command)
            except OSError as exc:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
                err_msg = f"Could not write {label} chart request for MT5 bridge: {exc}"
                data = (
                    "<!doctype html><meta charset=\"utf-8\"><title>MT5 chart request error</title>"
                    "<main style=\"font:16px Arial;max-width:720px;margin:8vh auto;padding:24px;"
                    "background:#101a2a;color:#f4f7fb;border-radius:14px\">"
                    f"<h1>{escape(err_msg)}</h1><p>This chart request does not place, change, or close an order.</p>"
                    "<p><a style=\"color:#75c8ff\" href=\"/global-markets\">Return to Global Markets</a></p></main>"
                ).encode("utf-8")
                self.send_response(503)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return

            ack = common / "NOUFAL_chart_ack.csv"
            state = "WAITING_FOR_MT5_BRIDGE"
            deadline = time.monotonic() + 2.2
            while time.monotonic() < deadline:
                try:
                    fields = ack.read_text(encoding="ascii", errors="replace").strip().split(",")
                    if len(fields) >= 3 and fields[0].strip() == request_id:
                        state = fields[2].strip().upper()
                        break
                except OSError:
                    pass
                time.sleep(0.12)
            if state == "OPENED":
                try:
                    ps_cmd = (
                        "$ws = New-Object -ComObject WScript.Shell; "
                        "$p = Get-Process -Name 'terminal64' -ErrorAction SilentlyContinue | "
                        "Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1; "
                        "if ($p) { $null = $ws.AppActivate($p.Id) }"
                    )
                    subprocess.run(
                        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                        capture_output=True,
                        timeout=2,
                        check=False,
                    )
                except Exception:
                    pass
            if state == "OPENED":
                message = f"{label} chart opened in MT5."
            elif state == "REJECTED":
                message = (
                    f"{label} chart request was rejected by NOUFALChartBridge "
                    "(expired timestamp or unsupported symbol). Verify MT5/system UTC clock and retry."
                )
            elif state == "FAILED":
                message = (
                    f"NOUFALChartBridge received the {label} request, but MT5 failed to open "
                    f"the {symbol} chart. Check that {symbol} is available in MT5 Market Watch."
                )
            elif state == "WAITING_FOR_MT5_BRIDGE":
                message = (
                    f"{label} chart request queued. Attach the chart-only "
                    "NOUFALChartBridge EA to MT5 once to enable this button."
                )
            else:
                message = f"{label} chart request returned unexpected bridge status: {state}."
            data = (
                "<!doctype html><meta charset=\"utf-8\"><title>MT5 chart request</title>"
                "<main style=\"font:16px Arial;max-width:720px;margin:8vh auto;padding:24px;"
                "background:#101a2a;color:#f4f7fb;border-radius:14px\">"
                f"<h1>{escape(message)}</h1><p>This chart request does not place, change, or close an order.</p>"
                "<p><a style=\"color:#75c8ff\" href=\"/global-markets\">Return to Global Markets</a></p></main>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return

        # ----------------------------------------------------
        # Serve local dashboard assets (robot image, icons)
        # ----------------------------------------------------

        if parsed.path.startswith("/static/"):
            relative_name = parsed.path.removeprefix("/static/")
            static_root = (BASE_DIR / "static").resolve()
            asset_path = (static_root / relative_name).resolve()
            if not asset_path.is_relative_to(static_root) or not asset_path.is_file():
                self.send_error(404)
                return
            data = asset_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(asset_path.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return

        # ----------------------------------------------------
        # Render the requested dashboard page
        # ----------------------------------------------------

        try:

            html = render_page(
                slug,
                query,
            )

            data = html.encode("utf-8")

            self.send_response(200)

            self.send_header(
                "Content-Type",
                "text/html; charset=utf-8",
            )

            self.send_header(
                "Content-Length",
                str(len(data)),
            )

            self.send_header(
                "Cache-Control",
                "no-store, no-cache, must-revalidate",
            )

            self.send_header(
                "Pragma",
                "no-cache",
            )

            self.send_header(
                "Expires",
                "0",
            )

            self.end_headers()

            self.wfile.write(data)

        except Exception as exc:

            message = escape(str(exc))

            data = (
                "<!doctype html>"
                "<html>"
                "<head>"
                '<meta charset="utf-8">'
                "<title>Dashboard Error</title>"
                "</head>"
                "<body>"
                "<h1>Dashboard Error</h1>"
                f"<pre>{message}</pre>"
                "</body>"
                "</html>"
            ).encode("utf-8")

            self.send_response(500)

            self.send_header(
                "Content-Type",
                "text/html; charset=utf-8",
            )

            self.send_header(
                "Content-Length",
                str(len(data)),
            )

            self.send_header(
                "Cache-Control",
                "no-store",
            )

            self.end_headers()

            self.wfile.write(data)

    # --------------------------------------------------------
    # Server logging
    # --------------------------------------------------------

    def log_message(self, fmt, *args):

        print(
            "%s - %s"
            % (
                self.address_string(),
                fmt % args,
            )
        )


# ============================================================
# START DASHBOARD SERVER
# ============================================================

if __name__ == "__main__":

    HOST = os.environ.get("NOUFAL_DASHBOARD_HOST", "0.0.0.0")

    PORT = int(os.environ.get("NOUFAL_DASHBOARD_PORT", "8503"))

    print("=" * 60)

    print("NOUFAL TRADING HEADQUARTERS")

    print("Modular Dashboard")

    print("=" * 60)

    print(
        f"Dashboard URL: http://{HOST}:{PORT}"
    )

    print(
        "Automatic refresh: Global Markets, Command Center"
    )

    print(
        f"Refresh interval: {AUTO_REFRESH_SECONDS} seconds"
    )

    print("Live trading: dashboard-controlled, verified Demo only")
    print("Internal CEO approval: REQUIRED for every order")

    print("=" * 60)

    # Start non-blocking automatic daily Research Lab, Macro & Self-Learning refresh daemon
    try:
        from manager.modules.research_lab.daily_auto_refresh import start_daily_refresh_daemon
        start_daily_refresh_daemon()
    except Exception as exc:
        print(f"[WARNING] Daily Research Lab refresh daemon skipped: {exc}")

    server = ThreadingHTTPServer(
        (HOST, PORT),
        Handler,
    )

    try:

        server.serve_forever()

    except KeyboardInterrupt:

        print("\nDashboard server stopped.")

    finally:

        server.server_close()

        print("Dashboard server closed.")