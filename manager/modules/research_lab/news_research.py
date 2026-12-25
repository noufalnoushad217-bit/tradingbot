"""
NEWS RESEARCH - DEEP RESEARCH LAB

- Local timestamped news CSV preferred.
- XOOMAR high-impact US economic calendar fallback.
- MT5 closed M5 candle fallback.
- No look-ahead bias.
- No trading or order execution.
- Descriptive event-impact analysis only.
"""

from __future__ import annotations

import csv
import json
import logging
import math
import os
import re
import time
import urllib.parse
import urllib.request

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]

SEARCH_DIRECTORIES = (
    PROJECT_ROOT / "data",
    PROJECT_ROOT / "research",
    PROJECT_ROOT / "reports",
    PROJECT_ROOT / "manager",
)

TIME_ALIASES = (
    "time",
    "timestamp",
    "datetime",
    "date",
    "release_time",
    "event_time",
    "time_utc",
)

EVENT_ALIASES = (
    "event",
    "event_name",
    "name",
    "title",
    "indicator",
)

OHLC_COLUMNS = {"open", "high", "low", "close"}

IGNORED_PARTS = {
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".git",
    ".vscode",
    ".idea",
    "site-packages",
    "node_modules",
    "backup",
    "backups",
    "tradingbot_backup",
    "_hold_for_review",
    "_archive_cleanup_review",
}

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024


# ============================================================
# TIMESTAMP UTILITIES
# ============================================================

def _parse_timestamp(value: Any) -> Optional[datetime]:

    if value is None:
        return None

    raw = str(value).strip()

    if not raw:
        return None

    try:
        number = float(raw)

        if math.isfinite(number):

            seconds = (
                number / 1000
                if abs(number) >= 1e11
                else number
            )

            if 0 <= seconds <= 253402300799:

                return datetime.fromtimestamp(
                    seconds,
                    tz=timezone.utc,
                )

    except (ValueError, TypeError, OverflowError, OSError):
        pass

    try:

        parsed = datetime.fromisoformat(
            raw.replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            parsed = parsed.replace(
                tzinfo=timezone.utc
            )

        return parsed.astimezone(timezone.utc)

    except (ValueError, TypeError, OverflowError):
        return None


def _column_map(rows):

    if not rows:
        return {}

    return {
        str(key).strip().lower().replace(" ", "_"): key
        for key in rows[0]
        if key is not None
    }


def _find_column(columns, aliases):

    for name in aliases:

        if name in columns:
            return columns[name]

    return None


def _read_csv(path: Path):

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        return list(csv.DictReader(file))


# ============================================================
# CSV DISCOVERY
# ============================================================

def _extract_symbol_from_command(
    command: str,
    default: str = "XAUUSDm",
) -> str:
    text = str(command or "")
    normalized = f" {re.sub(r'[^a-z0-9]+', ' ', text.lower()).strip()} "
    aliases = (
        ("xauusdm", "XAUUSDm"),
        ("btcusdm", "BTCUSDm"),
        ("ethusdm", "ETHUSDm"),
        ("eurusdm", "EURUSDm"),
        ("gbpusdm", "GBPUSDm"),
        ("usdjpym", "USDJPYm"),
        ("xauusd", "XAUUSDm"),
        ("btcusd", "BTCUSDm"),
        ("ethusd", "ETHUSDm"),
        ("eurusd", "EURUSDm"),
        ("gbpusd", "GBPUSDm"),
        ("usdjpy", "USDJPYm"),
        ("bitcoin", "BTCUSDm"),
        ("btc", "BTCUSDm"),
        ("gold", "XAUUSDm"),
        ("xau", "XAUUSDm"),
    )
    for token, mapped in aliases:
        if f" {token} " in normalized:
            return mapped

    generic_match = re.search(r"\b([A-Z]{6}m)\b", text)
    if generic_match:
        return generic_match.group(1)

    return default


def _discover_csv_files():

    found = set()
    root = PROJECT_ROOT.resolve()
    ignored_dirs = {part.lower() for part in IGNORED_PARTS}

    for directory in SEARCH_DIRECTORIES:

        try:

            resolved_dir = directory.resolve()

            if (
                not resolved_dir.is_relative_to(root)
                or not resolved_dir.is_dir()
            ):
                continue

            for dirpath, dirnames, filenames in os.walk(resolved_dir):

                dirnames[:] = [
                    d for d in dirnames
                    if d.lower() not in ignored_dirs
                ]

                for filename in filenames:

                    if not filename.lower().endswith(".csv"):
                        continue

                    path = Path(dirpath) / filename

                    try:

                        if any(
                            part.lower() in ignored_dirs
                            for part in path.parts
                        ):
                            continue

                        name = path.name.lower()

                        if (
                            name.endswith((
                                ".bak",
                                ".backup",
                                ".old",
                                ".orig",
                                "~",
                            ))
                            or ".backup_" in name
                            or "_backup" in name
                            or name.startswith((
                                "backup_",
                                "old_",
                            ))
                        ):
                            continue

                        resolved = path.resolve()

                        if not resolved.is_relative_to(root):
                            continue

                        if (
                            resolved.stat().st_size
                            <= MAX_FILE_SIZE_BYTES
                        ):
                            found.add(resolved)

                    except OSError:
                        continue

        except OSError:
            continue

    return sorted(found)


def _classify_csv_files():

    event_files = []
    candle_files = []

    for path in _discover_csv_files():

        try:

            with path.open(
                "r",
                encoding="utf-8-sig",
                newline="",
            ) as file:

                header = next(
                    csv.reader(file),
                    [],
                )

            columns = {
                str(name).strip().lower().replace(" ", "_")
                for name in header
                if name
            }

            has_time = bool(
                columns.intersection(TIME_ALIASES)
            )

            if (
                has_time
                and OHLC_COLUMNS.issubset(columns)
            ):
                candle_files.append(path)

            if (
                has_time
                and columns.intersection(EVENT_ALIASES)
            ):
                event_files.append(path)

        except (
            OSError,
            csv.Error,
            UnicodeError,
        ):
            continue

    return event_files, candle_files


# ============================================================
# MT5 CLOSED CANDLE DATA
# ============================================================

def _validate_ohlc_bars(raw_bars):
    """Validate OHLC bars for finite positive prices, range consistency, and unique UTC timestamps."""
    parsed = []
    rejected = 0

    for item in raw_bars:
        try:
            stamp = item.get("time")
            if not isinstance(stamp, datetime):
                stamp = _parse_timestamp(stamp)
            elif stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            else:
                stamp = stamp.astimezone(timezone.utc)

            prices = {
                key: float(item[key])
                for key in ("open", "high", "low", "close")
            }
            values = list(prices.values())

            valid = (
                stamp is not None
                and all(
                    math.isfinite(value) and value > 0
                    for value in values
                )
                and prices["high"] >= max(values)
                and prices["low"] <= min(values)
            )
            if not valid:
                rejected += 1
                continue

            parsed.append({
                "time": stamp,
                **prices,
            })
        except (KeyError, TypeError, ValueError, OverflowError):
            rejected += 1

    parsed.sort(key=lambda item: item["time"])

    deduplicated = []
    seen = set()
    for bar in parsed:
        if bar["time"] in seen:
            rejected += 1
            continue
        seen.add(bar["time"])
        deduplicated.append(bar)

    return deduplicated, rejected


def _load_mt5_closed_candles_validated(
    symbol: str,
    count: int = 500,
):

    try:

        import MetaTrader5 as mt5

    except ImportError:

        return [], 0, (
            "MetaTrader5 Python package is not installed."
        )

    initialized_here = False

    try:

        if mt5.terminal_info() is None:
            if not mt5.initialize():
                return [], 0, (
                    f"MT5 initialize failed: {mt5.last_error()}"
                )
            initialized_here = True

        if not mt5.symbol_select(symbol, True):

            return [], 0, (
                f"MT5 symbol unavailable: {symbol}; "
                f"{mt5.last_error()}"
            )

        # start_pos=1 means the currently forming candle
        # is excluded. Only completed candles are read.

        rates = mt5.copy_rates_from_pos(
            symbol,
            mt5.TIMEFRAME_M5,
            1,
            count,
        )

        if rates is None or len(rates) == 0:

            return [], 0, (
                f"No closed M5 rates returned: "
                f"{mt5.last_error()}"
            )

        raw_rows = []
        parse_rejected = 0

        for rate in rates:
            try:
                stamp = datetime.fromtimestamp(
                    int(rate["time"]),
                    tz=timezone.utc,
                )
                raw_rows.append({
                    "time": stamp,
                    "open": float(rate["open"]),
                    "high": float(rate["high"]),
                    "low": float(rate["low"]),
                    "close": float(rate["close"]),
                })
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                parse_rejected += 1

        validated, val_rejected = _validate_ohlc_bars(raw_rows)
        total_rejected = parse_rejected + val_rejected

        if not validated:
            return [], total_rejected, (
                "MT5 closed M5 candles failed OHLC validation."
            )

        return validated, total_rejected, None

    except Exception as exc:

        return [], 0, (
            f"{type(exc).__name__}: {exc}"
        )

    finally:

        if initialized_here:

            try:
                mt5.shutdown()

            except Exception:
                logger.exception(
                    "MT5 shutdown failed."
                )


def _load_mt5_closed_candles(
    symbol: str,
    count: int = 500,
):
    rows, _rejected, error = _load_mt5_closed_candles_validated(
        symbol,
        count=count,
    )
    return rows, error


# ============================================================
# CANDLE VALIDATION
# ============================================================

def _parse_candle_rows(rows, symbol):

    if not rows:
        return [], 0

    columns = _column_map(rows)

    time_key = _find_column(
        columns,
        TIME_ALIASES,
    )

    if (
        not time_key
        or not OHLC_COLUMNS.issubset(columns)
    ):
        return [], len(rows)

    symbol_key = columns.get("symbol")

    parsed = []
    rejected = 0

    for row in rows:

        if (
            symbol_key
            and str(row.get(symbol_key, "")).strip().upper()
            != symbol.upper()
        ):
            continue

        stamp = _parse_timestamp(
            row.get(time_key)
        )

        try:

            prices = {
                key: float(row[columns[key]])
                for key in (
                    "open",
                    "high",
                    "low",
                    "close",
                )
            }

            values = list(prices.values())

            valid = (
                stamp is not None
                and all(
                    math.isfinite(value) and value > 0
                    for value in values
                )
                and prices["high"] >= max(values)
                and prices["low"] <= min(values)
            )

            if not valid:

                rejected += 1
                continue

            parsed.append({
                "time": stamp,
                **prices,
            })

        except (
            KeyError,
            TypeError,
            ValueError,
            OverflowError,
        ):

            rejected += 1

    parsed.sort(
        key=lambda item: item["time"]
    )

    deduplicated = []
    seen = set()

    for bar in parsed:

        if bar["time"] in seen:

            rejected += 1
            continue

        seen.add(bar["time"])
        deduplicated.append(bar)

    return deduplicated, rejected


# ============================================================
# XOOMAR ECONOMIC CALENDAR
# ============================================================

def _fetch_xoomar_high_impact_events(
    start_time: datetime,
    end_time: datetime,
    timeout_seconds: int = 12,
):

    start_date = (
        start_time - timedelta(days=1)
    ).date().isoformat()

    end_date = (
        end_time + timedelta(days=1)
    ).date().isoformat()

    query = urllib.parse.urlencode({
        "from": start_date,
        "to": end_date,
        "importance": "high",
    })

    url = (
        "https://xoomar.com/api/markets/calendar?"
        f"{query}"
    )

    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "DeepResearchLab-NewsResearch/1.0",
        },
        method="GET",
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=timeout_seconds,
        ) as response:

            if response.status != 200:

                return [], (
                    f"Calendar API HTTP {response.status}"
                )

            payload = json.loads(
                response.read().decode("utf-8")
            )

        records = (
            payload.get("data", [])
            if isinstance(payload, dict)
            else []
        )

        events = []

        for item in records:

            if not isinstance(item, dict):
                continue

            name = str(
                item.get("eventName") or ""
            ).strip()

            stamp = item.get("scheduledAt")

            if not name or not stamp:
                continue

            events.append({
                "event_name": name,
                "release_time": stamp,
                "country": "United States",
                "importance": item.get(
                    "importance",
                    "high",
                ),
                "source": "XOOMAR",
                "timestamp_type": "scheduled_release_time",
            })

        return events, None

    except Exception as exc:

        return [], (
            f"{type(exc).__name__}: {exc}"
        )


# ============================================================
# CANDLE SOURCE SELECTION
# ============================================================

def _load_candles(
    symbol,
    candles_path,
    discovered_candles,
):

    candidates = []

    if candles_path:

        candidates.append(
            Path(candles_path).expanduser().resolve()
        )

    else:

        candidates.extend(discovered_candles)

    for path in candidates:

        if not path.is_relative_to(
            PROJECT_ROOT.resolve()
        ):

            return (
                [],
                None,
                "none",
                0,
                "Candle file is outside project directory.",
            )

        try:

            rows = _read_csv(path)

            parsed, rejected = _parse_candle_rows(
                rows,
                symbol,
            )

            if parsed:

                return (
                    parsed,
                    str(path.relative_to(PROJECT_ROOT.resolve())),
                    "CSV",
                    rejected,
                    None,
                )

        except (
            OSError,
            csv.Error,
            UnicodeError,
        ) as exc:

            logger.warning(
                "CSV read failed: %s",
                exc,
            )

    mt5_rows, mt5_rejected, mt5_error = (
        _load_mt5_closed_candles_validated(
            symbol,
            count=500,
        )
    )

    if mt5_rows:

        return (
            mt5_rows,
            f"MT5:{symbol}:M5",
            "MT5",
            mt5_rejected,
            None,
        )

    return (
        [],
        None,
        "none",
        mt5_rejected,
        mt5_error,
    )


# ============================================================
# NEWS RESEARCH ENGINE
# ============================================================

class NewsResearch:

    def analyze_event_impact(
        self,
        command="",
        events_path=None,
        candles_path=None,
        symbol=None,
        window_minutes=30,
        lookback_minutes=60,
        candle_interval_minutes=5,
    ):

        if symbol is None or not str(symbol).strip():
            symbol = _extract_symbol_from_command(
                command,
                default="XAUUSDm",
            )
        else:
            symbol = str(symbol).strip()

        base = {
            "module": "NEWS_RESEARCH",
            "symbol": symbol,
            "trading_enabled": False,
            "orders_sent": 0,
            "backtest_rerun": False,
        }

        # ----------------------------------------------------
        # PARAMETER VALIDATION
        # ----------------------------------------------------

        if (
            window_minutes <= 0
            or lookback_minutes <= 0
            or candle_interval_minutes <= 0
        ):

            return {
                **base,
                "status": "invalid_parameters",
                "research_completed": False,
                "message": "Time parameters must be positive.",
            }

        discovered_events, discovered_candles = (
            _classify_csv_files()
        )

        # ----------------------------------------------------
        # LOAD LOCAL NEWS EVENTS
        # ----------------------------------------------------

        event_path = (
            Path(events_path).expanduser().resolve()
            if events_path
            else (
                discovered_events[0]
                if discovered_events
                else None
            )
        )

        events = []
        event_source = None
        event_timestamp_type = None
        event_source_error = None

        if event_path is not None:

            if not event_path.is_relative_to(
                PROJECT_ROOT.resolve()
            ):

                return {
                    **base,
                    "status": "blocked",
                    "research_completed": False,
                    "message": (
                        "Event CSV is outside project directory."
                    ),
                }

            try:

                events = _read_csv(event_path)

                event_source = str(
                    event_path.relative_to(PROJECT_ROOT.resolve())
                )

                event_timestamp_type = (
                    "source_csv_timestamp"
                )

            except (
                OSError,
                csv.Error,
                UnicodeError,
            ) as exc:

                return {
                    **base,
                    "status": "read_error",
                    "research_completed": False,
                    "message": str(exc),
                }

        # ----------------------------------------------------
        # LOAD CLOSED CANDLES
        # ----------------------------------------------------

        (
            candles,
            candle_source,
            candle_source_type,
            rejected_candles,
            candle_error,
        ) = _load_candles(
            symbol,
            candles_path,
            discovered_candles,
        )

        # ----------------------------------------------------
        # ONLINE NEWS FALLBACK
        # ----------------------------------------------------

        if not events and candles:

            events, event_source_error = (
                _fetch_xoomar_high_impact_events(
                    candles[0]["time"],
                    candles[-1]["time"],
                )
            )

            if events:

                event_source = (
                    "XOOMAR Economic Calendar API"
                )

                event_timestamp_type = (
                    "scheduled_release_time"
                )

        if not events:

            return {
                **base,
                "status": "data_unavailable",
                "research_completed": False,
                "message": (
                    "No timestamped economic news events found."
                ),
                "event_files_found": len(discovered_events),
                "event_source_error": event_source_error,
                "candle_source": candle_source,
                "candle_source_type": candle_source_type,
                "candles_available": len(candles),
                "candles_rejected": rejected_candles,
                "candle_error": candle_error,
            }

        if not candles:

            return {
                **base,
                "status": "data_unavailable",
                "research_completed": False,
                "message": (
                    "News events found, but candle data unavailable."
                ),
                "event_source": event_source,
                "candle_error": candle_error,
            }

        # ----------------------------------------------------
        # VALIDATE NEWS COLUMNS
        # ----------------------------------------------------

        event_columns = _column_map(events)

        event_time_key = _find_column(
            event_columns,
            TIME_ALIASES,
        )

        event_name_key = _find_column(
            event_columns,
            EVENT_ALIASES,
        )

        if not event_time_key or not event_name_key:

            return {
                **base,
                "status": "invalid_event_data",
                "research_completed": False,
                "message": (
                    "Event data requires event name and timestamp."
                ),
            }

        interval = timedelta(
            minutes=candle_interval_minutes
        )

        lookback = timedelta(
            minutes=lookback_minutes
        )

        window = timedelta(
            minutes=window_minutes
        )

        # Minimum data coverage:
        # At least 70% of the expected candles must be present.
        # This avoids rejecting every event merely because
        # the scheduled release time is not on a 5-minute boundary.

        expected_before = max(
            1,
            math.ceil(
                lookback_minutes / candle_interval_minutes
            ),
        )

        expected_after = max(
            1,
            math.ceil(
                window_minutes / candle_interval_minutes
            ),
        )

        minimum_before = max(
            1,
            math.ceil(expected_before * 0.70),
        )

        minimum_after = max(
            1,
            math.ceil(expected_after * 0.70),
        )

        event_results = []
        skipped_events = 0
        skip_reasons = {}

        # ----------------------------------------------------
        # ANALYZE EACH EVENT
        # ----------------------------------------------------

        for event in events:

            event_time = _parse_timestamp(
                event.get(event_time_key)
            )

            event_name = str(
                event.get(event_name_key, "")
            ).strip()

            if event_time is None or not event_name:

                skipped_events += 1

                reason = (
                    "invalid_event_timestamp_or_name"
                )

                skip_reasons[reason] = (
                    skip_reasons.get(reason, 0) + 1
                )

                continue

            # PRE-EVENT:
            # Only candles that were fully closed before
            # the scheduled event time are considered.

            before = [
                bar
                for bar in candles
                if (
                    bar["time"] + interval <= event_time
                    and bar["time"] + interval
                    > event_time - lookback
                )
            ]

            # POST-EVENT:
            # Only candles that start at or after the event
            # and close within the requested event window.

            after = [
                bar
                for bar in candles
                if (
                    bar["time"] >= event_time
                    and bar["time"] + interval
                    <= event_time + window
                )
            ]

            before.sort(
                key=lambda item: item["time"]
            )

            after.sort(
                key=lambda item: item["time"]
            )

            # ------------------------------------------------
            # COVERAGE CHECK
            # ------------------------------------------------

            if (
                len(before) < minimum_before
                or len(after) < minimum_after
            ):

                skipped_events += 1

                reason = (
                    "insufficient_pre_or_post_event_candles"
                )

                skip_reasons[reason] = (
                    skip_reasons.get(reason, 0) + 1
                )

                continue

            reference_close = before[-1]["close"]

            if (
                not math.isfinite(reference_close)
                or reference_close <= 0
            ):

                skipped_events += 1

                reason = "invalid_reference_price"

                skip_reasons[reason] = (
                    skip_reasons.get(reason, 0) + 1
                )

                continue

            # ------------------------------------------------
            # PRICE MOVEMENT CALCULATION
            # ------------------------------------------------

            before_high = max(
                bar["high"]
                for bar in before
            )

            before_low = min(
                bar["low"]
                for bar in before
            )

            after_high = max(
                bar["high"]
                for bar in after
            )

            after_low = min(
                bar["low"]
                for bar in after
            )

            ending_close = after[-1]["close"]

            buy_swept = after_high > before_high

            sell_swept = after_low < before_low

            close_change = (
                ending_close / reference_close - 1
            ) * 100

            max_up = (
                after_high / reference_close - 1
            ) * 100

            max_down = (
                after_low / reference_close - 1
            ) * 100

            event_results.append({

                "event": event_name,

                "event_time_utc": (
                    event_time.isoformat()
                ),

                "symbol": symbol,

                "window_minutes": window_minutes,

                "lookback_minutes": lookback_minutes,

                "pre_candles_used": len(before),

                "post_candles_used": len(after),

                "reference_close": reference_close,

                "ending_close": ending_close,

                "close_change_pct": round(
                    close_change,
                    5,
                ),

                "max_up_move_pct": round(
                    max_up,
                    5,
                ),

                "max_down_move_pct": round(
                    max_down,
                    5,
                ),

                "buy_side_liquidity_swept": buy_swept,

                "sell_side_liquidity_swept": sell_swept,

                "both_sides_swept": (
                    buy_swept and sell_swept
                ),

                "first_post_candle_time": (
                    after[0]["time"].isoformat()
                ),

                "last_post_candle_time": (
                    after[-1]["time"].isoformat()
                ),

                "coverage_note": (
                    "Uses available fully closed candles. "
                    "The event time does not need to align "
                    "exactly with an M5 candle boundary."
                ),
            })

        # ----------------------------------------------------
        # SUMMARY COUNTS
        # ----------------------------------------------------

        both = sum(
            item["both_sides_swept"]
            for item in event_results
        )

        buy_only = sum(
            item["buy_side_liquidity_swept"]
            and not item["sell_side_liquidity_swept"]
            for item in event_results
        )

        sell_only = sum(
            item["sell_side_liquidity_swept"]
            and not item["buy_side_liquidity_swept"]
            for item in event_results
        )

        # ----------------------------------------------------
        # FINAL REPORT
        # ----------------------------------------------------

        return {

            **base,

            "status": (
                "completed"
                if event_results
                else "insufficient_data"
            ),

            "research_completed": bool(event_results),

            "command": command,

            "window_minutes": window_minutes,

            "lookback_minutes": lookback_minutes,

            "candle_interval_minutes": (
                candle_interval_minutes
            ),

            "events_file": (
                str(event_path.relative_to(PROJECT_ROOT.resolve()))
                if event_path is not None
                else None
            ),

            "event_source": event_source,

            "event_timestamp_type": (
                event_timestamp_type
            ),

            "event_source_error": event_source_error,

            "candle_source": candle_source,

            "candle_source_type": candle_source_type,

            "candles_available": len(candles),

            "candles_rejected": rejected_candles,

            "events_found": len(events),

            "events_analyzed": len(event_results),

            "events_skipped": skipped_events,

            "skip_reasons": skip_reasons,

            "both_sides_swept_count": both,

            "buy_side_only_count": buy_only,

            "sell_side_only_count": sell_only,

            "event_results": event_results,

            "event_source_note": (
                "XOOMAR provides high-impact US economic "
                "calendar schedules. scheduled_release_time "
                "is not independently verified actual "
                "publication time."
                if event_source == "XOOMAR Economic Calendar API"
                else (
                    "Event timestamps were read from the "
                    "local source CSV."
                )
            ),

            "interpretation_warning": (
                "Descriptive historical analysis only. "
                "It does not prove news caused the movement "
                "or establish a valid trading signal. "
                "Only completed candles are used. "
                "Events with insufficient candle coverage "
                "are skipped."
            ),

            "trading_enabled": False,

            "orders_sent": 0,

            "backtest_rerun": False,
        }

    # --------------------------------------------------------
    # RESEARCH COORDINATOR ENTRY POINT
    # --------------------------------------------------------

    def run(self, command=""):

        return self.analyze_event_impact(
            command=command
        )


# ============================================================
# AUTONOMOUS SELF-PREDICTING NEWS & MARKET BIAS ENGINE
# Probabilistic Advisory Model — NEVER auto-mutates live rules
# ============================================================

NEWS_FEED_PATH = Path(__file__).resolve().parents[2] / "news_calendar_feed.json"
NEWS_PREDICTIONS_PATH = Path(__file__).resolve().parent / "reports" / "news_bias_predictions.json"
_NEWS_BIAS_CACHE = {"ts": 0.0, "data": None}


def _parse_optional_float(val):
    if val is None or val == "":
        return None
    try:
        cleaned = str(val).replace("%", "").replace("K", "").replace("k", "").replace(",", "").strip()
        if not cleaned or cleaned.lower() in {"none", "null", "n/a", "pending", "check live calendar"}:
            return None
        num = float(cleaned)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def load_news_calendar_feed():
    """Load manager/news_calendar_feed.json cleanly."""
    if not NEWS_FEED_PATH.is_file():
        return {"timezone_display": "Oman GST (UTC+4)", "events": []}
    try:
        data = json.loads(NEWS_FEED_PATH.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {"timezone_display": "Oman GST (UTC+4)", "events": []}
    except (OSError, ValueError):
        return {"timezone_display": "Oman GST (UTC+4)", "events": []}


def upsert_news_calendar_event(
    *,
    event_id="",
    event_type="PPI",
    title="",
    date_utc="",
    time_gst="17:30 GST (Oman UTC+4)",
    previous=None,
    forecast=None,
    actual=None,
    impact="HIGH",
):
    """Update or add a macro event in manager/news_calendar_feed.json and clear prediction cache."""
    feed = load_news_calendar_feed()
    events = list(feed.get("events") or [])
    ev_type = str(event_type or "PPI").strip().upper()
    ev_id = str(event_id or "").strip() or f"US_{ev_type}_{datetime.now(timezone.utc).strftime('%Y%m%d')}"
    prev_f = _parse_optional_float(previous)
    fore_f = _parse_optional_float(forecast)
    act_f = _parse_optional_float(actual)
    d_utc = str(date_utc or "").strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    t_gst = str(time_gst or "17:30 GST (Oman UTC+4)").strip()

    # Derive approximate UTC time from GST (UTC+4) if formatted HH:MM
    t_utc = "13:30"
    m_hm = re.search(r"(\d{1,2}):(\d{2})", t_gst)
    if m_hm:
        hr_gst = int(m_hm.group(1))
        mn = int(m_hm.group(2))
        t_utc = f"{(hr_gst - 4) % 24:02d}:{mn:02d}"

    updated = False
    for ev in events:
        if isinstance(ev, dict) and str(ev.get("id")) == ev_id:
            if title:
                ev["title"] = str(title).strip()
            ev["event_type"] = ev_type
            ev["date_utc"] = d_utc
            ev["time_gst"] = t_gst
            ev["time_utc"] = t_utc
            ev["impact"] = str(impact or "HIGH").upper()
            ev["previous"] = prev_f
            ev["forecast"] = fore_f
            ev["actual"] = act_f
            updated = True
            break

    if not updated:
        events.insert(
            0,
            {
                "id": ev_id,
                "event_type": ev_type,
                "title": str(title or f"US {ev_type} Release").strip(),
                "currency": "USD",
                "impact": str(impact or "HIGH").upper(),
                "date_utc": d_utc,
                "time_utc": t_utc,
                "time_gst": t_gst,
                "previous": prev_f,
                "forecast": fore_f,
                "actual": act_f,
                "unit": "K" if ev_type == "NFP" else "%",
                "higher_is_usd_bullish": True,
                "affected_symbols": ["XAUUSDm", "BTCUSDm"],
            },
        )

    feed["events"] = events
    feed["updated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tmp = NEWS_FEED_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(feed, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(NEWS_FEED_PATH)
    _NEWS_BIAS_CACHE["ts"] = 0.0
    return compute_self_predicting_news_bias(force_refresh=True)


def _mt5_release_hour_stats(symbols=("XAUUSDm", "BTCUSDm"), shutdown_on_exit=False):
    """Compute real recent MT5 H1 baseline vs US macro release-hour (13-15 UTC) range & drift."""
    out = {}
    try:
        import MetaTrader5 as mt5
        if mt5.terminal_info() is None and not mt5.initialize():
            return out
        try:
            for sym in symbols:
                mt5.symbol_select(sym, True)
                rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_H1, 1, 140)
                if rates is None or len(rates) < 10:
                    continue
                all_ranges = []
                rel_ranges = []
                rel_drifts = []
                last_close = float(rates[-1]["close"])
                for r in rates:
                    hi, lo = float(r["high"]), float(r["low"])
                    op, cl = float(r["open"]), float(r["close"])
                    rng = max(0.0, hi - lo)
                    all_ranges.append(rng)
                    hr = datetime.fromtimestamp(int(r["time"]), tz=timezone.utc).hour
                    if hr in (13, 14):
                        rel_ranges.append(rng)
                        if op > 0:
                            rel_drifts.append((cl - op) / op)
                avg_all = sum(all_ranges) / len(all_ranges) if all_ranges else 0.0
                avg_rel = sum(rel_ranges) / len(rel_ranges) if rel_ranges else avg_all
                peak_rel = max(rel_ranges) if rel_ranges else avg_rel * 1.4
                est_usd = round((avg_rel * 0.65 + peak_rel * 0.35), 2)
                vol_pct = round((est_usd / last_close) * 100.0, 3) if last_close > 0 else 0.0
                avg_drift = (sum(rel_drifts) / len(rel_drifts)) if rel_drifts else 0.0
                out[sym] = {
                    "price": round(last_close, 2),
                    "baseline_h1_range": round(avg_all, 2),
                    "release_hour_avg_range": round(avg_rel, 2),
                    "estimated_range_usd": est_usd,
                    "expected_volatility_pct": vol_pct,
                    "release_hour_drift_pct": round(avg_drift * 100.0, 3),
                    "samples": len(rel_ranges),
                }
        finally:
            if shutdown_on_exit:
                mt5.shutdown()
    except Exception:
        pass
    return out


def _mt5_usd_gold_inverse_correlation(shutdown_on_exit=False):
    """Compute live DXYm (or inverted EURUSDm) vs XAUUSDm H1 Pearson correlation & USD momentum."""
    out = {
        "usd_symbol": "DXYm",
        "usd_price": None,
        "usd_h1_change_pct": 0.0,
        "usd_trend": "USD_FLAT",
        "pearson_r_usd_xau": -0.65,
        "correlation_measured": False,
        "samples": 0,
    }
    try:
        import MetaTrader5 as mt5
        if mt5.terminal_info() is None and not mt5.initialize():
            return out
        try:
            mt5.symbol_select("XAUUSDm", True)
            xau_rates = mt5.copy_rates_from_pos("XAUUSDm", mt5.TIMEFRAME_H1, 1, 100)
            usd_sym = None
            usd_rates = None
            invert_proxy = False
            for cand, inv in (("DXYm", False), ("EURUSDm", True)):
                mt5.symbol_select(cand, True)
                r = mt5.copy_rates_from_pos(cand, mt5.TIMEFRAME_H1, 1, 100)
                if r is not None and len(r) >= 20:
                    usd_sym = cand
                    usd_rates = r
                    invert_proxy = inv
                    break
            if usd_rates is None or xau_rates is None or len(xau_rates) < 20:
                return out

            xau_by_t = {int(r["time"]): float(r["close"]) for r in xau_rates}
            usd_by_t = {int(r["time"]): float(r["close"]) for r in usd_rates}
            common_t = sorted(set(xau_by_t.keys()) & set(usd_by_t.keys()))
            if len(common_t) >= 15:
                u_rets, g_rets = [], []
                for i in range(1, len(common_t)):
                    t0, t1 = common_t[i - 1], common_t[i]
                    u0, u1 = usd_by_t[t0], usd_by_t[t1]
                    g0, g1 = xau_by_t[t0], xau_by_t[t1]
                    if u0 > 0 and g0 > 0:
                        ur = (u1 - u0) / u0
                        if invert_proxy:
                            ur = -ur
                        gr = (g1 - g0) / g0
                        u_rets.append(ur)
                        g_rets.append(gr)
                n = len(u_rets)
                if n >= 12:
                    mu_u = sum(u_rets) / n
                    mu_g = sum(g_rets) / n
                    cov = sum((u_rets[i] - mu_u) * (g_rets[i] - mu_g) for i in range(n))
                    var_u = sum((u_rets[i] - mu_u) ** 2 for i in range(n))
                    var_g = sum((g_rets[i] - mu_g) ** 2 for i in range(n))
                    if var_u > 0 and var_g > 0:
                        r_val = max(-0.99, min(0.99, cov / math.sqrt(var_u * var_g)))
                        out["pearson_r_usd_xau"] = round(r_val, 3)
                        out["correlation_measured"] = True
                        out["samples"] = n

            last_u = float(usd_rates[-1]["close"])
            prev_u = float(usd_rates[-6]["close"]) if len(usd_rates) >= 6 else float(usd_rates[0]["close"])
            chg = ((last_u - prev_u) / prev_u * 100.0) if prev_u > 0 else 0.0
            if invert_proxy:
                chg = -chg
            out["usd_symbol"] = usd_sym if not invert_proxy else "USD_PROXY(inv EURUSDm)"
            out["usd_price"] = round(last_u, 4 if invert_proxy else 3)
            out["usd_h1_change_pct"] = round(chg, 3)
            out["usd_trend"] = "USD_FIRMING" if chg > 0.08 else ("USD_SOFTENING" if chg < -0.08 else "USD_FLAT")
        finally:
            if shutdown_on_exit:
                mt5.shutdown()
    except Exception:
        pass
    return out


def compute_self_predicting_news_bias(symbols=("XAUUSDm", "BTCUSDm"), cache_ttl_seconds=30.0, force_refresh=False):
    """Independently compute probabilistic Buy/Sell %, Expected Volatility %, and Engine Win Rates."""
    now_ts = time.time() if "time" in globals() else 0.0
    if (not force_refresh) and _NEWS_BIAS_CACHE["data"] is not None and (now_ts - _NEWS_BIAS_CACHE["ts"]) < cache_ttl_seconds:
        return _NEWS_BIAS_CACHE["data"]

    feed = load_news_calendar_feed()
    events = [e for e in (feed.get("events") or []) if isinstance(e, dict)]
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # Prioritize today's event (e.g., PPI) or first event with forecast/previous entered
    active_events = [e for e in events if str(e.get("date_utc")) == today_utc] or events[:2]
    primary_ev = active_events[0] if active_events else {
        "id": "US_PPI_MM", "event_type": "PPI", "title": "US PPI m/m", "time_gst": "17:30 GST (Oman UTC+4)",
        "impact": "HIGH", "previous": None, "forecast": None, "actual": None, "higher_is_usd_bullish": True,
    }

    # Load H4/H1 S/R & Liquidity Heatmap context
    brief_path = Path(__file__).resolve().parent / "reports" / "briefing_knowledge_latest.json"
    brief_doc = {}
    if brief_path.is_file():
        try:
            brief_doc = json.loads(brief_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            brief_doc = {}
    brief_map = {s.get("symbol"): s for s in (brief_doc.get("symbols") or []) if isinstance(s, dict)}

    # Load Engine Win Rates from Self-Learning Proposals
    prop_path = Path(__file__).resolve().parents[2] / "research_lab_proposals.json"
    prop_doc = {}
    if prop_path.is_file():
        try:
            prop_doc = json.loads(prop_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            prop_doc = {}
    eng_perf = prop_doc.get("engine_performance") or []
    bt_ref = prop_doc.get("backtest_reference") or {}

    mt5_stats = _mt5_release_hour_stats(symbols=symbols)
    usd_corr = _mt5_usd_gold_inverse_correlation()

    # 1) US Dollar Strength Bias (Macro Previous vs Forecast/Actual + live DXYm H1 trend)
    prev_v = _parse_optional_float(primary_ev.get("previous"))
    fore_v = _parse_optional_float(primary_ev.get("forecast"))
    act_v = _parse_optional_float(primary_ev.get("actual"))
    higher_usd_bull = bool(primary_ev.get("higher_is_usd_bullish", True))

    usd_macro_shift = 0.0
    macro_note = "Awaiting Previous & Forecast figures (macro USD tilt neutral at 0%)."
    if act_v is not None and fore_v is not None:
        diff = act_v - fore_v
        scale = max(abs(fore_v), 0.2)
        raw_t = max(-1.0, min(1.0, diff / scale))
        usd_macro_shift = (raw_t if higher_usd_bull else -raw_t) * 18.0
        macro_note = (
            f"Actual ({act_v}) vs Forecast ({fore_v}): "
            f"{'Hotter USD pressure -> inverse Gold Selling tilt' if (diff > 0 and higher_usd_bull) else ('Cooler USD pressure -> inverse Gold Buying tilt' if diff < 0 else 'In-line release')}."
        )
    elif fore_v is not None and prev_v is not None:
        diff = fore_v - prev_v
        scale = max(abs(prev_v), 0.2)
        raw_t = max(-1.0, min(1.0, diff / scale))
        usd_macro_shift = (raw_t if higher_usd_bull else -raw_t) * 13.0
        macro_note = (
            f"Forecast ({fore_v}) vs Previous ({prev_v}): "
            f"{'Firm USD consensus -> inverse Gold Selling tilt' if (diff > 0 and higher_usd_bull) else ('Soft USD consensus -> inverse Gold Buying tilt' if diff < 0 else 'Flat consensus vs Previous')}."
        )

    usd_tech_shift = max(-6.0, min(6.0, float(usd_corr.get("usd_h1_change_pct") or 0.0) * 18.0))
    usd_bull_prob = round(max(24.0, min(76.0, 50.0 + usd_macro_shift + usd_tech_shift)), 1)
    usd_bear_prob = round(100.0 - usd_bull_prob, 1)
    usd_bias_label = "USD_BULLISH" if usd_bull_prob >= 54.0 else ("USD_BEARISH" if usd_bear_prob >= 54.0 else "USD_NEUTRAL")

    pearson_r = float(usd_corr.get("pearson_r_usd_xau", -0.65))
    # Inverse correlation transfer weight (bounded so safe-haven / volatility exceptions remain probabilistic)
    inv_weight = round(max(0.45, min(0.85, abs(pearson_r) if pearson_r < 0 else 0.55)), 2)
    usd_pressure = usd_bull_prob - 50.0

    usd_bias_info = {
        "usd_symbol": usd_corr.get("usd_symbol", "DXYm"),
        "usd_price": usd_corr.get("usd_price"),
        "usd_h1_change_pct": usd_corr.get("usd_h1_change_pct", 0.0),
        "usd_trend": usd_corr.get("usd_trend", "USD_FLAT"),
        "usd_bull_prob_pct": usd_bull_prob,
        "usd_bear_prob_pct": usd_bear_prob,
        "usd_bias_label": usd_bias_label,
        "pearson_r_usd_xau": pearson_r,
        "correlation_measured": bool(usd_corr.get("correlation_measured")),
        "correlation_samples": int(usd_corr.get("samples") or 0),
        "inverse_weight_applied": inv_weight,
        "inverse_rule": (
            f"Live {usd_corr.get('usd_symbol', 'DXYm')} vs XAUUSDm correlation r={pearson_r:+.3f} "
            f"(weight {inv_weight:.2f}): USD up -> Gold Sell % rises; USD down -> Gold Buy % rises (probabilistic, not guaranteed)."
        ),
    }

    # 2) Historical Engine Win Rate estimates (blending live Demo + backtest prior, never claiming 100%)
    engine_wr_estimates = []
    for e in eng_perf:
        eng = str(e.get("engine") or "ENGINE")
        magic = e.get("magic")
        closed = int(e.get("closed") or 0)
        live_wr = e.get("win_rate_pct")
        bt_match = bt_ref.get(eng) or bt_ref.get("AMD") or {}
        prior_wr = float(bt_match.get("wr_pct") or 52.0)
        if isinstance(live_wr, (int, float)) and closed > 0:
            weight_live = min(0.70, closed / (closed + 10.0))
            est_wr = round(live_wr * weight_live + prior_wr * (1.0 - weight_live), 1)
        else:
            est_wr = round(prior_wr, 1)
        # High-impact news slightly compresses breakout/chop win rate by ~3% unless trend-aligned
        est_wr = round(max(30.0, min(72.0, est_wr - 2.5)), 1)
        engine_wr_estimates.append(
            {
                "engine": eng,
                "magic": magic,
                "estimated_win_rate_pct": est_wr,
                "live_sample_trades": closed,
                "net_7d_pnl": e.get("net_pnl", 0.0),
            }
        )
    if not engine_wr_estimates:
        engine_wr_estimates = [
            {"engine": "SR_SHIFT", "magic": 270002, "estimated_win_rate_pct": 54.0, "live_sample_trades": 0, "net_7d_pnl": 0.0},
            {"engine": "EMA_PULL12", "magic": 270003, "estimated_win_rate_pct": 52.0, "live_sample_trades": 0, "net_7d_pnl": 0.0},
            {"engine": "TG_SIGNAL", "magic": 270004, "estimated_win_rate_pct": 50.0, "live_sample_trades": 0, "net_7d_pnl": 0.0},
            {"engine": "AMD_SMC", "magic": 270001, "estimated_win_rate_pct": 44.0, "live_sample_trades": 0, "net_7d_pnl": 0.0},
        ]
    best_eng = max(engine_wr_estimates, key=lambda x: x["estimated_win_rate_pct"])

    # 3) Per-Symbol Probabilistic Prediction (XAUUSDm & BTCUSDm)
    symbol_predictions = []
    for sym in symbols:
        ms = mt5_stats.get(sym) or {}
        bm = brief_map.get(sym) or {}
        px = ms.get("price") or bm.get("price")
        res_z = bm.get("resistance_zones") or []
        sup_z = bm.get("support_zones") or []
        liq_z = bm.get("liquidity_heatmap") or []

        # Structure tilt: more upside room to nearest resistance vs support -> slight bullish tilt
        struct_tilt = 0.0
        if res_z and sup_z:
            d_res = abs(float(res_z[0].get("distance_pct") or 0.5))
            d_sup = abs(float(sup_z[0].get("distance_pct") or 0.5))
            if (d_res + d_sup) > 0:
                struct_tilt = max(-6.0, min(6.0, ((d_res - d_sup) / (d_res + d_sup)) * 8.0))

        # Liquidity magnet tilt: compare total heat score of nearby BSL vs SSL
        bsl_heat = sum(float(p.get("heat_score") or 0.0) for p in liq_z if p.get("side") == "BUY_SIDE")
        ssl_heat = sum(float(p.get("heat_score") or 0.0) for p in liq_z if p.get("side") == "SELL_SIDE")
        liq_tilt = 0.0
        if (bsl_heat + ssl_heat) > 0:
            liq_tilt = max(-5.0, min(5.0, ((bsl_heat - ssl_heat) / (bsl_heat + ssl_heat)) * 6.0))

        # Historical MT5 release-hour drift tilt
        drift_tilt = max(-4.0, min(4.0, float(ms.get("release_hour_drift_pct") or 0.0) * 12.0))

        # Apply USD vs Gold inverse correlation transfer (stronger on XAUUSDm, softer on BTCUSDm)
        sym_inv_factor = inv_weight if "XAU" in sym.upper() else round(inv_weight * 0.55, 2)
        usd_inverse_tilt = round(-usd_pressure * sym_inv_factor, 2)

        buy_prob = round(max(24.0, min(76.0, 50.0 + usd_inverse_tilt + struct_tilt + liq_tilt + drift_tilt)), 1)
        sell_prob = round(100.0 - buy_prob, 1)
        bias = "BULLISH_LEAN" if buy_prob >= 54.0 else ("BEARISH_LEAN" if sell_prob >= 54.0 else "NEUTRAL_TWO_WAY")

        est_vol = float(ms.get("expected_volatility_pct") or (0.85 if "XAU" in sym else 1.45))
        est_rng = float(ms.get("estimated_range_usd") or (round(px * est_vol / 100.0, 2) if px else 0.0))
        est_pips = round(est_rng * 10.0, 1) if "XAU" in sym else round(est_rng, 1)

        symbol_predictions.append(
            {
                "symbol": sym,
                "live_price": px,
                "buy_prob_pct": buy_prob,
                "sell_prob_pct": sell_prob,
                "bias_label": bias,
                "expected_volatility_pct": round(est_vol, 2),
                "estimated_range_usd": round(est_rng, 2),
                "estimated_pips": est_pips,
                "components": {
                    "usd_inverse_tilt_pct": round(usd_inverse_tilt, 1),
                    "structure_tilt_pct": round(struct_tilt, 1),
                    "liquidity_tilt_pct": round(liq_tilt, 1),
                    "historical_drift_tilt_pct": round(drift_tilt, 1),
                },
                "best_fit_engine": f"{best_eng['engine']} ({best_eng['magic']}) ~{best_eng['estimated_win_rate_pct']}% est. WR",
            }
        )

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_tag": "PROBABILISTIC_MODEL_ESTIMATE_ADVISORY_ONLY",
        "disclaimer": "Probabilistic model estimate from live USD/DXY inverse correlation, MT5 history, H4/H1 S/R, Liquidity Heatmap, and Demo engine stats. Does NOT auto-mutate live execution rules.",
        "primary_event": primary_ev,
        "all_events": events,
        "usd_bias": usd_bias_info,
        "macro_note": macro_note,
        "symbol_predictions": symbol_predictions,
        "estimated_engine_win_rates": engine_wr_estimates,
        "feed_path": str(NEWS_FEED_PATH),
    }

    try:
        NEWS_PREDICTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = NEWS_PREDICTIONS_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        tmp.replace(NEWS_PREDICTIONS_PATH)
    except OSError:
        pass

    _NEWS_BIAS_CACHE["ts"] = now_ts
    _NEWS_BIAS_CACHE["data"] = report
    return report


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO
    )

    result = NewsResearch().analyze_event_impact(
        command="analyze news impact for XAUUSDm"
    )

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False,
        default=str,
    ))