"""Dedicated Full-Width Shadow Trading Engines Details Page (/shadow-engines).

Strictly read-only display of ALL discovered shadow/backtest engines unclipped,
with filter/sort controls, MTF_PASS badges, embedded USTECm Shadow Backtest,
Virtual $100 Tracker, and Daily Winner Summary (Self-Learner Monitor).
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import Any, Dict

from dashboard.pages.command_deck import TRADINGBOT_DIR, _build_shadow_engines_leaderboard, _read_json_safe


def render_shadow_engines_page() -> str:
    lb = _build_shadow_engines_leaderboard()
    ustec_shadow = (
        _read_json_safe(
            TRADINGBOT_DIR / "manager" / "modules" / "research_lab" / "reports" / "ustec_shadow_backtest_latest.json"
        )
        if TRADINGBOT_DIR
        else {}
    ) or {}
    cand_doc = (
        _read_json_safe(TRADINGBOT_DIR / "manager" / "research_lab_candidates.json")
        if TRADINGBOT_DIR
        else {}
    ) or {}
    v100 = cand_doc.get("virtual_100_tracker") if isinstance(cand_doc.get("virtual_100_tracker"), dict) else {}
    daily_win = (
        _read_json_safe(
            TRADINGBOT_DIR / "manager" / "modules" / "research_lab" / "reports" / "shadow_daily_winner_summary.json"
        )
        if TRADINGBOT_DIR
        else {}
    ) or {}
    top4_shadow = (
        _read_json_safe(
            TRADINGBOT_DIR / "manager" / "modules" / "research_lab" / "reports" / "top4_shadow_comparison_latest.json"
        )
        if TRADINGBOT_DIR
        else {}
    ) or {}

    payload_json = json.dumps(
        {
            "leaderboard": lb,
            "ustec_shadow": ustec_shadow,
            "virtual_100": v100,
            "daily_winner": daily_win,
            "top4_shadow": top4_shadow,
        },
        default=str,
    ).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>NOUFAL · Shadow Trading Engines Leaderboard</title>
  <style>
    :root {{
      --bg: #070b14;
      --panel: #101726;
      --panel2: #0b111e;
      --border: rgba(255, 140, 0, 0.30);
      --orange: #ff8c00;
      --cyan: #38bdf8;
      --green: #10b981;
      --red: #ef4444;
      --text: #f1f5f9;
      --muted: #94a3b8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 16px 20px 30px;
      background: radial-gradient(circle at top right, rgba(255,140,0,0.08), transparent 40%), var(--bg);
      color: var(--text);
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    }}
    .topbar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      padding: 10px 14px;
      background: linear-gradient(90deg, #10192b, #162238);
      border: 1px solid var(--border);
      border-left: 4px solid var(--orange);
      border-radius: 10px;
      margin-bottom: 14px;
    }}
    .brand {{ font-size: 16px; font-weight: 800; color: var(--orange); letter-spacing: 0.4px; }}
    .sub {{ font-size: 12px; color: var(--muted); }}
    .nav-btns {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
    .btn {{
      background: rgba(255,140,0,0.14);
      border: 1px solid rgba(255,140,0,0.55);
      color: #fde68a;
      padding: 6px 12px;
      border-radius: 7px;
      font-size: 12px;
      font-weight: 700;
      text-decoration: none;
      cursor: pointer;
    }}
    .btn:hover {{ background: rgba(255,140,0,0.28); }}
    .btn-cyan {{
      background: rgba(56,189,248,0.14);
      border-color: rgba(56,189,248,0.55);
      color: #bae6fd;
    }}
    .kpi-row {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 10px;
      margin-bottom: 14px;
    }}
    .kpi {{
      background: var(--panel);
      border: 1px solid rgba(255,255,255,0.08);
      border-radius: 10px;
      padding: 10px 12px;
    }}
    .kpi-lbl {{ font-size: 10.5px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; }}
    .kpi-val {{ font-size: 20px; font-weight: 800; margin-top: 3px; }}
    .toolbar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 10px;
    }}
    .pills {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .fpill {{
      background: var(--panel);
      border: 1px solid rgba(255,255,255,0.14);
      color: var(--muted);
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 700;
      cursor: pointer;
    }}
    .fpill.active {{
      background: rgba(255,140,0,0.2);
      border-color: var(--orange);
      color: #fff;
    }}
    .ctrl-right {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
    input, select {{
      background: var(--panel);
      border: 1px solid rgba(255,255,255,0.15);
      color: var(--text);
      padding: 6px 10px;
      border-radius: 7px;
      font-size: 12px;
    }}
    .panel {{
      background: var(--panel);
      border: 1px solid rgba(255,255,255,0.09);
      border-radius: 10px;
      padding: 12px 14px;
      margin-bottom: 14px;
    }}
    .panel h3 {{
      margin: 0 0 10px;
      font-size: 13px;
      letter-spacing: 0.5px;
      text-transform: uppercase;
      color: var(--orange);
      display: flex;
      justify-content: space-between;
      align-items: center;
    }}
    .tbl-wrap {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
    th {{
      text-align: left;
      padding: 8px 8px;
      background: #0c1322;
      color: var(--orange);
      font-size: 10.5px;
      text-transform: uppercase;
      letter-spacing: 0.4px;
      border-bottom: 1px solid var(--border);
      white-space: nowrap;
    }}
    td {{
      padding: 7px 8px;
      border-bottom: 1px solid rgba(255,255,255,0.06);
      white-space: nowrap;
    }}
    tr:hover td {{ background: rgba(255,140,0,0.07); }}
    .b-mtf {{
      display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10px; font-weight: 800;
      color: #38bdf8; background: rgba(56,189,248,0.16); border: 1px solid rgba(56,189,248,0.65);
    }}
    .b-act {{
      display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10px; font-weight: 800;
      color: #4ade80; background: rgba(16,185,129,0.16); border: 1px solid rgba(16,185,129,0.55);
    }}
    .b-quar {{
      display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10px; font-weight: 800;
      color: #f87171; background: rgba(239,68,68,0.16); border: 1px solid rgba(239,68,68,0.55);
    }}
    .subgrid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
      gap: 14px;
    }}
  </style>
</head>
<body>
  <div class="topbar">
    <div>
      <div class="brand">SHADOW TRADING ENGINES · FULL LEADERBOARD</div>
      <div class="sub">Read-Only Self-Learner Aggregator · DEMO_ONLY=True · Zero Live Execution · Auto-Discovers All Research Lab Reports</div>
    </div>
    <div class="nav-btns">
      <a class="btn btn-cyan" href="/command-deck">← Command Deck</a>
      <a class="btn" href="/rooftop">Rooftop Classic</a>
      <a class="btn" href="/reports">Daily Reports</a>
    </div>
  </div>

  <div class="kpi-row" id="kpiRow"></div>

  <div class="panel" id="top4VirtualPanel">
    <h3>
      <span>Top 4 Promoted Shadow Engines · Virtual Capital ($100 / $200) · Daily / Weekly / Monthly</span>
      <span style="display:flex;gap:6px;align-items:center;">
        <button class="fpill active top4-cap-btn" data-cap="100">$100 Virtual</button>
        <button class="fpill top4-cap-btn" data-cap="200">$200 Virtual</button>
      </span>
    </h3>
    <div id="top4CardsWrap" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:10px;margin-bottom:10px;"></div>
    <div class="tbl-wrap" id="top4TableWrap"></div>
  </div>

  <div class="panel">
    <h3>
      <span>All Discovered Backtest &amp; Shadow Engines (Unclipped)</span>
      <span id="countMeta" style="color:var(--muted);font-size:11px;text-transform:none;"></span>
    </h3>
    <div class="toolbar">
      <div class="pills" id="filterPills">
        <button class="fpill active" data-f="ALL">All</button>
        <button class="fpill" data-f="MTF_PASS">MTF_PASS</button>
        <button class="fpill" data-f="ACTIVE_SHADOW">ACTIVE_SHADOW</button>
        <button class="fpill" data-f="QUARANTINED">QUARANTINED</button>
      </div>
      <div class="ctrl-right">
        <input id="searchBox" type="text" placeholder="Filter by engine or source..." />
        <select id="sortSel">
          <option value="default">Sort: Badge → RF → Net P&amp;L</option>
          <option value="rf">Sort: Recovery Factor</option>
          <option value="pnl">Sort: Net P&amp;L</option>
          <option value="wr">Sort: Win Rate %</option>
          <option value="dd">Sort: Lowest Max DD %</option>
        </select>
      </div>
    </div>
    <div class="tbl-wrap" id="fullTableWrap"></div>
  </div>

  <div class="subgrid">
    <div class="panel">
      <h3><span>USTECm Shadow Backtest (Read-Only)</span><span style="color:var(--cyan);font-size:10px;">SHADOW ONLY · NO EXEC</span></h3>
      <div id="ustecPanel"></div>
    </div>
    <div class="panel">
      <h3><span>Virtual $100 Tracker · 0.05L</span><span style="color:var(--green);font-size:10px;">ISOLATED · LOG ONLY</span></h3>
      <div id="v100Panel"></div>
    </div>
  </div>

  <script>
    const DATA = {payload_json};
    const LB = DATA.leaderboard || {{}};
    const ROWS = Array.isArray(LB.rows) ? LB.rows : [];
    let activeFilter = 'ALL';

    function esc(v) {{
      return String(v == null ? '' : v)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    }}

    function badgeHtml(b) {{
      if (b === 'MTF_PASS') return '<span class="b-mtf">MTF_PASS</span>';
      if (b === 'ACTIVE_SHADOW') return '<span class="b-act">ACTIVE_SHADOW</span>';
      return '<span class="b-quar">QUARANTINED</span>';
    }}

    function renderKpis() {{
      const top = ROWS[0] || {{}};
      document.getElementById('kpiRow').innerHTML = [
        ['Total Engines', LB.total || ROWS.length, '#fff'],
        ['MTF_PASS Winners', LB.mtf_pass || 0, '#38bdf8'],
        ['ACTIVE_SHADOW', LB.active_shadow || 0, '#10b981'],
        ['QUARANTINED', LB.quarantined || 0, '#ef4444'],
        ['Sources Scanned', LB.sources_scanned || 0, '#ff8c00'],
        ['#1 Top Engine', (top.name || '--').slice(0, 28), '#fde68a']
      ].map(([l, v, c]) => '<div class="kpi"><div class="kpi-lbl">' + esc(l) + '</div><div class="kpi-val" style="color:' + c + ';font-size:' + (String(v).length > 12 ? '13px' : '20px') + ';">' + esc(v) + '</div></div>').join('');
    }}

    function renderTable() {{
      const q = (document.getElementById('searchBox').value || '').trim().toLowerCase();
      const sortBy = document.getElementById('sortSel').value;
      let list = ROWS.filter(r => {{
        if (activeFilter !== 'ALL' && r.badge !== activeFilter) return false;
        if (q && !(String(r.name || '').toLowerCase().includes(q) || String(r.source || '').toLowerCase().includes(q))) return false;
        return true;
      }});
      list = list.slice();
      if (sortBy === 'rf') list.sort((a, b) => (b.recovery_factor || -999) - (a.recovery_factor || -999));
      else if (sortBy === 'pnl') list.sort((a, b) => (b.net_pnl_usd || -99999) - (a.net_pnl_usd || -99999));
      else if (sortBy === 'wr') list.sort((a, b) => (b.win_rate_pct || 0) - (a.win_rate_pct || 0));
      else if (sortBy === 'dd') list.sort((a, b) => (a.max_dd_pct == null ? 999 : a.max_dd_pct) - (b.max_dd_pct == null ? 999 : b.max_dd_pct));

      document.getElementById('countMeta').textContent = 'Showing ' + list.length + ' of ' + ROWS.length + ' engines · Updated ' + (LB.updated_at_utc || '--');
      const body = list.map(r => {{
        const pnl = Number(r.net_pnl_usd);
        const pnlClr = isFinite(pnl) ? (pnl >= 0 ? 'var(--green)' : 'var(--red)') : 'var(--muted)';
        const pnlTxt = isFinite(pnl) ? ((pnl >= 0 ? '+$' : '-$') + Math.abs(pnl).toFixed(2)) : '--';
        const posYr = r.positive_years_of_5 != null ? (r.positive_years_of_5 + '/5' + (r.active_years != null ? ' (' + r.active_years + 'y)' : '')) : '--';
        const slipPf = r.slippage_1_5x_pf != null ? Number(r.slippage_1_5x_pf).toFixed(2) : '--';
        return '<tr>'
          + '<td style="color:var(--orange);font-weight:800;">#' + esc(r.rank) + '</td>'
          + '<td style="font-weight:700;color:#fff;">' + esc(r.name) + '</td>'
          + '<td style="color:var(--muted);font-size:11px;">' + esc(r.source) + '</td>'
          + '<td style="color:var(--green);">' + esc(r.tp != null ? r.tp : '--') + '</td>'
          + '<td style="color:var(--red);">' + esc(r.sl != null ? r.sl : '--') + '</td>'
          + '<td>' + esc(r.trades != null ? r.trades : '--') + '</td>'
          + '<td>' + (r.win_rate_pct != null ? Number(r.win_rate_pct).toFixed(1) + '%' : '--') + '</td>'
          + '<td style="color:' + pnlClr + ';font-weight:700;">' + esc(pnlTxt) + '</td>'
          + '<td>' + (r.max_dd_pct != null ? Number(r.max_dd_pct).toFixed(1) + '%' : '--') + '</td>'
          + '<td style="font-weight:700;color:var(--cyan);">' + (r.recovery_factor != null ? Number(r.recovery_factor).toFixed(2) : '--') + '</td>'
          + '<td>' + esc(posYr) + '</td>'
          + '<td>' + esc(slipPf) + '</td>'
          + '<td>' + badgeHtml(r.badge) + '</td>'
          + '</tr>';
      }}).join('');
      document.getElementById('fullTableWrap').innerHTML =
        '<table><thead><tr><th>Rank</th><th>Full Engine / Variant Name</th><th>Source JSON</th><th>TP</th><th>SL</th><th>Trades</th><th>WR%</th><th>Net P&amp;L</th><th>Max DD%</th><th>RF</th><th>Pos Years</th><th>1.5x Slip PF</th><th>Badge</th></tr></thead><tbody>'
        + (body || '<tr><td colspan="13" style="color:var(--muted);">No matching engines.</td></tr>') + '</tbody></table>';
    }}

    function renderSubPanels() {{
      const us = DATA.ustec_shadow || {{}};
      const eng = us.engines || {{}};
      const keys = Object.keys(eng);
      if (!keys.length) {{
        document.getElementById('ustecPanel').innerHTML = '<div style="color:var(--muted);font-size:12px;">No USTECm shadow snapshot found.</div>';
      }} else {{
        const trs = keys.map(k => {{
          const e = eng[k] || {{}};
          const nr = Number(e.net_r);
          return '<tr><td><strong>' + esc(k) + '</strong></td><td>' + esc(e.total_trades ?? '--') + '</td><td>' + esc(e.win_rate_pct != null ? Number(e.win_rate_pct).toFixed(1) + '%' : '--')
            + '</td><td style="color:' + (nr >= 0 ? 'var(--green)' : 'var(--red)') + ';font-weight:700;">' + (isFinite(nr) ? ((nr >= 0 ? '+' : '') + nr.toFixed(2) + 'R') : '--')
            + '</td><td>' + esc(e.max_drawdown_r != null ? Number(e.max_drawdown_r).toFixed(2) + 'R' : '--')
            + '</td><td>' + esc(e.best_session_gst || '--') + '</td></tr>';
        }}).join('');
        document.getElementById('ustecPanel').innerHTML = '<div class="tbl-wrap"><table><thead><tr><th>Engine</th><th>Trades</th><th>WR%</th><th>Net R</th><th>Max DD</th><th>Best Session</th></tr></thead><tbody>' + trs + '</tbody></table></div>';
      }}

      const v = DATA.virtual_100 || {{}};
      if (!v || !v.available) {{
        document.getElementById('v100Panel').innerHTML = '<div style="color:var(--muted);font-size:12px;">Virtual $100 tracker data unavailable.</div>';
      }} else {{
        const d = Number(v.virtual_delta_usd);
        const dc = (isFinite(d) && d >= 0) ? 'var(--green)' : 'var(--red)';
        document.getElementById('v100Panel').innerHTML =
          '<div style="font-size:12.5px;line-height:1.7;">'
          + '<div><strong>Candidate:</strong> ' + esc(v.candidate_id || '--') + '</div>'
          + '<div><strong>Virtual Equity:</strong> <span style="color:#fff;font-weight:800;">$' + Number(v.virtual_equity_usd || 0).toFixed(2) + '</span>'
          + ' · <strong>Delta:</strong> <span style="color:' + dc + ';font-weight:800;">' + (isFinite(d) ? ((d >= 0 ? '+$' : '-$') + Math.abs(d).toFixed(2)) : '--') + '</span></div>'
          + '<div><strong>Win Rate:</strong> ' + esc(v.win_rate_pct != null ? Number(v.win_rate_pct).toFixed(1) + '%' : '--') + ' (' + esc(v.oos_trades ?? '--') + ' OOS trades) · <strong>Max DD:</strong> $' + esc(v.max_drawdown_usd ?? '--') + '</div>'
          + '<div style="color:var(--muted);font-size:11px;margin-top:4px;">' + esc(v.rules_summary || '') + '</div></div>';
      }}
    }}

    let activeCap = '100';
    function fmtUsd(v) {{
      const n = Number(v || 0);
      return (n >= 0 ? '+$' : '-$') + Math.abs(n).toFixed(2);
    }}
    function clrUsd(v) {{ return Number(v || 0) >= 0 ? 'var(--green)' : 'var(--red)'; }}

    function renderTop4Virtual() {{
      const doc = DATA.top4_shadow || {{}};
      const engs = Array.isArray(doc.engines) ? doc.engines : [];
      const cardsEl = document.getElementById('top4CardsWrap');
      const tblEl = document.getElementById('top4TableWrap');
      if (!engs.length) {{
        if (cardsEl) cardsEl.innerHTML = '<div style="color:var(--muted);font-size:12px;">Top 4 virtual comparison data unavailable.</div>';
        if (tblEl) tblEl.innerHTML = '';
        return;
      }}
      if (cardsEl) {{
        cardsEl.innerHTML = engs.map(e => {{
          const c = (e.capitals && e.capitals[activeCap]) || {{}};
          const d = c.daily || {{}}, w = c.weekly || {{}}, m = c.monthly || {{}};
          return '<div style="background:var(--panel2);border:1px solid rgba(56,189,248,0.28);border-radius:10px;padding:10px 12px;">'
            + '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">' + badgeHtml(e.badge) + '<span style="color:var(--cyan);font-size:11px;font-weight:800;">Capital $' + esc(activeCap) + '</span></div>'
            + '<div style="font-weight:800;color:#fff;font-size:12px;margin-bottom:6px;">' + esc(e.name) + '</div>'
            + '<div style="font-size:11px;color:var(--muted);display:grid;grid-template-columns:repeat(3,1fr);gap:6px;">'
            + '<div><strong>Daily</strong><br>' + (d.trades || 0) + 'T (' + (d.tp || 0) + 'TP/' + (d.sl || 0) + 'SL)<br><span style="color:' + clrUsd(d.pnl_usd) + ';font-weight:800;">' + fmtUsd(d.pnl_usd) + '</span></div>'
            + '<div><strong>Weekly (7d)</strong><br>' + (w.trades || 0) + 'T (' + (w.tp || 0) + 'TP/' + (w.sl || 0) + 'SL)<br><span style="color:' + clrUsd(w.pnl_usd) + ';font-weight:800;">' + fmtUsd(w.pnl_usd) + '</span></div>'
            + '<div><strong>Monthly (30d)</strong><br>' + (m.trades || 0) + 'T (' + (m.tp || 0) + 'TP/' + (m.sl || 0) + 'SL)<br><span style="color:' + clrUsd(m.pnl_usd) + ';font-weight:800;">' + fmtUsd(m.pnl_usd) + '</span></div>'
            + '</div></div>';
        }}).join('');
      }}
      if (tblEl) {{
        const trs = engs.map(e => {{
          const c = (e.capitals && e.capitals[activeCap]) || {{}};
          const d = c.daily || {{}}, w = c.weekly || {{}}, m = c.monthly || {{}};
          return '<tr>'
            + '<td style="color:var(--orange);font-weight:800;">#' + esc(e.rank) + '</td>'
            + '<td style="font-weight:700;color:#fff;">' + esc(e.name) + '</td>'
            + '<td style="font-weight:700;">$' + esc(activeCap) + '</td>'
            + '<td>' + (d.trades || 0) + ' / ' + (w.trades || 0) + ' / ' + (m.trades || 0) + '</td>'
            + '<td style="color:var(--green);">' + (d.tp || 0) + ' / ' + (w.tp || 0) + ' / ' + (m.tp || 0) + '</td>'
            + '<td style="color:var(--red);">' + (d.sl || 0) + ' / ' + (w.sl || 0) + ' / ' + (m.sl || 0) + '</td>'
            + '<td style="color:' + clrUsd(d.pnl_usd) + ';font-weight:700;">' + fmtUsd(d.pnl_usd) + '</td>'
            + '<td style="color:' + clrUsd(w.pnl_usd) + ';font-weight:700;">' + fmtUsd(w.pnl_usd) + '</td>'
            + '<td style="color:' + clrUsd(m.pnl_usd) + ';font-weight:700;">' + fmtUsd(m.pnl_usd) + '</td>'
            + '<td>' + badgeHtml(e.badge) + '</td></tr>';
        }}).join('');
        tblEl.innerHTML = '<table><thead><tr><th>#</th><th>Promoted Engine</th><th>Capital</th><th>Trades (D/W/M)</th><th>TP (D/W/M)</th><th>SL (D/W/M)</th><th>Daily P&amp;L</th><th>Weekly P&amp;L</th><th>Monthly P&amp;L</th><th>Badge</th></tr></thead><tbody>' + trs + '</tbody></table>';
      }}
    }}

    document.querySelectorAll('.top4-cap-btn').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.top4-cap-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        activeCap = btn.getAttribute('data-cap') || '100';
        renderTop4Virtual();
      }});
    }});

    document.querySelectorAll('.fpill:not(.top4-cap-btn)').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.fpill:not(.top4-cap-btn)').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        activeFilter = btn.getAttribute('data-f') || 'ALL';
        renderTable();
      }});
    }});
    document.getElementById('searchBox').addEventListener('input', renderTable);
    document.getElementById('sortSel').addEventListener('change', renderTable);
    renderKpis();
    renderTop4Virtual();
    renderTable();
    renderSubPanels();
  </script>
</body>
</html>"""
