"""Read-only Backtest page displaying stored historical results.

Reads existing manager/backtest_trades.csv and saved Research Lab reports
without rerunning backtests or placing orders.
"""

from collections import defaultdict
import csv
from html import escape
import json
import math
from pathlib import Path


def _find_project_root():
    for parent in Path(__file__).resolve().parents:
        if (parent / "manager" / "system_manager.py").is_file() or (parent / "manager").is_dir():
            return parent
    return None


def _finite(value):
    if value is None or str(value).strip() == "":
        return None
    try:
        num = float(str(value).replace(",", "").strip())
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _fmt(value, digits=2, suffix=""):
    num = _finite(value)
    if num is None:
        return "—"
    return f"{num:.{digits}f}{suffix}"


def _load_csv_summaries(root):
    csv_path = root / "manager" / "backtest_trades.csv"
    if not csv_path.is_file():
        return None, str(csv_path)

    grouped = defaultdict(list)
    try:
        with csv_path.open("r", newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                strategy = str(row.get("strategy") or "UNKNOWN").strip().upper() or "UNKNOWN"
                grouped[strategy].append(row)
    except (OSError, csv.Error):
        return None, str(csv_path)

    summaries = {}
    for strategy, rows in grouped.items():
        wins = losses = breakeven = ambiguous = open_count = 0
        resolved_rs = []
        conservative_rs = []
        for row in rows:
            outcome = str(row.get("outcome") or "").strip().upper().replace(" ", "_")
            r_val = _finite(row.get("r_multiple"))
            if outcome in {"TP", "WIN", "WON", "TAKE_PROFIT", "TARGET_HIT"}:
                wins += 1
                if r_val is not None:
                    resolved_rs.append(r_val)
                    conservative_rs.append(r_val)
            elif outcome in {"SL", "LOSS", "LOST", "STOP_LOSS", "STOPPED_OUT"}:
                losses += 1
                if r_val is not None:
                    resolved_rs.append(r_val)
                    conservative_rs.append(r_val)
            elif outcome in {"BE", "BREAKEVEN", "BREAK_EVEN", "FLAT", "SCRATCH"}:
                breakeven += 1
                be_r = r_val if r_val is not None else 0.0
                resolved_rs.append(be_r)
                conservative_rs.append(be_r)
            elif outcome in {"AMBIGUOUS", "COLLISION", "BOTH_HIT"}:
                ambiguous += 1
                conservative_rs.append(-1.0)
            else:
                open_count += 1

        resolved = wins + losses + breakeven
        equity = peak = max_dd = 0.0
        for r in resolved_rs:
            equity += r
            peak = max(peak, equity)
            max_dd = max(max_dd, peak - equity)

        summaries[strategy] = {
            "rows": len(rows),
            "resolved": resolved,
            "wins": wins,
            "losses": losses,
            "breakeven": breakeven,
            "ambiguous": ambiguous,
            "open": open_count,
            "win_rate_pct": (wins / resolved * 100.0) if resolved else None,
            "net_r": sum(resolved_rs) if resolved_rs else None,
            "expectancy_r": (sum(resolved_rs) / len(resolved_rs)) if resolved_rs else None,
            "max_dd_r": max_dd if resolved_rs else None,
            "conservative_net_r": sum(conservative_rs) if conservative_rs else None,
        }

    return summaries, str(csv_path)


def _load_research_json(root):
    path = root / "manager" / "modules" / "research_lab" / "reports" / "research_lab_latest.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _load_scalping_leaderboard(root):
    """Read decoupled research_backtest_worker.py leaderboard & Dec 25–Jan 4 queue (strictly read-only)."""
    lb = {}
    for p in (
        root / "manager" / "research_backtest_leaderboard.json",
        root / "manager" / "modules" / "research_lab" / "reports" / "research_backtest_leaderboard.json",
    ):
        if p.is_file():
            try:
                d = json.loads(p.read_text(encoding="utf-8-sig"))
                if isinstance(d, dict) and d.get("leaderboard"):
                    lb = d
                    break
            except (OSError, json.JSONDecodeError):
                continue
    queued_ids = set()
    q_path = root / "manager" / "engine_backtest_queue_dec25_jan04.json"
    if q_path.is_file():
        try:
            qd = json.loads(q_path.read_text(encoding="utf-8-sig"))
            for item in (qd.get("queued_candidates") or []):
                if isinstance(item, dict) and item.get("candidate_id"):
                    queued_ids.add(str(item["candidate_id"]))
        except (OSError, json.JSONDecodeError):
            pass
    return lb, queued_ids


def _render_scalping_queue_panel(root):
    lb_doc, queued_ids = _load_scalping_leaderboard(root) if root is not None else ({}, set())
    rows = lb_doc.get("leaderboard") if isinstance(lb_doc.get("leaderboard"), list) else []
    summary = lb_doc.get("summary") if isinstance(lb_doc.get("summary"), dict) else {}
    gen_at = str(lb_doc.get("generated_at_utc") or "—").replace("T", " ")[:19]

    if not rows:
        return (
            '<section class="panel" id="scalpingBacktestQueue">'
            '<h2>SCALPING BACKTEST QUEUE <span style="font-size:11px;color:#ff8c00;margin-left:8px;">SHADOW ONLY · NO AUTO-EXEC</span></h2>'
            '<p>No decoupled shadow leaderboard found yet. Run <code>py -m manager.modules.research_lab.research_backtest_worker</code>.</p>'
            '</section>'
        )

    tr_list = []
    for r in rows[:15]:
        cid = str(r.get("candidate_id") or "—")
        oos = r.get("oos_metrics") if isinstance(r.get("oos_metrics"), dict) else {}
        vsa = r.get("virtual_shadow_account") if isinstance(r.get("virtual_shadow_account"), dict) else {}
        if r.get("promotion_gate_passed") is True:
            st_lbl, st_clr = "READY", "#10b981"
        elif cid in queued_ids:
            st_lbl, st_clr = "QUEUED", "#ff8c00"
        else:
            st_lbl, st_clr = "RUNNING", "#38bdf8"

        trades = int(oos.get("trades") or 0)
        wr = _fmt(oos.get("win_rate_pct"), 1, "%")
        dd_u = _finite(vsa.get("oos_max_dd_usd"))
        dd_txt = f"${dd_u:.2f}" if dd_u is not None else "—"
        start_u = _finite(vsa.get("starting_balance_usd")) or 100.0
        eq_u = _finite(vsa.get("oos_virtual_equity_usd"))
        net_u = _finite(vsa.get("oos_virtual_delta_usd"))
        if eq_u is None and net_u is not None:
            eq_u = start_u + net_u
        bal_txt = f"${start_u:.0f} → ${eq_u:.2f}" if eq_u is not None else f"${start_u:.0f} → —"
        if net_u is not None:
            is_pos = net_u >= 0
            net_clr = "#10b981" if is_pos else "#ef4444"
            tag = "PROFIT" if is_pos else "MINUS"
            net_txt = f"{'+' if is_pos else '-'}${abs(net_u):.2f} ({tag})"
        else:
            net_clr = "#94a3b8"
            net_txt = "—"
        tr_list.append(
            f"<tr>"
            f"<td><b>#{int(r.get('rank') or 0)}</b></td>"
            f"<td title=\"{escape(str(r.get('rules_summary') or ''))}\"><code>{escape(cid)}</code></td>"
            f"<td><span style=\"color:{st_clr};font-weight:700;font-size:11px;\">{st_lbl}</span></td>"
            f"<td>{trades}</td>"
            f"<td>{wr}</td>"
            f"<td>{escape(bal_txt)}</td>"
            f"<td>{escape(dd_txt)}</td>"
            f"<td style=\"color:{net_clr};font-weight:700;\">{escape(net_txt)}</td>"
            f"</tr>"
        )

    tot = int(summary.get("total_variants_evaluated") or len(rows))
    rdy = int(summary.get("candidate_ready_count") or 0)
    return (
        '<section class="panel" id="scalpingBacktestQueue">'
        '<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">'
        '<h2 style="margin:0;">SCALPING BACKTEST QUEUE ($100 VIRTUAL)</h2>'
        f'<span style="font-size:11px;font-weight:700;color:#ff8c00;border:1px solid rgba(255,140,0,0.5);padding:2px 9px;border-radius:999px;">'
        f'SHADOW ONLY · $100 VIRTUAL · {tot} TESTED · {rdy} READY · {escape(gen_at)} UTC</span>'
        '</div>'
        '<p style="margin:6px 0 8px;font-size:12px;">Each scalping candidate runs on an isolated <strong>$100.00 virtual balance</strong> (0.05L USTECm / 0.01L XAU &amp; BTC) with Exness spread + slippage — showing direct Profit / Minus in USD (no Account B mixing).</p>'
        '<div class="table-scroll"><table><thead><tr>'
        '<th>Rank</th><th>Candidate Engine</th><th>Status</th><th>Trades</th>'
        '<th>Win %</th><th>Virtual Balance</th><th>Max DD ($)</th><th>Profit / Minus</th>'
        '</tr></thead><tbody>' + "".join(tr_list) + '</tbody></table></div>'
        '</section>'
    )


def render():
    root = _find_project_root()
    csv_summaries, csv_path = (_load_csv_summaries(root) if root is not None else (None, ""))
    research = _load_research_json(root) if root is not None else None
    reports = research.get("reports", {}) if isinstance(research, dict) and isinstance(research.get("reports"), dict) else {}
    amd_research = reports.get("amd_research", {}) if isinstance(reports.get("amd_research"), dict) else {}
    smc_research = reports.get("smc_research", {}) if isinstance(reports.get("smc_research"), dict) else {}
    backtest_analysis = reports.get("backtest_analysis", {}) if isinstance(reports.get("backtest_analysis"), dict) else {}

    amd_csv = csv_summaries.get("AMD") if isinstance(csv_summaries, dict) else None
    smc_csv = csv_summaries.get("SMC") if isinstance(csv_summaries, dict) else None

    if amd_csv:
        amd_card_body = (
            f"<p><strong>Trades:</strong> {amd_csv['rows']} ({amd_csv['resolved']} resolved) · "
            f"<strong>TP/SL/BE:</strong> {amd_csv['wins']}/{amd_csv['losses']}/{amd_csv['breakeven']}</p>"
            f"<p><strong>Win rate:</strong> {_fmt(amd_csv['win_rate_pct'], 2, '%')} · "
            f"<strong>Net R:</strong> {_fmt(amd_csv['net_r'], 2, 'R')} · "
            f"<strong>Max DD:</strong> {_fmt(amd_csv['max_dd_r'], 2, 'R')}</p>"
            f"<p><strong>Ambiguous:</strong> {amd_csv['ambiguous']} "
            f"(conservative Net R: {_fmt(amd_csv['conservative_net_r'], 2, 'R')})</p>"
        )
    elif amd_research:
        amd_card_body = (
            f"<p><strong>Records:</strong> {escape(str(amd_research.get('trade_records', '—')))} · "
            f"<strong>Win rate:</strong> {_fmt(amd_research.get('win_rate_pct'), 2, '%')} · "
            f"<strong>Net R:</strong> {_fmt(amd_research.get('net_r'), 2, 'R')}</p>"
        )
    else:
        amd_card_body = "<p>Stored results: not loaded</p>"

    smc_thresholds = (
        smc_research.get("previous_threshold_experiments", {}).get("results", [])
        if isinstance(smc_research.get("previous_threshold_experiments"), dict)
        else []
    )
    if smc_csv:
        smc_card_body = (
            f"<p><strong>Trades:</strong> {smc_csv['rows']} ({smc_csv['resolved']} resolved) · "
            f"<strong>TP/SL/BE:</strong> {smc_csv['wins']}/{smc_csv['losses']}/{smc_csv['breakeven']}</p>"
            f"<p><strong>Win rate:</strong> {_fmt(smc_csv['win_rate_pct'], 2, '%')} · "
            f"<strong>Net R:</strong> {_fmt(smc_csv['net_r'], 2, 'R')} · "
            f"<strong>Max DD:</strong> {_fmt(smc_csv['max_dd_r'], 2, 'R')}</p>"
        )
    elif smc_thresholds:
        smc_conclusion = escape(str(smc_research.get("conclusion") or "Stored threshold experiments loaded (0 SMC rows in current CSV)."))
        smc_card_body = (
            f"<p><strong>Current CSV SMC rows:</strong> 0 · "
            f"<strong>Stored threshold runs:</strong> {len(smc_thresholds)}</p>"
            f"<p>{smc_conclusion}</p>"
        )
    else:
        smc_card_body = "<p>Stored results: not loaded</p>"

    overall = backtest_analysis.get("overall", {}) if isinstance(backtest_analysis.get("overall"), dict) else {}
    costs_included = overall.get("costs_included", amd_research.get("costs_included"))
    stability = smc_research.get("previous_stability_analysis", {}) if isinstance(smc_research.get("previous_stability_analysis"), dict) else {}
    oos_flag = stability.get("independent_out_of_sample")
    oos_text = (
        "Established" if oos_flag is True
        else "Not yet established (in-sample/chronological splits only)" if oos_flag is False
        else "Pending stored test reports"
    )
    costs_text = (
        "Included" if costs_included is True
        else "Excluded (spread/commission/slippage not applied)" if costs_included is False
        else "Not recorded"
    )

    table_rows = []
    if isinstance(csv_summaries, dict):
        for name in ("AMD", "SMC", *[k for k in sorted(csv_summaries) if k not in {"AMD", "SMC"}]):
            s = csv_summaries.get(name)
            if not s:
                table_rows.append(
                    f"<tr><td>{escape(name)}</td><td>0</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>0</td></tr>"
                )
                continue
            table_rows.append(
                f"<tr><td>{escape(name)}</td><td>{s['rows']}</td>"
                f"<td>{s['wins']}/{s['losses']}/{s['breakeven']}</td>"
                f"<td>{_fmt(s['win_rate_pct'], 2, '%')}</td>"
                f"<td>{_fmt(s['expectancy_r'], 3, 'R')}</td>"
                f"<td>{_fmt(s['net_r'], 2, 'R')}</td>"
                f"<td>{_fmt(s['conservative_net_r'], 2, 'R')}</td>"
                f"<td>{_fmt(s['max_dd_r'], 2, 'R')}</td>"
                f"<td>{s['ambiguous']}</td></tr>"
            )

    comparison_html = (
        '<div class="table-scroll"><table><thead><tr>'
        '<th>Strategy</th><th>Trades</th><th>TP/SL/BE</th><th>Win Rate</th>'
        '<th>Expectancy</th><th>Net R</th><th>Conservative Net R</th><th>Max DD</th><th>Ambiguous</th>'
        '</tr></thead><tbody>' + "".join(table_rows) + '</tbody></table></div>'
        if table_rows
        else "<p>No stored trade rows loaded yet. Run <code>py manager/backtest_engine.py</code> to generate <code>manager/backtest_trades.csv</code>.</p>"
    )

    source_note = (
        f"<p class=\"card-footer\">CSV source: <code>{escape(csv_path)}</code> · Costs: {escape(costs_text)}</p>"
        if csv_summaries is not None
        else ""
    )

    scalping_queue_html = _render_scalping_queue_panel(root)

    return f"""
    {scalping_queue_html}
    <div class="cards">
      <article><h3>AMD Results</h3>{amd_card_body}</article>
      <article><h3>SMC Results</h3>{smc_card_body}</article>
      <article><h3>Out-of-sample Validation</h3><p><strong>Status:</strong> {escape(oos_text)}</p><p><strong>Transaction costs:</strong> {escape(costs_text)}</p></article>
    </div>
    <section class="panel">
      <h2>AMD vs SMC</h2>
      <p>Win rate, expectancy, net R, drawdown, breakeven, ambiguous candle outcomes, and cost notes are read from existing stored reports. This page does not rerun backtests automatically.</p>
      {comparison_html}
      {source_note}
    </section>
    """

