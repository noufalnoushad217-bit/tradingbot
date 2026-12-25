"""Read-only system and safety settings view for the modular trading dashboard."""

from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path


def _load_status_file(filename):
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "manager" / filename
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            continue
    return {}


def _is_fresh_heartbeat(timestamp_str, max_age_seconds=25):
    if not timestamp_str:
        return False
    try:
        dt = datetime.fromisoformat(str(timestamp_str))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds()
        return -5 <= age <= max_age_seconds
    except (TypeError, ValueError):
        return False


def _pill(text, tone="neutral"):
    colors = {
        "ok": ("rgba(22, 163, 74, 0.18)", "#4ade80", "rgba(74, 222, 128, 0.35)"),
        "warn": ("rgba(217, 119, 6, 0.18)", "#fbbf24", "rgba(251, 191, 36, 0.35)"),
        "neutral": ("rgba(148, 163, 184, 0.14)", "#cbd5e1", "rgba(148, 163, 184, 0.28)"),
    }
    bg, fg, border = colors.get(tone, colors["neutral"])
    return (
        f'<span style="display:inline-block;padding:3px 10px;border-radius:999px;'
        f"font-size:12px;font-weight:600;letter-spacing:0.2px;background:{bg};"
        f'color:{fg};border:1px solid {border};">{escape(str(text))}</span>'
    )


def _row(label, value_html):
    return (
        '<div style="display:flex;justify-content:space-between;align-items:center;'
        'gap:12px;padding:10px 0;border-bottom:1px solid rgba(148,163,184,0.14);">'
        f'<span style="color:#94a3b8;font-size:13px;">{escape(str(label))}</span>'
        f'<span style="color:#f8fafc;font-size:13px;font-weight:600;text-align:right;">{value_html}</span>'
        "</div>"
    )


def render():
    runner_status = _load_status_file("demo_runner_status.json")
    protection_status = _load_status_file("demo_runner_protection_status.json")

    updated_at = (
        runner_status.get("updated_at")
        or protection_status.get("updated_at")
        or "Not available"
    )
    runner_fresh = _is_fresh_heartbeat(runner_status.get("updated_at"))
    protection_fresh = _is_fresh_heartbeat(protection_status.get("updated_at"))
    runner_alive = runner_fresh and (runner_status.get("system_running") is True)
    protection_alive = protection_fresh and (protection_status.get("system_running") is True)
    stale_running_flag = (
        (not runner_alive and runner_status.get("system_running") is True)
        or (not protection_alive and protection_status.get("system_running") is True)
    )

    auto_execute = runner_alive and bool(runner_status.get("auto_execute", False))
    ceo_required = bool(runner_status.get("require_ceo_approval", True))
    shadow_enabled = bool(runner_status.get("shadow_trading", True))

    mt5_connected = (
        (runner_alive and bool(runner_status.get("mt5_connected")))
        or (protection_alive and bool(protection_status.get("mt5_connected")))
    )
    account_mode = str(
        runner_status.get("account_mode")
        or protection_status.get("account_mode")
        or ("DEMO" if (runner_status.get("demo_only") is True or protection_status.get("demo_only") is True) else "UNVERIFIED")
    ).upper()
    server_name = str(
        runner_status.get("server")
        or protection_status.get("server")
        or "Exness-MT5Trial16"
    )

    symbols = runner_status.get("symbols")
    if isinstance(symbols, list) and symbols:
        filtered_symbols = [str(s) for s in symbols if "ETH" not in str(s).upper()]
        symbols_text = ", ".join(filtered_symbols) if filtered_symbols else "XAUUSDm, BTCUSDm"
    else:
        symbols_text = "XAUUSDm, BTCUSDm (ETH excluded)"

    last_message = str(
        runner_status.get("last_message")
        or protection_status.get("last_message")
        or protection_status.get("message")
        or "Waiting for runner status update."
    )

    auto_badge = _pill("ON (DEMO)", "ok") if auto_execute else _pill("OFF", "warn")
    ceo_badge = _pill("REQUIRED", "ok") if ceo_required else _pill("CHECK", "warn")
    if runner_alive:
        runner_badge = _pill("RUNNING", "ok")
    elif protection_alive:
        runner_badge = _pill("PROTECTION ONLY", "ok")
    elif stale_running_flag:
        runner_badge = _pill("STALE / STOPPED", "warn")
    else:
        runner_badge = _pill("IDLE / OFF", "neutral")
    mt5_badge = _pill("CONNECTED", "ok") if mt5_connected else _pill("CHECK RUNNER", "warn")
    shadow_badge = _pill("ACTIVE", "ok") if shadow_enabled else _pill("PRESERVED", "neutral")

    card_style = (
        "background:rgba(15,23,42,0.82);border:1px solid rgba(148,163,184,0.18);"
        "border-radius:14px;padding:18px 20px;box-sizing:border-box;"
    )
    heading_style = (
        "margin:0 0 12px 0;font-size:15px;font-weight:700;"
        "letter-spacing:0.2px;color:#f1f5f9;"
    )
    btn_primary = (
        "display:inline-flex;align-items:center;justify-content:center;cursor:pointer;"
        "padding:10px 16px;border-radius:10px;text-decoration:none;"
        "font-size:13px;font-weight:600;background:#2563eb;color:#ffffff;"
        "border:1px solid #3b82f6;"
    )
    btn_secondary = (
        "display:inline-flex;align-items:center;justify-content:center;cursor:pointer;"
        "padding:10px 16px;border-radius:10px;text-decoration:none;"
        "font-size:13px;font-weight:600;background:rgba(30,41,59,0.9);"
        "color:#e2e8f0;border:1px solid rgba(148,163,184,0.28);"
    )

    return f"""
    <div style="font-family:system-ui,-apple-system,'Segoe UI',Roboto,Arial,sans-serif;line-height:1.5;color:#e2e8f0;">
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:16px;">
        <section style="{card_style}">
          <h3 style="{heading_style}">Safety &amp; Execution</h3>
          {_row("Auto Execution", auto_badge)}
          {_row("CEO Approval Gate", ceo_badge)}
          {_row("Account Mode", f"<code>{escape(account_mode)}</code> only")}
        </section>

        <section style="{card_style}">
          <h3 style="{heading_style}">Connections &amp; Runner</h3>
          {_row("Demo Runner", runner_badge)}
          {_row("MT5 Terminal", mt5_badge)}
          {_row("MT5 Server", f"<code>{escape(server_name)}</code>")}
          {_row("Shadow Logger", shadow_badge)}
        </section>

        <section style="{card_style}">
          <h3 style="{heading_style}">Active Scope &amp; Heartbeat</h3>
          {_row("Tracked Symbols", f"<b>{escape(symbols_text)}</b>")}
          {_row("Last Update", f'<code style="font-size:12px;">{escape(str(updated_at))}</code>')}
          <div style="padding-top:10px;">
            <div style="color:#94a3b8;font-size:12px;margin-bottom:4px;">Latest Runner Note</div>
            <div style="color:#cbd5e1;font-size:13px;">{escape(last_message)}</div>
          </div>
        </section>
      </div>

      <section style="{card_style}margin-top:16px;">
        <h3 style="{heading_style}">Quick Actions &amp; Pages</h3>
        <p style="margin:0 0 14px 0;color:#94a3b8;font-size:13px;">
          Refresh current status or navigate to runner controls and market views.
        </p>
        <div style="display:flex;gap:10px;flex-wrap:wrap;">
          <button type="button" onclick="window.location.reload();" style="{btn_primary}">Refresh Status</button>
          <a href="/live-trade" style="{btn_secondary}">Live Trade Controls</a>
          <a href="/global-markets" style="{btn_secondary}">Global Markets</a>
          <a href="/command-center" style="{btn_secondary}">Command Center</a>
          <a href="/rooftop" style="{btn_secondary}">Rooftop Overview</a>
        </div>
      </section>
    </div>
    """