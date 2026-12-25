
"""Reports page: Research Coordinator and Manager Decision Log."""

import html
import json


try:
    from dashboard.services.report_loader import get_latest_reports
    from dashboard.services.research_charts import render_research_charts
except ImportError:
    from services.report_loader import get_latest_reports
    from services.research_charts import render_research_charts


# ============================================================
# SAFE HTML HELPERS
# ============================================================

def _safe(value):
    if value is None:
        return "—"

    if isinstance(value, (dict, list)):
        value = json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            default=str,
        )

    return html.escape(str(value))


def _item(label, value):
    return (
        f"<p><strong>{_safe(label)}:</strong> "
        f"{_safe(value)}</p>"
    )


def _format_list(values, empty_message="No data available."):
    if values is None or values == "" or values == []:
        return f"<p>{_safe(empty_message)}</p>"

    if not isinstance(values, (list, tuple)):
        values = [values]

    items = "".join(
        f"<li>{_safe(value)}</li>"
        for value in values
    )

    return f"<ul>{items}</ul>"


def _format_notes(notes):
    return _format_list(
        notes,
        empty_message="No additional research notes.",
    )


def _format_details(value):
    if value is None or value == "":
        return "<p>No details provided.</p>"

    if isinstance(value, dict):
        rows = "".join(
            _item(key.replace("_", " ").title(), item)
            for key, item in value.items()
        )
        return rows or "<p>No details provided.</p>"

    if isinstance(value, (list, tuple)):
        return _format_list(value)

    return f"<p>{_safe(value)}</p>"


# ============================================================
# RESEARCH MODULE CARDS
# ============================================================

def _extract_module_metrics(report):
    """Collect real scalar metrics from top-level or nested 'overall'/'summary' dicts."""
    metric_keys = (
        "source",
        "files_found",
        "results_found",
        "trade_records",
        "resolved_trades",
        "wins",
        "losses",
        "win_rate_pct",
        "net_r",
        "average_r",
        "profit_factor",
        "profit_factor_r",
        "max_drawdown_r",
        "costs_included",
        "market_condition",
        "trend",
        "momentum",
        "volatility",
    )
    metrics = {}
    for key in metric_keys:
        val = report.get(key)
        if isinstance(val, (str, int, float, bool)) and str(val).strip() != "":
            metrics[key] = val

    for nested_key in ("overall", "existing_csv_analysis", "strategy_counts"):
        nested = report.get(nested_key)
        if not isinstance(nested, dict):
            continue
        for k, v in nested.items():
            if k not in metrics and isinstance(v, (str, int, float, bool)) and str(v).strip() != "":
                metrics[k] = v

    return metrics


def _render_module_reports(reports):
    cards = []

    for report in reports:
        if not isinstance(report, dict):
            continue

        module = (
            report.get("module_key")
            or report.get("module")
            or "Unknown module"
        )
        status = report.get("status", "Not specified")

        message = (
            report.get("message")
            or report.get("summary")
            or report.get("conclusion")
            or report.get("note")
        )
        if not message and isinstance(report.get("overall_comparison"), dict):
            message = report["overall_comparison"].get("note")

        metrics = _extract_module_metrics(report)
        findings = report.get("findings")
        limitations = report.get("limitations")
        notes = report.get("notes")
        recommendations = report.get("recommendations")

        details = ""

        if message:
            details += _item("Details", message)

        if metrics:
            details += "<h5>Key Metrics</h5>" + "".join(
                _item(k.replace("_", " ").title(), v)
                for k, v in list(metrics.items())[:10]
            )

        if findings:
            details += (
                "<h5>Findings</h5>"
                + _format_details(findings)
            )

        if limitations:
            details += (
                "<h5>Limitations</h5>"
                + _format_details(limitations)
            )

        if notes:
            details += (
                "<h5>Notes</h5>"
                + _format_details(notes)
            )

        if recommendations:
            details += (
                "<h5>Recommendations</h5>"
                + _format_details(recommendations)
            )

        if not details:
            details = "<p>No summary available.</p>"

        cards.append(f"""
        <article>
            <h4>{_safe(module)}</h4>
            {_item("Status", status)}
            {details}
        </article>
        """)

    return "".join(cards) or "<p>No module reports found.</p>"


# ============================================================
# RESEARCH EVALUATION CARDS
# ============================================================

def _render_evaluations(evaluations):
    cards = []

    for evaluation in evaluations:
        if not isinstance(evaluation, dict):
            continue

        module = (
            evaluation.get("source_module")
            or evaluation.get("module_key")
            or evaluation.get("module")
            or "Evaluation"
        )

        assessment = (
            evaluation.get("assessment")
            or evaluation.get("result")
            or evaluation.get("status")
            or "—"
        )
        status = evaluation.get("status")

        score = evaluation.get("score", "—")
        sample_size = evaluation.get("sample_size")
        oos = evaluation.get("independent_out_of_sample")
        costs = evaluation.get("transaction_costs_included")
        findings = evaluation.get("findings")
        blockers = evaluation.get("blockers")
        limitations = evaluation.get("limitations")
        recommendations = evaluation.get("recommendations")
        warning = evaluation.get("warning")

        extra_meta = ""
        if status and str(status).upper() != str(assessment).upper():
            extra_meta += _item("Status", status)
        if sample_size is not None:
            extra_meta += _item("Sample Size", sample_size)
        if oos is not None:
            extra_meta += _item("Out-of-Sample", oos)
        if costs is not None:
            extra_meta += _item("Costs Included", costs)

        findings_html = (
            "<h5>Findings</h5>" + _format_list(findings, "No findings recorded.")
            if findings
            else ""
        )
        limitations_html = (
            "<h5>Limitations</h5>" + _format_details(limitations)
            if limitations
            else ""
        )
        warning_html = _item("Note", warning) if warning else ""

        cards.append(f"""
        <article>
            <h4>{_safe(module)}</h4>
            {_item("Assessment", assessment)}
            {extra_meta}
            {_item("Score", score)}

            {findings_html}

            <h5>Blockers</h5>
            {_format_list(blockers, "No blockers recorded.")}

            {limitations_html}

            <h5>Recommendations</h5>
            {_format_details(recommendations)}
            {warning_html}
        </article>
        """)

    return "".join(cards) or "<p>No evaluations found.</p>"


# ============================================================
# MANAGER DECISION LOG
# ============================================================

def _module_decision_summary(module_name, module_data):
    """Render a compact, safe summary of one AMD/SMC/MARKET report."""
    if not isinstance(module_data, dict):
        return _item(module_name, module_data)

    report = module_data.get("report", {})
    if not isinstance(report, dict):
        report = {}

    fields = [
        _item("Module", module_name),
        _item("Module Status", module_data.get("status")),
    ]

    if report:
        fields.extend([
            _item("Direction", report.get("direction")),
            _item("Confidence", report.get("confidence")),
            _item("Valid", report.get("valid")),
        ])

    if module_data.get("error"):
        fields.append(_item("Error", module_data.get("error")))

    return "<section>" + "".join(fields) + "</section>"


def _render_manager_log(manager_log):
    if manager_log is None or manager_log == [] or manager_log == {}:
        return """
        <article>
            <h4>Manager Decision Log</h4>
            <p>Not connected — no verified Manager decision-history file found.</p>
            <p>Research Coordinator reports remain available independently.</p>
        </article>
        """

    if isinstance(manager_log, list):
        entries = manager_log[-20:]
    elif isinstance(manager_log, dict):
        entries = manager_log.get("decisions")
        if not isinstance(entries, list):
            entries = manager_log.get("entries")
        if not isinstance(entries, list):
            entries = [manager_log]
        entries = entries[-20:]
    else:
        entries = [manager_log]

    cards = []

    for entry in reversed(entries):
        if not isinstance(entry, dict):
            cards.append(f"<article><pre>{_safe(entry)}</pre></article>")
            continue

        # New JSONL format: {logged_at, candle_time, safety, result}
        result = entry.get("result")
        if not isinstance(result, dict):
            result = entry

        safety = entry.get("safety", {})
        if not isinstance(safety, dict):
            safety = {}

        timestamp = (
            entry.get("logged_at")
            or result.get("timestamp")
            or entry.get("timestamp")
            or entry.get("time")
            or "—"
        )
        candle_time = entry.get("candle_time")
        decision = (
            result.get("status")
            or entry.get("decision")
            or entry.get("action")
            or "—"
        )
        reason = (
            result.get("message")
            or entry.get("reason")
            or entry.get("message")
            or "—"
        )

        details = result.get("details")
        if not isinstance(details, dict):
            details = {}

        module_sections = []
        for module_name in ("sr_shift", "ema_pull12", "amd", "smc", "market"):
            if module_name in details and details.get(module_name):
                module_sections.append(
                    _module_decision_summary(
                        module_name.upper(),
                        details.get(module_name),
                    )
                )

        source_engine = result.get("source_engine") or result.get("strategy") or entry.get("strategy")
        strategy_mode = result.get("strategy_mode") or safety.get("strategy_mode")
        strategy_profile = result.get("strategy_profile")
        magic_number = result.get("magic_number") if result.get("magic_number") is not None else safety.get("magic_number")
        order_comment = result.get("order_comment")
        legacy_risk = entry.get("risk_checks")
        legacy_outcome = entry.get("outcome")

        card = f"""
        <article>
            <h4>Manager Decision — {_safe(decision)}</h4>
            {_item("Analysis Time", timestamp)}
            {_item("Symbol", result.get("symbol", entry.get("symbol")))}
            {_item("Closed Candle", candle_time)}
            {_item("Strategy Mode", strategy_mode)}
            {_item("Source Engine", source_engine)}
            {_item("Profile", strategy_profile)}
            {_item("Magic Number", magic_number)}
            {_item("Order Comment", order_comment)}
            {_item("Direction", result.get("direction", entry.get("direction")))}
            {_item("Confidence", result.get("confidence", entry.get("confidence")))}
            {_item("CEO Approved", result.get("approved", entry.get("approved")))}
            {_item("Execution Attempted", result.get("execution_attempted", entry.get("execution_attempted")))}
            {_item("Execution Success", result.get("execution_success", entry.get("execution_success")))}
            {_item("Reason", reason)}
            {_item("DEMO_ONLY", safety.get("demo_only"))}
            {_item("REQUIRE_CEO_APPROVAL", safety.get("require_ceo_approval"))}
            {_item("AUTO_EXECUTE", safety.get("auto_execute"))}
            {_item("Legacy Risk Checks", legacy_risk)}
            {_item("Legacy Outcome", legacy_outcome)}
            {"<h5>Strategy and Market Reports</h5>" + "".join(module_sections) if module_sections else ""}
        </article>
        """
        cards.append(card)

    return "".join(cards) or """
    <article><p>No Manager decisions recorded yet.</p></article>
    """


# ============================================================
# MAIN REPORTS PAGE
# ============================================================

def render():
    try:
        data = get_latest_reports()
    except Exception as exc:
        return f"""
        <div class="cards">
            <article>
                <h3>Reports Loading Error</h3>
                <p>{_safe(exc)}</p>
            </article>
        </div>
        """

    research = data.get("research")
    reports = data.get("reports", [])
    evaluations = data.get("evaluations", [])
    manager_log = data.get("manager_log")

    # --------------------------------------------------------
    # RESEARCH NOT CONNECTED
    # --------------------------------------------------------

    if not data.get("connected") or not isinstance(research, dict):
        return f"""
        <div class="cards">
            <article>
                <h3>Research Coordinator Report</h3>
                <p>{_safe(data.get("message", "Not loaded"))}</p>
            </article>
        </div>

        <h3>Manager Decision Log</h3>
        <div class="cards">
            {_render_manager_log(manager_log)}
        </div>
        """

    # --------------------------------------------------------
    # RESEARCH COORDINATOR SUMMARY
    # --------------------------------------------------------

    coordinator_html = f"""
    <article>
        <h3>Research Coordinator Report</h3>

        {_item("Lab", research.get("lab"))}
        {_item("Status", research.get("status"))}
        {_item("Research Completed", research.get("research_completed"))}
        {_item("Symbol", research.get("symbol"))}
        {_item("Command", research.get("command"))}
        {_item("Modules Requested", research.get("modules_requested"))}
        {_item("Saved At UTC", research.get("saved_at_utc"))}

        {_item("Research Only", research.get("research_only"))}
        {_item("Live Trading Approved", research.get("live_trading_approved"))}
        {_item("Trading Enabled", research.get("trading_enabled"))}
        {_item("Orders Sent", research.get("orders_sent"))}
    </article>
    """

    # --------------------------------------------------------
    # COMPLETED MODULES AND DATA GAPS
    # --------------------------------------------------------

    modules_html = f"""
    <article>
        <h3>Research Module Status</h3>

        <h4>Completed Research Modules</h4>
        {_format_list(
            research.get("modules_with_completed_research"),
            "No completed modules recorded.",
        )}

        <h4>Modules With Data Gaps or Errors</h4>
        {_format_list(
            research.get("modules_with_data_gaps_or_errors"),
            "No data gaps recorded.",
        )}
    </article>
    """

    # --------------------------------------------------------
    # LIMITATIONS AND RESEARCH NOTES
    # --------------------------------------------------------

    limitations_html = f"""
    <article>
        <h3>Research Limitations and Notes</h3>

        <h4>Research Notes</h4>
        {_format_notes(research.get("notes"))}

        {_item("Backtest Rerun", research.get("backtest_rerun"))}
        {_item("Strategy Changed", research.get("strategy_changed"))}
        {_item("Trading Enabled", research.get("trading_enabled"))}
    </article>
    """

    # --------------------------------------------------------
    # COMPLETE PAGE
    # --------------------------------------------------------

    completed = research.get("research_completed", 0)
    gaps = research.get("modules_with_data_gaps_or_errors", [])
    if not isinstance(gaps, list):
        gaps = []
    execution_count = research.get("orders_sent", 0)

    # --------------------------------------------------------
    # TOP SHADOW ENGINES (DAILY WINNER SUMMARY — READ-ONLY)
    # --------------------------------------------------------
    shadow_winner_html = ""
    try:
        from manager.modules.research_lab.shadow_self_learner_monitor import (
            run_shadow_self_learner_monitor,
        )
        sw = run_shadow_self_learner_monitor()
        top5 = sw.get("top_5_shadow_engines") or []
        if top5:
            rows_li = []
            for r in top5:
                pnl = float(r.get("net_pnl_usd") or 0.0)
                pnl_s = f"+${pnl:.2f}" if pnl >= 0 else f"-${abs(pnl):.2f}"
                dd_s = f"{r['max_dd_pct']:.1f}%" if r.get("max_dd_pct") is not None else "--"
                rows_li.append(
                    f"<tr>"
                    f"<td><strong>#{_safe(r.get('rank'))}</strong></td>"
                    f"<td>{_safe(r.get('name'))}</td>"
                    f"<td>{_safe(r.get('badge'))}</td>"
                    f"<td>{_safe(r.get('win_rate_pct'))}%</td>"
                    f"<td>{_safe(pnl_s)}</td>"
                    f"<td>{_safe(dd_s)}</td>"
                    f"<td>{_safe(r.get('recovery_factor'))}</td>"
                    f"</tr>"
                )
            shadow_winner_html = f"""
            <article style="margin:12px 0;">
              <h3>Top Shadow Engines (Daily Winner Summary) · <a href="/shadow-engines" style="color:#ff8c00;">Open Full Leaderboard ↗</a></h3>
              <p style="font-size:12px;opacity:0.85;">Read-only self-learner monitor · Discovered {_safe(sw.get('total_engines_discovered', 0))} engines ({_safe(sw.get('mtf_pass_count', 0))} MTF_PASS, {_safe(sw.get('active_shadow_count', 0))} ACTIVE_SHADOW, {_safe(sw.get('quarantined_count', 0))} QUARANTINED)</p>
              <table style="width:100%;font-size:12px;border-collapse:collapse;">
                <thead><tr><th>#</th><th>Engine / Variant</th><th>Badge</th><th>WR%</th><th>Net P&amp;L</th><th>Max DD%</th><th>RF</th></tr></thead>
                <tbody>{"".join(rows_li)}</tbody>
              </table>
            </article>
            """
    except Exception:
        shadow_winner_html = ""

    return f"""
    <section class="report-summary-grid">
      <article class="report-summary-card">
        <span>Research Status</span><strong>{_safe(research.get("status", "Not available"))}</strong>
        <small>Completed: {_safe(completed)}</small>
      </article>
      <article class="report-summary-card">
        <span>Data Gaps</span><strong>{_safe(len(gaps))}</strong>
        <small>See details below</small>
      </article>
      <article class="report-summary-card">
        <span>Recorded Orders</span><strong>{_safe(execution_count)}</strong>
        <small>As recorded in the saved report</small>
      </article>
    </section>
    {shadow_winner_html}
    {render_research_charts(research)}
    <details class="report-details">
      <summary>Full research, module reports, evaluations, and decision history</summary>
      <div class="cards">{coordinator_html}{modules_html}{limitations_html}</div>
      <h3>Research Module Reports</h3><div class="cards">{_render_module_reports(reports)}</div>
      <h3>Research Evaluations</h3><div class="cards">{_render_evaluations(evaluations)}</div>
      <h3>Manager Decision Log</h3><div class="cards">{_render_manager_log(manager_log)}</div>
    </details>
    """



