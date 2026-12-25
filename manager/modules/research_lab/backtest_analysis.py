
"""
Deep Research Lab — Backtest Analysis

Analyzes existing recorded backtest trades.

Safety:
- Does not rerun backtests.
- Does not connect to MT5 or place orders.
- Does not change trading strategies.
- Uses recorded outcomes and R-multiples only.
- Does not claim profitability when the evidence is incomplete.
"""

from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CSV = PROJECT_ROOT / "manager" / "backtest_trades.csv"

RESOLVED_OUTCOMES = {"TP", "SL", "BE"}

OUTCOME_ALIASES = {
    "TAKE_PROFIT": "TP",
    "TAKE PROFIT": "TP",
    "STOP_LOSS": "SL",
    "STOP LOSS": "SL",
    "BREAKEVEN": "BE",
    "BREAK_EVEN": "BE",
    "BREAK EVEN": "BE",
}


def _number(value: Any) -> Optional[float]:
    """Convert a value to a finite float."""
    if value is None or not str(value).strip():
        return None

    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _timestamp(value: Any) -> Optional[datetime]:
    """Parse an ISO timestamp into a comparable UTC-naive datetime."""
    if value is None or not str(value).strip():
        return None

    try:
        parsed = datetime.fromisoformat(
            str(value).strip().replace("Z", "+00:00")
        )

        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(
                tzinfo=None
            )

        return parsed

    except (ValueError, TypeError, OverflowError):
        return None


def _normalize_label(value: Any, default: str = "UNKNOWN") -> str:
    label = str(value or "").strip().upper()
    if not label:
        return default
    return label


def _normalize_outcome(value: Any, default: str = "UNKNOWN") -> str:
    label = str(value or "").strip().upper()
    if not label:
        return default
    return OUTCOME_ALIASES.get(label, label)


def _max_drawdown_r(values: list[float]) -> float:
    """Calculate maximum peak-to-trough drawdown in cumulative R."""
    equity = 0.0
    peak = 0.0
    maximum = 0.0

    for value in values:
        equity += value
        peak = max(peak, equity)
        maximum = max(maximum, peak - equity)

    return round(maximum, 3)


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate metrics from a set of existing records."""

    counts = Counter(row["outcome"] for row in rows)

    resolved = [
        row for row in rows
        if row["outcome"] in RESOLVED_OUTCOMES
    ]

    wins = sum(row["outcome"] == "TP" for row in resolved)
    losses = sum(row["outcome"] == "SL" for row in resolved)
    breakeven = sum(row["outcome"] == "BE" for row in resolved)
    decisive_count = wins + losses

    r_rows = [
        row for row in resolved
        if row["r_multiple"] is not None
    ]
    r_values = [row["r_multiple"] for row in r_rows]

    positive_r = [value for value in r_values if value > 0]
    negative_r = [value for value in r_values if value < 0]

    gross_profit_r = sum(positive_r)
    gross_loss_r = abs(sum(negative_r))

    if gross_loss_r > 0:
        profit_factor = round(gross_profit_r / gross_loss_r, 3)
        pf_note = "Calculated from recorded positive and negative R."
    elif gross_profit_r > 0:
        profit_factor = None
        pf_note = (
            "No negative R is recorded; profit factor is undefined "
            "or infinite, not zero."
        )
    else:
        profit_factor = None
        pf_note = "Insufficient R data to calculate profit factor."

    # Sequence metrics are withheld if the relevant timestamps
    # are missing; input row order is not assumed to be chronological.
    resolved_times_complete = (
        bool(resolved)
        and all(row["timestamp"] is not None for row in resolved)
    )
    r_times_complete = (
        bool(r_rows)
        and all(row["timestamp"] is not None for row in r_rows)
    )

    if r_times_complete:
        ordered_r_rows = sorted(
            r_rows,
            key=lambda row: (row["timestamp"], row["row_number"]),
        )
        drawdown = _max_drawdown_r([
            row["r_multiple"] for row in ordered_r_rows
        ])
    else:
        drawdown = None

    if resolved_times_complete:
        ordered_resolved = sorted(
            resolved,
            key=lambda row: (row["timestamp"], row["row_number"]),
        )

        current_streak = 0
        max_streak = 0

        for row in ordered_resolved:
            if row["outcome"] == "SL":
                current_streak += 1
                max_streak = max(max_streak, current_streak)
            else:
                current_streak = 0
    else:
        max_streak = None

    # Reward/risk is derived from recorded price levels. It is not
    # the same as realized R or account-level risk.
    rr_values = []

    for row in rows:
        entry = row["entry"]
        sl = row["stop_loss"]
        tp = row["take_profit"]

        if entry is None or sl is None or tp is None:
            continue

        risk = abs(entry - sl)
        reward = abs(tp - entry)

        if risk > 0 and reward > 0:
            rr_values.append(reward / risk)

    valid_bars = [
        row["bars_held"]
        for row in rows
        if row["bars_held"] is not None
        and row["bars_held"] >= 0
    ]

    unresolved_count = sum(
        count
        for outcome, count in counts.items()
        if outcome not in RESOLVED_OUTCOMES
    )

    return {
        "trade_records": len(rows),
        "outcome_counts": dict(counts),
        "resolved_trades": len(resolved),
        "unresolved_or_other_outcomes": unresolved_count,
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
        "records_with_r_multiple": len(r_values),
        "resolved_records_missing_r": len(resolved) - len(r_rows),
        "r_coverage_pct": (
            round(len(r_rows) / len(resolved) * 100, 2)
            if resolved else None
        ),
        "net_r": round(sum(r_values), 3) if r_values else None,
        "average_r": (
            round(sum(r_values) / len(r_values), 4)
            if r_values else None
        ),
        "average_win_r": (
            round(sum(positive_r) / len(positive_r), 4)
            if positive_r else None
        ),
        "average_loss_r": (
            round(sum(negative_r) / len(negative_r), 4)
            if negative_r else None
        ),
        "gross_profit_r": (
            round(gross_profit_r, 3) if r_values else None
        ),
        "gross_loss_r": (
            round(gross_loss_r, 3) if r_values else None
        ),
        "profit_factor_r": profit_factor,
        "profit_factor_note": pf_note,
        "max_drawdown_r": drawdown,
        "drawdown_chronology_reliable": r_times_complete,
        "max_consecutive_losses": max_streak,
        "streak_chronology_reliable": resolved_times_complete,
        "average_reward_risk_ratio": (
            round(sum(rr_values) / len(rr_values), 3)
            if rr_values else None
        ),
        "records_with_reward_risk_ratio": len(rr_values),
        "average_bars_held": (
            round(sum(valid_bars) / len(valid_bars), 2)
            if valid_bars else None
        ),
        "records_with_bars_held": len(valid_bars),
        "costs_included": False,
    }


class BacktestAnalysis:
    """Generate descriptive reports from existing backtest records."""

    def analyze_existing_trades(
        self,
        command: str = "",
        data_path: Optional[str | Path] = None,
    ) -> dict[str, Any]:

        try:
            project_root = PROJECT_ROOT.resolve()
            path = (
                Path(data_path).expanduser().resolve()
                if data_path is not None
                else DEFAULT_CSV.resolve()
            )
        except (OSError, RuntimeError, ValueError) as exc:
            return self._error("invalid_path", str(exc))

        try:
            if not path.is_relative_to(project_root):
                return self._error(
                    "blocked",
                    "Data file is outside the project folder.",
                )
        except (OSError, RuntimeError, ValueError) as exc:
            return self._error("invalid_path", str(exc))

        if not path.is_file():
            return self._error(
                "data_unavailable",
                f"Backtest file not found: {path}",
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
                    if name
                }

                missing = {"strategy", "outcome"} - set(headers)
                if missing:
                    return self._error(
                        "invalid_data",
                        "Required columns missing: "
                        + ", ".join(sorted(missing)),
                    )

                raw_rows = list(reader)

        except (OSError, csv.Error, UnicodeError) as exc:
            return self._error("read_error", str(exc))

        if not raw_rows:
            return self._error(
                "no_records",
                "The backtest file contains no records.",
            )

        def field(row: dict[str, Any], name: str) -> Any:
            key = headers.get(name)
            return row.get(key) if key else None

        records: list[dict[str, Any]] = []
        invalid_rows = 0

        for index, raw in enumerate(raw_rows, start=2):
            strategy = _normalize_label(field(raw, "strategy"))
            outcome = _normalize_outcome(field(raw, "outcome"))

            # Common optional grouping fields.
            direction = _normalize_label(
                field(raw, "direction")
                or field(raw, "side"),
                default="UNKNOWN",
            )
            confidence = _normalize_label(
                field(raw, "confidence"),
                default="UNKNOWN",
            )

            timestamp = (
                _timestamp(field(raw, "exit_time"))
                or _timestamp(field(raw, "entry_time"))
                or _timestamp(field(raw, "signal_time"))
            )

            # Month grouping requires a valid recorded timestamp.
            month = timestamp.strftime("%Y-%m") if timestamp else "UNKNOWN"

            record = {
                "row_number": index,
                "strategy": strategy,
                "outcome": outcome,
                "direction": direction,
                "confidence": confidence,
                "month": month,
                "timestamp": timestamp,
                "r_multiple": _number(field(raw, "r_multiple")),
                "bars_held": _number(field(raw, "bars_held")),
                "entry": _number(field(raw, "entry")),
                "stop_loss": _number(field(raw, "stop_loss")),
                "take_profit": _number(field(raw, "take_profit")),
            }

            if strategy == "UNKNOWN" or outcome == "UNKNOWN":
                invalid_rows += 1

            records.append(record)

        # Summaries by strategy, direction and confidence.
        by_strategy: dict[str, list[dict[str, Any]]] = defaultdict(list)
        by_direction: dict[str, list[dict[str, Any]]] = defaultdict(list)
        by_confidence: dict[str, list[dict[str, Any]]] = defaultdict(list)
        by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
        by_strategy_direction: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for record in records:
            by_strategy[record["strategy"]].append(record)
            by_direction[record["direction"]].append(record)
            by_confidence[record["confidence"]].append(record)
            by_month[record["month"]].append(record)

            key = f'{record["strategy"]}|{record["direction"]}'
            by_strategy_direction[key].append(record)

        strategy_summaries = {
            key: _summarize(group)
            for key, group in sorted(by_strategy.items())
        }
        direction_summaries = {
            key: _summarize(group)
            for key, group in sorted(by_direction.items())
        }
        confidence_summaries = {
            key: _summarize(group)
            for key, group in sorted(by_confidence.items())
        }
        strategy_direction_summaries = {
            key: _summarize(group)
            for key, group in sorted(by_strategy_direction.items())
        }

        # Monthly summaries are ordered chronologically. Unknown dates
        # appear last and are not treated as a real calendar month.
        month_summaries = {
            key: _summarize(by_month[key])
            for key in sorted(by_month, key=lambda value: (
                value == "UNKNOWN", value
            ))
        }

        all_summary = _summarize(records)

        missing_timestamps = sum(
            record["timestamp"] is None for record in records
        )
        missing_r = sum(
            record["outcome"] in RESOLVED_OUTCOMES
            and record["r_multiple"] is None
            for record in records
        )

        notes = [
            "This module analyzes existing CSV records only.",
            "No backtest was rerun and no trading orders were sent.",
            "R metrics use the recorded r_multiple values.",
            "Costs and slippage are not independently calculated.",
            "Monthly grouping uses exit_time, then entry_time, then signal_time.",
            "Missing timestamps can make drawdown and losing streak unavailable.",
            "Grouping fields absent from the CSV are reported as UNKNOWN.",
            "Historical backtest performance does not guarantee future results.",
        ]

        return {
            "module": "BACKTEST_ANALYSIS",
            "status": "completed",
            "research_completed": True,
            "command": command,
            "source": str(path.relative_to(project_root)),
            "total_records": len(records),
            "invalid_or_unknown_core_labels": invalid_rows,
            "records_missing_timestamp": missing_timestamps,
            "resolved_records_missing_r": missing_r,
            "overall": all_summary,
            "by_strategy": strategy_summaries,
            "by_direction": direction_summaries,
            "by_confidence": confidence_summaries,
            "by_strategy_and_direction": strategy_direction_summaries,
            "by_month": month_summaries,
            "data_quality": {
                "strategy_column_available": "strategy" in headers,
                "outcome_column_available": "outcome" in headers,
                "r_multiple_column_available": "r_multiple" in headers,
                "direction_column_available": (
                    "direction" in headers or "side" in headers
                ),
                "confidence_column_available": "confidence" in headers,
                "timestamp_columns_available": any(
                    name in headers
                    for name in ("exit_time", "entry_time", "signal_time")
                ),
                "costs_included": False,
            },
            "backtest_rerun": False,
            "strategy_changed": False,
            "trading_enabled": False,
            "orders_sent": 0,
            "research_only": True,
            "notes": notes,
        }

    @staticmethod
    def _error(status: str, message: str) -> dict[str, Any]:
        return {
            "module": "BACKTEST_ANALYSIS",
            "status": status,
            "research_completed": False,
            "message": message,
            "backtest_rerun": False,
            "strategy_changed": False,
            "trading_enabled": False,
            "orders_sent": 0,
        }

    def analyze_existing_results(
        self,
        command: str = "",
        data_path: Optional[str | Path] = None,
    ) -> dict[str, Any]:
        """Compatibility entry point."""
        return self.analyze_existing_trades(
            command=command,
            data_path=data_path,
        )

    def run(self, command: str = "") -> dict[str, Any]:
        """Entry point for Research Coordinator integration."""
        return self.analyze_existing_trades(command=command)


if __name__ == "__main__":
    import json

    print(json.dumps(
        BacktestAnalysis().analyze_existing_trades(),
        indent=2,
        ensure_ascii=False,
    ))
