"""Economic News & PPI Event Loader for NOUFAL Research Lab & Lab HQ.

Reads manager/economic_calendar.json (never fabricates forecast/actual values)
and computes live Oman GST (UTC+4) status for today's scheduled macro releases
such as US PPI. Strictly read-only — never alters live trading execution.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List


LAB_DIR = Path(__file__).resolve().parent
MANAGER_DIR = LAB_DIR.parents[1]
CALENDAR_PATH = MANAGER_DIR / "economic_calendar.json"
GST_TZ = timezone(timedelta(hours=4))


def load_economic_news_summary() -> Dict[str, Any]:
    """Load local economic calendar events with live Oman GST (UTC+4) status."""
    now_utc = datetime.now(timezone.utc)
    now_gst = now_utc.astimezone(GST_TZ)
    today_str = now_utc.strftime("%Y-%m-%d")

    raw: Dict[str, Any] = {}
    if CALENDAR_PATH.is_file():
        try:
            loaded = json.loads(CALENDAR_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                raw = loaded
        except (OSError, ValueError):
            raw = {}

    events_out: List[Dict[str, Any]] = []
    for ev in (raw.get("events") or []):
        if not isinstance(ev, dict):
            continue
        item = dict(ev)
        d_str = str(item.get("date_utc") or today_str)
        t_str = str(item.get("time_utc") or "13:30")
        status = "SCHEDULED"
        mins_to = None
        try:
            ev_dt = datetime.strptime(f"{d_str} {t_str}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            diff_min = int(round((ev_dt - now_utc).total_seconds() / 60.0))
            mins_to = diff_min
            if diff_min > 30:
                hrs = diff_min // 60
                rem = diff_min % 60
                status = f"UPCOMING (in {hrs}h {rem}m)" if hrs > 0 else f"UPCOMING (in {rem}m)"
            elif -15 <= diff_min <= 30:
                status = "HIGH_RISK_WINDOW"
            else:
                status = "RELEASED"
        except ValueError:
            pass
        item["live_status"] = status
        item["minutes_to_release"] = mins_to
        events_out.append(item)

    today_events = [e for e in events_out if str(e.get("date_utc")) == today_str] or events_out
    return {
        "available": bool(events_out),
        "calendar_path": str(CALENDAR_PATH),
        "now_gst": now_gst.strftime("%Y-%m-%d %H:%M GST (UTC+4)"),
        "now_utc": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
        "timezone_display": raw.get("timezone_display") or "Oman GST (UTC+4)",
        "note": raw.get("note") or "",
        "today_events": today_events,
        "all_events": events_out,
    }
