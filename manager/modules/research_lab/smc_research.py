
"""
Deep Research Lab — SMC Research

Analyzes existing SMC records and saved threshold experiments.

Safety:
- Does not generate SMC signals.
- Does not rerun historical backtests.
- Does not place orders.
- Does not modify the production SMC engine.
"""

from __future__ import annotations

import csv
import math
from collections import Counter
from pathlib import Path
from typing import Any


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


def _normalize_outcome(value: Any) -> str:
    label = str(value or "").strip().upper()
    if not label:
        return "UNKNOWN"
    return OUTCOME_ALIASES.get(label, label)


# Previously completed results supplied in the project history.
# Same XAUUSDm M5, 5,000-candle dataset.
# Preserve these results; do not represent them as new tests.
EXISTING_THRESHOLD_RESULTS = [
    {
        "threshold": 30,
        "trade_records": 501,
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
        "trade_records": 151,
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
        "trade_records": 144,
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
        "trade_records": 0,
        "tp": 0,
        "sl": 0,
        "ambiguous": 0,
        "unresolved": 0,
        "win_rate_pct": None,
        "net_r": None,
        "average_r": None,
    },
]

EXISTING_STABILITY_RESULTS = [
    {
        "threshold": 30,
        "period_1_net_r": -18.0,
        "period_2_net_r": -19.0,
        "period_3_net_r": -6.0,
    },
    {
        "threshold": 40,
        "period_1_net_r": -8.0,
        "period_2_net_r": -9.0,
        "period_3_net_r": 2.0,
    },
    {
        "threshold": 50,
        "period_1_net_r": -11.0,
        "period_2_net_r": -9.0,
        "period_3_net_r": 2.0,
    },
    {
        "threshold": 60,
        "period_1_net_r": 0.0,
        "period_2_net_r": 0.0,
        "period_3_net_r": 0.0,
    },
]


def _report(
    status: str,
    message: str,
    *,
    research_completed: bool = False,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "module": "SMC_RESEARCH",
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


def _finite_number(value: Any) -> float | None:
    if value is None or not str(value).strip():
        return None

    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


class SMCResearch:
    """Analyze saved SMC research without rerunning backtests."""

    def analyze_existing_results(
        self,
        command: str = "",
        data_path: str | Path | None = None,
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

        csv_summary: dict[str, Any] = {
            "source": _safe_relative_path(path),
            "file_available": path.is_file(),
            "total_records": 0,
            "strategy_counts": {},
            "smc_records": 0,
            "smc_outcomes": {},
            "smc_valid_r_records": 0,
            "smc_net_r": None,
            "smc_average_r": None,
            "costs_included": False,
        }

        limitations = [
            "Threshold experiments are historical results, not newly run tests.",
            "Threshold experiments used the same historical dataset and are not independent out-of-sample evidence.",
            "Trading costs and slippage were not included in the saved threshold results.",
            "Historical performance does not guarantee future results.",
            "No production threshold or SMC strategy rule is changed by this module.",
        ]

        if path.is_file():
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

                    required = {"strategy", "outcome"}
                    missing = required - set(headers)

                    if missing:
                        return _report(
                            "invalid_data",
                            "Required CSV columns are missing: "
                            + ", ".join(sorted(missing)),
                            source=_safe_relative_path(path),
                        )

                    strategy_key = headers["strategy"]
                    outcome_key = headers["outcome"]
                    r_key = headers.get("r_multiple")

                    strategy_counts: Counter[str] = Counter()
                    smc_outcomes: Counter[str] = Counter()
                    smc_r_values: list[float] = []
                    total_records = 0
                    smc_records = 0
                    invalid_rows = 0

                    for row in reader:
                        total_records += 1

                        strategy = (
                            str(row.get(strategy_key, "") or "")
                            .strip()
                            .upper()
                            or "UNKNOWN"
                        )
                        outcome = _normalize_outcome(
                            row.get(outcome_key, "")
                        )

                        strategy_counts[strategy] += 1

                        if strategy != "SMC":
                            continue

                        smc_records += 1
                        smc_outcomes[outcome] += 1

                        # Only recorded R values from resolved outcomes
                        # are eligible for performance aggregation.
                        if outcome in RESOLVED_OUTCOMES and r_key:
                            value = _finite_number(row.get(r_key, ""))

                            if value is not None:
                                smc_r_values.append(value)
                            else:
                                invalid_rows += 1

                    net_r = sum(smc_r_values)

                    csv_summary.update({
                        "total_records": total_records,
                        "strategy_counts": dict(strategy_counts),
                        "smc_records": smc_records,
                        "smc_outcomes": dict(smc_outcomes),
                        "smc_valid_r_records": len(smc_r_values),
                        "smc_net_r": (
                            round(net_r, 3)
                            if smc_r_values else None
                        ),
                        "smc_average_r": (
                            round(net_r / len(smc_r_values), 4)
                            if smc_r_values else None
                        ),
                        "smc_r_records_missing_or_invalid": invalid_rows,
                        "r_multiple_column_available": r_key is not None,
                    })

                    if smc_records == 0:
                        csv_summary["interpretation"] = (
                            "No SMC trade records exist in this CSV. "
                            "This dataset cannot establish SMC performance."
                        )
                    elif not smc_r_values:
                        csv_summary["interpretation"] = (
                            "SMC records exist, but no valid R values were "
                            "available for R-based performance analysis."
                        )
                    else:
                        csv_summary["interpretation"] = (
                            "Descriptive metrics calculated from recorded "
                            "SMC R values only; costs may be absent."
                        )

            except (OSError, csv.Error, UnicodeError, ValueError) as exc:
                return _report(
                    "read_error",
                    f"Could not read existing backtest CSV: {exc}",
                    source=_safe_relative_path(path),
                )
        else:
            csv_summary["interpretation"] = (
                "The CSV is unavailable. Saved threshold results below "
                "remain historical records and are not recalculated."
            )
            limitations.append(
                "The current backtest CSV was not found; live CSV analysis was skipped."
            )

        # Keep the saved results unchanged (never mutate globals in place)
        # and clearly label the sample on each copied item.
        # A zero-trade experiment is not a zero-return performance result.
        threshold_interpretation = {
            30: "Negative recorded net R; not profitable in this sample.",
            40: "Negative recorded net R; not profitable in this sample.",
            50: "Negative recorded net R; not profitable in this sample.",
            60: (
                "No trades were recorded; performance is not assessable. "
                "Do not interpret this as a profitable zero drawdown result."
            ),
        }

        threshold_results = []
        for saved in EXISTING_THRESHOLD_RESULTS:
            item = dict(saved)
            item["evidence_type"] = "previously_saved_result"
            item["interpretation"] = threshold_interpretation[
                item["threshold"]
            ]
            threshold_results.append(item)

        return _report(
            "completed_with_gaps",
            "Existing SMC records and saved threshold experiments were reviewed.",
            research_completed=True,
            command=command,
            existing_csv_analysis=csv_summary,
            previous_threshold_experiments={
                "dataset": "XAUUSDm M5, 5000 candles",
                "results": threshold_results,
                "new_backtest_run": False,
                "costs_included": False,
            },
            previous_stability_analysis={
                "results": [dict(item) for item in EXISTING_STABILITY_RESULTS],
                "independent_out_of_sample": False,
                "interpretation": (
                    "Threshold 30 was negative in all three periods. "
                    "Thresholds 40 and 50 were negative in the first two "
                    "periods and positive in the third. These are splits "
                    "of the same historical dataset, not independent OOS proof."
                ),
            },
            conclusion=(
                "None of the tested thresholds showed consistently positive "
                "results across all three recorded periods. Do not change "
                "the production SMC threshold based on these results alone."
            ),
            limitations=limitations,
        )

    def run(self, command: str = "") -> dict[str, Any]:
        return self.analyze_existing_results(command=command)


if __name__ == "__main__":
    import json

    print(json.dumps(
        SMCResearch().analyze_existing_results(),
        indent=2,
        ensure_ascii=False,
        allow_nan=False,
    ))
