
"""
Deep Research Lab — AMD Research

Analyzes existing AMD backtest records only.

Safety:
- Does not generate trading signals.
- Does not rerun backtests.
- Does not place orders.
- Does not change AMD strategy rules.
"""

from __future__ import annotations

import csv
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


def _discover_project_root() -> Path:
    current = Path(__file__).resolve()

    for parent in current.parents:
        if parent.name.lower() == "manager":
            return parent.parent
        if (parent / "manager").is_dir():
            return parent

    return current.parents[3] if len(current.parents) > 3 else current.parent


PROJECT_ROOT = _discover_project_root()
DEFAULT_CSV = PROJECT_ROOT / "manager" / "backtest_trades.csv"

RESOLVED_OUTCOMES = {"TP", "SL", "BE"}

OUTCOME_ALIASES = {
    "TAKE_PROFIT": "TP",
    "TAKE PROFIT": "TP",
    "STOP_LOSS": "SL",
    "STOP LOSS": "SL",
    "BREAK_EVEN": "BE",
    "BREAKEVEN": "BE",
    "BREAK EVEN": "BE",
}


def _result(
    status: str,
    message: str,
    *,
    research_completed: bool = False,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "module": "AMD_RESEARCH",
        "status": status,
        "research_completed": research_completed,
        "message": message,
        "backtest_rerun": False,
        "strategy_changed": False,
        "trading_enabled": False,
        "orders_sent": 0,
        **extra,
    }


def _safe_relative_path(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _parse_finite_float(value: Any) -> Optional[float]:
    if value is None or not str(value).strip():
        return None

    try:
        parsed = float(value)
        return parsed if math.isfinite(parsed) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _parse_timestamp(value: Any) -> Optional[datetime]:
    if value is None or not str(value).strip():
        return None

    try:
        parsed = datetime.fromisoformat(
            str(value).strip().replace("Z", "+00:00")
        )

        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)

        return parsed
    except (ValueError, TypeError, OverflowError):
        return None


def _normalize_outcome(value: Any) -> str:
    outcome = str(value or "").strip().upper()
    return OUTCOME_ALIASES.get(outcome, outcome or "UNKNOWN")


def _calculate_max_drawdown(values: list[float]) -> float:
    equity = 0.0
    peak = 0.0
    maximum_drawdown = 0.0

    for value in values:
        equity += value
        peak = max(peak, equity)
        maximum_drawdown = max(maximum_drawdown, peak - equity)

    return round(maximum_drawdown, 3)


def _r_metrics(
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    resolved = [
        row for row in records
        if row["outcome"] in RESOLVED_OUTCOMES
    ]

    scored = [
        row for row in resolved
        if row["r_multiple"] is not None
    ]

    positive = [
        row["r_multiple"] for row in scored
        if row["r_multiple"] > 0
    ]
    negative = [
        row["r_multiple"] for row in scored
        if row["r_multiple"] < 0
    ]

    net_r = sum(row["r_multiple"] for row in scored)
    gross_profit_r = sum(positive)
    gross_loss_r = abs(sum(negative))

    if gross_loss_r > 0:
        profit_factor = round(gross_profit_r / gross_loss_r, 3)
        profit_factor_note = "Calculated from recorded R-multiples."
    elif gross_profit_r > 0:
        profit_factor = None
        profit_factor_note = (
            "No negative R recorded; profit factor is undefined "
            "or infinite, not zero."
        )
    else:
        profit_factor = None
        profit_factor_note = "Insufficient R data to calculate profit factor."

    # Drawdown needs a trustworthy chronological sequence.
    timestamps_complete = (
        bool(scored)
        and all(row["timestamp"] is not None for row in scored)
    )

    if timestamps_complete:
        ordered = sorted(
            scored,
            key=lambda row: (row["timestamp"], row["row_number"]),
        )
        drawdown = _calculate_max_drawdown([
            row["r_multiple"] for row in ordered
        ])
    else:
        drawdown = None

    return {
        "resolved_trades": len(resolved),
        "records_with_valid_r": len(scored),
        "resolved_records_missing_r": len(resolved) - len(scored),
        "r_coverage_pct": (
            round(len(scored) / len(resolved) * 100, 2)
            if resolved else None
        ),
        "net_r": round(net_r, 3) if scored else None,
        "average_r": round(net_r / len(scored), 4) if scored else None,
        "average_positive_r": (
            round(sum(positive) / len(positive), 4)
            if positive else None
        ),
        "average_negative_r": (
            round(sum(negative) / len(negative), 4)
            if negative else None
        ),
        "gross_profit_r": round(gross_profit_r, 3) if scored else None,
        "gross_loss_r": round(gross_loss_r, 3) if scored else None,
        "profit_factor": profit_factor,
        "profit_factor_note": profit_factor_note,
        "max_drawdown_r": drawdown,
        "drawdown_chronology_reliable": timestamps_complete,
    }


class AMDResearch:
    """Research existing AMD trade outcomes without rerunning backtests."""

    def analyze_existing_backtest(
        self,
        command: str = "",
        data_path: Optional[str | Path] = None,
    ) -> dict[str, Any]:

        try:
            root = PROJECT_ROOT.resolve()
            path = (
                Path(data_path).expanduser().resolve()
                if data_path is not None
                else DEFAULT_CSV.resolve()
            )
        except (OSError, RuntimeError, ValueError) as exc:
            return _result("invalid_path", f"Could not resolve data path: {exc}")

        try:
            if not path.is_relative_to(root):
                return _result(
                    "blocked",
                    "Data file is outside the project folder.",
                )
        except (OSError, RuntimeError, ValueError) as exc:
            return _result("invalid_path", str(exc))

        if not path.is_file():
            return _result(
                "data_unavailable",
                f"Backtest data not found: {_safe_relative_path(path)}",
                source=_safe_relative_path(path),
            )

        try:
            with path.open(
                "r",
                encoding="utf-8-sig",
                newline="",
            ) as file:
                reader = csv.DictReader(file)
                headers = {
                    str(name).strip().lower(): name
                    for name in (reader.fieldnames or [])
                    if name and str(name).strip()
                }

                missing = {"strategy", "outcome"} - set(headers)
                if missing:
                    return _result(
                        "invalid_data",
                        "Required columns are missing: "
                        + ", ".join(sorted(missing)),
                        source=_safe_relative_path(path),
                    )

                raw_rows = list(reader)

        except (OSError, csv.Error, UnicodeError, ValueError) as exc:
            return _result(
                "read_error",
                f"Could not read research data: {exc}",
                source=_safe_relative_path(path),
            )

        def field(row: dict[str, Any], name: str) -> Any:
            key = headers.get(name)
            return row.get(key) if key else None

        records = []
        unknown_core_rows = 0

        for row_number, row in enumerate(raw_rows, start=2):
            strategy = str(field(row, "strategy") or "").strip().upper()

            if strategy != "AMD":
                continue

            outcome = _normalize_outcome(field(row, "outcome"))

            timestamp = (
                _parse_timestamp(field(row, "exit_time"))
                or _parse_timestamp(field(row, "entry_time"))
                or _parse_timestamp(field(row, "signal_time"))
            )

            if outcome == "UNKNOWN":
                unknown_core_rows += 1

            records.append({
                "row_number": row_number,
                "outcome": outcome,
                "r_multiple": _parse_finite_float(
                    field(row, "r_multiple")
                ),
                "timestamp": timestamp,
                "symbol": str(field(row, "symbol") or "").strip().upper()
                or "UNKNOWN",
                "direction": str(
                    field(row, "direction") or field(row, "side") or ""
                ).strip().upper() or "UNKNOWN",
                "confidence": str(field(row, "confidence") or "").strip()
                or "UNKNOWN",
            })

        if not records:
            return _result(
                "no_amd_records",
                "No AMD trade records were found.",
                source=_safe_relative_path(path),
                total_csv_rows=len(raw_rows),
            )

        outcomes = Counter(row["outcome"] for row in records)
        resolved = [
            row for row in records
            if row["outcome"] in RESOLVED_OUTCOMES
        ]

        wins = sum(row["outcome"] == "TP" for row in resolved)
        losses = sum(row["outcome"] == "SL" for row in resolved)
        breakeven = sum(row["outcome"] == "BE" for row in resolved)
        decisive_count = wins + losses

        metrics = _r_metrics(records)

        # Subgroup analysis is descriptive only; it does not establish
        # causality or prove that a subgroup will work in future.
        def summarize_group(group: list[dict[str, Any]]) -> dict[str, Any]:
            group_resolved = [
                row for row in group
                if row["outcome"] in RESOLVED_OUTCOMES
            ]
            group_wins = sum(
                row["outcome"] == "TP" for row in group_resolved
            )
            group_losses = sum(
                row["outcome"] == "SL" for row in group_resolved
            )
            group_be = sum(
                row["outcome"] == "BE" for row in group_resolved
            )
            group_decisive = group_wins + group_losses
            result = _r_metrics(group)
            result.update({
                "trade_records": len(group),
                "outcome_counts": dict(Counter(
                    row["outcome"] for row in group
                )),
                "wins": group_wins,
                "losses": group_losses,
                "breakeven": group_be,
                "win_rate_pct": (
                    round(group_wins / len(group_resolved) * 100, 2)
                    if group_resolved else None
                ),
                "win_rate_tp_sl_only_pct": (
                    round(group_wins / group_decisive * 100, 2)
                    if group_decisive else None
                ),
            })
            return result

        def grouped_by(key: str) -> dict[str, Any]:
            groups: dict[str, list[dict[str, Any]]] = {}

            for record in records:
                label = record[key]
                groups.setdefault(label, []).append(record)

            return {
                label: summarize_group(group)
                for label, group in sorted(groups.items())
            }

        monthly_groups: dict[str, list[dict[str, Any]]] = {}

        for record in records:
            month = (
                record["timestamp"].strftime("%Y-%m")
                if record["timestamp"] is not None
                else "UNKNOWN"
            )
            monthly_groups.setdefault(month, []).append(record)

        monthly_results = {
            month: summarize_group(group)
            for month, group in sorted(
                monthly_groups.items(),
                key=lambda item: (item[0] == "UNKNOWN", item[0]),
            )
        }

        timestamp_missing = sum(
            row["timestamp"] is None for row in records
        )

        notes = [
            "Only existing AMD records were analyzed.",
            "TP, SL, and BE (breakeven) are treated as resolved outcomes; TP/SL-only win rate is also reported.",
            "Missing R-multiples are not estimated or fabricated.",
            "Costs and slippage are not included unless already reflected in recorded R.",
            "Subgroup results are descriptive and may be affected by small samples.",
            "Historical results do not guarantee future performance.",
        ]

        if timestamp_missing:
            notes.append(
                "Some records lack a valid timestamp; chronological "
                "drawdown is unavailable when R-record timestamps are incomplete."
            )

        if "r_multiple" not in headers:
            notes.append(
                "The CSV has no r_multiple column, so R-based metrics "
                "cannot be calculated."
            )

        return {
            "module": "AMD_RESEARCH",
            "status": "completed",
            "research_completed": True,
            "source": _safe_relative_path(path),
            "command": command,
            "strategy": "AMD",
            "trade_records": len(records),
            "resolved_trades": len(resolved),
            "unresolved_or_other_outcomes": len(records) - len(resolved),
            "wins": wins,
            "losses": losses,
            "breakeven": breakeven,
            "win_rate_pct": (
                round(wins / len(resolved) * 100, 2)
                if resolved else None
            ),
            "win_rate_tp_sl_only_pct": (
                round(wins / decisive_count * 100, 2)
                if decisive_count else None
            ),
            "outcome_counts": dict(outcomes),
            "unknown_core_rows": unknown_core_rows,
            **metrics,
            "by_symbol": grouped_by("symbol"),
            "by_direction": grouped_by("direction"),
            "by_confidence": grouped_by("confidence"),
            "by_month": monthly_results,
            "data_quality": {
                "records_missing_timestamp": timestamp_missing,
                "r_multiple_column_available": "r_multiple" in headers,
                "timestamp_columns_available": any(
                    key in headers
                    for key in ("exit_time", "entry_time", "signal_time")
                ),
                "costs_included": False,
            },
            "costs_included": False,
            "backtest_rerun": False,
            "strategy_changed": False,
            "trading_enabled": False,
            "orders_sent": 0,
            "research_only": True,
            "notes": notes,
        }

    def run(self, command: str = "") -> dict[str, Any]:
        return self.analyze_existing_backtest(command=command)


if __name__ == "__main__":
    import json

    result = AMDResearch().analyze_existing_backtest()

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False,
        allow_nan=False,
    ))
