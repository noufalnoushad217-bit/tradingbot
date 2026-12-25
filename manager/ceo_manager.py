"""
NOUFAL'S CEO MANAGER
====================

ROLE:
    Central supervisory and validation department.

IMPORTANT:
    - CEO Manager does NOT generate trading signals.
    - CEO Manager does NOT execute MT5 orders.
    - CEO Manager does NOT blindly trust module signals.
    - CEO Manager receives module reports.
    - CEO Manager validates the analysis/evidence behind those reports.
    - CEO Manager detects conflicts, invalid reports and missing data.
    - CEO Manager decides whether trading approval should be:
          APPROVED
          BLOCKED
          WAIT
          WARNING

FLOW:
    AMD ENGINE ────────┐
    SMC ENGINE ────────┤
    MARKET ANALYSIS ───┤
    NEWS ──────────────┤
    LIQUIDITY ─────────┤
                       ↓
                 CEO MANAGER
                       ↓
              VALIDATION / AUDIT
                       ↓
              SUPERVISORY DECISION
                       ↓
                EXECUTION ENGINE
                       ↓
                      MT5

The Manager is the supervisor.
It is NOT the trader.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from math import isfinite
import os
from typing import Any, Dict, Optional, List


# ============================================================
# MODULE GROUPS
# ============================================================

PRIMARY_STRATEGIES = {
    "AMD",
    "SMC",
    "SR_SHIFT",
    "EMA_PULL12",
}

CONTEXT_MODULES = {
    "MARKET",
    "MARKET_ANALYSIS",
    "NEWS",
    "LIQUIDITY",
}


# ============================================================
# VALID VALUES
# ============================================================

VALID_DIRECTIONS = {
    "BUY",
    "SELL",
    "WAIT",
    "NONE",
    "",
}

VALID_APPROVALS = {
    "APPROVED",
    "BLOCKED",
    "WAIT",
    "WARNING",
}


# ============================================================
# CEO DECISION REPORT
# ============================================================

@dataclass
class CEODecision:
    status: str
    decision: str
    approved_for_execution: bool
    reason: str
    timestamp: str
    strategy_reports: Dict[str, Dict[str, Any]]
    context_reports: Dict[str, Dict[str, Any]]
    warnings: List[str]
    errors: List[str]
    conflicts: List[str]
    selected_strategy: Optional[str] = None
    selected_direction: Optional[str] = None
    confidence: float = 0.0
    symbol: Optional[str] = None
    entry: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ============================================================
# CEO MANAGER
# ============================================================

class CEOManager:
    def __init__(self, hybrid_demo_gate_enabled: Optional[bool] = None):
        self.reports: Dict[str, Dict[str, Any]] = {}
        self.warnings: List[str] = []
        self.errors: List[str] = []
        self.conflicts: List[str] = []
        self.last_decision: Optional[CEODecision] = None
        if hybrid_demo_gate_enabled is None:
            env_val = str(os.environ.get("NOUFAL_CEO_HYBRID_GATE", "1")).strip().lower()
            self.hybrid_demo_gate_enabled = env_val not in {"0", "false", "no", "off"}
        else:
            self.hybrid_demo_gate_enabled = bool(hybrid_demo_gate_enabled)

    # ========================================================
    # GENERAL HELPERS
    # ========================================================

    @staticmethod
    def _clean_module_name(module_name: Any) -> str:
        if module_name is None:
            return "UNKNOWN"

        name = str(module_name).strip().upper()
        replacements = {
            "AMD_ENGINE": "AMD",
            "SMC_ENGINE": "SMC",
            "SR_SHIFT_ENGINE": "SR_SHIFT",
            "SR_STRUCTURE_SHIFT": "SR_SHIFT",
            "SR_STRUCTURE_SHIFT_ENGINE": "SR_SHIFT",
            "EMA_PULL12_ENGINE": "EMA_PULL12",
            "EMA_12_200": "EMA_PULL12",
            "NOUFAL_EMA_12_200": "EMA_PULL12",
            "MARKET_ENGINE": "MARKET",
            "MARKET_ANALYSIS": "MARKET",
            "MARKET_ANALYSIS_ENGINE": "MARKET",
            "H1_MARKET": "H1_CONTEXT",
            "H1_MARKET_ANALYSIS": "H1_CONTEXT",
            "NEWS_ENGINE": "NEWS",
            "LIQUIDITY_ENGINE": "LIQUIDITY",
        }
        return replacements.get(name, name)

    @staticmethod
    def _as_number(value: Any) -> Optional[float]:
        """Return a finite float, or None for missing/invalid values."""
        if value is None or isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if isfinite(number) else None

    @staticmethod
    def _has_value(report: Dict[str, Any], *keys: str) -> bool:
        return any(key in report and report.get(key) is not None for key in keys)

    # ========================================================
    # REPORT EXTRACTION
    # ========================================================

    def _extract_report(self, report: Any) -> Dict[str, Any]:
        if report is None:
            return {}

        if hasattr(report, "to_dict"):
            try:
                report = report.to_dict()
            except Exception:
                return {}

        # Dataclasses and regular objects without to_dict().
        if not isinstance(report, dict) and hasattr(report, "__dict__"):
            try:
                report = dict(vars(report))
            except Exception:
                return {}

        if not isinstance(report, dict):
            return {}

        nested = report.get("report")
        if isinstance(nested, dict):
            result = dict(nested)
            if "department" in report:
                result["_department"] = report["department"]
            if "status" in report:
                result["_outer_status"] = report["status"]
            return result

        return dict(report)

    # ========================================================
    # DIRECTION EXTRACTION
    # ========================================================

    def _get_direction(self, report: Dict[str, Any]) -> str:
        direction = report.get("direction")
        if direction is None:
            direction = report.get("signal")
        if direction is None:
            direction = report.get("action")
        if direction is None:
            direction = report.get("bias")
        if direction is None:
            return ""

        direction = str(direction).strip().upper()
        if direction in {"LONG", "BULLISH"}:
            return "BUY"
        if direction in {"SHORT", "BEARISH"}:
            return "SELL"
        if direction in {"NEUTRAL", "NO_SIGNAL", "NO TRADE", "NO_TRADE"}:
            return "WAIT"
        if direction in {"", "NONE", "NULL"}:
            return ""
        return direction

    # ========================================================
    # CONFIDENCE
    # ========================================================

    def _get_confidence(self, report: Dict[str, Any]) -> float:
        raw = report.get("confidence", 0.0)
        value = self._as_number(raw)
        if value is None:
            return 0.0

        # Scale fractional 0.0–1.0 confidence (float) to 0–100%.
        # Preserve integer 1 on a 0–100 percentage scale as 1.0% rather than 100.0%.
        if 0.0 < value < 1.0 or (isinstance(raw, float) and value == 1.0):
            value *= 100.0

        return max(0.0, min(100.0, value))

    # ========================================================
    # VALIDITY
    # ========================================================

    def _get_valid(self, report: Dict[str, Any]) -> bool:
        value = report.get("valid", True)
        if isinstance(value, str):
            return value.strip().lower() in {"true", "yes", "valid", "1"}
        return bool(value)

    @staticmethod
    def _is_no_signal(direction: str) -> bool:
        return direction in {"WAIT", "NONE", ""}

    # ========================================================
    # RECEIVE REPORT
    # ========================================================

    def receive_report(self, module_name: str, report: Any) -> Dict[str, Any]:
        module = self._clean_module_name(module_name)
        normalized = self._extract_report(report)

        if not normalized:
            error = f"{module}: empty or invalid report."
            self.errors.append(error)
            self.reports[module] = {
                "_module": module,
                "_valid_report": False,
                "_error": error,
                "_direction": "",
                "_confidence": 0.0,
            }
            return self.reports[module]

        normalized["_module"] = module
        normalized["_direction"] = self._get_direction(normalized)
        normalized["_confidence"] = self._get_confidence(normalized)
        normalized["_valid_report"] = self._get_valid(normalized)
        self.reports[module] = normalized
        return normalized

    # ========================================================
    # STRATEGY REPORT VALIDATION
    # ========================================================

    def validate_strategy_report(
        self,
        module_name: str,
        report: Dict[str, Any],
    ) -> Dict[str, Any]:
        module = self._clean_module_name(module_name)
        result: Dict[str, Any] = {
            "module": module,
            "valid": True,
            "direction": "",
            "confidence": 0.0,
            "warnings": [],
            "errors": [],
            "evidence": [],
        }

        if not report:
            result["valid"] = False
            result["errors"].append("Empty strategy report.")
            return result

        direction = self._get_direction(report)
        confidence = self._get_confidence(report)
        result["direction"] = direction
        result["confidence"] = confidence

        if direction not in VALID_DIRECTIONS:
            result["valid"] = False
            result["errors"].append(f"Unknown direction: {direction}")
            return result

        # IMPORTANT:
        # A module's valid=False flag can mean "no setup currently exists".
        # That is a normal WAIT state, not an execution error. Only an
        # actionable BUY/SELL report must pass trade-signal validation.
        if self._is_no_signal(direction):
            result["valid"] = False
            result["warnings"].append(
                "No actionable signal from this strategy; waiting for a setup."
            )
            if not self._get_valid(report):
                result["warnings"].append(
                    "Module marks this no-signal report as invalid; treated as WAIT, not as a trade."
                )
            return result

        if not self._get_valid(report):
            outer_status = str(report.get("_outer_status") or "").strip().upper()
            result["valid"] = False
            if outer_status == "ANALYSIS":
                result["warnings"].append(
                    "Non-actionable ANALYSIS report marked invalid; treated as WAIT."
                )
                return result
            result["errors"].append(
                "Module marked an actionable BUY/SELL report as invalid."
            )

        if confidence <= 0:
            result["valid"] = False
            result["errors"].append(
                "Trading direction exists but confidence is missing or zero."
            )
        elif confidence < 50:
            result["warnings"].append("Low strategy confidence.")

        if module == "AMD":
            self._validate_amd_report(report, result)
        elif module == "SMC":
            self._validate_smc_report(report, result)
        elif module == "SR_SHIFT":
            self._validate_sr_shift_report(report, result)
        elif module == "EMA_PULL12":
            self._validate_ema_pull12_report(report, result)

        self._validate_trade_prices(report, result)
        return result

    # ========================================================
    # TRADE PRICE VALIDATION
    # ========================================================

    def _validate_trade_prices(
        self,
        report: Dict[str, Any],
        result: Dict[str, Any],
    ) -> None:
        direction = result["direction"]
        if direction not in {"BUY", "SELL"}:
            return

        entry = self._as_number(report.get("entry"))
        stop_loss = self._as_number(report.get("stop_loss"))
        target = self._as_number(report.get("take_profit"))
        if target is None:
            target = self._as_number(report.get("target"))

        # For a trade candidate, prices must be supplied and numeric.
        for label, value in (
            ("entry", entry),
            ("stop-loss", stop_loss),
            ("take-profit/target", target),
        ):
            if value is None or value <= 0:
                result["valid"] = False
                result["errors"].append(
                    f"Actionable {direction} report has missing, non-numeric, or non-positive {label}."
                )

        if entry is None or stop_loss is None or target is None:
            return

        if direction == "BUY":
            if not stop_loss < entry:
                result["valid"] = False
                result["errors"].append(
                    "BUY stop-loss must be below entry."
                )
            if not target > entry:
                result["valid"] = False
                result["errors"].append(
                    "BUY take-profit/target must be above entry."
                )
        else:
            if not stop_loss > entry:
                result["valid"] = False
                result["errors"].append(
                    "SELL stop-loss must be above entry."
                )
            if not target < entry:
                result["valid"] = False
                result["errors"].append(
                    "SELL take-profit/target must be below entry."
                )

        result["evidence"].append("Entry, stop-loss and target orientation checked.")

    # ========================================================
    # AMD VALIDATION
    # ========================================================

    def _validate_amd_report(
        self,
        report: Dict[str, Any],
        result: Dict[str, Any],
    ) -> None:
        direction = result["direction"]
        range_high = self._as_number(report.get("range_high"))
        range_low = self._as_number(report.get("range_low"))
        sweep_extreme = self._as_number(report.get("sweep_extreme"))
        sweep_side = str(report.get("sweep_side") or "").strip().upper()

        # Missing AMD sweep data is only a warning for a non-trade report.
        # This method is called for BUY/SELL only, so missing evidence blocks it.
        if range_high is None:
            result["valid"] = False
            result["errors"].append("AMD actionable signal is missing a numeric range_high.")
        if range_low is None:
            result["valid"] = False
            result["errors"].append("AMD actionable signal is missing a numeric range_low.")
        if sweep_extreme is None:
            result["valid"] = False
            result["errors"].append("AMD actionable signal is missing a numeric sweep_extreme.")

        if direction == "BUY":
            if sweep_side and sweep_side not in {"LOW", "SELL_SIDE", "BELOW", "DOWNSIDE"}:
                result["valid"] = False
                result["errors"].append("AMD BUY conflicts with reported sweep side.")
            if sweep_extreme is not None and range_low is not None and sweep_extreme >= range_low:
                result["valid"] = False
                result["errors"].append(
                    "AMD BUY sweep_extreme should be below range_low."
                )
            result["evidence"].append(
                "AMD BUY requires a downside/low sweep and bullish confirmation."
            )

        elif direction == "SELL":
            if sweep_side and sweep_side not in {"HIGH", "BUY_SIDE", "ABOVE", "UPSIDE"}:
                result["valid"] = False
                result["errors"].append("AMD SELL conflicts with reported sweep side.")
            if sweep_extreme is not None and range_high is not None and sweep_extreme <= range_high:
                result["valid"] = False
                result["errors"].append(
                    "AMD SELL sweep_extreme should be above range_high."
                )
            result["evidence"].append(
                "AMD SELL requires an upside/high sweep and bearish confirmation."
            )

        if range_high is not None and range_low is not None and range_high <= range_low:
            result["valid"] = False
            result["errors"].append("AMD range_high must be greater than range_low.")

        # Check consistency where the engine supplies these optional fields.
        # Do not require them because existing AMD report schemas may differ.
        close = self._as_number(report.get("close"))
        if close is None:
            close = self._as_number(report.get("signal_close"))
        if close is not None and range_high is not None and range_low is not None:
            if direction == "BUY" and close < range_low:
                result["valid"] = False
                result["errors"].append(
                    "AMD BUY close is below range_low; return/confirmation is not shown."
                )
            elif direction == "SELL" and close > range_high:
                result["valid"] = False
                result["errors"].append(
                    "AMD SELL close is above range_high; return/confirmation is not shown."
                )

    # ========================================================
    # SMC VALIDATION
    # ========================================================

    def _validate_smc_report(
        self,
        report: Dict[str, Any],
        result: Dict[str, Any],
    ) -> None:
        direction = result["direction"]
        market_structure = report.get("market_structure")
        bos = report.get("bos")
        choch = report.get("choch")
        liquidity_sweep = report.get("liquidity_sweep")

        has_structure_evidence = (
            market_structure is not None
            or bos is not None
            or choch is not None
            or liquidity_sweep is not None
            or bool(report.get("evidence"))
            or bool(report.get("reasons"))
        )

        if not has_structure_evidence:
            result["valid"] = False
            result["errors"].append(
                "SMC actionable signal has no clear structure/liquidity evidence."
            )
        else:
            result["evidence"].append(
                "SMC structural/liquidity evidence fields are present."
            )

        choch_upper = str(choch or "").strip().upper()
        bullish_choch = choch_upper in {"BULLISH_CHOCH", "BULLISH", "BUY", "UP"}
        bearish_choch = choch_upper in {"BEARISH_CHOCH", "BEARISH", "SELL", "DOWN"}

        if market_structure is not None:
            structure = str(market_structure).strip().upper()
            if direction == "BUY" and structure in {"BEARISH", "DOWN", "DOWNTREND", "BEAR"}:
                if bullish_choch:
                    result["evidence"].append(
                        "SMC BUY supported by bullish CHOCH reversal against prior bearish structure."
                    )
                else:
                    result["valid"] = False
                    result["errors"].append(
                        "SMC BUY conflicts with bearish market structure."
                    )
            elif direction == "SELL" and structure in {"BULLISH", "UP", "UPTREND", "BULL"}:
                if bearish_choch:
                    result["evidence"].append(
                        "SMC SELL supported by bearish CHOCH reversal against prior bullish structure."
                    )
                else:
                    result["valid"] = False
                    result["errors"].append(
                        "SMC SELL conflicts with bullish market structure."
                    )

        # CHOCH is optional: engines may explicitly return None when no
        # CHOCH is detected. Only warn when none of BOS, CHOCH, or a
        # liquidity-sweep event supports the setup.
        if (
            bos is None
            and choch is None
            and liquidity_sweep is None
        ):
            result["warnings"].append(
                "SMC report has no BOS, CHOCH, or liquidity-sweep event to support the setup."
            )

    # ========================================================
    # SR_SHIFT VALIDATION (PURE BOOLEAN — NO SCORING SYSTEM)
    # ========================================================

    def _validate_sr_shift_report(
        self,
        report: Dict[str, Any],
        result: Dict[str, Any],
    ) -> None:
        structure_shift = report.get("structure_shift")
        shift_level = self._as_number(report.get("shift_level"))
        zone_low = self._as_number(report.get("zone_low"))
        zone_high = self._as_number(report.get("zone_high"))
        setup_type = str(report.get("setup_type") or "").strip().upper()

        if structure_shift is not True:
            result["valid"] = False
            result["errors"].append(
                "SR_SHIFT actionable signal requires confirmed structure_shift=True."
            )
        if shift_level is None or shift_level <= 0:
            result["valid"] = False
            result["errors"].append(
                "SR_SHIFT actionable signal is missing a valid positive shift_level."
            )
        if zone_low is None or zone_high is None or zone_low <= 0 or zone_high < zone_low:
            result["valid"] = False
            result["errors"].append(
                "SR_SHIFT actionable signal is missing valid S/R zone bounds (zone_low <= zone_high)."
            )
        if setup_type not in {"TREND_PULLBACK", "MULTITOUCH_REVERSAL"}:
            result["warnings"].append(
                f"SR_SHIFT report has unrecognized setup_type: {setup_type or 'NONE'}."
            )
        result["evidence"].append(
            f"Pure-rule SR_SHIFT evidence checked (setup={setup_type or 'UNKNOWN'}, no scoring system)."
        )

    # ========================================================
    # EMA_PULL12 VALIDATION (PURE BOOLEAN — NO SCORING SYSTEM)
    # ========================================================

    def _validate_ema_pull12_report(
        self,
        report: Dict[str, Any],
        result: Dict[str, Any],
    ) -> None:
        ema_aligned = report.get("ema_aligned")
        pullback_touched = report.get("pullback_touched")
        ema12 = self._as_number(report.get("ema12"))
        ema200 = self._as_number(report.get("ema200"))
        setup_type = str(report.get("setup_type") or "").strip().upper()

        if ema_aligned is not True:
            result["valid"] = False
            result["errors"].append(
                "EMA_PULL12 actionable signal requires confirmed ema_aligned=True."
            )
        if pullback_touched is not True:
            result["valid"] = False
            result["errors"].append(
                "EMA_PULL12 actionable signal requires confirmed pullback_touched=True."
            )
        if ema12 is None or ema12 <= 0 or ema200 is None or ema200 <= 0:
            result["valid"] = False
            result["errors"].append(
                "EMA_PULL12 actionable signal is missing valid positive ema12/ema200 levels."
            )
        if setup_type not in {"M15_EMA12_PULLBACK", "M5_EMA12_PULLBACK"}:
            result["warnings"].append(
                f"EMA_PULL12 report has unrecognized setup_type: {setup_type or 'NONE'}."
            )
        result["evidence"].append(
            f"Pure-rule EMA_PULL12 evidence checked (setup={setup_type or 'UNKNOWN'}, no scoring system)."
        )

    # ========================================================
    # VALIDATE ALL STRATEGIES
    # ========================================================

    def validate_all_strategies(self) -> Dict[str, Dict[str, Any]]:
        results: Dict[str, Dict[str, Any]] = {}
        for module in sorted(PRIMARY_STRATEGIES):
            report = self.reports.get(module)
            if report is None:
                results[module] = {
                    "module": module,
                    "valid": False,
                    "direction": "",
                    "confidence": 0.0,
                    "warnings": [],
                    "errors": [],
                    "evidence": [],
                    "no_report": True,
                }
                continue
            results[module] = self.validate_strategy_report(module, report)
        return results

    # ========================================================
    # CONTEXT ADJUSTMENT
    # ========================================================

    def context_adjustment(self, strategy_direction: str) -> Dict[str, Any]:
        direction = str(strategy_direction).upper()
        bullish = 0
        bearish = 0
        neutral = 0
        used_modules = []

        for module in sorted(CONTEXT_MODULES):
            report = self.reports.get(module)
            if not report:
                continue
            context_direction = self._get_direction(report)
            used_modules.append(module)
            if context_direction == "BUY":
                bullish += 1
            elif context_direction == "SELL":
                bearish += 1
            else:
                neutral += 1

        conflict = (
            (direction == "BUY" and bearish > bullish)
            or (direction == "SELL" and bullish > bearish)
        )

        # Strong opposite market context blocks approval.
        strong_opposite_context = False

        for module in sorted(CONTEXT_MODULES):
            report = self.reports.get(module)
            if not report:
                continue

            bias = str(report.get("bias") or "").strip().upper()
            confidence = self._get_confidence(report)

            if direction == "SELL" and bias in {
                "STRONG_BUY", "STRONGLY_BULLISH"
            } and confidence >= 70:
                strong_opposite_context = True

            elif direction == "BUY" and bias in {
                "STRONG_SELL", "STRONGLY_BEARISH"
            } and confidence >= 70:
                strong_opposite_context = True

        return {
            "strategy_direction": direction,
            "bullish_context": bullish,
            "bearish_context": bearish,
            "neutral_context": neutral,
            "conflict": conflict,
            "strong_opposite_context": strong_opposite_context,
            "modules_used": used_modules,
        }

    # ========================================================
    # STRATEGY CONFLICT
    # ========================================================

    def detect_strategy_conflict(
        self,
        validated: Dict[str, Dict[str, Any]],
    ) -> Optional[str]:
        directions = {}
        for module, result in validated.items():
            if not result.get("valid"):
                continue
            direction = result.get("direction")
            if direction in {"BUY", "SELL"}:
                directions[module] = direction

        if len(directions) < 2 or len(set(directions.values())) <= 1:
            return None

        parts = [f"{module}={direction}" for module, direction in sorted(directions.items())]
        return "Strategy conflict detected: " + ", ".join(parts)

    # ========================================================
    # BEST VALID STRATEGY
    # ========================================================

    def select_best_candidate(
        self,
        validated: Dict[str, Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        candidates = []
        for module, result in validated.items():
            if not result.get("valid"):
                continue
            direction = result.get("direction")
            if direction not in {"BUY", "SELL"}:
                continue
            confidence = self._as_number(result.get("confidence")) or 0.0
            candidates.append({
                "module": module,
                "direction": direction,
                "confidence": confidence,
            })

        if not candidates:
            return None

        candidates.sort(key=lambda item: item["confidence"], reverse=True)
        return candidates[0]

    # ========================================================
    # FINAL DECISION
    # ========================================================

    def make_final_decision(self) -> CEODecision:
        self.warnings = []
        self.errors = []
        self.conflicts = []

        validated = self.validate_all_strategies()

        # Collect diagnostics. Missing reports and ordinary no-signal reports
        # are WAIT states, not hard errors.
        for module, result in validated.items():
            for warning in result.get("warnings", []):
                self.warnings.append(f"{module}: {warning}")
            for error in result.get("errors", []):
                self.errors.append(f"{module}: {error}")

        for module, report in self.reports.items():
            if report.get("_error"):
                self.errors.append(str(report["_error"]))

        conflict = self.detect_strategy_conflict(validated)
        if conflict:
            self.conflicts.append(conflict)

        candidate = self.select_best_candidate(validated)

        if candidate is None:
            has_actionable_errors = bool(self.errors)
            status = "BLOCKED" if has_actionable_errors else "WAIT"
            reason = (
                "Actionable strategy reports failed validation; execution is blocked."
                if has_actionable_errors
                else "No valid strategy report is available for approval; waiting for a setup."
            )
            decision = CEODecision(
                status=status,
                decision="WAIT",
                approved_for_execution=False,
                reason=reason,
                timestamp=datetime.now().isoformat(),
                strategy_reports=validated,
                context_reports={},
                warnings=list(self.warnings),
                errors=list(self.errors),
                conflicts=list(self.conflicts),
            )
            self.last_decision = decision
            return decision

        if conflict:
            decision = CEODecision(
                status="BLOCKED",
                decision="WAIT",
                approved_for_execution=False,
                reason=(
                    "Strategy modules disagree. CEO Manager will not approve "
                    "execution while a strong conflict exists."
                ),
                timestamp=datetime.now().isoformat(),
                strategy_reports=validated,
                context_reports={},
                warnings=list(self.warnings),
                errors=list(self.errors),
                conflicts=list(self.conflicts),
                selected_strategy=candidate["module"],
                selected_direction=candidate["direction"],
                confidence=candidate["confidence"],
            )
            self.last_decision = decision
            return decision

        context = self.context_adjustment(candidate["direction"])
        context_reports = {"CONTEXT_SUMMARY": context}
        if context["conflict"]:
            self.warnings.append(
                "Context modules conflict with the selected strategy direction."
            )

        if context["strong_opposite_context"]:
            reason = (
                "Strong opposite market context detected; "
                "execution approval blocked."
            )

            decision = CEODecision(
                status="BLOCKED",
                decision="WAIT",
                approved_for_execution=False,
                reason=reason,
                timestamp=datetime.now().isoformat(),
                strategy_reports=validated,
                context_reports=context_reports,
                warnings=list(self.warnings),
                errors=list(self.errors),
                conflicts=list(self.conflicts),
                selected_strategy=candidate["module"],
                selected_direction=candidate["direction"],
                confidence=candidate["confidence"],
            )
            self.last_decision = decision
            return decision  

        selected_report = self.reports.get(candidate["module"], {})
        symbol = selected_report.get("symbol")

        # Flag-gated demo-scoped Hybrid CEO Gate:
        #   USTECm  -> baseline CEOManager gate (no extra block)
        #   XAUUSDm -> variant_c_plus_a (aligned M15 MARKET >=75% + H1/EMA200 alignment + opposite M15/H1 >=60%)
        hybrid_block = self._evaluate_hybrid_demo_gate(
            symbol=symbol,
            direction=candidate["direction"],
        )
        if hybrid_block is not None:
            context_reports["HYBRID_GATE"] = {
                "enabled": True,
                "symbol": symbol,
                "profile": "variant_c_plus_a",
                "blocked": True,
                "reason": hybrid_block,
            }
            decision = CEODecision(
                status="BLOCKED",
                decision="WAIT",
                approved_for_execution=False,
                reason=hybrid_block,
                timestamp=datetime.now().isoformat(),
                strategy_reports=validated,
                context_reports=context_reports,
                warnings=list(self.warnings),
                errors=list(self.errors),
                conflicts=list(self.conflicts),
                selected_strategy=candidate["module"],
                selected_direction=candidate["direction"],
                confidence=candidate["confidence"],
                symbol=symbol,
            )
            self.last_decision = decision
            return decision

        entry = self._as_number(selected_report.get("entry"))
        stop_loss = self._as_number(selected_report.get("stop_loss"))
        take_profit = self._as_number(selected_report.get("take_profit"))
        if take_profit is None:
            take_profit = self._as_number(selected_report.get("target"))

        # Do not let unrelated no-signal reports block a valid candidate.
        # Errors in another actionable report remain visible in the audit;
        # they block approval only if that report is itself a valid opposing
        # candidate (handled by conflict detection) or the selected report
        # fails validation (which cannot happen for a selected candidate).
        selected_validation = validated.get(candidate["module"], {})
        if not selected_validation.get("valid"):
            decision = CEODecision(
                status="BLOCKED",
                decision="WAIT",
                approved_for_execution=False,
                reason="Selected strategy did not pass validation.",
                timestamp=datetime.now().isoformat(),
                strategy_reports=validated,
                context_reports=context_reports,
                warnings=list(self.warnings),
                errors=list(self.errors),
                conflicts=list(self.conflicts),
            )
            self.last_decision = decision
            return decision

        decision = CEODecision(
            status="APPROVED",
            decision=candidate["direction"],
            approved_for_execution=True,
            reason=(
                "Selected module report passed CEO validation and no strong "
                "strategy conflict was found. Context disagreement, if any, is a warning."
            ),
            timestamp=datetime.now().isoformat(),
            strategy_reports=validated,
            context_reports=context_reports,
            warnings=list(self.warnings),
            errors=list(self.errors),
            conflicts=list(self.conflicts),
            selected_strategy=candidate["module"],
            selected_direction=candidate["direction"],
            confidence=candidate["confidence"],
            symbol=symbol,
            entry=entry,
            stop_loss=stop_loss,
            take_profit=take_profit,
        )
        self.last_decision = decision
        return decision

    # ========================================================
    # HYBRID DEMO CEO GATE (FLAG-GATED: USTEC=BASELINE, XAU=C+A)
    # ========================================================

    def _evaluate_hybrid_demo_gate(
        self,
        symbol: Optional[str],
        direction: str,
    ) -> Optional[str]:
        """Flag-gated demo hybrid rule: USTECm uses baseline; XAUUSDm uses variant_c_plus_a."""
        if not self.hybrid_demo_gate_enabled:
            return None
        sym_u = str(symbol or "").strip().upper()
        dir_u = str(direction or "").strip().upper()
        if dir_u not in {"BUY", "SELL"} or not sym_u.startswith("XAU"):
            return None

        opp_dir = "SELL" if dir_u == "BUY" else "BUY"

        # Variant C (XAUUSDm asset-aware): require M15 MARKET aligned >= 75% (blocks NEUTRAL & opposing)
        m15_rep = self.reports.get("MARKET")
        if isinstance(m15_rep, dict) and m15_rep.get("_valid_report", True):
            m15_dir = self._get_direction(m15_rep)
            m15_conf = self._get_confidence(m15_rep)
            if m15_dir and (m15_dir != dir_u or m15_conf < 75.0):
                return (
                    f"CEO Hybrid Gate [XAU variant_c_plus_a]: M15 MARKET "
                    f"({m15_rep.get('bias') or m15_dir}, {m15_conf:.0f}%) not aligned with {dir_u}."
                )

        # Variant A (H1 / EMA200 alignment + opposite H1 MARKET >= 60%)
        h1_rep = self.reports.get("H1_CONTEXT")
        if isinstance(h1_rep, dict) and h1_rep.get("_valid_report", True):
            h1_dir = self._get_direction(h1_rep)
            h1_conf = self._get_confidence(h1_rep)
            h1_close = self._as_number(h1_rep.get("close"))
            h1_ema50 = self._as_number(h1_rep.get("ema_medium"))
            h1_ema200 = self._as_number(h1_rep.get("ema_slow"))

            if h1_ema200 is not None:
                if dir_u == "BUY" and (
                    (h1_close is not None and h1_close < h1_ema200)
                    or (h1_ema50 is not None and h1_ema50 < h1_ema200)
                ):
                    return "CEO Hybrid Gate [XAU variant_c_plus_a]: H1/EMA200 trend opposes BUY."
                if dir_u == "SELL" and (
                    (h1_close is not None and h1_close > h1_ema200)
                    or (h1_ema50 is not None and h1_ema50 > h1_ema200)
                ):
                    return "CEO Hybrid Gate [XAU variant_c_plus_a]: H1/EMA200 trend opposes SELL."

            if h1_dir == opp_dir and h1_conf >= 60.0:
                return (
                    f"CEO Hybrid Gate [XAU variant_c_plus_a]: opposite H1 MARKET "
                    f"({h1_rep.get('bias') or h1_dir}, {h1_conf:.0f}% >= 60%)."
                )

        return None

    # ========================================================
    # MANAGER STATUS
    # ========================================================

    def get_status(self) -> Dict[str, Any]:
        return {
            "manager": "CEO_MANAGER",
            "reports_received": list(self.reports.keys()),
            "warnings": list(self.warnings),
            "errors": list(self.errors),
            "conflicts": list(self.conflicts),
            "last_decision": (
                self.last_decision.to_dict() if self.last_decision else None
            ),
        }

    # ========================================================
    # RESET
    # ========================================================

    def reset_reports(self) -> None:
        self.reports.clear()
        self.warnings.clear()
        self.errors.clear()
        self.conflicts.clear()
        self.last_decision = None


# ============================================================
# DIRECT TEST
# ============================================================

if __name__ == "__main__":
    print("=" * 70)
    print("NOUFAL'S CEO MANAGER")
    print("=" * 70)

    manager = CEOManager()

    # This is a synthetic validation test only. It does not connect to MT5
    # and does not send orders.
    amd_report = {
        "department": "AMD_ENGINE",
        "status": "SIGNAL",
        "report": {
            "symbol": "XAUUSDm",
            "valid": True,
            "direction": "BUY",
            "confidence": 82,
            "range_high": 2650.0,
            "range_low": 2640.0,
            "sweep_extreme": 2638.0,
            "sweep_side": "LOW",
            "entry": 2645.0,
            "stop_loss": 2636.0,
            "target": 2658.5,
            "reasons": [
                "Low sweep detected.",
                "Price returned inside range.",
                "Bullish confirmation.",
            ],
        },
    }
    manager.receive_report("AMD_ENGINE", amd_report)

    smc_report = {
        "department": "SMC_ENGINE",
        "status": "SIGNAL",
        "report": {
            "symbol": "XAUUSDm",
            "valid": True,
            "direction": "BUY",
            "confidence": 76,
            "market_structure": "BULLISH",
            "bos": True,
            "choch": None,
            "liquidity_sweep": True,
            "entry": 2645.0,
            "stop_loss": 2637.0,
            "target": 2661.0,
        },
    }
    manager.receive_report("SMC_ENGINE", smc_report)

    decision = manager.make_final_decision()
    print()
    print("CEO STATUS:", decision.status)
    print("CEO DECISION:", decision.decision)
    print("APPROVED:", decision.approved_for_execution)
    print("SELECTED STRATEGY:", decision.selected_strategy)
    print("DIRECTION:", decision.selected_direction)
    print("CONFIDENCE:", decision.confidence)

    if decision.warnings:
        print("\nWARNINGS:")
        for warning in decision.warnings:
            print(" -", warning)

    if decision.errors:
        print("\nERRORS:")
        for error in decision.errors:
            print(" -", error)

    if decision.conflicts:
        print("\nCONFLICTS:")
        for item in decision.conflicts:
            print(" -", item)

    print("\nCEO Manager validation test finished.")
    print("No MT5 connection or trade orders were used.")