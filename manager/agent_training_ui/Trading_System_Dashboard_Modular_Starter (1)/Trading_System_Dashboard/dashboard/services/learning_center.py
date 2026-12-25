"""Readable, source-linked learning explanations for research and demo trades."""

from datetime import datetime, timezone
from html import escape
from pathlib import Path
from collections import deque
import json
import math

REPORT_LABELS = {
    "data_ingestion": "Data Inventory",
    "amd_research": "AMD Performance Review",
    "smc_research": "SMC Research",
    "pattern_discovery": "Pattern Discovery",
    "risk_research": "Risk Review",
    "strategy_research": "Strategy Comparison",
    "backtest_analysis": "Backtest Analysis",
    "news_research": "News Impact",
    "market_regime": "Market Regime",
    "knowledge_base": "Knowledge Base",
}


def find_project_root():
    for parent in Path(__file__).resolve().parents:
        if (parent / "manager" / "system_manager.py").is_file():
            return parent
    return None


def _read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def load_latest_research():
    root = find_project_root()
    if root is None:
        return None
    path = root / "manager" / "modules" / "research_lab" / "reports" / "research_lab_latest.json"
    return _read_json(path)


def load_latest_decision():
    root = find_project_root()
    if root is None:
        return None
    path = root / "manager" / "decision_history.jsonl"
    try:
        tail = deque(maxlen=256)
        with path.open("r", encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    tail.append(line)
        for line in reversed(tail):
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and isinstance(record.get("result"), dict):
                return record
    except OSError:
        return None
    return None


def _safe(value):
    if value is None or value == "":
        return "—"
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, indent=2, default=str)
    return escape(str(value))


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _metric(label, value, suffix=""):
    number = _number(value)
    if number is None:
        shown = _safe(value)
    else:
        shown = f"{number:,}{suffix}" if isinstance(value, int) and not isinstance(value, bool) else f"{number:,.2f}{suffix}"
    return f'<article class="report-summary-card"><span>{escape(label)}</span><strong>{shown}</strong></article>'


def _summary_for_report(key, report):
    if not isinstance(report, dict):
        return "The saved result is not in a readable report format."
    if key == "data_ingestion":
        count = report.get("files_found")
        message = report.get("message", "File inventory is available.")
        return f"{count if count is not None else 'Some'} files were found. {message}"
    if key == "amd_research":
        total = report.get("trade_records", "—")
        resolved = report.get("resolved_trades", "—")
        rate = _number(report.get("win_rate_pct"))
        net_r = _number(report.get("net_r"))
        if rate is not None and net_r is not None:
            return f"{total} records; {resolved} resolved. Win rate {rate:.2f}%; net result {net_r:.2f}R. These are saved historical results."
    if key == "smc_research":
        existing = report.get("existing_csv_analysis", {})
        count = existing.get("smc_records") if isinstance(existing, dict) else None
        conclusion = report.get("conclusion")
        if conclusion:
            return f"The saved trade file contains {count if count is not None else 'an unverified number of'} SMC records. {conclusion}"
        return str(report.get("message") or report.get("status") or "SMC findings are present in the saved report.")
    if key == "pattern_discovery":
        counts = report.get("strategy_counts", {})
        if isinstance(counts, dict):
            return f"Pattern review covers {counts.get('records', report.get('records_analyzed', '—'))} recorded trades, including {counts.get('tp', '—')} targets, {counts.get('sl', '—')} stop losses, and {counts.get('ambiguous', '—')} unresolved outcomes."
    if key == "risk_research":
        overall = report.get("overall", {})
        if isinstance(overall, dict) and overall:
            selected = [f"{name.replace('_', ' ')}: {value}" for name, value in overall.items() if isinstance(value, (str, int, float, bool))]
            return "; ".join(selected[:4])
    if key == "strategy_research":
        comparison = report.get("overall_comparison", {})
        if isinstance(comparison, dict) and comparison.get("note"):
            return str(comparison["note"])
        return str(report.get("conclusion") or report.get("message") or "No direct strategy comparison is available.")
    if key == "backtest_analysis":
        overall = report.get("overall", {})
        if isinstance(overall, dict) and overall:
            return f"{overall.get('trade_records', '—')} records; {overall.get('wins', '—')} wins and {overall.get('losses', '—')} losses; net {overall.get('net_r', '—')}R; costs included: {overall.get('costs_included', 'not recorded')}."
    if key == "news_research":
        return str(report.get("message") or "News analysis is unavailable in this saved result.")
    if key == "market_regime":
        return f"Latest saved snapshot: {report.get('market_condition', 'condition unavailable')}; trend {report.get('trend', 'not recorded')}; momentum {report.get('momentum', 'not recorded')}; volatility {report.get('volatility', 'not recorded')}."
    if key == "knowledge_base":
        return str(report.get("note") or f"Knowledge-base results found: {report.get('results_found', 'not recorded')}.")
    for field in ("message", "summary", "conclusion", "note", "status"):
        value = report.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "A saved report is available. Open the details to inspect its source fields."


def _report_details(report):
    metrics = []
    if not isinstance(report, dict):
        return ""
    for key in ("trade_records", "resolved_trades", "wins", "losses", "win_rate_pct", "net_r", "profit_factor", "max_drawdown_r", "costs_included", "backtest_rerun", "strategy_changed"):
        if key in report and isinstance(report[key], (str, int, float, bool)):
            metrics.append(f"<li><strong>{escape(key.replace('_', ' ').title())}:</strong> {_safe(report[key])}</li>")
    for key in ("limitations", "notes", "recommendations"):
        values = report.get(key)
        if isinstance(values, list) and values:
            items = "".join(f"<li>{_safe(item)}</li>" for item in values[:5])
            metrics.append(f"<li><strong>{escape(key.title())}</strong><ul>{items}</ul></li>")
    details = "<ul>" + "".join(metrics) + "</ul>" if metrics else "<p>Source fields are not available.</p>"
    raw = escape(json.dumps(report, ensure_ascii=False, indent=2, default=str)[:5000])
    return f"{details}<details><summary>Show saved source data</summary><pre>{raw}</pre></details>"


def render_research_reading(research=None):
    """Render a concise, accessible overview and one card per saved module."""
    if not isinstance(research, dict):
        research = load_latest_research()
    if not isinstance(research, dict):
        return '<section class="panel"><h2>Research Report</h2><p>No saved Research Lab report was found yet.</p></section>'

    reports = research.get("reports") if isinstance(research.get("reports"), dict) else {}
    gaps = research.get("modules_with_data_gaps_or_errors", [])
    done = research.get("modules_with_completed_research", [])
    if not isinstance(gaps, list):
        gaps = []
    if not isinstance(done, list):
        done = []
    amd = reports.get("amd_research", {})
    backtest = reports.get("backtest_analysis", {})
    overall = backtest.get("overall", {}) if isinstance(backtest, dict) else {}
    if not isinstance(amd, dict):
        amd = {}
    if not isinstance(overall, dict):
        overall = {}
    metrics = [
        _metric("Win rate", overall.get("win_rate_pct", amd.get("win_rate_pct")), "%"),
        _metric("Net result", overall.get("net_r", amd.get("net_r")), "R"),
        _metric("Profit factor", overall.get("profit_factor", amd.get("profit_factor"))),
        _metric("Unresolved modules", len(gaps)),
    ]

    cards = []
    for key, report in reports.items():
        label = REPORT_LABELS.get(key, key.replace("_", " ").title())
        status = str(report.get("status", "not recorded")).replace("_", " ").upper() if isinstance(report, dict) else "NOT RECORDED"
        summary = _summary_for_report(key, report)
        details = _report_details(report)
        cards.append(f"""
        <article class="learning-report-card">
          <div class="learning-report-heading"><h3>{escape(label)}</h3><span>{escape(status)}</span></div>
          <p>{escape(summary)}</p>
          <details><summary>Read notes and source values</summary>{details}</details>
        </article>
        """)

    notes = research.get("notes", [])
    if not isinstance(notes, list):
        notes = [notes] if notes else []
    notes_html = "".join(f"<li>{_safe(note)}</li>" for note in notes[:6])
    status = str(research.get("status", "not recorded")).replace("_", " ").upper()
    completed = str(research.get("research_completed", False)).lower() == "true"
    completed_text = "Completed with recorded gaps" if completed and gaps else "Completed" if completed else "Incomplete or unavailable"
    saved_at = escape(str(research.get("saved_at_utc", "Date not recorded")))
    gaps_html = ", ".join(str(item).replace("_", " ") for item in gaps) if gaps else "None recorded"
    return f"""
    <section class="panel learning-research-summary" id="research-report">
      <h2>Research Report · Reader Summary</h2>
      <p><strong>{escape(completed_text)}</strong> · Coordinator status: {escape(status)} · Saved: {saved_at}</p>
      <div class="report-summary-grid">{''.join(metrics)}</div>
      <p><strong>Modules completed:</strong> {len(done)} · <strong>Data gaps:</strong> {escape(gaps_html)} · <strong>Orders sent by research:</strong> {_safe(research.get('orders_sent', 0))}</p>
      <p>These figures describe the saved historical dataset. They are not live results or a prediction. The saved report marks transaction costs as excluded or unrecorded where noted.</p>
      <details><summary>Coordinator notes</summary><ul>{notes_html}</ul></details>
    </section>
    <section class="learning-report-list">
      <h2>Research Modules</h2>
      <div class="learning-report-grid">{''.join(cards) if cards else '<p>No module reports are saved.</p>'}</div>
    </section>
    """


def _report_record(details, key):
    value = details.get(key, {}) if isinstance(details, dict) else {}
    return value.get("report", {}) if isinstance(value, dict) and isinstance(value.get("report"), dict) else {}


def render_trade_lesson(record=None):
    """Explain the latest strategy and CEO decision without changing execution."""
    if not isinstance(record, dict):
        record = load_latest_decision()
    if not isinstance(record, dict):
        return '<section class="panel learning-center" id="learning-center"><h2>Learning Center</h2><p>No analysis decision has been saved yet. The explanation will appear here after the next system analysis.</p></section>'

    result = record.get("result") if isinstance(record.get("result"), dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    amd = _report_record(details, "amd")
    smc = _report_record(details, "smc")
    market = _report_record(details, "market")
    ceo = details.get("ceo") if isinstance(details.get("ceo"), dict) else {}
    amd_valid = amd.get("valid") is True
    smc_valid = smc.get("valid") is True
    approved = result.get("approved") is True or ceo.get("approved_for_execution") is True
    attempted = result.get("execution_attempted") is True
    executed = result.get("execution_success") is True

    market_direction = market.get("bias") or market.get("direction") or market.get("trend") or "No clear market direction"
    market_state = market.get("market_condition") or market.get("status") or "Not recorded"
    strategy_state = f"AMD {'valid' if amd_valid else 'waiting'} · SMC {'valid' if smc_valid else 'waiting'}"
    gate_state = "Approved" if approved else str(ceo.get("status") or result.get("status") or "Waiting").replace("_", " ").title()
    order_state = "Demo order sent" if executed else "Not sent" if not attempted else "Attempted · check result"

    nodes = [
        ("Market context", str(market_direction), "#3478f6"),
        ("AMD / SMC", strategy_state, "#36c98f" if amd_valid or smc_valid else "#e8b45c"),
        ("CEO approval", gate_state, "#36c98f" if approved else "#e8b45c"),
        ("Demo order", order_state, "#36c98f" if executed else "#53627a"),
    ]
    node_svg = []
    for index, (label, state, color) in enumerate(nodes):
        x = 10 + index * 218
        node_svg.append(f'<rect x="{x}" y="28" width="190" height="74" rx="12" fill="#101b2c" stroke="{color}" stroke-width="2"/><text x="{x+95}" y="55" text-anchor="middle" fill="#eaf2fd" font-size="14">{escape(label)}</text><text x="{x+95}" y="80" text-anchor="middle" fill="{color}" font-size="12">{escape(state[:26])}</text>')
        if index < len(nodes) - 1:
            node_svg.append(f'<path d="M{x+192} 65 H{x+214}" stroke="#788ba6" stroke-width="2" marker-end="url(#arrow)"/>')
    flow = '<svg role="img" aria-label="Market analysis to strategy validation to CEO approval to Demo order flow" viewBox="0 0 880 130" style="width:100%;height:auto"><defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#788ba6"/></marker></defs>' + "".join(node_svg) + '</svg>'

    if executed:
        explanation = f"A Demo order was reported for {result.get('symbol', 'the selected symbol')}. The saved analysis says the internal CEO gate approved it before execution."
    elif approved and not executed:
        explanation = str(result.get("message") or "The signal was approved, but the order was not reported as successfully sent. Check the execution result before drawing conclusions.")
    elif not amd_valid and not smc_valid:
        explanation = "No order was sent. Market context alone does not trigger a trade: neither AMD nor SMC provided a valid setup, so the internal CEO gate returned WAIT."
    elif not approved:
        explanation = str(ceo.get("reason") or result.get("message") or "No order was sent because the internal CEO gate did not approve this setup.")
    elif not attempted:
        explanation = str(result.get("message") or "No order was attempted. The system is waiting for a complete, approved setup.")
    else:
        explanation = str(result.get("message") or "The latest analysis did not confirm a completed order.")

    reasons = []
    for label, report in (("AMD", amd), ("SMC", smc), ("Market", market)):
        values = report.get("reasons", [])
        if isinstance(values, list):
            for reason in values[:2]:
                reasons.append(f"<li><strong>{label}:</strong> {_safe(reason)}</li>")
    reason_html = "<ul>" + "".join(reasons[:6]) + "</ul>" if reasons else "<p>No detailed reason list was saved for this decision.</p>"
    symbol = escape(str(result.get("symbol") or "—"))
    decision_time = escape(str(record.get("logged_at") or result.get("timestamp") or "Time not recorded"))
    status = escape(str(result.get("status") or "Not recorded").replace("_", " "))
    return f"""
    <section class="panel learning-center" id="learning-center">
      <h2>Learning Center · Why the system decided this</h2>
      <p><strong>{symbol} · {status}</strong> · Latest decision: {decision_time}</p>
      <div class="learning-flow">{flow}</div>
      <p class="learning-explanation">{escape(explanation)}</p>
      <details><summary>Read the evidence behind this decision</summary>{reason_html}</details>
      <p class="learning-principle"><strong>Key idea:</strong> A market bias is context, not a trade signal. A strategy setup must validate, the internal CEO gate must approve it, and only then can the Demo runner send an order.</p>
      <small>This explanation is assembled from the saved AMD, SMC, market, and CEO reports. It does not predict the next market move or alter trading settings.</small>
    </section>
    """


def render_research_evaluations(research):
    evaluations = research.get("evaluations", []) if isinstance(research, dict) else []
    if isinstance(evaluations, dict):
        items = list(evaluations.items())
    elif isinstance(evaluations, list):
        items = [(str(index + 1), item) for index, item in enumerate(evaluations)]
    else:
        items = []
    cards = []
    for name, item in items:
        if not isinstance(item, dict):
            continue
        source_name = item.get("source_module") or name
        title = REPORT_LABELS.get(source_name, str(source_name).replace("_", " ").title())
        assessment = item.get("assessment") or item.get("status") or "Not assessed"
        score = item.get("score")
        findings = item.get("findings", [])
        blockers = item.get("blockers", [])
        recommendations = item.get("recommendations", [])
        def list_html(values):
            if not isinstance(values, list) or not values:
                return "<li>None recorded</li>"
            return "".join(f"<li>{_safe(value)}</li>" for value in values[:4])
        cards.append(f"""
        <article class="learning-report-card">
          <h3>{_safe(title)}</h3><p><strong>{_safe(assessment)}</strong>{' · Score ' + _safe(score) if score is not None else ''}</p>
          <details><summary>Findings, blockers, and next checks</summary>
            <h4>Findings</h4><ul>{list_html(findings)}</ul>
            <h4>Blockers</h4><ul>{list_html(blockers)}</ul>
            <h4>Recommended checks</h4><ul>{list_html(recommendations)}</ul>
          </details>
        </article>
        """)
    if not cards:
        return ""
    return f'<section class="learning-report-list"><h2>Research Quality Review</h2><div class="learning-report-grid">{"".join(cards)}</div></section>'
