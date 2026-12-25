
"""
Deep Research Lab — Risk Research

Analyzes risk metrics from existing recorded backtest trades.

Safety:
- Does not rerun backtests.
- Does not connect to MT5 or place orders.
- Does not change the trading strategy.
- Uses recorded R-multiples where available.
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


def _number(value: Any) -> Optional[float]:
    if value is None or not str(value).strip():
        return None

    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _timestamp(value: Any) -> Optional[datetime]:
    if value is None or not str(value).strip():
        return None

    try:
        result = datetime.fromisoformat(
            str(value).strip().replace("Z", "+00:00")
        )

        # Normalize timezone-aware values to UTC. Naive timestamps
        # remain naive; the source timezone cannot be inferred safely.
        if result.tzinfo is not None:
            result = result.astimezone(timezone.utc).replace(tzinfo=None)

        return result
    except (ValueError, TypeError, OverflowError):
        return None


def _max_drawdown_r(values: list[float]) -> float:
    """Maximum peak-to-trough drawdown in cumulative recorded R."""
    equity = 0.0
    peak = 0.0
    max_drawdown = 0.0

    for value in values:
        equity += value
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)

    return round(max_drawdown, 3)


def _max_losing_streak(outcomes: list[str]) -> int:
    current = 0
    longest = 0

    for outcome in outcomes:
        if outcome == "SL":
            current += 1
            longest = max(longest, current)
        elif outcome == "TP":
            current = 0

    return longest


def _report(
    status: str,
    message: str,
    *,
    research_completed: bool = False,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "module": "RISK_RESEARCH",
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


class RiskResearch:
    """Report risk characteristics of existing trade records."""

    def analyze_existing_trades(
        self,
        command: str = "",
        data_path: Optional[str | Path] = None,
    ) -> dict[str, Any]:

        try:
            path = (
                Path(data_path).expanduser().resolve()
                if data_path is not None
                else DEFAULT_CSV.resolve()
            )
            root = PROJECT_ROOT.resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            return _report("invalid_path", str(exc))

        try:
            if not path.is_relative_to(root):
                return _report(
                    "blocked",
                    "Data file is outside the project folder.",
                )
        except (OSError, RuntimeError, ValueError) as exc:
            return _report("invalid_path", str(exc))

        if not path.is_file():
            return _report(
                "data_unavailable",
                f"Trade records not found: {_safe_relative_path(path)}",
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
                    return _report(
                        "invalid_data",
                        "Required columns missing: "
                        + ", ".join(sorted(missing)),
                        source=_safe_relative_path(path),
                    )

                raw_rows = list(reader)

        except (OSError, csv.Error, UnicodeError, ValueError) as exc:
            return _report(
                "read_error",
                f"Could not read trade records: {exc}",
                source=_safe_relative_path(path),
            )

        if not raw_rows:
            return _report(
                "no_records",
                "The trade file contains no records.",
                source=_safe_relative_path(path),
            )

        def field(row: dict[str, Any], name: str) -> Any:
            key = headers.get(name)
            return row.get(key) if key else None

        normalized: list[dict[str, Any]] = []

        for row_number, raw in enumerate(raw_rows, start=2):
            outcome = (
                str(field(raw, "outcome") or "")
                .strip()
                .upper()
                or "UNKNOWN"
            )

            timestamp = (
                _timestamp(field(raw, "exit_time"))
                or _timestamp(field(raw, "entry_time"))
                or _timestamp(field(raw, "signal_time"))
            )

            normalized.append({
                "row_number": row_number,
                "strategy": (
                    str(field(raw, "strategy") or "")
                    .strip()
                    .upper()
                    or "UNKNOWN"
                ),
                "outcome": outcome,
                "r_multiple": _number(field(raw, "r_multiple")),
                "pnl_price": _number(field(raw, "pnl_price")),
                "bars_held": _number(field(raw, "bars_held")),
                "entry": _number(field(raw, "entry")),
                "stop_loss": _number(field(raw, "stop_loss")),
                "take_profit": _number(field(raw, "take_profit")),
                "timestamp": timestamp,
            })

        def summarize(group: list[dict[str, Any]]) -> dict[str, Any]:
            outcome_counts = Counter(
                item["outcome"] for item in group
            )

            resolved = [
                item for item in group
                if item["outcome"] in {"TP", "SL"}
            ]

            # Only valid recorded R-values from resolved outcomes
            # contribute to R-based performance metrics.
            r_records = [
                item for item in resolved
                if item["r_multiple"] is not None
            ]
            r_values = [
                item["r_multiple"] for item in r_records
            ]

            wins = sum(
                item["outcome"] == "TP" for item in resolved
            )
            losses = sum(
                item["outcome"] == "SL" for item in resolved
            )

            positive_r = [
                value for value in r_values if value > 0
            ]
            negative_r = [
                value for value in r_values if value < 0
            ]

            gross_profit_r = sum(positive_r)
            gross_loss_r = abs(sum(negative_r))

            if gross_loss_r > 0:
                profit_factor = round(
                    gross_profit_r / gross_loss_r, 3
                )
                profit_factor_note = "Calculated from recorded R-values."
            elif gross_profit_r > 0:
                profit_factor = None
                profit_factor_note = (
                    "No negative R-values; profit factor is undefined "
                    "or infinite, not zero."
                )
            else:
                profit_factor = None
                profit_factor_note = (
                    "Insufficient positive and negative R data."
                )

            rr_values = []

            for item in group:
                entry = item["entry"]
                sl = item["stop_loss"]
                tp = item["take_profit"]

                if entry is None or sl is None or tp is None:
                    continue

                risk = abs(entry - sl)
                reward = abs(tp - entry)

                if risk > 0 and reward > 0:
                    rr_values.append(reward / risk)

            bars = [
                item["bars_held"] for item in group
                if item["bars_held"] is not None
                and item["bars_held"] >= 0
            ]

            # Drawdown requires every scored trade to have a valid
            # timestamp. Otherwise chronological ordering is uncertain.
            all_scored_have_time = (
                bool(r_records)
                and all(item["timestamp"] is not None for item in r_records)
            )

            if all_scored_have_time:
                chronological_r = sorted(
                    r_records,
                    key=lambda item: (
                        item["timestamp"],
                        item["row_number"],
                    ),
                )
                max_drawdown = _max_drawdown_r([
                    item["r_multiple"] for item in chronological_r
                ])
            else:
                max_drawdown = None

            # Losing streak is computed only when the resolved trade
            # sequence can be ordered reliably.
            all_resolved_have_time = (
                bool(resolved)
                and all(item["timestamp"] is not None for item in resolved)
            )

            if all_resolved_have_time:
                chronological_outcomes = sorted(
                    resolved,
                    key=lambda item: (
                        item["timestamp"],
                        item["row_number"],
                    ),
                )
                max_losing_streak = _max_losing_streak([
                    item["outcome"] for item in chronological_outcomes
                ])
            else:
                max_losing_streak = None

            return {
                "trade_records": len(group),
                "outcome_counts": dict(outcome_counts),
                "resolved_trades": len(resolved),
                "unresolved_or_other_outcomes": len(group) - len(resolved),
                "wins": wins,
                "losses": losses,
                "win_rate_pct": (
                    round(wins / len(resolved) * 100, 2)
                    if resolved else None
                ),
                "records_with_r_multiple": len(r_values),
                "resolved_records_missing_r": len(resolved) - len(r_values),
                "r_coverage_pct": (
                    round(len(r_values) / len(resolved) * 100, 2)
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
                "profit_factor_r": profit_factor,
                "profit_factor_note": profit_factor_note,
                "max_drawdown_r": max_drawdown,
                "drawdown_chronology_reliable": all_scored_have_time,
                "max_consecutive_losses": max_losing_streak,
                "losing_streak_chronology_reliable": all_resolved_have_time,
                "average_reward_risk_ratio": (
                    round(sum(rr_values) / len(rr_values), 3)
                    if rr_values else None
                ),
                "average_bars_held": (
                    round(sum(bars) / len(bars), 2)
                    if bars else None
                ),
                "costs_included": False,
                "limitations": [
                    "R-metrics use recorded values only.",
                    "Drawdown is measured in cumulative R, not account equity.",
                    "Missing R-values are excluded, not treated as zero.",
                    "Drawdown and losing streak require reliable timestamps.",
                    "Reward/risk ratio uses entry, SL and TP prices when available.",
                ],
            }

        overall = summarize(normalized)

        strategies = sorted({
            item["strategy"] for item in normalized
        })

        by_strategy = {
            strategy: summarize([
                item for item in normalized
                if item["strategy"] == strategy
            ])
            for strategy in strategies
        }

        return _report(
            "completed",
            "Risk metrics calculated from existing recorded trades.",
            research_completed=True,
            command=command,
            source=_safe_relative_path(path),
            overall=overall,
            by_strategy=by_strategy,
            data_quality={
                "total_csv_rows": len(raw_rows),
                "records_with_timestamp": sum(
                    item["timestamp"] is not None for item in normalized
                ),
                "records_without_timestamp": sum(
                    item["timestamp"] is None for item in normalized
                ),
                "r_multiple_column_available": "r_multiple" in headers,
                "costs_included": False,
            },
            notes=[
                "Historical performance does not guarantee future results.",
                "Costs and slippage are not included unless reflected in the source values.",
                "This report is for research, not automatic risk approval.",
            ],
        )

    def run(self, command: str = "") -> dict[str, Any]:
        return self.analyze_existing_trades(command=command)


if __name__ == "__main__":
    import json

    print(json.dumps(
        RiskResearch().analyze_existing_trades(),
        indent=2,
        ensure_ascii=False,
        allow_nan=False,
    ))
