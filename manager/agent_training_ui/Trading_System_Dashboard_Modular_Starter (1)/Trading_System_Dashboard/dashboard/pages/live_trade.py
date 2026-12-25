"""Read-only monitor for the exact verified MT5 Demo account."""

from html import escape
import math

try:
    from dashboard.services.bot_status import get_status
    from dashboard.services.engine_attribution import build_engine_boxes, summarize_by_engine
    from dashboard.services.learning_center import render_trade_lesson
    from dashboard.services.trade_lesson_images import render_trade_lesson_images
except ImportError:
    from services.bot_status import get_status
    from services.engine_attribution import build_engine_boxes, summarize_by_engine
    from services.learning_center import render_trade_lesson
    from services.trade_lesson_images import render_trade_lesson_images


def _display(value, digits=2):
    if value is None:
        return "—"
    try:
        num = float(value)
        if not math.isfinite(num):
            return "—"
        return f"{num:,.{digits}f}"
    except (TypeError, ValueError):
        return escape(str(value))


def _engine_card(status, runner_on):
    """Summary card showing which strategy engine the runner is using."""
    mode = status.get("strategy_mode") or "AMD_SMC"
    run_mode = status.get("run_mode") or ("DRY_RUN" if status.get("dry_run") else "DEMO_AUTO")
    magic = status.get("magic_number")
    comment = status.get("order_comment")
    state = "active" if runner_on else "last run"
    if str(mode).upper() == "SETUP4":
        detail = (
            f"{run_mode} ({state}) · XAU: SR_SHIFT (270002) · "
            "BTC: EMA_PULL12 (270003)"
        )
    else:
        detail = (
            f"{run_mode} ({state}) · magic {magic if magic is not None else '—'}"
            f" · {comment or '—'}"
        )
    return (
        '<article class="report-summary-card"><span>Strategy Engine</span>'
        f'<strong>{escape(str(mode))}</strong>'
        f'<small>{escape(detail)}</small></article>'
    )


def _sr_shift_panel(status):
    """Source-attributed engine panel for SR_SHIFT / EMA_PULL12 / SETUP4."""
    mode = str(status.get("strategy_mode") or "").upper()
    events = status.get("sr_shift_events") or []
    summary = status.get("paper_summary") or {}
    engine_signals = status.get("engine_signals") or {}
    if mode not in {"SR_SHIFT", "EMA_PULL12", "SETUP4", "ALL"} and not events:
        return ""

    engine_rows = []
    if isinstance(engine_signals, dict):
        for symbol, item in engine_signals.items():
            engines = item.get("engines") if isinstance(item, dict) else {}
            for name, rep in (engines or {}).items():
                if not isinstance(rep, dict):
                    continue
                engine_rows.append(
                    "<tr><td>{sym}</td><td>{time}</td><td>{eng}</td><td>{status}</td>"
                    "<td>{valid}</td><td>{dir}</td><td>{profile}</td><td>{setup}</td></tr>".format(
                        sym=escape(str(symbol)),
                        time=escape(str(item.get("candle_time", "—"))),
                        eng=escape(str(name)),
                        status=escape(str(rep.get("status") or "—")),
                        valid="YES" if rep.get("valid") else "no",
                        dir=escape(str(rep.get("direction") or "—")),
                        profile=escape(str(rep.get("profile") or "—")),
                        setup=escape(str(rep.get("setup_type") or "—")),
                    )
                )
    engines_html = (
        '<div class="table-scroll"><table><thead><tr><th>Symbol</th><th>Candle</th>'
        '<th>Engine</th><th>Status</th><th>Valid</th><th>Direction</th><th>Profile</th>'
        '<th>Setup</th></tr></thead><tbody>' + "".join(engine_rows) + "</tbody></table></div>"
        if engine_rows else "<p>No engine analysis recorded yet in this run.</p>"
    )

    per_symbol = summary.get("per_symbol") if isinstance(summary, dict) else {}
    paper_cards = []
    for symbol, s in (per_symbol or {}).items():
        if not isinstance(s, dict):
            continue
        paper_cards.append(
            '<article class="report-summary-card"><span>{sym} · SR_SHIFT paper</span>'
            '<strong>{r} R</strong><small>closed {c} · TP {tp} / SL {sl} / BE {be} / AMB {amb} · open {o}</small></article>'.format(
                sym=escape(str(symbol)),
                r=_display(s.get("net_r"), 2),
                c=escape(str(s.get("closed", 0))),
                tp=escape(str(s.get("tp", 0))),
                sl=escape(str(s.get("sl", 0))),
                be=escape(str(s.get("be", 0))),
                amb=escape(str(s.get("ambiguous", 0))),
                o=escape(str(s.get("open", 0))),
            )
        )
    paper_html = (
        '<section class="report-summary-grid">' + "".join(paper_cards) + "</section>"
        if paper_cards else "<p>No SR_SHIFT paper trades yet (signals are rare by design: ~1.7/day XAU, ~0.5/day BTC).</p>"
    )

    event_rows = []
    for ev in reversed(events[-15:]):
        if not isinstance(ev, dict):
            continue
        event_rows.append(
            "<tr><td>{t}</td><td>{e}</td><td>{sym}</td><td>{d}</td><td>{p}</td>"
            "<td>{a}</td><td>{entry}</td><td>{sl}</td><td>{tp}</td><td>{r}</td></tr>".format(
                t=escape(str(ev.get("logged_at", "—"))[:19]),
                e=escape(str(ev.get("event_type", "—"))),
                sym=escape(str(ev.get("symbol", "—"))),
                d=escape(str(ev.get("direction") or "—")),
                p=escape(str(ev.get("strategy_profile") or "—")),
                a=escape(str(ev.get("action") or ev.get("outcome") or ev.get("reason") or "—")),
                entry=_display(ev.get("entry"), 3),
                sl=_display(ev.get("stop_loss"), 3),
                tp=_display(ev.get("take_profit"), 3),
                r=_display(ev.get("r_multiple"), 2),
            )
        )
    events_html = (
        '<div class="table-scroll"><table><thead><tr><th>Logged (UTC)</th><th>Event</th>'
        '<th>Symbol</th><th>Side</th><th>Profile</th><th>Action / Outcome</th><th>Entry</th>'
        '<th>SL</th><th>TP</th><th>R</th></tr></thead><tbody>' + "".join(event_rows) + "</tbody></table></div>"
        if event_rows else "<p>No SR_SHIFT signal has been journaled yet.</p>"
    )

    return f"""
    <section class="panel">
      <h2>Pure-Rule Engines (SR_SHIFT / EMA_PULL12 / SETUP4) · Source-Attributed Activity</h2>
      <p><strong>SR_SHIFT</strong> (R19B XAUUSDm · magic 270002 · <code>NOUFAL_SR_SHIFT_*</code>) · <strong>EMA_PULL12</strong> (R2M BTCUSDm · magic 270003 · <code>NOUFAL_EMA_12_200_*</code>). Journal: <code>manager/sr_shift_journal.jsonl</code>.</p>
      <h3>Latest analysis per engine</h3>
      {engines_html}
      <h3>Dry-run paper trades</h3>
      {paper_html}
      <h3>Recent SR_SHIFT events</h3>
      {events_html}
    </section>
    """


def _tg_signal_panel(status):
    """Isolated Telegram signal listener panel (magic 270004 / NOUFAL_TG_SIGNAL)."""
    tg_status = status.get("tg_signal_status")
    tg_events = status.get("tg_signal_events") or []
    if not tg_status and not tg_events:
        return ""
    st = tg_status if isinstance(tg_status, dict) else {}
    running = st.get("listener_running") is True
    run_mode = st.get("run_mode") or ("DRY_RUN" if st.get("dry_run", True) else "DEMO_AUTO")
    chat_id = st.get("target_chat_id")
    chat_user = st.get("target_chat_username")
    chat_title = st.get("target_chat_title") or "—"
    chat_ref = f"@{chat_user}" if chat_user else (str(chat_id) if chat_id is not None else "—")
    rows = []
    for ev in reversed(tg_events[-12:]):
        if not isinstance(ev, dict):
            continue
        rows.append(
            "<tr><td>{t}</td><td>{e}</td><td>{sym}</td><td>{d}</td><td>{entry}</td>"
            "<td>{sl}</td><td>{tp}</td><td>{note}</td></tr>".format(
                t=escape(str(ev.get("logged_at", "—"))[:19]),
                e=escape(str(ev.get("event_type", "—"))),
                sym=escape(str(ev.get("symbol") or "—")),
                d=escape(str(ev.get("direction") or "—")),
                entry=_display(ev.get("entry"), 3),
                sl=_display(ev.get("stop_loss"), 3),
                tp=_display(ev.get("take_profit"), 3),
                note=escape(str(ev.get("reject_reason") or ev.get("error") or ev.get("order_comment") or "—")),
            )
        )
    events_html = (
        '<div class="table-scroll"><table><thead><tr><th>Logged (UTC)</th><th>Event</th>'
        '<th>Symbol</th><th>Side</th><th>Entry</th><th>SL</th><th>TP</th><th>Details</th>'
        '</tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>"
        if rows else "<p>No live Telegram signal events logged yet.</p>"
    )
    return f"""
    <section class="panel">
      <h2>Telegram Signal Listener (Isolated · Magic 270004 / NOUFAL_TG_SIGNAL)</h2>
      <p>Status: <strong>{'RUNNING' if running else 'STOPPED'}</strong> · Mode: <strong>{escape(str(run_mode))}</strong> · Target chat: <code>{escape(str(chat_ref))}</code> ({escape(str(chat_title))}) · Journal: <code>manager/tg_signal_journal.jsonl</code>.</p>
      {events_html}
    </section>
    """


def render_four_engine_boxes(status, positions=None, history=None):
    """Render 4 separate boxes (one per setup/engine) with trades, TP/SL hits, WR, SL & TP."""
    boxes = status.get("engine_boxes")
    if not isinstance(boxes, list) or not boxes:
        boxes = build_engine_boxes(
            positions if positions is not None else status.get("positions"),
            history if history is not None else status.get("trade_history"),
            sr_events=status.get("sr_shift_events"),
            tg_events=status.get("tg_signal_events"),
        )

    cards = []
    for box in boxes:
        wr = f"{box['win_rate_pct']:.1f}%" if box.get("win_rate_pct") is not None else "—"
        net_pnl = float(box.get("floating_pnl", 0.0) or 0.0) + float(box.get("realized_pnl", 0.0) or 0.0)
        trade_rows = []
        for tr in box.get("trades") or []:
            trade_rows.append(
                "<tr>"
                f"<td>{escape(str(tr.get('ticket', '—')))}</td>"
                f"<td>{escape(str(tr.get('symbol', '—')))}</td>"
                f"<td>{escape(str(tr.get('side', '—')))}</td>"
                f"<td><strong>{escape(str(tr.get('status', '—')))}</strong></td>"
                f"<td>{_display(tr.get('entry'), 3)}</td>"
                f"<td>{_display(tr.get('stop_loss'), 3)}</td>"
                f"<td>{_display(tr.get('take_profit'), 3)}</td>"
                f"<td>{_display(tr.get('profit'), 2)}</td>"
                "</tr>"
            )
        trades_table = (
            '<div class="table-scroll"><table><thead><tr>'
            '<th>Ticket</th><th>Symbol</th><th>Side</th><th>Status</th>'
            '<th>Entry</th><th>SL</th><th>TP</th><th>P/L</th>'
            '</tr></thead><tbody>' + "".join(trade_rows) + '</tbody></table></div>'
            if trade_rows
            else '<p style="opacity:0.75;margin:8px 0 0;">No Demo trades taken by this engine yet (last 7 days).</p>'
        )
        cards.append(
            f"""
            <article class="panel" style="margin:0;border:1px solid rgba(91,177,224,0.32);border-radius:12px;padding:14px;">
              <div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
                <h3 style="margin:0;font-size:15px;">{escape(str(box.get('engine', '')))} · {escape(str(box.get('label', '')))}</h3>
                <span style="font-size:12px;opacity:0.85;"><code>{escape(str(box.get('source', '')))}</code> · Magic <code>{escape(str(box.get('magic', '—')))}</code></span>
              </div>
              <div style="display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin-bottom:10px;">
                <div style="background:rgba(15,32,52,0.55);border-radius:8px;padding:8px;"><div style="font-size:11px;opacity:0.75;">Total Trades</div><strong>{escape(str(box.get('total_trades', 0)))}</strong></div>
                <div style="background:rgba(15,32,52,0.55);border-radius:8px;padding:8px;"><div style="font-size:11px;opacity:0.75;">TP Hit</div><strong style="color:#4ade80;">{escape(str(box.get('tp_hits', 0)))}</strong></div>
                <div style="background:rgba(15,32,52,0.55);border-radius:8px;padding:8px;"><div style="font-size:11px;opacity:0.75;">SL Hit</div><strong style="color:#f87171;">{escape(str(box.get('sl_hits', 0)))}</strong></div>
                <div style="background:rgba(15,32,52,0.55);border-radius:8px;padding:8px;"><div style="font-size:11px;opacity:0.75;">Win Rate</div><strong>{escape(wr)}</strong></div>
                <div style="background:rgba(15,32,52,0.55);border-radius:8px;padding:8px;"><div style="font-size:11px;opacity:0.75;">Net P/L</div><strong>{_display(net_pnl, 2)}</strong></div>
              </div>
              {trades_table}
            </article>
            """
        )

    return (
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:14px;">'
        + "".join(cards)
        + "</div>"
    )


def render_tg_live_alert_widget():
    """Front-most pop-up notification widget for ANY incoming @XAUUSDGOLDMASTER64 message."""
    return """
    <div id="noufalTgAlertPopup" role="alertdialog" aria-live="assertive" style="display:none;position:fixed;top:18px;right:18px;z-index:99999;width:min(470px,94vw);background:linear-gradient(160deg,#0c2238,#06101c);color:#eaf6ff;border:2px solid #38bdf8;border-radius:14px;box-shadow:0 22px 65px rgba(0,0,0,0.72),0 0 28px rgba(56,189,248,0.28);padding:14px 16px;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;border-bottom:1px solid rgba(148,163,184,0.22);padding-bottom:8px;margin-bottom:10px;">
        <div>
          <div id="tgAlertBadge" style="font-size:11px;font-weight:700;letter-spacing:0.8px;color:#38bdf8;">@XAUUSDGOLDMASTER64 · LIVE MESSAGE</div>
          <div id="tgAlertTime" style="font-size:11px;opacity:0.75;margin-top:2px;"></div>
        </div>
        <button id="tgAlertClose" type="button" aria-label="Dismiss alert" style="background:rgba(148,163,184,0.16);color:#eaf6ff;border:1px solid rgba(148,163,184,0.35);border-radius:8px;width:30px;height:30px;font-size:18px;cursor:pointer;line-height:1;">×</button>
      </div>
      <div style="font-size:12px;margin-bottom:8px;">
        <div style="opacity:0.7;font-size:11px;margin-bottom:3px;">Incoming Message:</div>
        <pre id="tgAlertMsg" style="margin:0;white-space:pre-wrap;word-break:break-word;background:rgba(2,8,16,0.65);border:1px solid rgba(148,163,184,0.2);border-radius:8px;padding:8px;font-size:12px;max-height:110px;overflow:auto;"></pre>
      </div>
      <div id="tgAlertParsed" style="font-size:12px;margin-bottom:8px;line-height:1.45;"></div>
      <div id="tgAlertExec" style="font-size:12px;padding:7px 9px;border-radius:8px;background:rgba(15,32,52,0.75);border-left:3px solid #38bdf8;"></div>
    </div>
    <script>
    (function () {
      var box = document.getElementById('noufalTgAlertPopup');
      if (!box) return;
      var badge = document.getElementById('tgAlertBadge');
      var timeEl = document.getElementById('tgAlertTime');
      var msgEl = document.getElementById('tgAlertMsg');
      var parsedEl = document.getElementById('tgAlertParsed');
      var execEl = document.getElementById('tgAlertExec');
      var closeBtn = document.getElementById('tgAlertClose');
      var STORAGE_KEY = 'noufal_tg_alert_dismissed_v1';
      var currentKey = null;

      function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>\"']/g, function (c) {
          return {'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}[c];
        });
      }

      closeBtn.addEventListener('click', function () {
        box.style.display = 'none';
        if (currentKey) {
          try { window.localStorage.setItem(STORAGE_KEY, currentKey); } catch (e) {}
        }
      });

      function showEvent(ev, st) {
        var evKey = String(ev.message_id || '') + '|' + String(ev.logged_at || '') + '|' + String(ev.event_type || '');
        var dismissed = null;
        try { dismissed = window.localStorage.getItem(STORAGE_KEY); } catch (e) {}
        if (dismissed === evKey) return;
        currentKey = evKey;

        var et = String(ev.event_type || 'event').toLowerCase();
        var color = '#38bdf8';
        var label = '@XAUUSDGOLDMASTER64 · ' + et.toUpperCase();
        if (et === 'demo_executed') { color = '#4ade80'; label = '@XAUUSDGOLDMASTER64 · DEMO EXECUTED'; }
        else if (et === 'demo_sltp_modified') { color = '#4ade80'; label = '@XAUUSDGOLDMASTER64 · SL/TP MODIFIED'; }
        else if (et === 'execution_failed' || et === 'sltp_modify_failed') { color = '#f87171'; label = '@XAUUSDGOLDMASTER64 · ' + et.toUpperCase(); }
        else if (et === 'dry_run_planned') { color = '#38bdf8'; label = '@XAUUSDGOLDMASTER64 · SIGNAL PARSED (DRY-RUN)'; }
        else if (et === 'dry_run_sltp_modify') { color = '#c084fc'; label = '@XAUUSDGOLDMASTER64 · SL/TP MODIFY (DRY-RUN)'; }
        else if (et === 'dry_run_partial_signal') { color = '#fbbf24'; label = '@XAUUSDGOLDMASTER64 · PARTIAL SIGNAL'; }
        else if (et === 'ignored_non_signal') { color = '#fbbf24'; label = '@XAUUSDGOLDMASTER64 · SKIPPED / REJECTED'; }

        box.style.borderColor = color;
        badge.style.color = color;
        badge.textContent = label;
        execEl.style.borderLeftColor = color;

        var liveTxt = (st && st.listener_running) ? 'Listener: RUNNING' : 'Listener: STOPPED';
        timeEl.textContent = 'Msg #' + (ev.message_id || '—') + ' · ' + (ev.message_date_utc || ev.logged_at || '—') + ' · ' + liveTxt;

        var rawText = ev.raw_preview || (ev.signal && ev.signal.raw_text) || '(no text)';
        msgEl.textContent = rawText;

        if (ev.symbol || ev.direction) {
          parsedEl.innerHTML = '<strong>Parsed:</strong> ' + esc(ev.symbol || '—') + ' <strong>' + esc(ev.direction || '—') + '</strong>'
            + ' | Entry: <code>' + esc(ev.entry != null ? ev.entry : '—') + '</code>'
            + ' | SL: <code>' + esc(ev.stop_loss != null ? ev.stop_loss : '—') + '</code>'
            + ' | TP: <code>' + esc(ev.take_profit != null ? ev.take_profit : '—') + '</code>'
            + (ev.reject_reason ? '<div style="color:#fbbf24;margin-top:4px;">Reason: ' + esc(ev.reject_reason) + '</div>' : '');
        } else {
          parsedEl.innerHTML = '<strong>Skip / Reject Reason:</strong> <span style="color:#fbbf24;">' + esc(ev.reject_reason || 'Not a valid trade signal') + '</span>';
        }

        var execText = 'Status: ';
        if (et === 'demo_executed') {
          var tk = ev.execution && ev.execution.ticket ? ('Ticket ' + ev.execution.ticket) : 'OK';
          execText += 'DEMO ORDER EXECUTED (' + tk + ' · magic ' + (ev.magic_number || 270004) + ' · ' + (ev.order_comment || 'NOUFAL_TG_SIGNAL') + ')';
        } else if (et === 'demo_sltp_modified') {
          var tk2 = ev.execution && ev.execution.ticket ? ('Ticket ' + ev.execution.ticket) : 'OK';
          execText += 'SL/TP MODIFIED ON DEMO (' + tk2 + ' · trigger=' + (ev.trigger || 'FOLLOWUP') + ')';
        } else if (et === 'execution_failed' || et === 'sltp_modify_failed') {
          execText += 'FAILED — ' + (ev.error || (ev.execution && ev.execution.message) || 'Unknown error');
        } else if (et === 'dry_run_planned') {
          execText += 'DRY-RUN ENTRY LOGGED (no MT5 order sent · magic ' + (ev.magic_number || 270004) + (ev.immediate_entry_without_sltp ? ' · awaiting SL/TP follow-up' : '') + ')';
        } else if (et === 'dry_run_sltp_modify') {
          execText += 'DRY-RUN SL/TP MODIFICATION LOGGED (trigger=' + (ev.trigger || 'FOLLOWUP') + (ev.move_sl_to_be ? ' · MOVE SL TO BE' : '') + ')';
        } else if (et === 'dry_run_partial_signal') {
          execText += 'LOGGED ONLY — partial prices';
        } else {
          execText += 'SKIPPED — no MT5 order or modification sent';
        }
        execEl.textContent = execText;
        box.style.display = 'block';
      }

      function poll() {
        fetch('/api/tg-alerts', { cache: 'no-store' })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (data) {
            if (data && data.latest_event) {
              showEvent(data.latest_event, data.status || null);
            }
          })
          .catch(function () {});
      }

      poll();
      window.setInterval(poll, 3000);
    })();
    </script>
    """


def render_external_popup_page():
    """Standalone external pop-up window showing the 4 separate engine/setup boxes."""
    status = get_status()
    demo_ok = status.get("demo_only") is True
    server = escape(str(status.get("account_server") or "MT5 Demo"))
    checked = escape(str(status.get("checked_at") or ""))
    boxes_html = render_four_engine_boxes(status)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta http-equiv="refresh" content="10">
  <title>NOUFAL — 4-Engine Trade Monitor Pop-Up</title>
  <link rel="stylesheet" href="/static/dashboard.css">
  <link rel="stylesheet" href="/static/dashboard_new.css">
  <style>
    body {{ margin:0; padding:16px; background:#07111d; color:#e7f5ff; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; }}
    .popup-topbar {{ display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:14px; padding-bottom:10px; border-bottom:1px solid rgba(91,177,224,0.25); }}
    .popup-topbar h1 {{ margin:0; font-size:18px; letter-spacing:0.5px; }}
    .popup-meta {{ font-size:12px; opacity:0.8; }}
    table {{ width:100%; border-collapse:collapse; font-size:12px; }}
    th, td {{ padding:6px 7px; border-bottom:1px solid rgba(148,163,184,0.16); text-align:left; white-space:nowrap; }}
    th {{ opacity:0.8; font-weight:600; }}
  </style>
</head>
<body>
  <header class="popup-topbar">
    <div>
      <h1>NOUFAL 4-ENGINE MONITOR (EXTERNAL POP-UP)</h1>
      <div class="popup-meta">Account: {'VERIFIED DEMO' if demo_ok else 'NOT VERIFIED'} ({server}) · Auto-refresh: 10s · Updated: {checked} · Read-only</div>
    </div>
    <a class="btn btn-primary" href="/live-trade" target="_blank" rel="noopener">Open Full Dashboard</a>
  </header>
  {boxes_html}
  {render_tg_live_alert_widget()}
</body>
</html>"""


def _attribution_panel(status, positions, history):
    """Unified per-engine source attribution breakdown across all 4 engines + OTHER."""
    rows_data = status.get("engine_attribution_summary")
    if not isinstance(rows_data, list) or not rows_data:
        rows_data = summarize_by_engine(positions, history)
    body = []
    for row in rows_data:
        magic = row.get("magic")
        body.append(
            "<tr><td><strong>{src}</strong></td><td>{lbl}</td><td><code>{magic}</code></td>"
            "<td><code>{cmt}</code></td><td>{op}</td><td>{fpnl}</td><td>{d7}</td><td>{rpnl}</td></tr>".format(
                src=escape(str(row.get("source", "OTHER"))),
                lbl=escape(str(row.get("label", "—"))),
                magic=escape(str(magic if magic is not None else "—")),
                cmt=escape(str(row.get("comment_prefix", "—"))),
                op=escape(str(row.get("open_positions", 0))),
                fpnl=_display(row.get("floating_pnl"), 2),
                d7=escape(str(row.get("deals_7d", 0))),
                rpnl=_display(row.get("realized_pnl_7d"), 2),
            )
        )
    return (
        '<section class="panel">'
        '<h2>Engine Source Attribution Breakdown (Open &amp; 7-Day Demo P/L)</h2>'
        '<div class="table-scroll"><table><thead><tr>'
        '<th>Source Tag</th><th>Engine</th><th>Magic</th><th>Comment Tag</th>'
        '<th>Open Pos</th><th>Floating P/L</th><th>7d Deals</th><th>7d Net P/L</th>'
        '</tr></thead><tbody>' + "".join(body) + '</tbody></table></div>'
        '</section>'
    )


def render(control_token="", control_message=""):
    status = get_status()
    runner_on = status.get("system_running") is True
    automatic = status.get("auto_execute") is True
    demo_ok = status.get("demo_only") is True
    positions = status.get("positions")
    if not isinstance(positions, list):
        positions = []

    rows = []
    for position in positions:
        rows.append("""
        <tr>
          <td>{ticket}</td><td>{source}</td><td>{magic}</td><td>{comment}</td><td>{symbol}</td><td>{side}</td>
          <td>{volume}</td><td>{opened}</td><td>{sl}</td>
          <td>{tp}</td><td>{profit}</td>
        </tr>
        """.format(
            ticket=escape(str(position.get("ticket", "—"))),
            source=escape(str(position.get("source", "OTHER"))),
            magic=escape(str(position.get("magic", "—"))),
            comment=escape(str(position.get("comment") or "—")),
            symbol=escape(str(position.get("symbol", "—"))),
            side=escape(str(position.get("side", "—"))),
            volume=_display(position.get("volume"), 2),
            opened=_display(position.get("price_open"), 5),
            sl=_display(position.get("stop_loss"), 5),
            tp=_display(position.get("take_profit"), 5),
            profit=_display(position.get("profit"), 2),
        ))
    positions_html = (
        '<div class="table-scroll"><table><thead><tr>'
        '<th>Ticket</th><th>Source</th><th>Magic</th><th>Comment</th><th>Symbol</th><th>Side</th><th>Volume</th>'
        '<th>Entry</th><th>Stop loss</th><th>Take profit</th><th>Demo P/L</th>'
        '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>'
        if rows else '<p>No open Demo positions were returned by MT5.</p>'
    )

    history = status.get("trade_history")
    history_rows = []
    if isinstance(history, list):
        for deal in history:
            history_rows.append("""
            <tr>
              <td>{time}</td><td>{ticket}</td><td>{source}</td><td>{magic}</td><td>{comment}</td><td>{symbol}</td><td>{side}</td>
              <td>{entry}</td><td>{volume}</td><td>{price}</td><td>{profit}</td>
            </tr>
            """.format(
                time=escape(str(deal.get("time", "—"))),
                ticket=escape(str(deal.get("ticket", "—"))),
                source=escape(str(deal.get("source", "OTHER"))),
                magic=escape(str(deal.get("magic", "—"))),
                comment=escape(str(deal.get("comment") or "—")),
                symbol=escape(str(deal.get("symbol", "—"))),
                side=escape(str(deal.get("side", "—"))),
                entry=escape(str(deal.get("entry", "—"))),
                volume=_display(deal.get("volume"), 2),
                price=_display(deal.get("price"), 5),
                profit=_display(deal.get("profit"), 2),
            ))
    history_html = (
        '<div class="table-scroll"><table><thead><tr>'
        '<th>Time</th><th>Deal</th><th>Source</th><th>Magic</th><th>Comment</th><th>Symbol</th><th>Side</th>'
        '<th>Entry/Exit</th><th>Volume</th><th>Price</th><th>Net Demo P/L</th>'
        '</tr></thead><tbody>' + "".join(history_rows) + '</tbody></table></div>'
        if history_rows else '<p>No completed Demo fills were returned for the last seven days.</p>'
    )

    mode = "VERIFIED DEMO" if demo_ok else "DEMO ACCOUNT NOT VERIFIED"
    dry_run = status.get("dry_run") is True
    if runner_on and dry_run:
        execution = "DRY-RUN · no MT5 orders"
    else:
        execution = "ON · CEO approval required" if automatic and demo_ok else "OFF"
    engine_card = _engine_card(status, runner_on)
    four_boxes_html = render_four_engine_boxes(status, positions, history if isinstance(history, list) else [])
    four_boxes_section = (
        '<section class="panel">'
        '<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px;">'
        '<h2 style="margin:0;">4-Engine Trade &amp; Performance Boxes (Separated by Magic Number)</h2>'
        '<button type="button" class="btn btn-primary" '
        'onclick="window.open(\'/engine-popup\',\'noufal_4engine_popup\',\'width=1360,height=880,resizable=yes,scrollbars=yes\')">'
        'Open External 4-Box Pop-Up ↗</button>'
        '</div>'
        + four_boxes_html
        + '</section>'
    )
    attribution_panel = _attribution_panel(status, positions, history if isinstance(history, list) else [])
    sr_panel = _sr_shift_panel(status)
    tg_panel = _tg_signal_panel(status)
    connection = "CONNECTED" if status.get("mt5_connected") and demo_ok else "NOT VERIFIED"
    balance = _display(status.get("account_balance")) if demo_ok else "—"
    equity = _display(status.get("account_equity")) if demo_ok else "—"
    count = status.get("open_positions") if demo_ok else "—"
    pnl = _display(status.get("floating_profit")) if demo_ok else "—"
    start_disabled = "" if demo_ok and status.get("mt5_connected") and not runner_on else "disabled"
    stop_disabled = "" if runner_on else "disabled"
    action_message = (
        f'<p class="notice" role="status">{escape(str(control_message))}</p>'
        if control_message else ""
    )
    controls = f"""
    <section class="panel">
      <h2>Demo Runner Control</h2>
      <p>Start begins the demo analysis runner. It can send an order only after MT5 Demo verification and internal CEO approval. Stop asks it to finish its current analysis and stop. This page never closes an open position.</p>
      {action_message}
      <div style="display:flex;gap:10px;flex-wrap:wrap">
        <form method="post" action="/live-trade/action">
          <input type="hidden" name="token" value="{escape(control_token, quote=True)}">
          <input type="hidden" name="action" value="start">
          <button class="btn btn-primary" type="submit" {start_disabled}>Start Demo Trading</button>
        </form>
        <form method="post" action="/live-trade/action">
          <input type="hidden" name="token" value="{escape(control_token, quote=True)}">
          <input type="hidden" name="action" value="stop">
          <button class="btn btn-primary" type="submit" {stop_disabled}>Stop Demo Runner</button>
        </form>
      </div>
      <p>Trading stays restricted to verified Demo mode; every order must pass the system CEO approval check.</p>
    </section>
    """

    return f"""
    {controls}
    <section class="report-summary-grid">
      <article class="report-summary-card"><span>Account</span><strong>{mode}</strong><small>{escape(str(status.get('account_server') or 'Server not verified'))}</small></article>
      <article class="report-summary-card"><span>Demo Order Mode</span><strong>{execution}</strong><small>Internal CEO approval is required for each order</small></article>
      <article class="report-summary-card"><span>Runner</span><strong>{'RUNNING' if runner_on else 'STOPPED'}</strong><small>{escape(str(status.get('runner_last_seen') or 'No recent heartbeat'))}</small></article>
      <article class="report-summary-card"><span>Balance</span><strong>{balance}</strong><small>Demo account only</small></article>
      <article class="report-summary-card"><span>Equity</span><strong>{equity}</strong><small>Demo account only</small></article>
      <article class="report-summary-card"><span>Open positions</span><strong>{escape(str(count))}</strong><small>Floating demo P/L: {pnl}</small></article>
      {engine_card}
    </section>
    {four_boxes_section}
    {attribution_panel}
    {sr_panel}
    {tg_panel}
    <section class="panel">
      <h2>Open Demo Positions</h2>
      <p>MT5 connection: {connection}. Position and history details are read-only; runner controls are above.</p>
      {positions_html}
      <p>{escape(str(status.get('message', 'No status message.')))}</p>
    </section>
    <section class="panel">
      <h2>Recent Demo Trade History · Last 7 Days</h2>
      {history_html}
      <p>{escape(str(status.get('history_message') or 'NOUFAL deals use magic 270001 (AMD/SMC); NOUFAL_SR_SHIFT uses magic 270002 / NOUFAL_SR_SHIFT_*; NOUFAL_EMA_12_200 uses magic 270003 / NOUFAL_EMA_12_200_*; NOUFAL_TG_SIGNAL uses magic 270004 / NOUFAL_TG_SIGNAL; OTHER marks another source on this Demo account.'))}</p>
    </section>
    {render_trade_lesson()}
    {render_trade_lesson_images(status)}
    """


