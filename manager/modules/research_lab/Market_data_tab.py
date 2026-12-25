
"""
Deep Research Lab — Market Data Lab

Inspects existing project CSV files and identifies their purpose.

Supported classifications:
- Historical OHLC market candles
- Recorded backtest trades
- Timestamped economic news events
- Other CSV datasets

This module is read-only.
It does not fetch new data, rerun backtests, generate trade signals,
modify strategies or send trading orders.
"""

from __future__ import annotations

import csv
import logging
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

try:
    from .data_ingestion import PROJECT_ROOT, find_data_files
except ImportError:
    _module_dir = str(Path(__file__).resolve().parent)
    if _module_dir not in sys.path:
        sys.path.insert(0, _module_dir)
    from data_ingestion import PROJECT_ROOT, find_data_files

logger = logging.getLogger(__name__)

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024

TIME_ALIASES = (
    "time",
    "timestamp",
    "datetime",
    "date",
    "time_utc",
    "candle_time",
    "signal_time",
    "entry_time",
    "exit_time",
    "event_time",
    "release_time",
)

EVENT_ALIASES = (
    "event",
    "event_name",
    "name",
    "title",
    "indicator",
)

OHLC_COLUMNS = {"open", "high", "low", "close"}

IGNORED_DIRECTORIES = {
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".vscode",
    ".git",
    ".idea",
    "site-packages",
    "node_modules",
    "tradingbot_backup",
    "backup",
    "backups",
    "_hold_for_review",
    "_archive_cleanup_review",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}


def _validate_path(path: str | Path) -> Path:
    """Validate that the requested CSV belongs to this project."""
    file_path = Path(path).expanduser().resolve()
    project_root = PROJECT_ROOT.resolve()

    if not file_path.is_file():
        raise FileNotFoundError(
            f"CSV file not found: {file_path}"
        )

    if not file_path.is_relative_to(project_root):
        raise ValueError(
            "File must be inside the project folder."
        )

    if any(
        part.lower() in IGNORED_DIRECTORIES
        for part in file_path.parts
    ):
        raise ValueError(
            "Refusing to inspect an excluded directory."
        )

    filename = file_path.name.lower()
    if (
        filename.endswith((".bak", ".backup", ".old", ".orig", "~"))
        or ".backup_" in filename
        or "_backup_" in filename
        or filename.endswith("_backup.csv")
        or filename.startswith(("backup_", "old_"))
    ):
        raise ValueError(
            "Refusing to inspect a backup CSV file."
        )

    if file_path.suffix.lower() != ".csv":
        raise ValueError(
            "Only CSV files are supported."
        )

    if file_path.stat().st_size > MAX_FILE_SIZE_BYTES:
        raise ValueError(
            "CSV exceeds the 50 MB inspection limit."
        )

    return file_path


def _normalise_columns(
    columns: list[str],
) -> dict[str, str]:
    """Map lowercase column names to their original spelling."""
    return {
        str(column).strip().lower(): column
        for column in columns
        if column
    }


def _classify_csv(columns: set[str]) -> str:
    """Classify a CSV based on its column schema."""
    if OHLC_COLUMNS.issubset(columns):
        return "ohlc_market_data"

    if {"strategy", "outcome"}.issubset(columns):
        return "backtest_trade_results"

    has_time = bool(columns.intersection(TIME_ALIASES))
    has_event_name = bool(columns.intersection(EVENT_ALIASES))

    if has_time and has_event_name:
        return "economic_news_events"

    if has_time:
        return "timestamped_data"

    return "other_csv"


def _is_finite_number(value: Any) -> Optional[float]:
    try:
        number = float(value)

        if math.isfinite(number):
            return number

        return None

    except (TypeError, ValueError, OverflowError):
        return None


def _timestamp_looks_valid(value: Any) -> bool:
    """Check common ISO timestamp or Unix timestamp representations."""
    if value is None:
        return False

    text = str(value).strip()

    if not text:
        return False

    # ISO timestamps and common date forms.
    try:
        datetime.fromisoformat(
            text.replace("Z", "+00:00")
        )
        return True
    except (ValueError, TypeError, OverflowError):
        pass

    # Unix timestamps in seconds or milliseconds.
    try:
        number = float(text)

        if math.isfinite(number):
            if 0 < number < 100_000_000_000:
                return True

            if 100_000_000_000 <= number < 100_000_000_000_000:
                return True

    except (TypeError, ValueError, OverflowError):
        pass

    return False


def inspect_csv(path: str | Path) -> dict[str, Any]:
    """
    Inspect a CSV schema and count rows without modifying its contents.

    For OHLC CSVs, also count rows with valid and invalid OHLC values.
    """
    file_path = _validate_path(path)

    with file_path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        reader = csv.DictReader(file)
        original_columns = reader.fieldnames or []

        columns = _normalise_columns(original_columns)
        column_names = set(columns)

        classification = _classify_csv(column_names)

        time_key = next(
            (
                columns[name]
                for name in TIME_ALIASES
                if name in columns
            ),
            None,
        )

        symbol_key = columns.get("symbol")

        row_count = 0
        empty_rows = 0
        timestamp_present_rows = 0
        valid_timestamp_rows = 0
        valid_ohlc_rows = 0
        invalid_ohlc_rows = 0
        missing_ohlc_rows = 0
        ohlc_rows_checked = 0

        for row in reader:
            # Count each CSV record, even if it contains blank cells.
            row_count += 1

            if not any(
                value is not None and str(value).strip()
                for value in row.values()
            ):
                empty_rows += 1
                continue

            if time_key:
                timestamp = row.get(time_key)

                if timestamp is not None and str(timestamp).strip():
                    timestamp_present_rows += 1

                    if _timestamp_looks_valid(timestamp):
                        valid_timestamp_rows += 1

            if not OHLC_COLUMNS.issubset(column_names):
                continue

            ohlc_rows_checked += 1

            values = {
                name: _is_finite_number(
                    row.get(columns[name])
                )
                for name in OHLC_COLUMNS
            }

            if any(value is None for value in values.values()):
                missing_ohlc_rows += 1
                continue

            open_price = values["open"]
            high_price = values["high"]
            low_price = values["low"]
            close_price = values["close"]

            # A conventional OHLC candle's high/low must contain
            # both the open and close values.
            valid_bar = (
                high_price >= low_price
                and high_price >= max(open_price, close_price)
                and low_price <= min(open_price, close_price)
                and min(
                    open_price,
                    high_price,
                    low_price,
                    close_price,
                ) > 0
            )

            if valid_bar:
                valid_ohlc_rows += 1
            else:
                invalid_ohlc_rows += 1

    relative_path = str(
        file_path.relative_to(PROJECT_ROOT.resolve())
    )

    return {
        "file": relative_path,
        "size_bytes": file_path.stat().st_size,
        "columns": original_columns,
        "columns_normalized": sorted(column_names),
        "rows": row_count,
        "empty_rows": empty_rows,
        "classification": classification,
        "has_ohlc": OHLC_COLUMNS.issubset(column_names),
        "has_timestamp_column": time_key is not None,
        "timestamp_column": time_key,
        "timestamp_present_rows": timestamp_present_rows,
        "valid_timestamp_rows": valid_timestamp_rows,
        "has_symbol_column": symbol_key is not None,
        "has_strategy_column": "strategy" in columns,
        "has_outcome_column": "outcome" in columns,
        "ohlc_rows_checked": ohlc_rows_checked,
        "valid_ohlc_rows": valid_ohlc_rows,
        "invalid_ohlc_rows": invalid_ohlc_rows,
        "missing_ohlc_rows": missing_ohlc_rows,
    }


def discover_market_csvs() -> list[Path]:
    """
    Discover eligible CSV files through the central Data Ingestion module.

    Uses the same exclusions as the central scanner.
    """
    found: list[Path] = []

    for path in find_data_files(extensions=(".csv",)):
        try:
            resolved = path.resolve()

            if not resolved.is_relative_to(
                PROJECT_ROOT.resolve()
            ):
                continue

            if resolved.is_file():
                found.append(resolved)

        except OSError as exc:
            logger.warning(
                "Cannot inspect discovered CSV %s: %s",
                path,
                exc,
            )

    return sorted(set(found))


def build_market_data_report() -> dict[str, Any]:
    """Build a read-only catalogue of existing CSV datasets."""
    reports: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for path in discover_market_csvs():
        try:
            reports.append(inspect_csv(path))

        except (OSError, ValueError, csv.Error) as exc:
            errors.append({
                "file": str(path),
                "error": str(exc),
            })

    classification_counts: dict[str, int] = {}

    for item in reports:
        classification = item["classification"]

        classification_counts[classification] = (
            classification_counts.get(classification, 0) + 1
        )

    ohlc_files = [
        item for item in reports
        if item["classification"] == "ohlc_market_data"
    ]

    trade_files = [
        item for item in reports
        if item["classification"] == "backtest_trade_results"
    ]

    event_files = [
        item for item in reports
        if item["classification"] == "economic_news_events"
    ]

    has_valid_ohlc = any(
        item["valid_ohlc_rows"] > 0
        for item in ohlc_files
    )

    return {
        "module": "MARKET_DATA_LAB",
        "status": (
            "inventory_completed"
            if not errors
            else "inventory_completed_with_errors"
        ),
        "research_completed": False,
        "files_checked": len(reports) + len(errors),
        "files_found": len(reports),
        "classification_counts": classification_counts,
        "ohlc_files_found": len(ohlc_files),
        "trade_result_files_found": len(trade_files),
        "economic_news_files_found": len(event_files),
        "valid_ohlc_data_available": has_valid_ohlc,
        "files": reports,
        "errors": errors,
        "message": (
            "Existing CSV inventory completed. File discovery alone "
            "does not establish that data is suitable for research."
        ),
        "trading_enabled": False,
        "orders_sent": 0,
    }


class MarketDataTab:
    """Convenience interface for future Coordinator/UI integration."""

    def run(self, command: str = "") -> dict[str, Any]:
        report = build_market_data_report()
        report["command"] = command
        return report

    def inspect(self, path: str | Path) -> dict[str, Any]:
        return inspect_csv(path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    result = build_market_data_report()

    print("\nDEEP RESEARCH LAB — MARKET DATA REPORT")
    print("=" * 60)
    print("Status:", result["status"])
    print("CSV files found:", result["files_found"])
    print("OHLC files:", result["ohlc_files_found"])
    print("Backtest result files:", result["trade_result_files_found"])
    print("Economic news files:", result["economic_news_files_found"])
    print(
        "Valid OHLC data available:",
        result["valid_ohlc_data_available"],
    )

    for item in result["files"]:
        print(f"\nFile: {item['file']}")
        print(f"Classification: {item['classification']}")
        print(f"Rows: {item['rows']}")
        print(f"Columns: {', '.join(item['columns'])}")
        print(f"Valid OHLC rows: {item['valid_ohlc_rows']}")

    for error in result["errors"]:
        print(
            f"\nCould not inspect {error['file']}: "
            f"{error['error']}"
        )

    print("\nRead-only inspection complete.")
    print("No backtest was run and no orders were sent.")
    print("=" * 60)
