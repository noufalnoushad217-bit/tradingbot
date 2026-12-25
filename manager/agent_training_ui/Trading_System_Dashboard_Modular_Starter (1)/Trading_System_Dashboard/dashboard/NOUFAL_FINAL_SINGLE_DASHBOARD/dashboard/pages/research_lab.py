"""
Deep Research Lab Dashboard.

Research only. This page does not execute trades.
Research starts only when Run Research is clicked.
"""

from pathlib import Path
from html import escape
from datetime import datetime, timezone
import sys
import json
import threading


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
    temporary_path = report_path.with_suffix(".tmp")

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

        temporary_path.replace(report_path)

    except Exception:
        try:
            if temporary_path.exists():
                temporary_path.unlink()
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

            _LAST_RESULT = {
                "status": "error",
                "message": _LAST_ERROR,
                "research_only": True,
            }

            LAST_ACTION_RESULT = _LAST_RESULT

            return _LAST_RESULT

        try:
            result = coordinator.run_all_research()

            if not isinstance(result, dict):
                raise TypeError(
                    "run_all_research() did not return a dictionary."
                )

            _LAST_RESULT = dict(result)
            _LAST_ERROR = None

            # Save only after the coordinator returns a result.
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

            _LAST_RESULT = {
                "status": "error",
                "message": _LAST_ERROR,
                "research_only": True,
            }

            LAST_ACTION_RESULT = _LAST_RESULT

            return _LAST_RESULT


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
            <h3>{number:02d} Â· {escape(name)}</h3>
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
                    â€” {escape(status)}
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
        <h3>{number:02d} Â· {escape(name)}</h3>
        <p><strong>Status:</strong> {category_status}</p>
        {''.join(report_html)}
    </article>
    """


# ============================================================
# DASHBOARD RENDER
# ============================================================

def render():
    """
    Render the dashboard without automatically running research.

    Previously saved reports are loaded for display.
    """

    global _LAST_RESULT, _LAST_ERROR

    coordinator, connection_error = get_coordinator()

    with _STATE_LOCK:
        result = as_dict(_LAST_RESULT)

    # Recover a saved result after a dashboard restart.
    if not result:
        saved_result = load_saved_research_result()

        if saved_result:
            result = saved_result

            with _STATE_LOCK:
                if not _LAST_RESULT:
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
        result = as_dict(LAST_ACTION_RESULT)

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

    if _LAST_ERROR:
        status = "ERROR"
        message = _LAST_ERROR

    report_count = sum(
        1
        for name in MODULES
        if any(
            key in reports
            for key in REPORT_MAP.get(name, ())
        )
    )

    cards = "".join(
        render_module_card(number, name, reports)
        for number, name in enumerate(MODULES, 1)
    )

    evaluation_html = ""

    if evaluations:
        evaluation_html = f"""
        <section class="panel">
            <h2>Research Evaluations</h2>
            <pre>{escape(safe_json_dump(evaluations)[:12000])}</pre>
        </section>
        """

    result_html = ""

    if result:
        result_html = f"""
        <section class="panel">
            <h2>Coordinator Summary</h2>
            <pre>{escape(safe_json_dump(result)[:14000])}</pre>
        </section>
        """

    report_path_html = ""

    saved_path = result.get("report_saved_to")

    if saved_path:
        report_path_html = f"""
        <p>
            <strong>Report file:</strong>
            <code>{escape(str(saved_path))}</code>
        </p>
        """
    elif result.get("saved_at_utc"):
        try:
            report_path_html = f"""
            <p>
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
        <div class="notice">
            {escape(save_message)}
        </div>
        """
    else:
        save_notice_html = ""

    return f"""
    <section class="research-overview">

        <h2>Deep Research Lab</h2>

        <p class="subtitle">
            Research and evidence analysis only.
            No trade execution.
        </p>

        <div class="cards">

            <article>
                <h3>Research Coordinator</h3>
                <p>
                    <strong>
                        {"CONNECTED" if connected else "NOT CONNECTED"}
                    </strong>
                </p>
                <p>{escape(str(message))}</p>
            </article>

            <article>
                <h3>Research Run Status</h3>
                <p><strong>{escape(status)}</strong></p>
                <p>
                    Opening this page does not automatically
                    start research.
                </p>
            </article>

            <article>
                <h3>Module Slots</h3>
                <p><strong>15</strong></p>
                <p>Configured dashboard categories.</p>
            </article>

            <article>
                <h3>Categories With Reports</h3>
                <p><strong>{report_count} / 15</strong></p>
                <p>
                    Categories with at least one matching
                    report in the available result.
                </p>
            </article>

        </div>

        <div class="notice">
            Missing data and module errors must not be treated
            as successful research. This page does not place trades.
        </div>

        {save_notice_html}
        {report_path_html}

        <p>
            <a
                class="active"
                href="/research-lab?action=run"
                style="
                    display:inline-block;
                    padding:12px 18px;
                    border-radius:10px;
                    text-decoration:none;
                    font-weight:700;
                "
            >
                Run Research
            </a>
        </p>

        <p class="subtitle">
            Click once and wait for the research run to finish.
        </p>

        <div class="cards">
            {cards}
        </div>

        {evaluation_html}
        {result_html}

    </section>
    """
