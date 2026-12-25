"""
Deep Research Lab — Research Evaluator

Evaluates research reports for:
- Completion and data quality
- Evidence source identification
- Sample sufficiency
- Performance metrics
- Data limitations
- Out-of-sample validation
- Transaction-cost coverage

Safety:
- No trading signals.
- No backtest execution.
- No strategy modification.
- No live-trading approval.
"""

from __future__ import annotations

import math
from typing import Any


class ResearchEvaluator:

    MINIMUM_SAMPLE_FOR_BASIC_REVIEW = 30
    PREFERRED_SAMPLE_FOR_STRONGER_REVIEW = 100

    FAILED_STATUSES = {
        "error",
        "failed",
        "blocked",
        "data_unavailable",
        "invalid_data",
        "invalid_event_data",
        "read_error",
        "insufficient_data",
        "invalid_report",
        "invalid_parameters",
        "not_found",
    }

    PARTIAL_STATUSES = {
        "completed_with_gaps",
        "completed_with_blockers",
        "completed_with_cautions",
        "insufficient_evidence",
    }

    @staticmethod
    def _is_number(value: Any) -> bool:

        if isinstance(value, bool):
            return False

        try:
            number = float(value)

            return (
                math.isfinite(number)
            )

        except (
            TypeError,
            ValueError,
            OverflowError,
        ):
            return False

    @staticmethod
    def _to_int(value: Any) -> int | None:
        if not ResearchEvaluator._is_number(value):
            return None
        number = float(value)
        return int(round(number))

    @staticmethod
    def _as_dict(value: Any) -> dict[str, Any]:

        return (
            value
            if isinstance(value, dict)
            else {}
        )

    @staticmethod
    def _as_list(value: Any) -> list:

        return (
            value
            if isinstance(value, list)
            else []
        )

    # ========================================================
    # SOURCE DETECTION
    # ========================================================

    def _identify_sources(
        self,
        report: dict[str, Any],
    ) -> list[str]:

        source_fields = (
            "source",
            "source_file",
            "source_path",
            "data_source",
            "candles_file",
            "events_file",
            "candle_source",
            "event_source",
            "source_dataset",
        )

        sources = []

        for key in source_fields:

            value = report.get(key)

            if (
                isinstance(value, str)
                and value.strip()
                and value not in sources
            ):
                sources.append(value.strip())

        # Nested source information
        for section_name in (
            "overall",
            "summary",
            "existing_csv_analysis",
        ):

            section = self._as_dict(
                report.get(section_name)
            )

            if section_name == "existing_csv_analysis":
                if section.get("file_available") is False:
                    continue
                if (
                    "smc_records" in section
                    and self._is_number(section.get("smc_records"))
                    and float(section.get("smc_records")) == 0
                ):
                    continue

            for key in source_fields:

                value = section.get(key)

                if (
                    isinstance(value, str)
                    and value.strip()
                    and value.strip() not in sources
                ):
                    sources.append(value.strip())

        return sources

    # ========================================================
    # SAMPLE SIZE DETECTION
    # ========================================================

    def _identify_sample_size(
        self,
        report: dict[str, Any],
    ) -> int | None:

        sample_keys = (
            "smc_records",
            "resolved_trades",
            "events_analyzed",
            "records_analyzed",
            "trade_records",
            "total_records",
            "candles_analyzed",
            "candles_available",
            "sample_size",
        )

        sections = [
            report,
            self._as_dict(report.get("overall")),
            self._as_dict(report.get("summary")),
            self._as_dict(
                report.get("existing_csv_analysis")
            ),
        ]

        for section in sections:

            for key in sample_keys:

                value = section.get(key)

                if not self._is_number(value):
                    continue

                number = float(value)

                if (
                    number >= 0
                    and number.is_integer()
                ):
                    return int(number)

        strategy_counts = self._as_dict(
            report.get("strategy_counts")
        )
        if strategy_counts:
            numeric_counts = [
                int(float(v))
                for v in strategy_counts.values()
                if self._is_number(v)
                and float(v) >= 0
                and float(v).is_integer()
            ]
            if numeric_counts:
                return sum(numeric_counts)

        return None

    # ========================================================
    # METRIC DETECTION
    # ========================================================

    def _identify_metrics(
        self,
        report: dict[str, Any],
    ) -> dict[str, Any]:

        metric_keys = (
            "win_rate_pct",
            "net_r",
            "average_r",
            "profit_factor",
            "profit_factor_r",
            "max_drawdown_r",
            "max_drawdown_pct",
            "expectancy_r",
            "total_trades",
            "winning_trades",
            "losing_trades",
            "smc_net_r",
            "smc_average_r",
        )

        metrics = {}

        for section_name in (
            "overall",
            "metrics",
            "summary",
            "existing_csv_analysis",
        ):

            section = self._as_dict(
                report.get(section_name)
            )

            for key in metric_keys:

                value = section.get(key)

                if (
                    key not in metrics
                    and self._is_number(value)
                ):
                    metrics[key] = value

        for key in metric_keys:

            value = report.get(key)

            if (
                key not in metrics
                and self._is_number(value)
            ):
                metrics[key] = value

        if not metrics:
            by_strategy = self._as_dict(
                report.get("csv_results_by_strategy")
            )
            valid_strats = [
                (strat_name, self._as_dict(strat_data))
                for strat_name, strat_data in by_strategy.items()
                if isinstance(strat_data, dict)
            ]
            single_strat = len(valid_strats) == 1
            for strat_name, strat_data in valid_strats:
                for key in metric_keys:
                    value = strat_data.get(key)
                    if not self._is_number(value):
                        continue
                    out_key = (
                        key
                        if single_strat
                        else f"{str(strat_name).lower()}_{key}"
                    )
                    if out_key not in metrics:
                        metrics[out_key] = value

        return metrics

    def _identify_boolean_flag(
        self,
        report: dict[str, Any],
        keys: tuple[str, ...],
    ) -> bool | None:
        """Read a boolean research flag from top-level or nested sections."""
        for key in keys:
            val = report.get(key)
            if isinstance(val, bool):
                return val

        nested_values: list[bool] = []
        for section_name in (
            "overall",
            "summary",
            "data_quality",
            "existing_csv_analysis",
            "previous_threshold_experiments",
            "previous_stability_analysis",
            "previous_smc_threshold_research",
            "previous_smc_stability_research",
        ):
            section = self._as_dict(report.get(section_name))
            for key in keys:
                val = section.get(key)
                if isinstance(val, bool):
                    nested_values.append(val)

        if not nested_values:
            return None
        if all(nested_values):
            return True
        return False

    # ========================================================
    # LIMITATION DETECTION
    # ========================================================

    def _identify_limitations(
        self,
        report: dict[str, Any],
    ) -> list[str]:

        limitations = []

        for key in (
            "limitations",
            "notes",
            "warnings",
        ):

            values = report.get(key)

            if isinstance(values, list):

                limitations.extend(
                    str(value)
                    for value in values
                    if value
                )

            elif isinstance(values, str) and values.strip():

                limitations.append(values.strip())

        return list(dict.fromkeys(limitations))

    # ========================================================
    # EVALUATION
    # ========================================================

    def evaluate(
        self,
        report: dict[str, Any],
        module_name: str = "UNKNOWN",
        command: str = "",
    ) -> dict[str, Any]:

        if (
            not isinstance(report, dict)
            or not report
        ):

            return {
                "module": "RESEARCH_EVALUATOR",
                "status": "insufficient_evidence",
                "research_completed": False,
                "source_module": module_name,
                "assessment": "INSUFFICIENT",
                "score": 0,
                "findings": [],
                "blockers": [
                    "No usable research report was provided."
                ],
                "recommendations": [
                    "Provide the actual report from the relevant research module."
                ],
                "live_trading_approved": False,
                "strategy_changed": False,
                "trading_enabled": False,
                "orders_sent": 0,
            }

        findings = []
        blockers = []
        recommendations = []

        score = 0

        status = str(
            report.get("status", "")
        ).strip().lower()

        research_completed = report.get(
            "research_completed"
        )

        # ----------------------------------------------------
        # 1. COMPLETION STATUS
        # ----------------------------------------------------

        if status in self.FAILED_STATUSES:

            blockers.append(
                f"Source module status is {status}."
            )

        elif research_completed is not True:

            blockers.append(
                "Research completion has not been established."
            )

        elif status in self.PARTIAL_STATUSES:

            score += 10

            findings.append(
                "The module completed partially, but its report "
                "contains gaps or cautions."
            )

            recommendations.append(
                "Resolve the reported data gaps before treating "
                "the findings as complete."
            )

        else:

            score += 20

            findings.append(
                "The source module reports completed research."
            )

        # ----------------------------------------------------
        # 2. SOURCE IDENTIFICATION
        # ----------------------------------------------------

        sources = self._identify_sources(report)

        if sources:

            score += 15

            findings.append(
                "Research data source(s) identified: "
                + ", ".join(sources)
            )

        else:

            blockers.append(
                "The report does not identify a usable data source."
            )

        # ----------------------------------------------------
        # 3. SAMPLE SIZE
        # ----------------------------------------------------

        sample_count = self._identify_sample_size(
            report
        )

        if sample_count is None:

            blockers.append(
                "A valid sample size could not be established."
            )

        elif sample_count == 0:

            blockers.append(
                "The report contains zero analyzed records."
            )

        elif sample_count >= (
            self.PREFERRED_SAMPLE_FOR_STRONGER_REVIEW
        ):

            score += 20

            findings.append(
                f"Large reported sample: {sample_count} records."
            )

        elif sample_count >= (
            self.MINIMUM_SAMPLE_FOR_BASIC_REVIEW
        ):

            score += 12

            findings.append(
                f"Usable preliminary sample: {sample_count} records."
            )

            recommendations.append(
                "Verify the findings using a separate dataset."
            )

        else:

            score += 5

            findings.append(
                f"Small sample: {sample_count} records."
            )

            recommendations.append(
                "Treat the findings as preliminary because "
                "the sample is small."
            )

        # ----------------------------------------------------
        # 4. MODULE-SPECIFIC DATA QUALITY
        # ----------------------------------------------------

        module_lower = str(
            module_name
        ).lower()

        if "news" in module_lower:

            events_found = report.get(
                "events_found"
            )

            events_analyzed = report.get(
                "events_analyzed"
            )

            events_skipped = report.get(
                "events_skipped"
            )

            found_i = self._to_int(events_found)
            analyzed_i = self._to_int(events_analyzed)
            skipped_i = self._to_int(events_skipped)

            if (
                found_i is not None
                and analyzed_i is not None
                and skipped_i is not None
            ):

                findings.append(
                    "News event coverage: "
                    f"{analyzed_i} analyzed out of "
                    f"{found_i} found; "
                    f"{skipped_i} skipped."
                )

                if skipped_i > 0:

                    recommendations.append(
                        "Review skipped news events and their "
                        "data-coverage reasons."
                    )

                if analyzed_i == 0:

                    blockers.append(
                        "No news events were successfully analyzed."
                    )

            if (
                report.get("event_timestamp_type")
                == "scheduled_release_time"
            ):

                findings.append(
                    "News timestamps represent scheduled release "
                    "times, not verified actual publication times."
                )

                recommendations.append(
                    "Use verified actual publication timestamps "
                    "when available."
                )

            if (
                report.get("both_sides_swept_count") is not None
                or report.get("sell_side_only_count") is not None
            ):

                findings.append(
                    "Liquidity sweep observations are descriptive "
                    "and do not establish news causation."
                )

        if "backtest" in module_lower:

            if report.get("backtest_rerun") is True:

                findings.append(
                    "The report indicates that a backtest was rerun."
                )

            else:

                findings.append(
                    "Existing historical results were reused; "
                    "no new backtest run is reported."
                )

        # ----------------------------------------------------
        # 5. PERFORMANCE METRICS
        # ----------------------------------------------------

        metrics = self._identify_metrics(report)

        if metrics:

            score += 15

            findings.append(
                "Numerical metrics available: "
                + ", ".join(sorted(metrics.keys()))
            )

            # Negative results are valid research findings.
            # They do not reduce evidence-quality score.

            if (
                "net_r" in metrics
                and float(metrics["net_r"]) < 0
            ):

                findings.append(
                    "Recorded net R is negative. This is a "
                    "performance finding, not a data-quality failure."
                )

            pf_value = metrics.get(
                "profit_factor",
                metrics.get("profit_factor_r"),
            )
            if (
                pf_value is not None
                and float(pf_value) < 1
            ):

                findings.append(
                    "Reported profit factor is below 1."
                )

        else:

            findings.append(
                "No standard numerical performance metrics "
                "were identified."
            )

            recommendations.append(
                "Include suitable numerical metrics where "
                "the research module supports them."
            )

        # ----------------------------------------------------
        # 6. LIMITATIONS
        # ----------------------------------------------------

        limitations = self._identify_limitations(
            report
        )

        if limitations:

            score += 10

            findings.append(
                f"{len(limitations)} limitation(s) or caveat(s) "
                "are documented."
            )

        else:

            recommendations.append(
                "Document assumptions, data limitations, "
                "unresolved outcomes and research caveats."
            )

        # ----------------------------------------------------
        # 7. OUT-OF-SAMPLE VALIDATION
        # ----------------------------------------------------

        out_of_sample = self._identify_boolean_flag(
            report,
            ("independent_out_of_sample", "independent_out_of_sample_test"),
        )

        if out_of_sample is True:

            score += 10

            findings.append(
                "Independent out-of-sample validation is explicitly "
                "reported."
            )

        else:

            findings.append(
                "Independent out-of-sample validation is not established."
            )

            recommendations.append(
                "Validate proposed improvements on data that was "
                "not used to develop or select the candidate."
            )

        # ----------------------------------------------------
        # 8. TRANSACTION COSTS
        # ----------------------------------------------------

        costs_included = self._identify_boolean_flag(
            report,
            ("costs_included", "costs_and_slippage_included"),
        )

        if costs_included is True:

            score += 10

            findings.append(
                "Transaction costs are explicitly reported as included."
            )

        else:

            findings.append(
                "Transaction-cost inclusion has not been established."
            )

            recommendations.append(
                "Evaluate spread, commission, slippage and financing "
                "costs before drawing profitability conclusions."
            )

        # ----------------------------------------------------
        # 9. FINAL ASSESSMENT
        # ----------------------------------------------------

        score = min(score, 100)

        if blockers:

            assessment = "INSUFFICIENT"
            final_status = "completed_with_blockers"

        elif (
            score >= 80
            and out_of_sample is True
            and costs_included is True
        ):

            assessment = "STRONGER_EVIDENCE"
            final_status = "completed"

        elif score >= 55:

            assessment = "LIMITED"
            final_status = "completed_with_cautions"

        else:

            assessment = "PRELIMINARY"
            final_status = "completed_with_cautions"

        recommendations = list(
            dict.fromkeys(recommendations)
        )

        # ----------------------------------------------------
        # FINAL REPORT
        # ----------------------------------------------------

        return {

            "module": "RESEARCH_EVALUATOR",

            "status": final_status,

            "research_completed": True,

            "source_module": module_name,

            "command": command,

            "source_status": status,

            "assessment": assessment,

            "score": score,

            "findings": findings,

            "blockers": blockers,

            "recommendations": recommendations,

            "identified_sources": sources,

            "sample_size": sample_count,

            "metrics_identified": metrics,

            "limitations_identified": limitations,

            "independent_out_of_sample": (
                out_of_sample is True
            ),

            "transaction_costs_included": (
                costs_included is True
            ),

            "live_trading_approved": False,

            "strategy_changed": False,

            "trading_enabled": False,

            "orders_sent": 0,

            "warning": (
                "This is a rule-based research-quality assessment. "
                "It is not proof of profitability, statistical "
                "significance or permission to trade."
            ),
        }

    # ========================================================
    # COORDINATOR ENTRY POINT
    # ========================================================

    def run(
        self,
        command: str = "",
        report: dict[str, Any] | None = None,
        module_name: str = "UNKNOWN",
    ) -> dict[str, Any]:

        if report is None:

            return {
                "module": "RESEARCH_EVALUATOR",
                "status": "awaiting_report",
                "research_completed": False,
                "command": command,
                "message": (
                    "Provide a research module's actual report "
                    "to evaluate its evidence."
                ),
                "live_trading_approved": False,
                "trading_enabled": False,
                "orders_sent": 0,
            }

        return self.evaluate(
            report=report,
            module_name=module_name,
            command=command,
        )


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    import json

    evaluator = ResearchEvaluator()

    # Existing AMD historical data example.
    # This is a read-only evaluator test.
    example_report = {

        "module": "BACKTEST_ANALYSIS",

        "status": "completed",

        "research_completed": True,

        "source": "manager/backtest_trades.csv",

        "trade_records": 388,

        "resolved_trades": 385,

        "overall": {
            "win_rate_pct": 35.84,
            "net_r": -40.0,
            "average_r": -0.1039,
            "profit_factor": 0.838,
        },

        "costs_included": False,

        "limitations": [
            "Historical sample only.",
            "Transaction costs and slippage excluded.",
            "Three ambiguous outcomes.",
        ],

        "independent_out_of_sample": False,

        "backtest_rerun": False,
    }

    result = evaluator.evaluate(
        report=example_report,
        module_name="BACKTEST_ANALYSIS",
        command="evaluate existing AMD backtest",
    )

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False,
        default=str,
    ))