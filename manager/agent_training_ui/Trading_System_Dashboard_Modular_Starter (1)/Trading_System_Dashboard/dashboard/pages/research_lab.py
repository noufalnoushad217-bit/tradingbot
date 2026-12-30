"""
Deep Research Lab Dashboard.

Research only. This page does not execute trades.
Research starts only when Run Research is clicked.
"""

from pathlib import Path
from html import escape
from datetime import datetime, timezone
import os
import sys
import json
import threading
import uuid

try:
    from dashboard.services.research_charts import render_research_charts
    from dashboard.services.learning_center import render_research_reading, render_research_evaluations, render_trade_lesson, load_latest_research
    from dashboard.services.trade_lesson_images import render_trade_lesson_images
except ImportError:
    from services.research_charts import render_research_charts
    from services.learning_center import render_research_reading, render_research_evaluations, render_trade_lesson, load_latest_research
    from services.trade_lesson_images import render_trade_lesson_images


MODULES = [
    "Market Structure",
    "SL Failure Analysis",
    "Pattern Recognition",
    "Time Session",
    "Volatility Impact",
    "Risk Optimizer",
    "Strategy Performance",
    "Correlation",
    "Trade Management",
    "Data Validation",
    "News Impact",
    "Scenario Testing",
    "Equity Analysis",
    "Final Research",
    "Report Generator",
]


REPORT_MAP = {
    "Market Structure": ("market_regime",),
    "SL Failure Analysis": ("risk_research",),
    "Pattern Recognition": ("pattern_discovery",),
    "Time Session": ("market_regime",),
    "Volatility Impact": ("market_regime",),
    "Risk Optimizer": ("risk_research",),
    "Strategy Performance": (
        "amd_research",
        "smc_research",
        "strategy_research",
        "backtest_analysis",
    ),
    "Correlation": ("backtest_analysis",),
    "Trade Management": ("risk_research",),
    "Data Validation": ("data_ingestion",),
    "News Impact": ("news_research",),
    "Scenario Testing": ("strategy_research",),
    "Equity Analysis": ("backtest_analysis",),
    "Final Research": ("research_evaluator",),
    "Report Generator": ("research_coordinator",),
}


_COORDINATOR = None
_LAST_RESULT = None
_LAST_ERROR = None
LAST_ACTION_RESULT = None

_STATE_LOCK = threading.RLock()


# ============================================================
# PROJECT PATHS
# ============================================================

def find_project_root():
    """Find the tradingbot folder containing the Research Lab."""

    current_file = Path(__file__).resolve()

    for parent in current_file.parents:
        coordinator_file = (
            parent
            / "manager"
            / "modules"
            / "research_lab"
            / "research_coordinator.py"
        )

        if coordinator_file.is_file():
            return parent

    return None


def get_report_directory():
    """Return the persistent Research Lab reports directory."""

    root = find_project_root()

    if root is None:
        raise FileNotFoundError(
            "Could not find the tradingbot project root. "
            "Expected manager/modules/research_lab/"
            "research_coordinator.py."
        )

    report_dir = (
        root
        / "manager"
        / "modules"
        / "research_lab"
        / "reports"
    )

    report_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    return report_dir


def get_latest_report_path():
    """Return the latest research report JSON path."""

    return get_report_directory() / "research_lab_latest.json"


# ============================================================
# JSON HELPERS
# ============================================================

def safe_json_dump(data):
    """Convert Python data to readable JSON."""

    return json.dumps(
        data,
        indent=2,
        ensure_ascii=False,
        default=str
    )


def save_research_result(result):
    """
    Save the research result atomically.

    This function does not execute or modify trades.
    """

    if not isinstance(result, dict):
        raise TypeError(
            "Research result must be a dictionary."
        )

    report_path = get_latest_report_path()
    temporary_path = report_path.with_name(
        f"{report_path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    )

    saved_result = dict(result)

    saved_result["saved_at_utc"] = (
        datetime.now(timezone.utc).isoformat()
    )

    # Research-only safety indicators.
    # These are reporting fields, not a replacement for
    # execution controls inside the trading system.
    saved_result["research_only"] = True
    saved_result.setdefault("trading_enabled", False)
    saved_result.setdefault("orders_sent", 0)
    saved_result.setdefault("live_trading_approved", False)

    try:
        with temporary_path.open(
            "w",
            encoding="utf-8"
        ) as file:
            json.dump(
                saved_result,
                file,
                indent=2,
                ensure_ascii=False,
                default=str
            )

        os.replace(temporary_path, report_path)

    except Exception:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass

        raise

    return str(report_path)


def load_saved_research_result():
    """
    Load the most recently saved result.

    Returns None when no valid saved report exists.
    Does not start a research run.
    """

    try:
        report_path = get_latest_report_path()

        if not report_path.is_file():
            return None

        with report_path.open(
            "r",
            encoding="utf-8"
        ) as file:
            result = json.load(file)

        if not isinstance(result, dict):
            return None

        return result

    except (
        OSError,
        json.JSONDecodeError,
        TypeError,
        ValueError,
    ):
        return None


# ============================================================
# RESEARCH COORDINATOR
# ============================================================

def get_coordinator():
    """Import the existing ResearchCoordinator."""

    global _COORDINATOR

    root = find_project_root()

    if root is None:
        return None, (
            "Could not find the tradingbot project root. "
            "Expected manager/modules/research_lab/"
            "research_coordinator.py."
        )

    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    try:
        from manager.modules.research_lab.research_coordinator import (
            ResearchCoordinator
        )

        with _STATE_LOCK:
            if _COORDINATOR is None:
                _COORDINATOR = ResearchCoordinator()

            coordinator = _COORDINATOR

        return coordinator, None

    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


# ============================================================
# RUN RESEARCH
# ============================================================

def run_research():
    """
    Run research only when explicitly requested.

    No trade execution is performed by this dashboard function.
    """

    global _LAST_RESULT, _LAST_ERROR, LAST_ACTION_RESULT

    with _STATE_LOCK:
        coordinator, error = get_coordinator()

        if coordinator is None:
            _LAST_ERROR = error or "Coordinator unavailable."

            err_payload = {
                "status": "error",
                "message": _LAST_ERROR,
                "research_only": True,
            }

            # Keep any previously valid _LAST_RESULT intact instead of locking
            # the page onto a sticky error stub.
            LAST_ACTION_RESULT = err_payload

            return err_payload

        try:
            result = coordinator.run_all_research()

            if not isinstance(result, dict):
                raise TypeError(
                    "run_all_research() did not return a dictionary."
                )

            _LAST_RESULT = dict(result)
            _LAST_ERROR = None

            # Avoid duplicating writes when ResearchCoordinator already persisted
            # research_lab_latest.json with a backup.
            persistence = as_dict(_LAST_RESULT.get("report_persistence"))
            already_saved = (
                persistence.get("status") == "saved"
                and bool(_LAST_RESULT.get("report_saved_to"))
            )
            if already_saved:
                _LAST_RESULT["report_save_status"] = "saved"
            else:
                try:
                    report_path = save_research_result(_LAST_RESULT)

                    _LAST_RESULT["report_saved_to"] = report_path
                    _LAST_RESULT["report_save_status"] = "saved"

                except Exception as save_error:
                    _LAST_RESULT["report_save_status"] = "failed"
                    _LAST_RESULT["report_save_error"] = (
                        f"{type(save_error).__name__}: {save_error}"
                    )

            LAST_ACTION_RESULT = _LAST_RESULT

            return _LAST_RESULT

        except Exception as exc:
            _LAST_ERROR = f"{type(exc).__name__}: {exc}"

            err_payload = {
                "status": "error",
                "message": _LAST_ERROR,
                "research_only": True,
            }

            LAST_ACTION_RESULT = err_payload

            return err_payload


# ============================================================
# REPORT HELPERS
# ============================================================

def as_dict(value):
    """Return a dictionary or an empty dictionary."""

    if isinstance(value, dict):
        return value

    return {}


def report_summary(report):
    """Create a short readable summary of a report."""

    report = as_dict(report)

    for key in (
        "message",
        "summary",
        "finding",
        "recommendation",
        "status",
    ):
        value = report.get(key)

        if isinstance(value, str) and value.strip():
            return value.strip()[:700]

    if report:
        return safe_json_dump(report)[:700]

    return "The report is empty."


def report_status(report):
    """Extract a readable status from a report."""

    report = as_dict(report)

    status = report.get(
        "status",
        "report_available"
    )

    return str(status).replace("_", " ").upper()


def report_is_error(report):
    """Identify common explicit error statuses."""

    status = report_status(report)

    error_terms = (
        "ERROR",
        "FAILED",
        "FAILURE",
        "EXCEPTION",
    )

    return any(term in status for term in error_terms)


def render_module_card(number, name, reports):
    """Render one dashboard module category."""

    matching_reports = []

    for key in REPORT_MAP.get(name, ()):
        if key in reports:
            matching_reports.append(
                (key, reports[key])
            )

    if not matching_reports:
        return f"""
        <article class="research-module">
            <h3>{number:02d} · {escape(name)}</h3>
            <p><strong>Status:</strong> AWAITING REPORT</p>
            <p>
                No matching report is available from the
                current saved research result.
            </p>
        </article>
        """

    report_html = []
    has_error = False

    for key, report in matching_reports:
        status = report_status(report)

        if report_is_error(report):
            has_error = True

        report_html.append(
            f"""
            <div class="research-report">
                <p>
                    <strong>{escape(key)}</strong>
                    — {escape(status)}
                </p>
                <p>{escape(report_summary(report))}</p>
            </div>
            """
        )

    category_status = (
        "CHECK REPORT ERRORS"
        if has_error
        else "REPORT AVAILABLE"
    )

    return f"""
    <article class="research-module">
        <h3>{number:02d} · {escape(name)}</h3>
        <p><strong>Status:</strong> {category_status}</p>
        {''.join(report_html)}
    </article>
    """


# ============================================================
# DASHBOARD RENDER
# ============================================================

def render(control_token=""):
    """
    Render the dashboard without automatically running research.

    Previously saved reports are loaded for display.
    """

    global _LAST_RESULT, _LAST_ERROR

    coordinator, connection_error = get_coordinator()

    with _STATE_LOCK:
        result = as_dict(_LAST_RESULT)
        last_error = _LAST_ERROR

    # Recover a saved result after a restart or whenever _LAST_RESULT has no
    # valid reports payload (preventing a sticky error stub from hiding saved data).
    if not result or not as_dict(result.get("reports")):
        saved_result = load_saved_research_result()

        if saved_result:
            result = saved_result

            with _STATE_LOCK:
                if not as_dict(_LAST_RESULT).get("reports"):
                    _LAST_RESULT = saved_result

    reports = {}
    evaluations = {}

    if coordinator is not None:
        reports = as_dict(
            getattr(coordinator, "last_reports", {})
        )

        evaluations = as_dict(
            getattr(coordinator, "last_evaluations", {})
        )

    if not result and LAST_ACTION_RESULT:
        candidate = as_dict(LAST_ACTION_RESULT)
        if candidate.get("reports"):
            result = candidate

    if result:
        reports = (
            as_dict(result.get("reports"))
            or reports
        )

        evaluations = (
            as_dict(result.get("evaluations"))
            or evaluations
        )

    connected = coordinator is not None

    status = str(
        result.get("status", "NOT RUN")
    ).replace("_", " ").upper()

    if result:
        message = (
            "Loaded the latest saved research result."
            if result.get("saved_at_utc")
            else "Research result available."
        )
    elif connected:
        message = (
            "Coordinator imported. "
            "Click Run Research to start."
        )
    else:
        message = (
            connection_error
            or "Research Coordinator unavailable."
        )

    error_banner_html = ""
    if last_error:
        error_banner_html = f"""
        <div class="notice notice-danger" role="alert">
            <strong>Last Research Run Error:</strong> {escape(str(last_error))}
        </div>
        """
        if not result:
            status = "ERROR"
            message = last_error

    report_count = sum(
        1
        for name in MODULES
        if any(
            key in reports
            for key in REPORT_MAP.get(name, ())
        )
    )

    module_cards_html = "".join(
        render_module_card(index, name, reports)
        for index, name in enumerate(MODULES, start=1)
    )

    research_html = render_research_reading(result if result.get("reports") else None)

    evaluation_html = render_research_evaluations(result)

    result_html = ""
    if result:
        full_result = escape(safe_json_dump(result)[:14000])
        result_html = f"""
        <details class="report-details">
          <summary>Open raw coordinator data</summary>
          <pre>{full_result}</pre>
        </details>
        """

    report_path_html = ""

    saved_path = result.get("report_saved_to")

    if saved_path:
        report_path_html = f"""
        <p class="card-footer">
            <strong>Report file:</strong>
            <code>{escape(str(saved_path))}</code>
        </p>
        """
    elif result.get("saved_at_utc"):
        try:
            report_path_html = f"""
            <p class="card-footer">
                <strong>Saved report:</strong>
                <code>{escape(str(get_latest_report_path()))}</code>
            </p>
            """
        except Exception:
            report_path_html = ""

    save_status = result.get("report_save_status")

    if save_status == "failed":
        save_message = (
            "Research finished, but saving the report failed: "
            + str(result.get("report_save_error", "Unknown error"))
        )

        save_notice_html = f"""
        <div class="notice notice-danger">
            {escape(save_message)}
        </div>
        """
    else:
        save_notice_html = ""

    if control_token:
        run_action_html = f"""
        <form method="post" action="/research-lab/action">
            <input type="hidden" name="token" value="{escape(str(control_token), quote=True)}">
            <input type="hidden" name="action" value="run">
            <button class="btn btn-primary" type="submit"{"" if connected else " disabled"}>Run Research</button>
        </form>
        """
    else:
        run_action_html = (
            '<a class="btn btn-primary" href="/research-lab?action=run">Run Research</a>'
            if connected
            else '<button class="btn btn-primary" type="button" disabled>Run Research</button>'
        )

    status_tone = (
        "red" if (last_error and not result) or "ERROR" in status
        else "green" if connected and result
        else "amber"
    )

    control_panel_html = f"""
    <section class="panel">
        <div class="research-status-bar">
            <div>
                <div class="eyebrow">RESEARCH COORDINATOR · READ-ONLY</div>
                <h2 class="panel-title">Deep Research Lab</h2>
                <p class="subtitle">
                    Research and evidence analysis only. No trade execution.
                </p>
            </div>
            <div class="research-actions">
                <span class="status {status_tone}">● {escape(status)}</span>
                {run_action_html}
            </div>
        </div>
        <p class="card-footer">
            {escape(str(message))} · Modules with reports: <strong>{report_count}/{len(MODULES)}</strong>
        </p>
        {report_path_html}
        {error_banner_html}
        {save_notice_html}
    </section>
    """

    learning_html = render_trade_lesson()
    # Avoid redundant MT5 initialize/shutdown on every /research-lab auto-refresh.
    trade_images_html = render_trade_lesson_images(allow_live_mt5=False)
    chart_source = result if result.get("reports") else load_latest_research()

    # Economic News & PPI Event Panel (Oman GST / UTC+4)
    econ_news_html = ""
    try:
        from manager.modules.research_lab.economic_news_feed import load_economic_news_summary
        en_doc = load_economic_news_summary()
        en_evs = en_doc.get("today_events") or []
        if en_evs:
            ev_cards = []
            for ev in en_evs:
                imp = str(ev.get("impact") or "HIGH").upper()
                tone = "red" if imp == "HIGH" else "amber"
                ev_cards.append(
                    f"""
                    <article class="learning-report-card">
                        <div class="learning-report-heading">
                            <h3>{escape(str(ev.get('title') or 'Macro Event'))} ({escape(str(ev.get('currency') or 'USD'))})</h3>
                            <span class="status {tone}">{escape(imp)} · {escape(str(ev.get('live_status') or 'SCHEDULED'))}</span>
                        </div>
                        <p class="subtitle">
                            <strong>Oman Time:</strong> {escape(str(ev.get('time_gst') or '—'))} ·
                            <strong>UTC:</strong> {escape(str(ev.get('date_utc') or ''))} {escape(str(ev.get('time_utc') or ''))} ·
                            <strong>Pairs:</strong> {escape(', '.join(ev.get('affected_symbols') or []))}
                        </p>
                        <p style="font-size:12px;margin:6px 0 3px;"><strong>Pre-News Risk:</strong> {escape(str(ev.get('pre_news_risk_note') or ''))}</p>
                        <p style="font-size:12px;margin:0;"><strong>Post-News Risk:</strong> {escape(str(ev.get('post_news_risk_note') or ''))}</p>
                        <p class="card-footer" style="margin-top:8px;">Forecast: {escape(str(ev.get('forecast') or '—'))} · Previous: {escape(str(ev.get('previous') or '—'))} · Actual: {escape(str(ev.get('actual') or '—'))}</p>
                    </article>
                    """
                )
            econ_news_html = f"""
            <section class="panel">
                <div class="research-status-bar">
                    <div>
                        <div class="eyebrow">ECONOMIC NEWS &amp; PPI RISK MONITOR · {escape(str(en_doc.get('timezone_display') or 'Oman GST'))}</div>
                        <h2 class="panel-title">Today's Macro Events &amp; PPI Window</h2>
                        <p class="subtitle">Now: <strong>{escape(str(en_doc.get('now_gst') or '—'))}</strong> · Editable source: <code>manager/economic_calendar.json</code></p>
                    </div>
                    <div class="research-actions">
                        <span class="status red">● {len(en_evs)} EVENT(S) TRACKED</span>
                    </div>
                </div>
                <div class="learning-report-grid">{''.join(ev_cards)}</div>
            </section>
            """
    except Exception:
        econ_news_html = ""

    # Autonomous Self-Predicting News & Market Bias Engine Panel + Quick Input Form
    news_bias_html = ""
    try:
        from manager.modules.research_lab.news_research import compute_self_predicting_news_bias
        nb = compute_self_predicting_news_bias()
        pev = nb.get("primary_event") or {}
        ub = nb.get("usd_bias") or {}
        spreds = nb.get("symbol_predictions") or []
        ewrs = nb.get("estimated_engine_win_rates") or []
        usd_bull_p = float(ub.get("usd_bull_prob_pct") or 50.0)
        usd_bear_p = float(ub.get("usd_bear_prob_pct") or 50.0)
        usd_lbl = str(ub.get("usd_bias_label") or "USD_NEUTRAL")
        u_tone = "green" if "BULL" in usd_lbl else ("red" if "BEAR" in usd_lbl else "amber")
        pred_cards = [
            f"""
            <article class="learning-report-card">
                <div class="learning-report-heading">
                    <h3>US Dollar ({escape(str(ub.get('usd_symbol') or 'DXYm'))}) · {escape(str(ub.get('usd_price') or '—'))}</h3>
                    <span class="status {u_tone}">{escape(usd_lbl)}</span>
                </div>
                <div style="display:flex;justify-content:space-between;font-size:12px;font-weight:700;margin:6px 0 4px;">
                    <span style="color:#22C55E;">USD BULL {usd_bull_p:.1f}%</span>
                    <span style="color:#EF4444;">USD BEAR {usd_bear_p:.1f}%</span>
                </div>
                <div style="width:100%;height:8px;border-radius:999px;background:#EF4444;overflow:hidden;margin-bottom:8px;">
                    <div style="width:{usd_bull_p:.1f}%;height:100%;background:#22C55E;"></div>
                </div>
                <p class="subtitle">
                    <strong>USD / Gold Inverse Corr (r):</strong> <code>{escape(str(ub.get('pearson_r_usd_xau', -0.65)))}</code>
                    (n={int(ub.get('correlation_samples') or 0)} H1 bars) · <strong>Trend:</strong> {escape(str(ub.get('usd_trend') or '—'))}
                </p>
                <p class="card-footer" style="margin-top:6px;">{escape(str(ub.get('inverse_rule') or ''))}</p>
            </article>
            """
        ]
        for sp in spreds:
            buy_p = float(sp.get("buy_prob_pct") or 50.0)
            sell_p = float(sp.get("sell_prob_pct") or 50.0)
            bias_lbl = str(sp.get("bias_label") or "NEUTRAL_TWO_WAY")
            b_tone = "green" if "BULLISH" in bias_lbl else ("red" if "BEARISH" in bias_lbl else "amber")
            pred_cards.append(
                f"""
                <article class="learning-report-card">
                    <div class="learning-report-heading">
                        <h3>{escape(str(sp.get('symbol')))} · Price {escape(str(sp.get('live_price') or '—'))}</h3>
                        <span class="status {b_tone}">{escape(bias_lbl)}</span>
                    </div>
                    <div style="display:flex;justify-content:space-between;font-size:12px;font-weight:700;margin:6px 0 4px;">
                        <span style="color:#22C55E;">BUY {buy_p:.1f}%</span>
                        <span style="color:#EF4444;">SELL {sell_p:.1f}%</span>
                    </div>
                    <div style="width:100%;height:8px;border-radius:999px;background:#EF4444;overflow:hidden;margin-bottom:8px;">
                        <div style="width:{buy_p:.1f}%;height:100%;background:#22C55E;"></div>
                    </div>
                    <p class="subtitle">
                        <strong>Expected Volatility:</strong> {escape(str(sp.get('expected_volatility_pct')))}% ·
                        <strong>Est. Range:</strong> ~${escape(str(sp.get('estimated_range_usd')))} ({escape(str(sp.get('estimated_pips')))} pips/pts)
                    </p>
                    <p class="card-footer" style="margin-top:6px;">Best-Fit Est.: <strong>{escape(str(sp.get('best_fit_engine') or '—'))}</strong></p>
                </article>
                """
            )
        wr_chips = " · ".join(
            f"<strong>{escape(str(w.get('engine')))} ({escape(str(w.get('magic')))}):</strong> ~{escape(str(w.get('estimated_win_rate_pct')))}% est. WR ({int(w.get('live_sample_trades') or 0)} live)"
            for w in ewrs
        )
        news_bias_html = f"""
        <section class="panel">
            <div class="research-status-bar">
                <div>
                    <div class="eyebrow">AUTONOMOUS SELF-PREDICTING NEWS &amp; MARKET BIAS ENGINE · PROBABILISTIC ESTIMATE</div>
                    <h2 class="panel-title">{escape(str(pev.get('title') or 'US PPI'))} — Independent Bot Forecast</h2>
                    <p class="subtitle">{escape(str(nb.get('macro_note') or ''))} · {escape(str(nb.get('disclaimer') or ''))}</p>
                </div>
                <div class="research-actions">
                    <span class="status amber">● NO AUTO-MUTATION</span>
                </div>
            </div>
            <form method="post" action="/api/news-feed" style="display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end;margin:10px 0 12px;padding:10px;border:1px solid var(--border);border-radius:10px;background:rgba(0,0,0,0.28);">
                <label style="font-size:11px;display:flex;flex-direction:column;gap:3px;">Event
                    <select name="event_id" style="padding:6px 8px;border-radius:7px;background:#0D0A09;color:#FAFAFA;border:1px solid var(--border);">
                        <option value="US_PPI_MM">US PPI m/m (17:30 GST)</option>
                        <option value="US_CORE_PPI_MM">US Core PPI m/m (17:30 GST)</option>
                        <option value="US_CPI_MM">US CPI m/m (17:30 GST)</option>
                        <option value="US_NFP">US NFP (17:30 GST)</option>
                        <option value="US_FOMC_RATE">US FOMC Rate (23:00 GST)</option>
                    </select>
                </label>
                <label style="font-size:11px;display:flex;flex-direction:column;gap:3px;">Oman GST Time
                    <input name="time_gst" type="text" value="{escape(str(pev.get('time_gst') or '17:30 GST (Oman UTC+4)'))}" style="width:170px;padding:6px 8px;border-radius:7px;background:#0D0A09;color:#FAFAFA;border:1px solid var(--border);">
                </label>
                <label style="font-size:11px;display:flex;flex-direction:column;gap:3px;">Previous
                    <input name="previous" type="text" value="{escape('' if pev.get('previous') is None else str(pev.get('previous')))}" placeholder="e.g. 0.2" style="width:82px;padding:6px 8px;border-radius:7px;background:#0D0A09;color:#FAFAFA;border:1px solid var(--border);">
                </label>
                <label style="font-size:11px;display:flex;flex-direction:column;gap:3px;">Forecast
                    <input name="forecast" type="text" value="{escape('' if pev.get('forecast') is None else str(pev.get('forecast')))}" placeholder="e.g. 0.3" style="width:82px;padding:6px 8px;border-radius:7px;background:#0D0A09;color:#FAFAFA;border:1px solid var(--border);">
                </label>
                <label style="font-size:11px;display:flex;flex-direction:column;gap:3px;">Actual
                    <input name="actual" type="text" value="{escape('' if pev.get('actual') is None else str(pev.get('actual')))}" placeholder="optional" style="width:82px;padding:6px 8px;border-radius:7px;background:#0D0A09;color:#FAFAFA;border:1px solid var(--border);">
                </label>
                <button type="submit" class="primary-btn" style="padding:7px 14px;border-radius:8px;cursor:pointer;">Save &amp; Recompute Bias</button>
            </form>
            <div class="learning-report-grid">{''.join(pred_cards)}</div>
            <p class="card-footer" style="margin-top:10px;"><strong>Estimated Engine Win Rates (Probabilistic Model):</strong> {wr_chips}</p>
        </section>
        """
    except Exception:
        news_bias_html = ""
    econ_news_html = econ_news_html + news_bias_html

    # Auto-Fed Morning/Evening Briefing Market Context (Key Levels, H4/H1 S/R Fields & Liquidity Heatmap)
    proposals_html = ""
    try:
        from manager.modules.research_lab.self_learning_advisor import load_latest_proposals
        prop_doc = load_latest_proposals()
        props = prop_doc.get("proposals") or []
        srcs = prop_doc.get("sources_aggregated") or {}
        if props:
            applied_cnt = sum(1 for pr in props if pr.get("applied_manually") is True)
            prop_cards = []
            for pr in props:
                prio = str(pr.get("priority") or "P3_INFO")
                pillar = str(pr.get("pillar") or "GENERAL").replace("_", " ")
                is_applied = bool(pr.get("applied_manually"))
                tone = "green" if is_applied else ("red" if "P1" in prio else ("amber" if "P2" in prio else "green"))
                badge_txt = f"APPLIED · {prio}" if is_applied else prio
                impl_note = str(pr.get("implementation_summary") or "")
                footer_txt = (
                    f"Status: <strong style='color:var(--green,#22c55e);'>APPLIED (User Approved · Daily Caps Untouched)</strong>"
                    if is_applied
                    else "Auto-Applied: <strong>No (Manual Approval Required · Daily Caps Untouched)</strong>"
                )
                impl_html = (
                    f"<p style='font-size:11px;color:var(--green,#22c55e);margin:6px 0 0;'><strong>Implemented:</strong> {escape(impl_note)}</p>"
                    if (is_applied and impl_note)
                    else ""
                )
                prop_cards.append(
                    f"""
                    <article class="learning-report-card">
                        <div class="learning-report-heading">
                            <h3>{escape(str(pr.get('target_engine') or 'Engine'))} · {escape(str(pr.get('category') or 'INSIGHT'))}</h3>
                            <span class="status {tone}">{escape(badge_txt)}</span>
                        </div>
                        <p style="font-size:11px;color:var(--cyan);font-weight:700;margin:0 0 6px;">PILLAR: {escape(pillar)}</p>
                        <p class="subtitle"><strong>Finding:</strong> {escape(str(pr.get('finding') or ''))}</p>
                        <p style="font-size:12px;margin:6px 0 0;"><strong>Recommended Adjustment:</strong> {escape(str(pr.get('recommended_adjustment') or ''))}</p>
                        {impl_html}
                        <p class="card-footer" style="margin-top:8px;">{footer_txt}</p>
                    </article>
                    """
                )
            proposals_html = f"""
            <section class="panel">
                <div class="research-status-bar">
                    <div>
                        <div class="eyebrow">SELF-LEARNING &amp; IMPROVEMENT ADVISOR · ADVISORY ONLY</div>
                        <h2 class="panel-title">Self-Learned Insights &amp; Recommended Adjustments</h2>
                        <p class="subtitle">Aggregated from Research Lab reports, briefing snapshots, backtest CSV, and {int(srcs.get('mt5_closed_trades_analyzed') or 0)} closed MT5 Demo trades (270001–270004). Never auto-mutates live rules.</p>
                    </div>
                    <div class="research-actions">
                        <span class="status {'green' if applied_cnt else 'amber'}">● {applied_cnt}/{len(props)} APPLIED · MANUAL REVIEW</span>
                    </div>
                </div>
                <p class="card-footer">
                    Saved Report: <code>manager/research_lab_proposals.json</code> ·
                    Generated UTC: <code>{escape(str(prop_doc.get('generated_at_utc') or '—'))}</code>
                </p>
                <div class="learning-report-grid">{''.join(prop_cards)}</div>
            </section>
            """
    except Exception:
        proposals_html = ""

    briefing_knowledge_html = ""
    try:
        from manager.modules.research_lab.briefing_knowledge_bridge import load_briefing_knowledge_summary
        bk_summary = load_briefing_knowledge_summary(limit=5)
        bk_meta = bk_summary.get("meta") or {}
        bk_latest = bk_summary.get("latest") or {}
        bk_syms = bk_latest.get("symbols") or []
        bk_hist = bk_summary.get("recent_snapshots") or []
        basis_txt = bk_latest.get("liquidity_data_basis") or (
            "Derived from MT5 OHLC swing, session extreme, range boundary, psychological level, and tick-volume structure (not full Level-2 order-book depth)."
        )
        sym_cards = []
        for s in bk_syms:
            sess = s.get("sessions") or {}
            a_s = sess.get("asia") or {}
            l_s = sess.get("london") or {}
            n_s = sess.get("new_york") or {}
            res_html = "".join(
                f"<li><strong>R ({escape(str(z.get('timeframe')))}):</strong> "
                f"{escape(str(z.get('zone_low')))} – {escape(str(z.get('zone_high')))} "
                f"({escape(str(z.get('touches')))} touches, {escape(str(z.get('distance_pct')))}%)</li>"
                for z in (s.get("resistance_zones") or [])
            ) or "<li>No major resistance mapped.</li>"
            sup_html = "".join(
                f"<li><strong>S ({escape(str(z.get('timeframe')))}):</strong> "
                f"{escape(str(z.get('zone_low')))} – {escape(str(z.get('zone_high')))} "
                f"({escape(str(z.get('touches')))} touches, {escape(str(z.get('distance_pct')))}%)</li>"
                for z in (s.get("support_zones") or [])
            ) or "<li>No major support mapped.</li>"
            liq_rows = "".join(
                f"<tr><td><strong>{escape(str(p.get('side')))}</strong></td>"
                f"<td>{escape(str(p.get('price')))}</td>"
                f"<td>{escape(str(p.get('intensity')))}</td>"
                f"<td>{escape(', '.join(p.get('sources') or []))}</td>"
                f"<td>{escape(str(p.get('distance_pct')))}%</td></tr>"
                for p in (s.get("liquidity_heatmap") or [])
            )
            sym_cards.append(
                f"""
                <article class="learning-report-card">
                    <div class="learning-report-heading">
                        <h3>{escape(str(s.get('symbol')))} · Price {escape(str(s.get('price')))}</h3>
                        <span>Day {escape(str(s.get('day_low')))} – {escape(str(s.get('day_high')))}</span>
                    </div>
                    <p class="subtitle">
                        <strong>PDH / PDL:</strong> {escape(str(s.get('pdh')))} / {escape(str(s.get('pdl')))} ·
                        <strong>Asia:</strong> {escape(str(a_s.get('low') or '—'))}–{escape(str(a_s.get('high') or '—'))} ·
                        <strong>London:</strong> {escape(str(l_s.get('low') or '—'))}–{escape(str(l_s.get('high') or '—'))} ·
                        <strong>NY:</strong> {escape(str(n_s.get('low') or '—'))}–{escape(str(n_s.get('high') or '—'))}
                    </p>
                    <p style="margin:6px 0 4px;"><strong>Major H4/H1 Support &amp; Resistance Fields</strong></p>
                    <ul style="margin:0 0 8px 16px;padding:0;font-size:12px;">{res_html}{sup_html}</ul>
                    <p style="margin:6px 0 4px;"><strong>Liquidity Heatmap Zones (BSL / SSL)</strong></p>
                    <div style="overflow-x:auto;">
                        <table class="data-table">
                            <thead><tr><th>Pool</th><th>Price</th><th>Heat</th><th>Cluster Sources</th><th>Dist</th></tr></thead>
                            <tbody>{liq_rows or '<tr><td colspan="5">No nearby clusters mapped.</td></tr>'}</tbody>
                        </table>
                    </div>
                </article>
                """
            )
        hist_rows = "".join(
            f"<li><code>{escape(str(h.get('saved_at_utc') or '—'))}</code> · "
            f"<strong>{escape(str(h.get('briefing_period') or '—'))}</strong> · "
            f"Trigger: {escape(str(h.get('trigger') or '—'))} · "
            f"Symbols: {len(h.get('symbols') or [])}</li>"
            for h in bk_hist
        )
        briefing_knowledge_html = f"""
        <section class="panel">
            <div class="research-status-bar">
                <div>
                    <div class="eyebrow">AUTO-FED MORNING / EVENING BRIEFING KNOWLEDGE STORE</div>
                    <h2 class="panel-title">Key Levels, H4/H1 S/R Fields &amp; Liquidity Heatmap</h2>
                    <p class="subtitle">{escape(basis_txt)}</p>
                </div>
                <div class="research-actions">
                    <span class="status green">● AUTO-FEED ARMED ({int(bk_meta.get('total_snapshots') or 0)} SNAPSHOTS)</span>
                </div>
            </div>
            <p class="card-footer">
                Latest Period: <strong>{escape(str(bk_meta.get('briefing_period') or '—'))}</strong> ·
                Last Trigger: <strong>{escape(str(bk_meta.get('last_trigger') or '—'))}</strong> ·
                Saved UTC: <code>{escape(str(bk_meta.get('saved_at_utc') or '—'))}</code>
            </p>
            <div class="learning-report-grid">
                {''.join(sym_cards) if sym_cards else '<p class="subtitle">Open /command-deck or trigger a Voice Briefing to auto-feed the latest MT5 Key Levels &amp; Liquidity Heatmap snapshot.</p>'}
            </div>
            {f'<details class="report-details" style="margin-top:12px;"><summary>Recent Auto-Fed Daily Briefing Snapshots ({len(bk_hist)})</summary><ul style="margin:8px 0 0 18px;font-size:12px;">{hist_rows}</ul></details>' if hist_rows else ''}
        </section>
        """
    except Exception:
        briefing_knowledge_html = ""

    modules_registry_html = f"""
    <details class="report-details">
      <summary>Research Lab Module Registry ({report_count}/{len(MODULES)} reporting)</summary>
      <div class="research-modules-grid">
        {module_cards_html}
      </div>
    </details>
    """

    top4_shadow_html = ""
    try:
        top4_path = Path(__file__).resolve().parents[5] / "manager" / "modules" / "research_lab" / "reports" / "top4_shadow_comparison_latest.json"
        if not top4_path.exists():
            top4_path = Path(r"c:\Users\User\OneDrive\Desktop\tradingbot\manager\modules\research_lab\reports\top4_shadow_comparison_latest.json")
        if top4_path.exists():
            top4_doc = json.loads(top4_path.read_text(encoding="utf-8"))
            top4_json_str = json.dumps(top4_doc, default=str).replace("</", "<\\/")
            top4_shadow_html = f"""
            <section class="panel" id="rlTop4ShadowPanel">
                <div class="research-status-bar">
                    <div>
                        <div class="eyebrow">PROMOTED TOP 4 SHADOW ENGINES · 1-WEEK BACKTEST COMPARISON (SHADOW ONLY · NO EXEC)</div>
                        <h2 class="panel-title">Top 4 Shadow Engines — 7-Day Virtual Capital Comparison ($100 / $200)</h2>
                        <p class="subtitle">2 MTF_PASS (XAUUSDm_SESSION_RANGE_BO [H1]) + 2 ACTIVE_SHADOW (USTECm_SMC_SWEEP_REV [M15]) · Causal 0.5% risk/trade · As of <code>{escape(str((top4_doc.get('window_gst') or {}).get('as_of') or top4_doc.get('generated_at_utc') or '—'))}</code></p>
                    </div>
                    <div class="research-actions" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                        <button type="button" class="btn rl-cap-btn active" data-cap="100" style="padding:6px 12px;border-radius:8px;border:1px solid #ff8c00;background:rgba(255,140,0,0.25);color:#fff;font-weight:700;cursor:pointer;">$100 Virtual</button>
                        <button type="button" class="btn rl-cap-btn" data-cap="200" style="padding:6px 12px;border-radius:8px;border:1px solid rgba(56,189,248,0.45);background:rgba(15,23,42,0.8);color:#cbd5e1;font-weight:700;cursor:pointer;">$200 Virtual</button>
                        <button type="button" id="rlOpenTop4Popup" style="padding:6px 12px;border-radius:8px;border:1px solid #38bdf8;background:rgba(56,189,248,0.18);color:#38bdf8;font-weight:700;cursor:pointer;">📊 Open 7-Day &amp; D/W/M Popup ↗</button>
                    </div>
                </div>
                <div id="rlTop4TableWrap" style="margin-top:10px;overflow-x:auto;"></div>
            </section>
            <div id="rlTop4Modal" style="display:none;position:fixed;inset:0;background:rgba(4,7,14,0.86);z-index:9500;padding:24px;overflow:auto;">
                <div style="max-width:1180px;margin:0 auto;background:#0e1628;border:1px solid rgba(255,140,0,0.45);border-radius:14px;padding:18px 20px;color:#f1f5f9;">
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;border-bottom:1px solid rgba(148,163,184,0.2);padding-bottom:10px;margin-bottom:14px;">
                        <div>
                            <div style="font-size:11px;letter-spacing:0.9px;color:#ff8c00;font-weight:800;">RESEARCH LAB BACKTEST POPUP · ISOLATED VIRTUAL CAPITAL</div>
                            <h3 style="margin:4px 0 0;font-size:18px;color:#fff;">Top 4 Promoted Shadow Engines — 7-Day Trades &amp; Daily / Weekly / Monthly Breakdown</h3>
                        </div>
                        <div style="display:flex;gap:8px;align-items:center;">
                            <button type="button" class="rl-cap-btn active" data-cap="100" style="padding:5px 11px;border-radius:8px;border:1px solid #ff8c00;background:rgba(255,140,0,0.25);color:#fff;font-weight:700;cursor:pointer;">$100</button>
                            <button type="button" class="rl-cap-btn" data-cap="200" style="padding:5px 11px;border-radius:8px;border:1px solid rgba(56,189,248,0.45);background:rgba(15,23,42,0.8);color:#cbd5e1;font-weight:700;cursor:pointer;">$200</button>
                            <button type="button" id="rlCloseTop4Popup" style="padding:5px 12px;border-radius:8px;border:1px solid rgba(239,68,68,0.5);background:rgba(239,68,68,0.16);color:#fecaca;font-weight:700;cursor:pointer;">✕ Close</button>
                        </div>
                    </div>
                    <div id="rlTop4ModalCards" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-bottom:14px;"></div>
                    <div id="rlTop4ModalLog" style="overflow-x:auto;"></div>
                </div>
            </div>
            <script>
            (function() {{
                var TOP4 = {top4_json_str};
                var activeCap = '100';
                function fmtUsd(v) {{
                    var n = Number(v || 0);
                    return (n >= 0 ? '+$' : '-$') + Math.abs(n).toFixed(2);
                }}
                function clrUsd(v) {{ return Number(v || 0) >= 0 ? '#10b981' : '#ef4444'; }}
                function renderTop4() {{
                    var engs = (TOP4 && TOP4.engines) || [];
                    var rows = engs.map(function(e) {{
                        var c = (e.capitals && e.capitals[activeCap]) || {{}};
                        var d = c.daily || {{}}, w = c.weekly || {{}}, m = c.monthly || {{}};
                        var bClr = e.badge === 'MTF_PASS' ? '#38bdf8' : '#10b981';
                        return '<tr>'
                            + '<td style="font-weight:800;color:#ff8c00;">#' + e.rank + '</td>'
                            + '<td style="font-weight:700;color:#fff;">' + e.name + '</td>'
                            + '<td><span style="color:' + bClr + ';font-weight:800;font-size:11px;">' + e.badge + '</span></td>'
                            + '<td style="font-weight:700;">$' + activeCap + '</td>'
                            + '<td>' + (w.trades || 0) + 'T (' + (w.tp || 0) + ' TP / ' + (w.sl || 0) + ' SL)</td>'
                            + '<td style="color:' + clrUsd(w.pnl_usd) + ';font-weight:800;">' + fmtUsd(w.pnl_usd) + '</td>'
                            + '<td style="font-weight:700;color:#fff;">$' + Number(w.ending_balance_usd || activeCap).toFixed(2) + '</td>'
                            + '<td>' + (m.trades || 0) + 'T · <span style="color:' + clrUsd(m.pnl_usd) + ';font-weight:700;">' + fmtUsd(m.pnl_usd) + '</span></td>'
                            + '</tr>';
                    }}).join('');
                    var wrap = document.getElementById('rlTop4TableWrap');
                    if (wrap) {{
                        wrap.innerHTML = '<table style="width:100%;border-collapse:collapse;font-size:12.5px;"><thead><tr style="text-align:left;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.2);">'
                            + '<th style="padding:7px;">#</th><th style="padding:7px;">Promoted Engine</th><th style="padding:7px;">Badge</th><th style="padding:7px;">Virtual Capital</th>'
                            + '<th style="padding:7px;">7-Day Trades (TP/SL)</th><th style="padding:7px;">7-Day Net P&amp;L</th><th style="padding:7px;">7-Day End Bal</th><th style="padding:7px;">30-Day (Trades · P&amp;L)</th>'
                            + '</tr></thead><tbody>' + rows + '</tbody></table>';
                    }}
                    var cards = document.getElementById('rlTop4ModalCards');
                    if (cards) {{
                        cards.innerHTML = engs.map(function(e) {{
                            var c = (e.capitals && e.capitals[activeCap]) || {{}};
                            var d = c.daily || {{}}, w = c.weekly || {{}}, m = c.monthly || {{}};
                            return '<div style="background:#131d33;border:1px solid rgba(56,189,248,0.28);border-radius:10px;padding:12px;">'
                                + '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;"><span style="color:#ff8c00;font-weight:800;font-size:11px;">#' + e.rank + ' · ' + e.badge + '</span><span style="color:#38bdf8;font-weight:800;font-size:11px;">Virtual $' + activeCap + '</span></div>'
                                + '<div style="font-weight:800;color:#fff;font-size:12.5px;margin-bottom:8px;">' + e.name + '</div>'
                                + '<table style="width:100%;font-size:11.5px;border-collapse:collapse;">'
                                + '<tr style="color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.15);"><td>Period</td><td>Trades</td><td>TP / SL</td><td style="text-align:right;">P&amp;L</td></tr>'
                                + '<tr><td>Daily (24h)</td><td>' + (d.trades || 0) + '</td><td>' + (d.tp || 0) + ' / ' + (d.sl || 0) + '</td><td style="text-align:right;color:' + clrUsd(d.pnl_usd) + ';font-weight:700;">' + fmtUsd(d.pnl_usd) + '</td></tr>'
                                + '<tr><td>Weekly (7d)</td><td>' + (w.trades || 0) + '</td><td>' + (w.tp || 0) + ' / ' + (w.sl || 0) + '</td><td style="text-align:right;color:' + clrUsd(w.pnl_usd) + ';font-weight:700;">' + fmtUsd(w.pnl_usd) + '</td></tr>'
                                + '<tr><td>Monthly (30d)</td><td>' + (m.trades || 0) + '</td><td>' + (m.tp || 0) + ' / ' + (m.sl || 0) + '</td><td style="text-align:right;color:' + clrUsd(m.pnl_usd) + ';font-weight:700;">' + fmtUsd(m.pnl_usd) + '</td></tr>'
                                + '</table></div>';
                        }}).join('');
                    }}
                    var logEl = document.getElementById('rlTop4ModalLog');
                    if (logEl) {{
                        var trs = [];
                        engs.forEach(function(e) {{
                            (e.weekly_trades_log || []).forEach(function(t) {{
                                var p = (Number(activeCap) * 0.005) * Number(t.r_mult || 0);
                                trs.push('<tr><td>' + e.name + '</td><td>' + t.entry_gst + '</td><td>' + t.exit_gst + '</td><td>' + t.side + '</td><td>' + t.outcome + '</td><td style="color:' + clrUsd(p) + ';font-weight:700;">' + fmtUsd(p) + '</td></tr>');
                            }});
                        }});
                        logEl.innerHTML = '<div style="font-size:11px;font-weight:800;color:#94a3b8;margin-bottom:6px;text-transform:uppercase;">Simulated 7-Day Trade Log (Virtual $' + activeCap + ' · 0.5% risk/trade)</div>'
                            + '<table style="width:100%;border-collapse:collapse;font-size:11.5px;"><thead><tr style="text-align:left;color:#94a3b8;border-bottom:1px solid rgba(148,163,184,0.2);"><th>Engine</th><th>Entry (GST)</th><th>Exit (GST)</th><th>Side</th><th>Outcome</th><th>Sim P&amp;L</th></tr></thead><tbody>'
                            + (trs.length ? trs.join('') : '<tr><td colspan="6" style="color:#94a3b8;padding:8px;">No simulated trades triggered in the last 7 days for these variants.</td></tr>')
                            + '</tbody></table>';
                    }}
                }}
                document.querySelectorAll('.rl-cap-btn').forEach(function(b) {{
                    b.addEventListener('click', function() {{
                        activeCap = b.getAttribute('data-cap') || '100';
                        document.querySelectorAll('.rl-cap-btn').forEach(function(x) {{
                            var on = x.getAttribute('data-cap') === activeCap;
                            x.style.background = on ? 'rgba(255,140,0,0.25)' : 'rgba(15,23,42,0.8)';
                            x.style.borderColor = on ? '#ff8c00' : 'rgba(56,189,248,0.45)';
                            x.style.color = on ? '#fff' : '#cbd5e1';
                        }});
                        renderTop4();
                    }});
                }});
                var ob = document.getElementById('rlOpenTop4Popup');
                var cb = document.getElementById('rlCloseTop4Popup');
                var md = document.getElementById('rlTop4Modal');
                if (ob && md) ob.addEventListener('click', function() {{ md.style.display = 'block'; renderTop4(); }});
                if (cb && md) cb.addEventListener('click', function() {{ md.style.display = 'none'; }});
                renderTop4();
            }})();
            </script>
            """
    except Exception:
        top4_shadow_html = ""

    return f"""
    <section class="research-overview">

        {control_panel_html}
        {top4_shadow_html}
        {econ_news_html}
        {proposals_html}
        {briefing_knowledge_html}
        {learning_html}
        {trade_images_html}
        {research_html}
        {render_research_charts(chart_source)}
        {evaluation_html}
        {modules_registry_html}
        {result_html}

    </section>
    """

