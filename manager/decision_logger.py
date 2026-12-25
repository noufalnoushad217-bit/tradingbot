"""
Append-only decision history for NOUFAL TRADING SYSTEM.
Recording only: this module never approves or executes trades.
"""
from __future__ import annotations

import json
import math
import threading
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

LOG_FILE = Path(__file__).resolve().parent / "decision_history.jsonl"
_LOCK = threading.Lock()


def _json_safe(value: Any) -> Any:
    """Convert Python, NumPy and pandas values into JSON-safe values."""
    if value is None or isinstance(value, (str, bool, int)):
        return value

    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Path):
        return str(value)

    if hasattr(value, "item") and callable(value.item):
        try:
            return _json_safe(value.item())
        except Exception:
            pass

    if isinstance(value, Mapping):
        return {str(k): _json_safe(v) for k, v in value.items()}

    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]

    try:
        if value != value:
            return None
    except Exception:
        pass

    return str(value)


def log_system_result(
    result: Mapping[str, Any],
    *,
    candle_time: Any = None,
    safety: Mapping[str, Any] | None = None,
) -> None:
    """Append one analysis result; never changes trading decisions."""
    record = {
        "event_type": "analysis_decision",
        "logged_at": datetime.now().astimezone().isoformat(),
        "candle_time": _json_safe(candle_time),
        "safety": _json_safe(safety or {}),
        "result": _json_safe(result),
    }

    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(
        record,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )

    with _LOCK:
        with LOG_FILE.open("a", encoding="utf-8", newline="\n") as file:
            file.write(line + "\n")
            file.flush()
