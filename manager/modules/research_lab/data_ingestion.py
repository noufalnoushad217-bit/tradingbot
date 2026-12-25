"""
Deep Research Lab — Data Ingestion

Reads existing research data files without modifying them.
Scans known project folders and excludes configuration, cache,
virtual-environment, backup and dependency folders.
"""

import csv
import json
import logging
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


# =============================================================================
# PROJECT ROOT DISCOVERY
# =============================================================================

def _discover_project_root(module_path: Path) -> Path:
    """Find the tradingbot root without assuming a fixed nesting depth."""
    resolved = module_path.resolve()

    # Walk upward and accept only a directory that looks like the project root.
    for candidate in (resolved.parent, *resolved.parents):
        if (candidate / "manager").is_dir():
            return candidate

    # Fallback for standalone tests: find the named project folder if present.
    parts = resolved.parts
    for index in range(len(parts) - 1, -1, -1):
        if parts[index].lower() == "tradingbot":
            candidate = Path(*parts[: index + 1])
            if candidate.exists():
                return candidate

    # Do not accidentally treat a drive or filesystem root as project root.
    return resolved.parent


PROJECT_ROOT = _discover_project_root(Path(__file__))


# =============================================================================
# DATA DISCOVERY CONFIGURATION
# =============================================================================

DATA_DIRECTORIES = (
    PROJECT_ROOT / "data",
    PROJECT_ROOT / "research",
    PROJECT_ROOT / "reports",
    PROJECT_ROOT / "manager",
)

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

IGNORED_FILENAMES = {
    "settings.json",
    "launch.json",
    "tasks.json",
    "extensions.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "data_ingestion_backup.py",
}

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024


def _is_ignored_path(path: Path) -> bool:
    """Return True if a path contains an excluded directory or filename."""
    ignored = {
        name.lower()
        for name in IGNORED_DIRECTORIES
    }

    if any(part.lower() in ignored for part in path.parts):
        return True

    filename = path.name.lower()
    if filename in IGNORED_FILENAMES:
        return True

    # Exclude obvious backup copies, not normal research files.
    return (
        filename.endswith((".bak", ".backup", ".old", ".orig", "~"))
        or filename.endswith(("_backup.csv", "_backup.json", "_backup.py"))
        or ".backup_" in filename
        or "_backup_" in filename
        or filename.startswith(("backup_", "old_"))
    )


# =============================================================================
# FIND EXISTING DATA FILES
# =============================================================================

def find_data_files(
    extensions: tuple[str, ...] = (".csv", ".json"),
) -> list[Path]:
    """
    Find existing CSV/JSON files without scanning excluded directories.

    Source files are only discovered here; they are not modified.
    """
    found: set[Path] = set()

    allowed_extensions = {
        ext.lower() if ext.startswith(".") else f".{ext.lower()}"
        for ext in extensions
    }

    project_root = PROJECT_ROOT.resolve()
    ignored_dirs = {name.lower() for name in IGNORED_DIRECTORIES}

    for configured_directory in DATA_DIRECTORIES:
        directory = configured_directory
        try:
            directory = directory.resolve()

            # Ignore configured directories outside this project.
            if not directory.is_relative_to(project_root):
                logger.warning(
                    "Skipping directory outside project: %s",
                    directory,
                )
                continue

            if not directory.is_dir():
                continue

            for dirpath, dirnames, filenames in os.walk(directory):
                dirnames[:] = [
                    name
                    for name in dirnames
                    if name.lower() not in ignored_dirs
                ]

                for filename in filenames:
                    path = Path(dirpath) / filename

                    if _is_ignored_path(path):
                        continue

                    if path.suffix.lower() not in allowed_extensions:
                        continue

                    try:
                        resolved_path = path.resolve()

                        # Ensure discovered files remain inside the project.
                        if not resolved_path.is_relative_to(project_root):
                            continue

                        # Skip files that are too large for initial research.
                        if resolved_path.stat().st_size > MAX_FILE_SIZE_BYTES:
                            logger.info(
                                "Skipping oversized file: %s",
                                resolved_path,
                            )
                            continue

                        found.add(resolved_path)

                    except OSError as exc:
                        logger.warning(
                            "Could not inspect file %s: %s",
                            path,
                            exc,
                        )

        except OSError as exc:
            logger.warning(
                "Could not scan directory %s: %s",
                directory,
                exc,
            )

    return sorted(found)


# =============================================================================
# READ EXISTING DATA FILES
# =============================================================================

def read_data_file(path: str | Path) -> Any:
    """
    Read a CSV or JSON file without writing to or altering the source.

    Files outside the project and files in excluded paths are rejected.
    """
    file_path = Path(path).expanduser().resolve()
    project_root = PROJECT_ROOT.resolve()

    if not file_path.is_file():
        raise FileNotFoundError(
            f"Data file not found: {file_path}"
        )

    if not file_path.is_relative_to(project_root):
        raise ValueError(
            "Refusing to read a file outside the project folder."
        )

    if _is_ignored_path(file_path):
        raise ValueError(
            "Refusing to read a file from an excluded directory "
            "or configuration file."
        )

    try:
        if file_path.stat().st_size > MAX_FILE_SIZE_BYTES:
            raise ValueError(
                "Refusing to read a file larger than 50 MB."
            )

    except OSError as exc:
        raise OSError(
            f"Could not inspect data file: {exc}"
        ) from exc

    suffix = file_path.suffix.lower()

    if suffix == ".json":
        with file_path.open(
            "r",
            encoding="utf-8-sig",
        ) as file:
            return json.load(file)

    if suffix == ".csv":
        with file_path.open(
            "r",
            encoding="utf-8-sig",
            newline="",
        ) as file:
            return list(csv.DictReader(file))

    raise ValueError(
        f"Unsupported file type: {suffix}"
    )


# =============================================================================
# DATA INVENTORY
# =============================================================================

def inventory_existing_data() -> list[dict[str, Any]]:
    """
    Return discovered file metadata.

    This inventory does not claim that files contain valid market data.
    """
    inventory: list[dict[str, Any]] = []

    for path in find_data_files():
        try:
            inventory.append({
                "path": str(path.relative_to(PROJECT_ROOT)),
                "extension": path.suffix.lower(),
                "size_bytes": path.stat().st_size,
            })

        except (OSError, ValueError) as exc:
            logger.warning(
                "Could not catalogue file %s: %s",
                path,
                exc,
            )

    return inventory


# =============================================================================
# DATA VALIDATION — READ ONLY
# =============================================================================

OHLC_COLUMN_ALIASES = {
    "time": ("time", "timestamp", "datetime", "date"),
    "open": ("open", "o"),
    "high": ("high", "h"),
    "low": ("low", "l"),
    "close": ("close", "c"),
}


def _normalise_column_name(name: Any) -> str:
    """Normalize column names for flexible CSV header matching."""
    return str(name).strip().lower().replace(" ", "_")


def _find_column(
    available_columns: list[str],
    aliases: tuple[str, ...],
) -> str | None:
    """Find the actual column name matching one of the aliases."""
    lookup = {
        _normalise_column_name(column): column
        for column in available_columns
    }

    for alias in aliases:
        if alias in lookup:
            return lookup[alias]

    return None


# =============================================================================
# TIMESTAMP VALIDATION
# =============================================================================

def validate_timestamps(values: list[Any]) -> dict[str, Any]:
    """Validate timestamps and identify invalid or duplicate values."""
    valid = 0
    invalid = 0
    duplicates = 0
    seen: set[str] = set()

    for value in values:
        if value is None or not str(value).strip():
            invalid += 1
            continue

        raw = str(value).strip()
        parsed = None

        # Support Unix timestamps in seconds or milliseconds.
        try:
            number = float(raw)

            if math.isfinite(number):
                seconds = (
                    number / 1000
                    if abs(number) >= 1e11
                    else number
                )

                if 0 <= seconds <= 253402300799:
                    parsed = datetime.fromtimestamp(
                        seconds,
                        tz=timezone.utc,
                    )

        except (ValueError, OverflowError, OSError):
            pass

        # If it was not a Unix timestamp, try ISO-8601.
        if parsed is None:
            try:
                parsed = datetime.fromisoformat(
                    raw.replace("Z", "+00:00")
                )

            except (ValueError, OverflowError):
                invalid += 1
                continue

        # Normalize timestamps consistently to UTC for duplicate checking.
        # Naive timestamps are treated as UTC; source values are not changed.
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        else:
            parsed = parsed.astimezone(timezone.utc)

        key = parsed.isoformat()

        if key in seen:
            duplicates += 1
        else:
            seen.add(key)

        valid += 1

    return {
        "total": len(values),
        "valid": valid,
        "invalid": invalid,
        "duplicates": duplicates,
        "passed": (
            len(values) > 0
            and invalid == 0
            and duplicates == 0
        ),
    }


# =============================================================================
# OHLC MARKET DATA VALIDATION
# =============================================================================

def validate_ohlc_data(
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Validate OHLC market data without modifying the supplied rows.

    Checks:
    - Required timestamp and OHLC columns.
    - Finite, positive prices.
    - Valid candle high/low relationships.
    - Valid and non-duplicate timestamps.
    """
    if not rows:
        return {
            "status": "data_unavailable",
            "valid": False,
            "rows_total": 0,
            "valid_rows": 0,
            "invalid_rows": 0,
            "errors": ["No rows supplied."],
        }

    columns = list(rows[0].keys())

    resolved = {
        field: _find_column(columns, aliases)
        for field, aliases in OHLC_COLUMN_ALIASES.items()
    }

    missing = [
        field
        for field, column in resolved.items()
        if column is None
    ]

    if missing:
        return {
            "status": "invalid_schema",
            "valid": False,
            "rows_total": len(rows),
            "valid_rows": 0,
            "invalid_rows": len(rows),
            "missing_columns": missing,
            "errors": [
                "Missing required columns: " + ", ".join(missing)
            ],
        }

    valid_rows = 0
    invalid_rows = 0
    errors: list[str] = []
    timestamps: list[Any] = []

    for index, row in enumerate(rows, start=1):
        timestamps.append(row.get(resolved["time"]))

        try:
            prices = {
                field: float(row.get(resolved[field]))
                for field in ("open", "high", "low", "close")
            }

            if not all(
                math.isfinite(value) and value > 0
                for value in prices.values()
            ):
                raise ValueError(
                    "Prices must be finite and positive."
                )

            if prices["high"] < max(
                prices["open"],
                prices["close"],
                prices["low"],
            ):
                raise ValueError(
                    "High is below another candle price."
                )

            if prices["low"] > min(
                prices["open"],
                prices["close"],
                prices["high"],
            ):
                raise ValueError(
                    "Low is above another candle price."
                )

            valid_rows += 1

        except (TypeError, ValueError, OverflowError) as exc:
            invalid_rows += 1

            # Avoid excessively large error reports.
            if len(errors) < 20:
                errors.append(f"Row {index}: {exc}")

    timestamp_report = validate_timestamps(timestamps)

    passed = (
        valid_rows == len(rows)
        and timestamp_report["passed"]
    )

    return {
        "status": (
            "validation_completed"
            if passed
            else "validation_failed"
        ),
        "valid": passed,
        "rows_total": len(rows),
        "valid_rows": valid_rows,
        "invalid_rows": invalid_rows,
        "columns": resolved,
        "timestamp_validation": timestamp_report,
        "errors": errors,
        "trading_enabled": False,
        "orders_sent": 0,
    }


# =============================================================================
# DATA FILE CLASSIFICATION
# =============================================================================

def classify_data_file(path: str | Path) -> dict[str, Any]:
    """Identify the general type of a supported research data file."""
    file_path = Path(path).expanduser().resolve()

    result = {
        "path": str(file_path),
        "classification": "unknown",
        "status": "inspection_failed",
        "rows": 0,
        "errors": [],
    }

    try:
        data = read_data_file(file_path)

        if (
            isinstance(data, list)
            and data
            and all(isinstance(row, dict) for row in data)
        ):
            result["rows"] = len(data)

            columns = {
                _normalise_column_name(key)
                for row in data[:20]
                for key in row.keys()
            }

            has_ohlc = all(
                any(alias in columns for alias in aliases)
                for aliases in OHLC_COLUMN_ALIASES.values()
            )

            if has_ohlc:
                result["classification"] = "ohlc_market_data"
                result["validation"] = validate_ohlc_data(data)
                result["status"] = result["validation"]["status"]

            elif {
                "outcome",
                "r_multiple",
            }.issubset(columns):
                result["classification"] = "backtest_trade_results"
                result["status"] = "identified"

            elif {
                "event",
                "event_name",
                "impact",
            } & columns:
                result["classification"] = "economic_news_events"
                result["status"] = "identified"

            else:
                result["classification"] = "tabular_data"
                result["status"] = "identified"

        elif isinstance(data, (dict, list)):
            result["classification"] = "json_research_data"
            result["status"] = "identified"

        else:
            result["errors"].append(
                "Unsupported data structure."
            )

    except (
        OSError,
        ValueError,
        csv.Error,
        json.JSONDecodeError,
    ) as exc:
        result["errors"].append(str(exc))

    return result


# =============================================================================
# MT5 CLOSED-CANDLE FALLBACK — READ ONLY
# =============================================================================

MT5_RESEARCH_SYMBOLS = ("XAUUSDm",)
MT5_RESEARCH_TIMEFRAME_NAME = "M5"
MT5_RESEARCH_CANDLE_COUNT = 500


def _get_mt5_closed_candle_status(
    symbols: tuple[str, ...] = MT5_RESEARCH_SYMBOLS,
    candle_count: int = MT5_RESEARCH_CANDLE_COUNT,
) -> dict[str, Any]:
    """Read and validate closed MT5 candles for research only.

    Position 1 skips the currently forming candle. This function never sends
    orders and only shuts down MT5 if this call initialized the connection.
    """
    result: dict[str, Any] = {
        "status": "data_unavailable",
        "available": False,
        "source": "MT5",
        "timeframe": MT5_RESEARCH_TIMEFRAME_NAME,
        "candles_used": 0,
        "trading_enabled": False,
        "orders_sent": 0,
    }

    try:
        import MetaTrader5 as mt5
    except ImportError as exc:
        result["error"] = (
            "MetaTrader5 package is not installed or cannot be imported: "
            f"{exc}"
        )
        return result

    initialized_here = False
    try:
        if mt5.terminal_info() is None:
            if not mt5.initialize():
                result["error"] = f"MT5 initialize failed: {mt5.last_error()}"
                return result
            initialized_here = True

        for symbol in symbols:
            try:
                symbol_info = mt5.symbol_info(symbol)
                if symbol_info is None:
                    result["error"] = f"MT5 symbol not found: {symbol}"
                    continue

                if not symbol_info.visible and not mt5.symbol_select(symbol, True):
                    result["error"] = (
                        f"Could not select MT5 symbol {symbol}: {mt5.last_error()}"
                    )
                    continue

                # start_pos=1 means the currently forming candle is excluded.
                rates = mt5.copy_rates_from_pos(
                    symbol, mt5.TIMEFRAME_M5, 1, int(candle_count)
                )
                if rates is None or len(rates) == 0:
                    result["error"] = (
                        f"No closed M5 candles returned for {symbol}: "
                        f"{mt5.last_error()}"
                    )
                    continue

                candles = [
                    {
                        "time": datetime.fromtimestamp(
                            int(rate["time"]), tz=timezone.utc
                        ).isoformat(),
                        "open": float(rate["open"]),
                        "high": float(rate["high"]),
                        "low": float(rate["low"]),
                        "close": float(rate["close"]),
                    }
                    for rate in rates
                ]
                validation = validate_ohlc_data(candles)
                result.update({
                    "symbol": symbol,
                    "source": f"MT5:{symbol}:M5",
                    "candles_used": len(candles),
                    "latest_candle_time": candles[-1]["time"],
                    "validation": validation,
                    "available": bool(validation.get("valid", False)),
                    "status": (
                        "completed" if validation.get("valid", False)
                        else "validation_failed"
                    ),
                    "trading_enabled": False,
                    "orders_sent": 0,
                })
                if not validation.get("valid", False):
                    result["error"] = (
                        "MT5 candles were received but failed OHLC validation."
                    )
                return result
            except Exception as exc:
                result["error"] = f"{symbol}: {exc}"
                logger.exception("MT5 candle inspection failed for %s", symbol)

        return result
    except Exception as exc:
        logger.exception("MT5 research data fallback failed")
        result["error"] = str(exc)
        return result
    finally:
        if initialized_here:
            try:
                mt5.shutdown()
            except Exception:
                logger.warning("MT5 research fallback shutdown failed.")


# =============================================================================
# MARKET DATA STATUS REPORT
# =============================================================================

def get_market_data_status() -> dict[str, Any]:
    """Report research files and validated OHLC data, with an MT5 fallback.

    MT5 fallback reads closed M5 candles only. No trading orders are placed.
    """
    reports: list[dict[str, Any]] = []

    for path in find_data_files():
        try:
            report = classify_data_file(path)
            report["path"] = str(path.relative_to(PROJECT_ROOT))
            reports.append(report)
        except (OSError, ValueError) as exc:
            reports.append({
                "path": str(path),
                "classification": "unknown",
                "status": "inspection_failed",
                "errors": [str(exc)],
            })

    ohlc_reports = [
        report for report in reports
        if report["classification"] == "ohlc_market_data"
    ]
    valid_file_ohlc = any(
        report.get("validation", {}).get("valid", False)
        for report in ohlc_reports
    )
    invalid_ohlc = [
        report for report in ohlc_reports
        if not report.get("validation", {}).get("valid", False)
    ]

    # Prefer validated project data. Query MT5 only when no valid OHLC file exists.
    mt5_report = None
    if not valid_file_ohlc:
        mt5_report = _get_mt5_closed_candle_status()

    valid_mt5_ohlc = bool(mt5_report and mt5_report.get("available", False))
    valid_ohlc = valid_file_ohlc or valid_mt5_ohlc

    limitations: list[str] = []
    if not ohlc_reports:
        limitations.append(
            "No CSV/JSON file with all required timestamp and OHLC columns "
            "was discovered in the configured data folders."
        )
    elif not valid_file_ohlc:
        limitations.append(
            "OHLC-like files were found, but none passed timestamp and price "
            "validation. Inspect each file's validation errors."
        )

    if not valid_file_ohlc and not valid_mt5_ohlc:
        mt5_error = (
            mt5_report.get("error") if mt5_report
            else "MT5 fallback was not run."
        )
        limitations.append(
            "No valid MT5 closed-candle fallback data was available. "
            f"Details: {mt5_error}"
        )

    scanned_directories = []
    project_root = PROJECT_ROOT.resolve()
    for directory in DATA_DIRECTORIES:
        try:
            resolved_directory = directory.resolve()
            if resolved_directory.is_relative_to(project_root):
                scanned_directories.append(
                    str(resolved_directory.relative_to(project_root))
                )
        except (OSError, ValueError):
            continue

    return {
        "module": "DATA_INGESTION",
        "status": "completed" if valid_ohlc else "completed_with_gaps",
        "files_checked": len(reports),
        "ohlc_files_found": len(ohlc_reports),
        "invalid_ohlc_files": len(invalid_ohlc),
        "valid_ohlc_data_available": valid_ohlc,
        "valid_file_ohlc_data_available": valid_file_ohlc,
        "valid_mt5_ohlc_data_available": valid_mt5_ohlc,
        "mt5_market_data": mt5_report,
        "scanned_directories": scanned_directories,
        "limitations": limitations,
        "files": reports,
        "trading_enabled": False,
        "orders_sent": 0,
    }


# =============================================================================
# STANDALONE EXECUTION
# =============================================================================

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    files = inventory_existing_data()

    print("\nDEEP RESEARCH LAB — DATA INVENTORY")
    print("=" * 55)

    if not files:
        print(
            "No eligible CSV/JSON files found "
            "in the configured folders."
        )

    else:
        for item in files:
            print(
                f"{item['path']} | "
                f"{item['extension']} | "
                f"{item['size_bytes']} bytes"
            )

    print(f"\nFiles found: {len(files)}")
    print("Read-only inventory complete.")
    print("No source files were modified.")
    print("No trading orders were sent.")