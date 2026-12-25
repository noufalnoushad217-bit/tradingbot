"""Render truthful SVG charts from saved historical Research Lab data."""

from html import escape
import math


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _first_number(*values):
    for value in values:
        parsed = _number(value)
        if parsed is not None:
            return parsed
    return None


def _outcome_count(outcomes, *keys):
    if not isinstance(outcomes, dict):
        return None
    normalized = {str(k).strip().upper(): v for k, v in outcomes.items()}
    total = 0.0
    found = False
    for key in keys:
        val = _number(normalized.get(key))
        if val is not None:
            total += val
            found = True
    return total if found else None


def render_research_charts(research):
    """Return a compact chart for actual saved metrics, or an empty-state note."""
    if not isinstance(research, dict):
        return '<section class="panel"><h2>Research Charts</h2><p>No saved research data is available.</p></section>'

    reports = research.get("reports")
    if not isinstance(reports, dict):
        reports = {}
    backtest = reports.get("backtest_analysis")
    if not isinstance(backtest, dict):
        backtest = {}
    overall = backtest.get("overall")
    if not isinstance(overall, dict):
        overall = {}
    amd = reports.get("amd_research")
    if not isinstance(amd, dict):
        amd = {}

    overall_outcomes = overall.get("outcome_counts")
    amd_outcomes = amd.get("outcome_counts")
    if isinstance(overall_outcomes, dict) and overall_outcomes:
        outcomes = overall_outcomes
    elif isinstance(amd_outcomes, dict) and amd_outcomes:
        outcomes = amd_outcomes
    else:
        outcomes = {}

    wins = _first_number(
        overall.get("wins"),
        amd.get("wins"),
        _outcome_count(outcomes, "TP", "WIN", "TAKE_PROFIT"),
    )
    losses = _first_number(
        overall.get("losses"),
        amd.get("losses"),
        _outcome_count(outcomes, "SL", "LOSS", "STOP_LOSS"),
    )
    breakeven = _first_number(
        overall.get("breakeven"),
        amd.get("breakeven"),
        _outcome_count(outcomes, "BE", "BREAKEVEN", "BREAK_EVEN"),
        0.0,
    ) or 0.0
    ambiguous = _first_number(
        overall.get("ambiguous"),
        amd.get("ambiguous"),
        _outcome_count(outcomes, "AMBIGUOUS"),
        0.0,
    ) or 0.0
    open_unresolved = _first_number(
        overall.get("open_unresolved"),
        amd.get("open_unresolved"),
        _outcome_count(outcomes, "OPEN", "UNRESOLVED"),
        0.0,
    ) or 0.0
    unresolved_total = max(0.0, ambiguous) + max(0.0, open_unresolved)

    if wins is None or losses is None:
        return '<section class="panel"><h2>Research Charts</h2><p>The saved report does not contain verified win and loss counts.</p></section>'

    rows = [
        ("Wins", max(0.0, wins), "#36c98f"),
        ("Losses", max(0.0, losses), "#f06b78"),
    ]
    if breakeven > 0:
        rows.append(("Breakeven", max(0.0, breakeven), "#55b8ff"))
    rows.append(("Unresolved", unresolved_total, "#e8b45c"))

    scale_max = max((value for _, value, _ in rows), default=0.0) or 1.0
    svg_rows = []
    for index, (label, value, color) in enumerate(rows):
        y = 32 + index * 40
        width = min(360.0, 360.0 * value / scale_max)
        svg_rows.append(
            f'<text x="8" y="{y + 15}" fill="#b9c8da" font-size="13">{escape(label)}</text>'
            f'<rect x="112" y="{y}" width="360" height="22" rx="6" fill="#142339"/>'
            f'<rect x="112" y="{y}" width="{width:.1f}" height="22" rx="6" fill="{color}"/>'
            f'<text x="484" y="{y + 16}" fill="#f2f6fb" font-size="13">{value:g}</text>'
        )
    svg_height = max(160, 44 + len(rows) * 40)
    chart = (
        '<svg role="img" aria-label="Historical wins, losses, and unresolved trade counts" '
        f'viewBox="0 0 520 {svg_height}" preserveAspectRatio="xMidYMid meet" '
        'style="width:100%;max-width:640px;height:auto">'
        + "".join(svg_rows)
        + '</svg>'
    )

    metrics = {
        "Win rate": _first_number(overall.get("win_rate_pct"), amd.get("win_rate_pct")),
        "Net R": _first_number(overall.get("net_r"), amd.get("net_r")),
        "Profit factor": _first_number(
            overall.get("profit_factor"),
            overall.get("profit_factor_r"),
            amd.get("profit_factor"),
            amd.get("profit_factor_r"),
        ),
        "Max drawdown (R)": _first_number(overall.get("max_drawdown_r"), amd.get("max_drawdown_r")),
    }
    cards = []
    for label, number in metrics.items():
        if number is not None:
            suffix = "%" if label == "Win rate" else ""
            cards.append(f'<article class="report-summary-card"><span>{escape(label)}</span><strong>{number:.2f}{suffix}</strong></article>')

    costs_included = overall.get("costs_included")
    if costs_included is None:
        costs_included = amd.get("costs_included")
    cost_note = "Transaction costs included" if costs_included is True else "Transaction costs excluded or not recorded"
    saved_at = escape(str(research.get("saved_at_utc", "Date not recorded")))
    return f"""
    <section class="panel research-chart-panel">
      <h2>Historical Research Results</h2>
      <p>Saved report: {saved_at} · {cost_note}. These are historical research figures, not live account performance.</p>
      <div class="research-chart-layout"><div>{chart}</div><div class="report-summary-grid">{''.join(cards)}</div></div>
    </section>
    """
