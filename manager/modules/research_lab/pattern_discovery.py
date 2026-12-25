
"""
Deep Research Lab — Pattern Discovery v2.0

Analyzes existing trade records and reports descriptive patterns only.

Safety:
- Reads existing CSV records only.
- Does not rerun backtests.
- Does not generate trading signals or place orders.
- Does not change AMD/SMC strategy rules.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CSV = PROJECT_ROOT / "manager" / "backtest_trades.csv"

MIN_PATTERN_RECORDS = 20

VALID_OUTCOMES = {
    "TP",
    "SL",
    "OPEN",
    "AMBIGUOUS",
}


def _number(value: Any) -> Optional[float]:
    """Return a finite number or None."""
    if value is None or isinstance(value, bool):
        return None

    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _integer(value: Any) -> Optional[int]:
    number = _number(value)

    if number is None or not number.is_integer():
        return None

    return int(number)


def _bucket(
    value: Optional[float],
    ranges: list[tuple[float, float, str]],
) -> str:
    if value is None:
        return "UNKNOWN"

    for lower, upper, label in ranges:
        if lower <= value < upper:
            return label

    return "OUT_OF_RANGE"


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize outcomes and R values using separate sample counts."""
    tp = sum(row["outcome"] == "TP" for row in rows)
    sl = sum(row["outcome"] == "SL" for row in rows)
    ambiguous = sum(row["outcome"] == "AMBIGUOUS" for row in rows)
    open_count = sum(row["outcome"] == "OPEN" for row in rows)

    unknown_outcomes = sum(
        row["outcome"] not in VALID_OUTCOMES
        for row in rows
    )

    resolved = tp + sl

    # Outcome resolution and valid R data are different samples.
    r_values = [
        row["r_multiple"]
        for row in rows
        if row["outcome"] in {"TP", "SL"}
        and row["r_multiple"] is not None
    ]

    valid_r_count = len(r_values)
    net_r = sum(r_values) if r_values else None
    average_r = (
        sum(r_values) / valid_r_count
        if valid_r_count
        else None
    )

    return {
        "records": len(rows),
        "tp": tp,
        "sl": sl,
        "ambiguous": ambiguous,
        "open": open_count,
        "unknown_outcomes": unknown_outcomes,
        "resolved_trades": resolved,
        "win_rate_pct": round(tp / resolved * 100, 2)
        if resolved else None,
        "valid_r_trades": valid_r_count,
        "net_r": round(net_r, 3) if net_r is not None else None,
        "average_r": round(average_r, 4)
        if average_r is not None else None,
        "r_coverage_pct": round(valid_r_count / resolved * 100, 2)
        if resolved else None,
        "sample_warning": (
            f"Small sample: fewer than {MIN_PATTERN_RECORDS} records."
            if len(rows) < MIN_PATTERN_RECORDS
            else None
        ),
        "interpretation": (
            "Descriptive historical statistics only; not proof of "
            "future profitability."
        ),
    }


class PatternDiscovery:
    """Find descriptive patterns in existing backtest trade records."""

    def analyze_existing_trades(
        self,
        command: str = "",
        data_path: Optional[str | Path] = None,
    ) -> dict[str, Any]:

        if data_path is None:
            path = DEFAULT_CSV.resolve()
        else:
            try:
                path = Path(data_path).expanduser().resolve()
            except (OSError, RuntimeError, ValueError) as exc:
                return self._error(
                    "invalid_path",
                    f"Could not resolve data path: {exc}",
                )

        project_root = PROJECT_ROOT.resolve()

        if not path.is_relative_to(project_root):
            return self._error(
                "blocked",
                "Data file is outside the project folder.",
            )

        if not path.is_file():
            return self._error(
                "data_unavailable",
                f"Trade data not found: {path}",
            )

        try:
            with path.open(
                "r",
                encoding="utf-8-sig",
                newline="",
            ) as file:
                reader = csv.DictReader(file)

                # Preserve the original CSV header names while allowing
                # case-insensitive column lookup.
                original_headers = reader.fieldnames or []
                headers: dict[str, str] = {}

                for header in original_headers:
                    if not header:
                        continue

                    normalized_header = header.strip().lower()

                    if normalized_header in headers:
                        return self._error(
                            "invalid_data",
                            "Duplicate column names after normalization: "
                            f"{normalized_header}",
                        )

                    headers[normalized_header] = header

                required = {"strategy", "direction", "outcome"}
                missing = required - set(headers)

                if missing:
                    return self._error(
                        "invalid_data",
                        "Missing required columns: "
                        + ", ".join(sorted(missing)),
                    )

                rows = list(reader)

        except (OSError, csv.Error, UnicodeError) as exc:
            return self._error("read_error", str(exc))

        if not rows:
            return self._error(
                "no_records",
                "The trade CSV contains no records.",
            )

        def get_value(
            raw: dict[str, Any],
            name: str,
        ) -> Any:
            original_name = headers.get(name)
            return raw.get(original_name) if original_name else None

        normalized: list[dict[str, Any]] = []
        invalid_rows = 0

        for raw in rows:
            strategy = str(
                get_value(raw, "strategy") or ""
            ).strip().upper() or "UNKNOWN"

            direction = str(
                get_value(raw, "direction") or ""
            ).strip().upper() or "UNKNOWN"

            outcome = str(
                get_value(raw, "outcome") or ""
            ).strip().upper() or "UNKNOWN"

            if outcome not in VALID_OUTCOMES:
                invalid_rows += 1

            confidence = _number(get_value(raw, "confidence"))
            bars_held = _number(get_value(raw, "bars_held"))
            r_multiple = _number(get_value(raw, "r_multiple"))

            # Negative holding-bar counts are invalid metadata.
            if bars_held is not None and bars_held < 0:
                bars_held = None

            # Confidence is expected to be a percentage in [0, 100].
            # Out-of-range values are kept as OUT_OF_RANGE, not clamped.
            if confidence is not None and not 0 <= confidence <= 100:
                confidence = None

            # Only TP/SL records are resolved outcomes. Do not include
            # R values from OPEN or AMBIGUOUS records in performance stats.
            if outcome not in {"TP", "SL"}:
                r_multiple = None

            entry_time = str(
                get_value(raw, "entry_time") or ""
            ).strip()

            # Keep the recorded hour; do not silently convert timezone.
            entry_hour = None

            if "T" in entry_time:
                try:
                    hour_text = entry_time.split("T", 1)[1][:2]
                    hour = int(hour_text)

                    if 0 <= hour <= 23:
                        entry_hour = hour
                except (ValueError, IndexError):
                    entry_hour = None

            normalized.append({
                "strategy": strategy,
                "direction": direction,
                "outcome": outcome,
                "confidence": confidence,
                "bars_held": bars_held,
                "r_multiple": r_multiple,
                "entry_hour": entry_hour,
            })

        grouping_definitions = {
            "strategy": lambda row: row["strategy"],
            "direction": lambda row: row["direction"],
            "confidence_band": lambda row: _bucket(
                row["confidence"],
                [
                    (0, 40, "0-39"),
                    (40, 60, "40-59"),
                    (60, 80, "60-79"),
                    (80, 100.000001, "80-100"),
                ],
            ),
            "holding_bars": lambda row: _bucket(
                row["bars_held"],
                [
                    (0, 4, "0-3"),
                    (4, 9, "4-8"),
                    (9, 16, "9-15"),
                    (16, float("inf"), "16+"),
                ],
            ),
            "entry_hour_as_recorded": lambda row: (
                f"{row['entry_hour']:02d}:00"
                if row["entry_hour"] is not None
                else "UNKNOWN"
            ),
        }

        patterns: dict[str, dict[str, Any]] = {}

        for group_name, key_function in grouping_definitions.items():
            groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)

            for row in normalized:
                groups[key_function(row)].append(row)

            patterns[group_name] = {
                label: _summarize(group_rows)
                for label, group_rows in sorted(
                    groups.items(),
                    key=lambda item: str(item[0]),
                )
            }

        candidates = []

        for dimension, groups in patterns.items():
            for label, stats in groups.items():
                # Require a minimum number of records and resolved outcomes.
                if stats["records"] < MIN_PATTERN_RECORDS:
                    continue

                if stats["resolved_trades"] < MIN_PATTERN_RECORDS:
                    continue

                # Do not label a group positive/negative if its R values
                # are missing or incomplete.
                if stats["valid_r_trades"] != stats["resolved_trades"]:
                    continue

                net_r = stats["net_r"]
                win_rate = stats["win_rate_pct"]

                if net_r is None or win_rate is None:
                    continue

                candidates.append({
                    "dimension": dimension,
                    "group": label,
                    "records": stats["records"],
                    "resolved_trades": stats["resolved_trades"],
                    "valid_r_trades": stats["valid_r_trades"],
                    "win_rate_pct": win_rate,
                    "net_r": net_r,
                    "finding_type": (
                        "positive_historical_group"
                        if net_r > 0
                        else "negative_historical_group"
                        if net_r < 0
                        else "neutral_historical_group"
                    ),
                    "interpretation": (
                        "Descriptive observation only. This does not "
                        "establish causation, statistical significance, "
                        "out-of-sample validity, or a recommended filter."
                    ),
                })

        candidates.sort(
            key=lambda item: (
                item["dimension"],
                -item["records"],
                str(item["group"]),
            )
        )

        return {
            "module": "PATTERN_DISCOVERY",
            "module_version": "2.0.0",
            "status": "completed",
            "research_completed": True,
            "command": command,
            "source": str(path.relative_to(project_root)),
            "records_analyzed": len(normalized),
            "invalid_outcome_rows": invalid_rows,
            "strategy_counts": _summarize(normalized),
            "grouped_patterns": patterns,
            "candidate_observations": candidates,
            "backtest_rerun": False,
            "costs_included": False,
            "strategy_changed": False,
            "trading_enabled": False,
            "orders_sent": 0,
            "limitations": [
                "Findings are descriptive and do not establish causation.",
                "Small groups are not promoted to candidate observations.",
                "Candidate observations require complete R coverage.",
                "Costs and slippage are not inferred when absent from source data.",
                "Entry-hour labels use the timestamp as recorded in the CSV.",
                "No out-of-sample validation is performed by this module.",
                "Historical patterns do not guarantee future performance.",
            ],
        }

    @staticmethod
    def _error(status: str, message: str) -> dict[str, Any]:
        return {
            "module": "PATTERN_DISCOVERY",
            "module_version": "2.0.0",
            "status": status,
            "research_completed": False,
            "message": message,
            "backtest_rerun": False,
            "strategy_changed": False,
            "trading_enabled": False,
            "orders_sent": 0,
        }

    def run(self, command: str = "") -> dict[str, Any]:
        """Compatibility entry point for Research Coordinator."""
        return self.analyze_existing_trades(command=command)


if __name__ == "__main__":
    import json

    result = PatternDiscovery().analyze_existing_trades()

    print(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
        )
    )
