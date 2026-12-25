
"""
Deep Research Lab — Strategy Research

Analyzes existing AMD backtest records and previously saved SMC
research results.

Safety:
- Reads existing CSV records only.
- Does not generate signals or rerun backtests.
- Does not place orders.
- Does not change production strategy settings.
- Does not claim strategy superiority without comparable evidence.
"""

from __future__ import annotations

import csv
import math
from collections import Counter
from pathlib import Path
from typing import Any, Optional


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CSV = PROJECT_ROOT / "manager" / "backtest_trades.csv"


# Previously recorded SMC experiments. These are not new calculations.
EXISTING_SMC_THRESHOLD_RESULTS = [
    {
        "threshold": 30,
        "records": 501,
        "tp": 153,
        "sl": 345,
        "ambiguous": 0,
        "unresolved": 3,
        "win_rate_pct": 30.72,
        "net_r": -39.0,
        "average_r": -0.078,
    },
    {
        "threshold": 40,
        "records": 151,
        "tp": 45,
        "sl": 104,
        "ambiguous": 0,
        "unresolved": 2,
        "win_rate_pct": 30.20,
        "net_r": -14.0,
        "average_r": -0.094,
    },
    {
        "threshold": 50,
        "records": 144,
        "tp": 42,
        "sl": 101,
        "ambiguous": 0,
        "unresolved": 1,
        "win_rate_pct": 29.37,
        "net_r": -17.0,
        "average_r": -0.119,
    },
    {
        "threshold": 60,
        "records": 0,
        "tp": 0,
        "sl": 0,
        "ambiguous": 0,
        "unresolved": 0,
        "win_rate_pct": None,
        "net_r": 0.0,
        "average_r": None,
    },
]

EXISTING_SMC_STABILITY_RESULTS = [
    {"threshold": 30, "period_net_r": [-18.0, -19.0, -6.0]},
    {"threshold": 40, "period_net_r": [-8.0, -9.0, 2.0]},
    {"threshold": 50, "period_net_r": [-11.0, -9.0, 2.0]},
    {"threshold": 60, "period_net_r": [0.0, 0.0, 0.0]},
]

RESOLVED_OUTCOMES = {"TP", "SL"}
OUTCOME_ALIASES = {
    "TAKE_PROFIT": "TP",
    "TAKE PROFIT": "TP",
    "STOP_LOSS": "SL",
    "STOP LOSS": "SL",
}


def _number(value: Any) -> Optional[float]:
    """Convert to finite float; invalid values become None."""
    if value is None or not str(value).strip():
        return None

    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _error(status: str, message: str) -> dict[str, Any]:
    return {
        "module": "STRATEGY_RESEARCH",
        "status": status,
        "research_completed": False,
        "message": message,
        "backtest_rerun": False,
        "strategy_changed": False,
        "trading_enabled": False,
        "orders_sent": 0,
    }


def _summarize_strategy(
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Summarize recorded outcomes and R-multiples."""

    outcome_counts = Counter(row["outcome"] for row in rows)

    resolved = [
        row for row in rows
        if row["outcome"] in RESOLVED_OUTCOMES
    ]

    wins = sum(row["outcome"] == "TP" for row in resolved)
    losses = sum(row["outcome"] == "SL" for row in resolved)

    r_values = [
        row["r_multiple"]
        for row in resolved
        if row["r_multiple"] is not None
    ]

    positive_r = [value for value in r_values if value > 0]
    negative_r = [value for value in r_values if value < 0]

    gross_profit_r = sum(positive_r)
    gross_loss_r = abs(sum(negative_r))

    if gross_loss_r > 0:
        profit_factor = round(gross_profit_r / gross_loss_r, 3)
        profit_factor_note = "Calculated from recorded positive and negative R."
    elif gross_profit_r > 0:
        profit_factor = None
        profit_factor_note = (
            "No negative R is recorded; profit factor is undefined "
            "or infinite, not zero."
        )
    else:
        profit_factor = None
        profit_factor_note = (
            "Insufficient positive/negative R data to calculate "
            "profit factor."
        )

    unresolved_count = sum(
        count
        for outcome, count in outcome_counts.items()
        if outcome not in RESOLVED_OUTCOMES
    )

    return {
        "trade_records": len(rows),
        "outcome_counts": dict(outcome_counts),
        "resolved_trades": len(resolved),
        "unresolved_or_unrecognized_trades": unresolved_count,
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
        "gross_profit_r": (
            round(gross_profit_r, 3) if r_values else None
        ),
        "gross_loss_r": (
            round(gross_loss_r, 3) if r_values else None
        ),
        "profit_factor_r": profit_factor,
        "profit_factor_note": profit_factor_note,
        "costs_included": False,
    }


class StrategyResearch:
    """Analyze existing AMD records and saved SMC research results."""

    def analyze_existing_results(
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
            return _error("invalid_path", str(exc))

        # Restrict access to files inside the project folder.
        try:
            if not path.is_relative_to(project_root):
                return _error(
                    "blocked",
                    "Data file is outside the project folder.",
                )
        except (OSError, RuntimeError, ValueError) as exc:
            return _error("invalid_path", str(exc))

        if not path.is_file():
            return _error(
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
                    return _error(
                        "invalid_data",
                        "Required columns missing: "
                        + ", ".join(sorted(missing)),
                    )

                raw_rows = list(reader)

        except (OSError, csv.Error, UnicodeError) as exc:
            return _error("read_error", str(exc))

        if not raw_rows:
            return {
                "module": "STRATEGY_RESEARCH",
                "status": "no_records",
                "research_completed": False,
                "message": "The backtest file contains no records.",
                "previous_smc_threshold_research": (
                    EXISTING_SMC_THRESHOLD_RESULTS
                ),
                "previous_smc_stability_research": (
                    EXISTING_SMC_STABILITY_RESULTS
                ),
                "backtest_rerun": False,
                "strategy_changed": False,
                "trading_enabled": False,
                "orders_sent": 0,
            }

        def get_field(row: dict[str, Any], name: str) -> Any:
            key = headers.get(name)
            return row.get(key) if key else None

        groups: dict[str, list[dict[str, Any]]] = {
            "AMD": [],
            "SMC": [],
        }
        all_strategies: Counter[str] = Counter()

        for raw in raw_rows:
            strategy = (
                str(get_field(raw, "strategy") or "")
                .strip().upper()
                or "UNKNOWN"
            )
            outcome = (
                str(get_field(raw, "outcome") or "")
                .strip().upper()
                or "UNKNOWN"
            )
            outcome = OUTCOME_ALIASES.get(outcome, outcome)

            record = {
                "outcome": outcome,
                "r_multiple": _number(
                    get_field(raw, "r_multiple")
                ),
            }

            all_strategies[strategy] += 1

            if strategy in groups:
                groups[strategy].append(record)

        by_strategy = {
            name: _summarize_strategy(records)
            for name, records in groups.items()
            if records
        }

        amd_available = bool(groups["AMD"])
        smc_csv_available = bool(groups["SMC"])
        both_in_csv = amd_available and smc_csv_available

        if both_in_csv:
            csv_conclusion = (
                "AMD and SMC records both exist in this CSV. "
                "Their metrics can be displayed together, but a fair "
                "comparison still requires matching symbols, periods, "
                "cost assumptions and execution rules."
            )
        elif amd_available:
            csv_conclusion = (
                "AMD records exist, but SMC records are absent from this "
                "CSV. A direct comparison from this CSV is incomplete."
            )
        elif smc_csv_available:
            csv_conclusion = (
                "SMC records exist, but AMD records are absent from this "
                "CSV. A direct comparison from this CSV is incomplete."
            )
        else:
            csv_conclusion = (
                "No AMD or SMC records were found in this CSV."
            )

        negative_thresholds = [
            item["threshold"]
            for item in EXISTING_SMC_THRESHOLD_RESULTS
            if item["records"] > 0 and item["net_r"] < 0
        ]

        smc_conclusion = (
            "Previously saved SMC threshold experiments with negative "
            f"net R: {negative_thresholds}. Threshold 60 generated no "
            "trades, so its performance cannot be assessed. Costs and "
            "slippage were excluded. These findings do not establish "
            "that AMD or SMC is superior."
        )

        if both_in_csv:
            comparison_note = (
                "Both strategies appear in the CSV, but symbol, date "
                "range, execution assumptions and cost coverage must be "
                "verified before ranking them. Saved SMC experiments "
                "remain separate from the CSV comparison."
            )
        else:
            comparison_note = (
                "The CSV does not contain both AMD and SMC records. "
                "Saved SMC experiments are shown separately and do not "
                "replace missing strategy records. A fully comparable "
                "AMD-versus-SMC evaluation remains incomplete."
            )

        return {
            "module": "STRATEGY_RESEARCH",
            "status": (
                "completed"
                if both_in_csv
                else "completed_with_gaps"
            ),
            "research_completed": True,
            "command": command,
            "source": str(path.relative_to(project_root)),
            "total_records": len(raw_rows),
            "strategy_counts": dict(all_strategies),

            "csv_results_by_strategy": by_strategy,
            "csv_comparison": {
                "amd_records_available": amd_available,
                "smc_records_available": smc_csv_available,
                "direct_comparison_complete": both_in_csv,
                "conclusion": csv_conclusion,
            },

            "previous_smc_threshold_research": {
                "dataset": "XAUUSDm M5, 5000 candles",
                "source_type": "Previously recorded experiment",
                "results": EXISTING_SMC_THRESHOLD_RESULTS,
                "costs_and_slippage_included": False,
                "conclusion": smc_conclusion,
            },

            "previous_smc_stability_research": {
                "dataset": "Same historical research dataset",
                "source_type": "Previously recorded period splits",
                "results": EXISTING_SMC_STABILITY_RESULTS,
                "independent_out_of_sample_test": False,
                "conclusion": (
                    "Period splits are diagnostic evidence, not "
                    "independent out-of-sample proof. Costs and "
                    "slippage were excluded."
                ),
            },

            "overall_comparison": {
                "direct_same_dataset_comparison_complete": False,
                "note": comparison_note,
                "strategy_superiority_established": False,
            },

            "backtest_rerun": False,
            "strategy_changed": False,
            "trading_enabled": False,
            "orders_sent": 0,
            "research_only": True,

            "limitations": [
                "CSV statistics use existing records only.",
                "Saved SMC experiments are not newly calculated.",
                "Saved SMC experiments used XAUUSDm M5 with 5000 candles.",
                "AMD and SMC comparability has not been independently verified.",
                "Costs and slippage were excluded from saved research.",
                "Period splits are not independent out-of-sample validation.",
                "Historical results do not guarantee future performance.",
            ],
        }

    def run(self, command: str = "") -> dict[str, Any]:
        """Entry point for Command Dispatcher integration."""
        return self.analyze_existing_results(command=command)


if __name__ == "__main__":
    import json

    result = StrategyResearch().analyze_existing_results(
        command="Standalone strategy research"
    )

    print(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
        )
    )
