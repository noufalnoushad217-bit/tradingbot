"""
NOUFAL TRADING SYSTEM
SYSTEM MANAGER
Version: 1.1.0

Role:
    Connect AMD, SMC, Market Analysis, CEO Manager,
    Execution Engine and Telegram.

Safety:
    DEMO_ONLY = True
    REQUIRE_CEO_APPROVAL = True
    AUTO_EXECUTE = False

This version is for integration testing.
No automatic trade execution is enabled.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple
import importlib
import os
import traceback

import pandas as pd


# ============================================================
# PROJECT IMPORTS
# system_manager.py must be inside the manager folder.
# Engine files must be inside manager/modules.
# ============================================================

from manager.modules.amd_engine import AMDEngine, AMDConfig
from manager.modules.smc_engine import SMCEngine, SMCConfig
from manager.modules.sr_structure_shift_engine import (
    SRStructureShiftEngine,
    SRShiftConfig,
)
from manager.modules.ema_pull12_engine import (
    EMAPull12Engine,
    EMAPull12Config,
)
from manager.modules.market_analysis import MarketAnalysisEngine
from manager.modules.execution_engine import ExecutionEngine, ExecutionConfig
from manager.ceo_manager import CEOManager
from manager.decision_logger import log_system_result

# Import Telegram as a module so this code does not assume
# that telegram_engine.py contains a TelegramEngine class.
telegram_module = importlib.import_module(
    "manager.modules.telegram_engine"
)


# ============================================================
# CONFIGURATION
# ============================================================

VALID_STRATEGY_MODES = ("AMD_SMC", "SR_SHIFT", "EMA_PULL12", "SETUP4", "ALL")

# Engine source attribution (MT5 magic number + order comment tags).
# Legacy AMD/SMC orders keep the exact original magic/comment so existing
# history, dashboards and protection logic remain unchanged.
LEGACY_MAGIC_NUMBER = 270001
LEGACY_ORDER_COMMENT = "Noufal_AI_Manager"
SR_SHIFT_MAGIC_NUMBER = 270002
SR_SHIFT_ORDER_COMMENT = "NOUFAL_SR_SHIFT"
EMA_PULL12_MAGIC_NUMBER = 270003
EMA_PULL12_ORDER_COMMENT = "NOUFAL_EMA_12_200"

# Setup 4 Best-of-Breed Split (zero same-symbol overlap):
#   XAUUSDm -> SR_SHIFT (R19B, magic 270002)
#   BTCUSDm -> EMA_PULL12 (R2M, magic 270003)
SETUP4_SYMBOL_ROUTING = {
    "XAUUSDM": "SR_SHIFT",
    "BTCUSDM": "EMA_PULL12",
}


def sr_shift_order_comment(profile: Optional[str]) -> str:
    """Build the MT5 order comment tag for an SR_SHIFT trade (<= 31 chars)."""
    short = str(profile or "").split("_")[0].strip().upper()
    tag = f"{SR_SHIFT_ORDER_COMMENT}_{short}" if short else SR_SHIFT_ORDER_COMMENT
    return tag[:31]


def ema_pull12_order_comment(profile: Optional[str]) -> str:
    """Build the MT5 order comment tag for an EMA_PULL12 trade (<= 31 chars)."""
    short = str(profile or "").split("_")[0].strip().upper()
    tag = f"{EMA_PULL12_ORDER_COMMENT}_{short}" if short else EMA_PULL12_ORDER_COMMENT
    return tag[:31]


@dataclass
class SystemConfig:
    DEMO_ONLY: bool = True
    REQUIRE_CEO_APPROVAL: bool = True
    AUTO_EXECUTE: bool = False
    TELEGRAM_ENABLED: bool = True

    DEFAULT_VOLUME: float = 0.01
    DEFAULT_SYMBOL: str = "XAUUSDm"
    # Selectable strategy mode:
    #   "AMD_SMC"    -> legacy AMD + SMC engines (default for backwards compatibility)
    #   "SR_SHIFT"   -> Option A pure-rule S/R + Structure Shift (R19B XAUUSDm + R02 BTCUSDm)
    #   "EMA_PULL12" -> Pure-rule EMA 12 / EMA 200 pullback engine (R2A XAUUSDm + R2M BTCUSDm)
    #   "SETUP4"     -> Best-of-Breed Split: SR_SHIFT R19B (XAUUSDm, 270002) + EMA_PULL12 R2M (BTCUSDm, 270003)
    #   "ALL"        -> run SR_SHIFT + EMA_PULL12 + AMD + SMC together
    STRATEGY_MODE: str = "AMD_SMC"
    # Dry-run labelling + defense-in-depth: when True, no MT5 order is ever sent
    # (AUTO_EXECUTE must stay False). Approved signals are logged as planned orders.
    DRY_RUN: bool = False

    # Concept / automated engine exposure & daily trade caps (overridable via manager/exposure_limits.json)
    # Per-engine limits only (0 = disabled for combined totals so engines never block each other)
    MAX_OPEN_POSITIONS_PER_ENGINE_SYMBOL: int = 1
    MAX_OPEN_POSITIONS_PER_ENGINE: int = 2
    MAX_OPEN_POSITIONS_TOTAL_BOTS: int = 0
    MAX_DAILY_TRADES_PER_ENGINE: int = 4
    MAX_DAILY_TRADES_TOTAL_BOTS: int = 0

    # 1-week Demo/Shadow rotation safety: 0.5% equity risk cap on XAUUSDm (flag-gated, demo-scoped)
    XAU_DEMO_MAX_RISK_PCT: float = 0.5
    XAU_DEMO_VOL_CAP_MIN_USD: float = 10.0
    XAU_DEMO_VOL_CAP_MAX_USD: float = 15.0
    POST_HARVEST_COOLDOWN_MINUTES: int = 60

    SYSTEM_NAME: str = "NOUFAL TRADING SYSTEM"
    VERSION: str = "1.1.0"


# ============================================================
# SYSTEM RESULT
# ============================================================

@dataclass
class SystemResult:
    success: bool = False
    symbol: str = ""
    status: str = "WAIT"

    strategy: Optional[str] = None
    direction: Optional[str] = None
    confidence: float = 0.0

    approved: bool = False
    execution_attempted: bool = False
    execution_success: bool = False

    message: str = ""
    timestamp: str = ""

    details: Optional[Dict[str, Any]] = None

    # Engine source attribution (visible in logs, decision history and status)
    strategy_mode: Optional[str] = None
    source_engine: Optional[str] = None
    strategy_profile: Optional[str] = None
    setup_type: Optional[str] = None
    magic_number: Optional[int] = None
    order_comment: Optional[str] = None
    dry_run: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ============================================================
# SYSTEM MANAGER
# ============================================================

class SystemManager:

    def __init__(self, strategy_mode: Optional[str] = None) -> None:
        self.config = SystemConfig()

        # Module configurations
        self.amd_config = AMDConfig()
        self.smc_config = SMCConfig()
        self.sr_shift_config = SRShiftConfig()
        self.ema_pull12_config = EMAPull12Config()

        self.execution_config = ExecutionConfig(
            demo_only=self.config.DEMO_ONLY,
            default_lot=self.config.DEFAULT_VOLUME,
        )

        # Correct analyzer class names
        self.amd = AMDEngine(
            config=self.amd_config
        )

        self.smc = SMCEngine(
            config=self.smc_config
        )

        self.sr_shift = SRStructureShiftEngine(
            config=self.sr_shift_config
        )

        self.ema_pull12 = EMAPull12Engine(
            config=self.ema_pull12_config
        )

        self.market = MarketAnalysisEngine()
        self.ceo = CEOManager()

        self.execution = ExecutionEngine(
            config=self.execution_config
        )

        # Apply selectable strategy mode (explicit arg > env > default AMD_SMC)
        requested_mode = (
            strategy_mode
            if strategy_mode is not None
            else os.environ.get("NOUFAL_STRATEGY_MODE", self.config.STRATEGY_MODE)
        )
        self.set_strategy_mode(requested_mode)

        # Telegram integration is handled through the module.
        # No assumed TelegramEngine class is required.
        self.last_result: Optional[SystemResult] = None
        self.running = False

    def set_strategy_mode(self, mode: str) -> str:
        """Select active strategy mode ('AMD_SMC', 'SR_SHIFT', 'EMA_PULL12', 'SETUP4', or 'ALL')."""
        normalized = str(mode or "AMD_SMC").strip().upper()
        if normalized not in VALID_STRATEGY_MODES:
            raise ValueError(
                f"Invalid strategy_mode {mode!r}. Expected one of {VALID_STRATEGY_MODES}."
            )
        self.config.STRATEGY_MODE = normalized
        if normalized == "SR_SHIFT":
            self.execution_config.symbol_protection_overrides = (
                self.sr_shift.get_execution_protection_overrides()
            )
            self.execution_config.magic_number = SR_SHIFT_MAGIC_NUMBER
            self.execution_config.order_comment = SR_SHIFT_ORDER_COMMENT
            self.execution_config.managed_magic_numbers = (SR_SHIFT_MAGIC_NUMBER,)
        elif normalized == "EMA_PULL12":
            self.execution_config.symbol_protection_overrides = (
                self.ema_pull12.get_execution_protection_overrides()
            )
            self.execution_config.magic_number = EMA_PULL12_MAGIC_NUMBER
            self.execution_config.order_comment = EMA_PULL12_ORDER_COMMENT
            self.execution_config.managed_magic_numbers = (EMA_PULL12_MAGIC_NUMBER,)
        elif normalized == "SETUP4":
            sr_ovr = self.sr_shift.get_execution_protection_overrides()
            ema_ovr = self.ema_pull12.get_execution_protection_overrides()
            combined_ovr: Dict[str, Dict[str, Any]] = {}
            if "XAUUSDm" in sr_ovr:
                combined_ovr["XAUUSDm"] = dict(sr_ovr["XAUUSDm"])
            if "BTCUSDm" in ema_ovr:
                combined_ovr["BTCUSDm"] = dict(ema_ovr["BTCUSDm"])
            self.execution_config.symbol_protection_overrides = combined_ovr
            self.execution_config.magic_number = SR_SHIFT_MAGIC_NUMBER
            self.execution_config.order_comment = SR_SHIFT_ORDER_COMMENT
            self.execution_config.managed_magic_numbers = (
                SR_SHIFT_MAGIC_NUMBER,
                EMA_PULL12_MAGIC_NUMBER,
            )
        else:
            # Proposal PROP_AMD_SMC_EXEC_BE_TIMING:
            # Raise AMD_SMC (270001) breakeven trigger above early choke points (>= 1.25R + 15m hold)
            # with a small M5 ATR buffer beyond entry instead of exact entry price.
            amd_be_profile = {
                "breakeven_trigger_r": 1.25,
                "min_hold_minutes": 15.0,
                "breakeven_buffer_atr_mult": 0.15,
                "trailing_start_r": 1.6,
                "trailing_gap_r": 0.65,
            }
            self.execution_config.symbol_protection_overrides = {
                "XAUUSDm": dict(amd_be_profile),
                "BTCUSDm": dict(amd_be_profile),
            }
            self.execution_config.magic_number = LEGACY_MAGIC_NUMBER
            self.execution_config.order_comment = LEGACY_ORDER_COMMENT
            self.execution_config.managed_magic_numbers = (LEGACY_MAGIC_NUMBER,)
        return normalized

    @staticmethod
    def _setup4_engine_for_symbol(symbol: str) -> str:
        """Return the routed Setup 4 engine for a symbol ('SR_SHIFT' or 'EMA_PULL12')."""
        return SETUP4_SYMBOL_ROUTING.get(str(symbol or "").strip().upper(), "SR_SHIFT")

    def _magic_number_for(
        self,
        strategy: Optional[str],
        symbol: Optional[str] = None,
    ) -> int:
        """Resolve exact MT5 magic number for the selected strategy / Setup 4 symbol."""
        eng = str(strategy or "").strip().upper()
        if eng == "SR_SHIFT":
            return SR_SHIFT_MAGIC_NUMBER
        if eng == "EMA_PULL12":
            return EMA_PULL12_MAGIC_NUMBER
        if eng in {"AMD", "SMC"}:
            return LEGACY_MAGIC_NUMBER
        if self.config.STRATEGY_MODE == "SETUP4" and symbol:
            routed = self._setup4_engine_for_symbol(symbol)
            return EMA_PULL12_MAGIC_NUMBER if routed == "EMA_PULL12" else SR_SHIFT_MAGIC_NUMBER
        return int(self.execution_config.magic_number)

    def _order_comment_for(
        self,
        strategy: Optional[str],
        profile: Optional[str],
        symbol: Optional[str] = None,
    ) -> str:
        """Per-order comment tag: SR_SHIFT and EMA_PULL12 trades are always tagged by profile."""
        eng = str(strategy or "").strip().upper()
        if eng == "SR_SHIFT":
            return sr_shift_order_comment(profile)
        if eng == "EMA_PULL12":
            return ema_pull12_order_comment(profile)
        if eng in {"AMD", "SMC"}:
            return LEGACY_ORDER_COMMENT
        if self.config.STRATEGY_MODE == "SETUP4" and symbol:
            routed = self._setup4_engine_for_symbol(symbol)
            return EMA_PULL12_ORDER_COMMENT if routed == "EMA_PULL12" else SR_SHIFT_ORDER_COMMENT
        return str(self.execution_config.order_comment)

    def _apply_source_attribution(
        self,
        result: SystemResult,
        strategy_mode: str,
        decision: Dict[str, Any],
        active_strategy_reports: Dict[str, Dict[str, Any]],
    ) -> None:
        """Fill engine source attribution fields without changing the decision."""
        result.strategy_mode = strategy_mode
        result.dry_run = bool(self.config.DRY_RUN)
        engine = str(result.strategy or "").upper() or None
        result.source_engine = engine
        if engine and engine in active_strategy_reports:
            rep = active_strategy_reports[engine].get("report") or {}
            if isinstance(rep, dict):
                result.strategy_profile = rep.get("profile") or None
                result.setup_type = rep.get("setup_type") or rep.get("setup") or None
        result.magic_number = self._magic_number_for(engine, result.symbol)
        result.order_comment = self._order_comment_for(
            engine, result.strategy_profile, result.symbol
        )

    # ========================================================
    # LOGGING
    # ========================================================

    @staticmethod
    def _log(message: str) -> None:
        print(f"[SYSTEM MANAGER] {message}")


    def _finish_analysis(
        self,
        result: SystemResult,
        data: Any = None,
    ) -> SystemResult:
        """Persist one analysis outcome without changing its decision."""

        self.last_result = result
        candle_time = None

        try:
            if isinstance(data, pd.DataFrame) and not data.empty:
                candle_time = (
                    data.iloc[-1]["time"]
                    if "time" in data.columns
                    else data.index[-1]
                )
        except Exception:
            candle_time = None

        try:
            log_system_result(
                result.to_dict(),
                candle_time=candle_time,
                safety={
                    "demo_only": self.config.DEMO_ONLY,
                    "require_ceo_approval": self.config.REQUIRE_CEO_APPROVAL,
                    "auto_execute": self.config.AUTO_EXECUTE,
                    "dry_run": bool(self.config.DRY_RUN),
                    "strategy_mode": self.config.STRATEGY_MODE,
                    "magic_number": int(
                        result.magic_number
                        if result.magic_number is not None
                        else self.execution_config.magic_number
                    ),
                },
            )
        except Exception as exc:
            # Logging failure must not change analysis or execution decisions.
            self._log(
                f"Decision log write failed: {type(exc).__name__}: {exc}"
            )

        return result

    # ========================================================
    # START
    # ========================================================

    def start(self) -> bool:
        self.running = True

        self._log("SYSTEM STARTED")
        self._log(f"Version: {self.config.VERSION}")
        self._log(f"DEMO_ONLY: {self.config.DEMO_ONLY}")
        self._log(
            f"CEO APPROVAL REQUIRED: "
            f"{self.config.REQUIRE_CEO_APPROVAL}"
        )
        self._log(
            f"AUTO_EXECUTE: {self.config.AUTO_EXECUTE}"
        )

        return True

    # ========================================================
    # STOP
    # ========================================================

    def stop(self) -> None:
        self.running = False

        try:
            self.execution.disconnect()
        except Exception as exc:
            self._log(f"Disconnect notice: {exc}")

        self._log("SYSTEM STOPPED")

    # ========================================================
    # TELEGRAM
    # ========================================================

    def _telegram(self, message: str) -> None:
        if not self.config.TELEGRAM_ENABLED:
            return

        try:
            sender = getattr(telegram_module, "send_telegram_message", None)
            if callable(sender):
                sender(message)
                return

            engine_class = getattr(telegram_module, "TelegramEngine", None)
            if engine_class is not None:
                engine = engine_class()
                engine.send_message(message)
                return

            self._log("Telegram sending is unavailable; message was not sent.")

        except Exception as exc:
            self._log(f"Telegram warning: {exc}")

    # ========================================================
    # NORMALIZE REPORT
    # ========================================================

    @staticmethod
    def _normalize_report(
        report: Any,
        department: str,
    ) -> Dict[str, Any]:

        if report is None:
            return {
                "department": department,
                "status": "ERROR",
                "report": {},
                "error": "Module returned no report.",
            }

        if isinstance(report, dict):
            if "department" in report and "report" in report:
                return report

            return {
                "department": department,
                "status": "ANALYSIS",
                "report": report,
            }

        if hasattr(report, "to_dict"):
            try:
                return {
                    "department": department,
                    "status": "ANALYSIS",
                    "report": report.to_dict(),
                }
            except Exception:
                pass

        try:
            return {
                "department": department,
                "status": "ANALYSIS",
                "report": vars(report),
            }
        except Exception:
            return {
                "department": department,
                "status": "ERROR",
                "report": {"raw": str(report)},
            }

    # ========================================================
    # CALL ANALYZER
    # ========================================================

    @staticmethod
    def _call_analyzer(
        analyzer: Any,
        data: pd.DataFrame,
        symbol: str,
    ) -> Any:

        # Prefer a module's manager-report interface if available.
        manager_method = getattr(
            analyzer,
            "get_manager_report",
            None,
        )

        if callable(manager_method):
            try:
                return manager_method(data, symbol=symbol)
            except TypeError:
                return manager_method(data)

        for method_name in ("analyze", "run", "process"):
            method = getattr(
                analyzer,
                method_name,
                None,
            )

            if not callable(method):
                continue

            try:
                return method(data, symbol=symbol)
            except TypeError:
                try:
                    return method(data)
                except TypeError:
                    continue

        raise AttributeError(
            f"{type(analyzer).__name__} has no supported "
            f"analysis method."
        )

    # ========================================================
    # RUN ONE ANALYSIS MODULE
    # ========================================================

    def _run_module(
        self,
        analyzer: Any,
        data: pd.DataFrame,
        symbol: str,
        department: str,
    ) -> Dict[str, Any]:

        try:
            raw_report = self._call_analyzer(
                analyzer,
                data,
                symbol,
            )

            return self._normalize_report(
                raw_report,
                department,
            )

        except Exception as exc:
            self._log(
                f"{department} analysis error: {exc}"
            )

            return {
                "department": department,
                "status": "ERROR",
                "report": {},
                "error": str(exc),
            }

    # ========================================================
    # SEND REPORT TO CEO
    # ========================================================

    def send_to_ceo(
        self,
        department: str,
        report: Dict[str, Any],
    ) -> bool:

        try:
            self.ceo.receive_report(
                department,
                report,
            )
            return True

        except Exception as exc:
            self._log(
                f"CEO report error ({department}): {exc}"
            )
            return False

    # ========================================================
    # CEO DECISION
    # ========================================================

    def get_ceo_decision(self) -> Dict[str, Any]:

        try:
            decision = self.ceo.make_final_decision()

            if hasattr(decision, "to_dict"):
                return decision.to_dict()

            if isinstance(decision, dict):
                return decision

            return {
                "decision": str(decision),
                "approved": False,
            }

        except Exception as exc:
            self._log(f"CEO decision error: {exc}")

            return {
                "decision": "BLOCK",
                "approved": False,
                "reason": str(exc),
            }

    # ========================================================
    # MAIN ANALYSIS PIPELINE
    # ========================================================

    def analyze(
        self,
        data: pd.DataFrame,
        symbol: str,
        *,
        m15_data: Optional[pd.DataFrame] = None,
        h1_data: Optional[pd.DataFrame] = None,
        h4_data: Optional[pd.DataFrame] = None,
    ) -> SystemResult:

        result = SystemResult(
            symbol=symbol,
            timestamp=datetime.now().isoformat(),
            strategy_mode=self.config.STRATEGY_MODE,
            dry_run=bool(self.config.DRY_RUN),
            magic_number=int(self.execution_config.magic_number),
        )

        # Validate input data.
        if not isinstance(data, pd.DataFrame):
            result.status = "BLOCK"
            result.message = "Input must be a pandas DataFrame."
            return self._finish_analysis(result, data)

        required_columns = {
            "open", "high", "low", "close"
        }

        missing = required_columns - set(data.columns)

        if missing:
            result.status = "BLOCK"
            result.message = (
                f"Missing OHLC columns: {sorted(missing)}"
            )
            return self._finish_analysis(result, data)

        if len(data) < 20:
            result.status = "BLOCK"
            result.message = "Not enough candles for analysis."
            return self._finish_analysis(result, data)

        # Start each analysis cycle with fresh CEO reports.
        try:
            self.ceo.reset_reports()
        except Exception as exc:
            self._log(f"CEO reset notice: {exc}")

        strategy_mode = str(
            getattr(self.config, "STRATEGY_MODE", "AMD_SMC") or "AMD_SMC"
        ).strip().upper()

        amd_report: Optional[Dict[str, Any]] = None
        smc_report: Optional[Dict[str, Any]] = None
        sr_shift_report: Optional[Dict[str, Any]] = None
        ema_pull12_report: Optional[Dict[str, Any]] = None
        active_strategy_reports: Dict[str, Dict[str, Any]] = {}

        run_sr_shift = strategy_mode in {"SR_SHIFT", "ALL"} or (
            strategy_mode == "SETUP4" and self._setup4_engine_for_symbol(symbol) == "SR_SHIFT"
        )
        run_ema_pull12 = strategy_mode in {"EMA_PULL12", "ALL"} or (
            strategy_mode == "SETUP4" and self._setup4_engine_for_symbol(symbol) == "EMA_PULL12"
        )

        if strategy_mode in {"AMD_SMC", "ALL"}:
            amd_report = self._run_module(
                self.amd, data, symbol, "AMD"
            )
            smc_report = self._run_module(
                self.smc, data, symbol, "SMC"
            )
            active_strategy_reports["AMD"] = amd_report
            active_strategy_reports["SMC"] = smc_report

        if run_sr_shift:
            try:
                raw_sr = self.sr_shift.get_manager_report(
                    data,
                    symbol=symbol,
                    m15_df=m15_data,
                    h1_df=h1_data,
                )
                sr_shift_report = self._normalize_report(raw_sr, "SR_SHIFT")
            except Exception as exc:
                self._log(f"SR_SHIFT analysis error: {exc}")
                sr_shift_report = {
                    "department": "SR_SHIFT",
                    "status": "ERROR",
                    "report": {},
                    "error": str(exc),
                }
            active_strategy_reports["SR_SHIFT"] = sr_shift_report

        if run_ema_pull12:
            try:
                raw_ema = self.ema_pull12.get_manager_report(
                    data,
                    symbol=symbol,
                    m15_df=m15_data,
                    h1_df=h1_data,
                )
                ema_pull12_report = self._normalize_report(raw_ema, "EMA_PULL12")
            except Exception as exc:
                self._log(f"EMA_PULL12 analysis error: {exc}")
                ema_pull12_report = {
                    "department": "EMA_PULL12",
                    "status": "ERROR",
                    "report": {},
                    "error": str(exc),
                }
            active_strategy_reports["EMA_PULL12"] = ema_pull12_report

        market_report = self._run_module(
            self.market, data, symbol, "MARKET"
        )

        # Optional causal H1 context for flag-gated CEO Hybrid Gate (XAUUSDm variant_c_plus_a)
        h1_context_report: Optional[Dict[str, Any]] = None
        if h1_data is not None and isinstance(h1_data, pd.DataFrame) and len(h1_data) >= 220:
            try:
                h1_raw = self.market.analyze(h1_data, symbol=symbol)
                h1_dict = h1_raw.to_dict() if hasattr(h1_raw, "to_dict") else dict(h1_raw)
                h1_dict["close"] = float(h1_data["close"].iloc[-1])
                h1_context_report = {
                    "department": "H1_CONTEXT",
                    "status": h1_dict.get("status", "OK"),
                    "report": h1_dict,
                }
            except Exception as exc:
                self._log(f"H1_CONTEXT notice (fail-open): {exc}")

        # Send active strategy reports and market context to the CEO.
        report_delivery: Dict[str, bool] = {}
        for dept, rep in active_strategy_reports.items():
            report_delivery[dept] = self.send_to_ceo(dept, rep)
        report_delivery["MARKET"] = self.send_to_ceo("MARKET", market_report)
        if h1_context_report is not None:
            self.send_to_ceo("H1_CONTEXT", h1_context_report)

        # If any report failed to reach the CEO, block this cycle.
        if not all(report_delivery.values()):
            result.status = "BLOCK"
            result.message = "One or more reports failed to reach CEO."
            result.details = {
                "strategy_mode": strategy_mode,
                "amd": amd_report,
                "smc": smc_report,
                "sr_shift": sr_shift_report,
                "ema_pull12": ema_pull12_report,
                "market": market_report,
                "report_delivery": report_delivery,
            }
            return self._finish_analysis(result, data)

        decision = self.get_ceo_decision()

        # ========================================================
        # CEO VALIDATION DIAGNOSTICS
        # ========================================================
        # Diagnostic output only. Does not change strategy signals or decisions.

        print("\\n========== CEO VALIDATION DIAGNOSTICS ==========")

        for module, module_report in active_strategy_reports.items():
            details = module_report.get("report", {})
            if not isinstance(details, dict):
                details = {}

            print(
                f"[{module}] "
                f"Status={module_report.get('status')} | "
                f"Direction={details.get('direction')} | "
                f"Confidence={details.get('confidence')} | "
                f"Valid={details.get('valid')}"
            )

            if module_report.get("error"):
                print(f"[{module}] ENGINE ERROR: {module_report['error']}")

            for reason in details.get("reasons") or []:
                print(f"[{module}] Reason: {reason}")

        print("\\n---------- CEO DECISION ----------")
        print(f"Status: {decision.get('status')}")
        print(f"Reason: {decision.get('reason')}")

        for module, validation in (
            decision.get("strategy_reports") or {}
        ).items():
            if validation.get("no_report"):
                continue
            print(
                f"\\n[{module}] "
                f"Direction={validation.get('direction')} | "
                f"Confidence={validation.get('confidence')} | "
                f"Valid={validation.get('valid')}"
            )

            for error in validation.get("errors", []):
                print(f"[{module}] VALIDATION ERROR: {error}")

            for warning in validation.get("warnings", []):
                print(f"[{module}] WARNING: {warning}")

        for error in decision.get("errors", []):
            print(f"CEO ERROR: {error}")

        for conflict in decision.get("conflicts", []):
            print(f"CEO CONFLICT: {conflict}")

        print("===============================================\\n")

        result.details = {
            "strategy_mode": strategy_mode,
            "amd": amd_report,
            "smc": smc_report,
            "sr_shift": sr_shift_report,
            "ema_pull12": ema_pull12_report,
            "market": market_report,
            "ceo": decision,
            "report_delivery": report_delivery,
        }

        # CEO approval must be explicit. Do not infer approval from status/text.
        result.approved = (
            decision.get("approved_for_execution") is True
        )

        result.strategy = (
            decision.get("selected_strategy")
            or decision.get("strategy")
        )

        result.direction = (
            decision.get("selected_direction")
            or decision.get("direction")
            or decision.get("signal")
        )

        try:
            result.confidence = float(
                decision.get("confidence", 0.0)
            )
        except (TypeError, ValueError):
            result.confidence = 0.0

        result.status = str(
            decision.get("status")
            or decision.get("decision")
            or "WAIT"
        ).upper()

        result.message = str(
            decision.get("reason")
            or decision.get("message")
            or "CEO decision completed."
        )

        self._apply_source_attribution(
            result, strategy_mode, decision, active_strategy_reports
        )
        if result.source_engine:
            self._log(
                f"SOURCE ENGINE: {result.source_engine}"
                f" | profile={result.strategy_profile or '-'}"
                f" | setup={result.setup_type or '-'}"
                f" | magic={result.magic_number}"
                f" | comment={result.order_comment}"
                f" | mode={strategy_mode}"
                f"{' | DRY-RUN' if self.config.DRY_RUN else ''}"
            )

        # Safety gate: approval is mandatory.
        if (
            self.config.REQUIRE_CEO_APPROVAL
            and not result.approved
        ):
            result.status = (
                result.status
                if result.status in {"BLOCK", "BLOCKED", "ERROR"}
                else "WAIT"
            )

            result.execution_attempted = False
            self._log("CEO DID NOT APPROVE. EXECUTION BLOCKED.")

            return self._finish_analysis(result, data)

        # Pure-rule forensic guards for AMD_SMC (270001) only (no scoring system; daily caps untouched):
        # 1. XAUUSDm London/NY liquidity window (07:00-20:00 UTC)
        # 2. M5 displacement + H1 structure confirmation
        # 3. Opposing H4 S/R zone proximity gate
        # 4. Minimum structural M5 ATR SL floor (>= 1.2x M5 ATR)
        if strategy_mode == "AMD_SMC" and str(result.source_engine or "").upper() in {"AMD", "SMC"}:
            guard_block = self._apply_amd_smc_forensic_guards(
                data=data,
                symbol=symbol,
                direction=str(result.direction or "").upper(),
                decision=decision,
                h1_data=h1_data,
                h4_data=h4_data,
            )
            if guard_block is not None:
                result.approved = False
                result.status = "WAIT"
                result.execution_attempted = False
                result.message = guard_block
                if isinstance(result.details, dict):
                    result.details["amd_smc_guard_block"] = guard_block
                self._log(guard_block)
                return self._finish_analysis(result, data)

        # Pure-rule Research Lab runtime integration (no scoring system; fail-open; never touches TG_SIGNAL):
        # Consumes research_lab_latest.json, briefing_knowledge_latest.json,
        # news_calendar_feed.json / news_bias_predictions.json, and research_lab_proposals.json.
        try:
            from manager.modules.research_lab.runtime_context_bridge import (
                evaluate_lab_trade_guards,
            )
            last_px = float(data["close"].iloc[-1])
            hi_s = data["high"].astype(float)
            lo_s = data["low"].astype(float)
            cl_s = data["close"].astype(float)
            tr_s = pd.concat(
                [(hi_s - lo_s).abs(), (hi_s - cl_s.shift(1)).abs(), (lo_s - cl_s.shift(1)).abs()],
                axis=1,
            ).max(axis=1)
            cur_atr = float(tr_s.tail(14).mean()) if len(tr_s) >= 14 else float(tr_s.mean())
            lab_block, lab_ctx = evaluate_lab_trade_guards(
                symbol=symbol,
                direction=str(result.direction or "").upper(),
                price=last_px,
                m5_atr=cur_atr,
                source_engine=str(result.source_engine or strategy_mode),
            )
            if isinstance(result.details, dict):
                result.details["research_lab_context"] = lab_ctx
            if lab_block is not None:
                result.approved = False
                result.status = "WAIT"
                result.execution_attempted = False
                result.message = lab_block
                self._log(lab_block)
                return self._finish_analysis(result, data)
        except Exception as exc:
            self._log(f"Research Lab context notice (fail-open): {exc}")

        # Automatic execution is disabled by default (and always in DRY_RUN).
        if not self.config.AUTO_EXECUTE or self.config.DRY_RUN:
            result.execution_attempted = False

            planned = self._build_planned_order(decision, symbol, result)
            if planned is not None:
                result.details["planned_order"] = planned
            if self.config.DRY_RUN:
                result.message = (
                    f"DRY-RUN [{result.source_engine or 'UNKNOWN'}]: "
                    f"CEO approved {result.direction} {symbol}; no MT5 order sent. "
                    + result.message
                )
                self._log(
                    "DRY-RUN: planned order logged only. No MT5 order will be sent."
                )
            else:
                self._log(
                    "AUTO_EXECUTE=False. No MT5 order will be sent."
                )

            return self._finish_analysis(result, data)

        # Do not execute unless explicit CEO approval exists.
        execution = self.execute_approved_trade(
            decision=decision,
            symbol=symbol,
            strategy_profile=result.strategy_profile,
        )

        result.execution_attempted = True
        result.execution_success = bool(
            execution.get("success", False)
        )

        result.details["execution"] = execution

        if result.execution_success:
            result.status = "EXECUTED"
            result.message = "Execution engine reported success."
        else:
            result.status = "EXECUTION_FAILED"
            result.message = str(
                execution.get("message", "Execution failed.")
            )

        return self._finish_analysis(result, data)

    # ========================================================
    # EXECUTION
    # ========================================================

    def _build_planned_order(
        self,
        decision: Dict[str, Any],
        symbol: str,
        result: SystemResult,
    ) -> Optional[Dict[str, Any]]:
        """Describe the order that WOULD be sent (dry-run / AUTO_EXECUTE off)."""
        if not result.approved:
            return None
        report = decision.get("report") or {}
        if not isinstance(report, dict):
            report = {}
        if not report and isinstance(result.details, dict) and result.source_engine:
            mod_key = result.source_engine.lower()
            mod_payload = result.details.get(mod_key)
            if isinstance(mod_payload, dict) and isinstance(mod_payload.get("report"), dict):
                report = mod_payload["report"]
        return {
            "source_engine": result.source_engine,
            "strategy_profile": result.strategy_profile,
            "setup_type": result.setup_type,
            "symbol": symbol,
            "direction": result.direction,
            "signal_entry": report.get("entry") or decision.get("entry"),
            "stop_loss": (
                report.get("stop_loss")
                or report.get("stop")
                or decision.get("stop_loss")
                or decision.get("stop")
            ),
            "take_profit": (
                report.get("target")
                or report.get("take_profit")
                or decision.get("take_profit")
                or decision.get("target")
            ),
            "risk_reward": report.get("risk_reward"),
            "be_trigger_r": report.get("be_trigger_r"),
            "volume": self.config.DEFAULT_VOLUME,
            "magic_number": result.magic_number,
            "order_comment": result.order_comment,
            "dry_run": bool(self.config.DRY_RUN),
        }

    def execute_approved_trade(
        self,
        decision: Dict[str, Any],
        symbol: str,
        *,
        strategy_profile: Optional[str] = None,
    ) -> Dict[str, Any]:

        # Defense-in-depth safety checks. Fail closed by default.
        if not self.config.DEMO_ONLY:
            return {
                "success": False,
                "message": "Blocked: DEMO_ONLY must remain True.",
            }

        # This method must never send an order while automatic execution is off,
        # even if it is called directly rather than through analyze().
        if not self.config.AUTO_EXECUTE:
            return {
                "success": False,
                "message": "Blocked: AUTO_EXECUTE is False. No MT5 order sent.",
            }

        if self.config.DRY_RUN:
            return {
                "success": False,
                "message": "Blocked: DRY_RUN is True. No MT5 order sent.",
            }

        # Require the exact approval field emitted by CEOManager.
        if decision.get("approved_for_execution") is not True:
            return {
                "success": False,
                "message": "Explicit CEO execution approval is missing.",
            }

        direction = str(
            decision.get("selected_direction")
            or decision.get("direction")
            or decision.get("signal")
            or ""
        ).upper()

        if direction not in {"BUY", "SELL"}:
            return {
                "success": False,
                "message": f"Invalid direction: {direction}",
            }

        report = decision.get("report") or {}

        stop_loss = (
            report.get("stop_loss")
            or report.get("stop")
            or decision.get("stop_loss")
            or decision.get("stop")
        )

        take_profit = (
            report.get("target")
            or report.get("take_profit")
            or decision.get("take_profit")
            or decision.get("target")
        )

        if stop_loss is None or take_profit is None:
            return {
                "success": False,
                "message": "Stop Loss or Take Profit is missing.",
            }

        try:
            source_engine = str(
                decision.get("selected_strategy") or decision.get("strategy") or ""
            ).upper()
            order_magic = self._magic_number_for(source_engine, symbol)
            order_comment = self._order_comment_for(
                source_engine,
                strategy_profile
                or (report.get("profile") if isinstance(report, dict) else None),
                symbol,
            )

            # Enforce max open positions, cross-engine opposite-direction guard & daily caps
            cap_block = self._check_exposure_caps(
                symbol=symbol,
                order_magic=order_magic,
                source_engine=source_engine or "ENGINE",
                direction=direction,
            )
            if cap_block is not None:
                self._log(cap_block)
                return {
                    "success": False,
                    "message": cap_block,
                    "source_engine": source_engine or None,
                    "magic_number": order_magic,
                    "order_comment": order_comment,
                }

            # Enforce 0.5% demo equity risk cap on XAUUSDm (prevents 0.01L spike drawdowns)
            order_volume = float(self.config.DEFAULT_VOLUME)
            entry_hint = (
                report.get("entry")
                if isinstance(report, dict)
                else None
            ) or decision.get("entry")
            risk_block, adjusted_volume = self._check_xau_demo_equity_risk_cap(
                symbol=symbol,
                entry_price=entry_hint,
                stop_loss=float(stop_loss),
                requested_volume=order_volume,
            )
            if risk_block is not None:
                self._log(risk_block)
                return {
                    "success": False,
                    "message": risk_block,
                    "source_engine": source_engine or None,
                    "magic_number": order_magic,
                    "order_comment": order_comment,
                }
            order_volume = adjusted_volume

            execution_result = self.execution.execute(
                action=direction,
                symbol=symbol,
                volume=order_volume,
                stop_loss=float(stop_loss),
                take_profit=float(take_profit),
                comment=order_comment,
                magic_number=order_magic,
            )

            if hasattr(execution_result, "to_dict"):
                payload = execution_result.to_dict()
            elif isinstance(execution_result, dict):
                payload = dict(execution_result)
            else:
                payload = {
                    "success": bool(
                        getattr(execution_result, "success", False)
                    ),
                    "message": str(
                        getattr(execution_result, "message", "")
                    ),
                }
            payload.setdefault("source_engine", source_engine or None)
            payload["magic_number"] = order_magic
            payload["order_comment"] = order_comment
            return payload

        except Exception as exc:
            self._log(f"Execution error: {exc}")

            return {
                "success": False,
                "message": str(exc),
            }

    def _check_xau_demo_equity_risk_cap(
        self,
        *,
        symbol: str,
        entry_price: Any,
        stop_loss: float,
        requested_volume: float,
    ) -> tuple[Optional[str], float]:
        """Demo-scoped 0.5% equity risk cap on XAUUSDm to prevent 0.01L SL spike drawdowns."""
        if not self.config.DEMO_ONLY:
            return None, requested_volume
        if not str(symbol or "").strip().upper().startswith("XAU"):
            return None, requested_volume

        raw_pct = os.environ.get("NOUFAL_XAU_MAX_RISK_PCT")
        try:
            max_risk_pct = (
                float(raw_pct)
                if raw_pct is not None and str(raw_pct).strip() != ""
                else float(getattr(self.config, "XAU_DEMO_MAX_RISK_PCT", 0.5))
            )
        except (TypeError, ValueError):
            max_risk_pct = 0.5

        if max_risk_pct <= 0.0:
            return None, requested_volume

        try:
            import MetaTrader5 as mt5

            acc = mt5.account_info()
            si = mt5.symbol_info(symbol)
            if acc is None or si is None:
                return None, requested_volume

            equity = float(getattr(acc, "equity", 0.0) or 0.0)
            contract_size = float(getattr(si, "trade_contract_size", 100.0) or 100.0)
            vol_min = float(getattr(si, "volume_min", 0.01) or 0.01)
            vol_step = float(getattr(si, "volume_step", 0.01) or 0.01)

            px = None
            if entry_price is not None:
                try:
                    px = float(entry_price)
                except (TypeError, ValueError):
                    px = None
            if px is None or px <= 0:
                tick = mt5.symbol_info_tick(symbol)
                if tick is not None:
                    px = float(getattr(tick, "ask", 0.0) or getattr(tick, "bid", 0.0) or 0.0)

            if equity <= 0 or px is None or px <= 0:
                return None, requested_volume

            sl_dist = abs(px - float(stop_loss))
            if sl_dist <= 0:
                return None, requested_volume

            pct_cap_usd = equity * (max_risk_pct / 100.0)
            vol_min_usd = float(getattr(self.config, "XAU_DEMO_VOL_CAP_MIN_USD", 10.0) or 10.0)
            vol_max_usd = float(getattr(self.config, "XAU_DEMO_VOL_CAP_MAX_USD", 15.0) or 15.0)
            raw_usd = os.environ.get("NOUFAL_XAU_MAX_RISK_USD")
            if raw_usd is not None and str(raw_usd).strip() != "":
                try:
                    vol_cap_usd = float(raw_usd)
                except (TypeError, ValueError):
                    vol_cap_usd = 12.5
            else:
                # Volatility-aware $10-$15 breathing room from live XAUUSDm M15 ATR(14)
                vol_cap_usd = 12.5
                try:
                    rates_m15 = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M15, 1, 20)
                    if rates_m15 is not None and len(rates_m15) >= 15:
                        trs = []
                        for idx in range(1, len(rates_m15)):
                            hi = float(rates_m15[idx]["high"])
                            lo = float(rates_m15[idx]["low"])
                            pc = float(rates_m15[idx - 1]["close"])
                            trs.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
                        m15_atr = sum(trs[-14:]) / 14.0
                        if m15_atr > 0:
                            vol_cap_usd = max(vol_min_usd, min(vol_max_usd, round(m15_atr * 2.5, 2)))
                except Exception:
                    pass

            max_risk_usd = max(pct_cap_usd, vol_cap_usd)
            risk_at_req = sl_dist * requested_volume * contract_size
            if risk_at_req <= max_risk_usd:
                return None, requested_volume

            # Step down volume if possible; if even min lot (0.01L) exceeds cap, block
            max_lot = max_risk_usd / (sl_dist * contract_size)
            stepped_lot = int(max_lot / vol_step) * vol_step
            if stepped_lot >= vol_min:
                return None, round(stepped_lot, 2)

            min_lot_risk = sl_dist * vol_min * contract_size
            return (
                f"Blocked: XAUUSDm demo risk cap exceeded "
                f"(risk ${min_lot_risk:.2f} at {vol_min:.2f}L > cap ${max_risk_usd:.2f} "
                f"[vol-aware ${vol_cap_usd:.2f} / {max_risk_pct:.2f}% eq=${pct_cap_usd:.2f}]).",
                requested_volume,
            )
        except Exception as exc:
            self._log(f"XAU demo risk cap notice (fail-open): {exc}")
            return None, requested_volume

    def _check_exposure_caps(
        self,
        *,
        symbol: str,
        order_magic: int,
        source_engine: str,
        direction: Optional[str] = None,
    ) -> Optional[str]:
        """Enforce live MT5 concurrent open-position, cross-engine opposite-direction, and daily trade caps."""
        bot_magics = {
            LEGACY_MAGIC_NUMBER,
            SR_SHIFT_MAGIC_NUMBER,
            EMA_PULL12_MAGIC_NUMBER,
            270004,
        }
        opposite_guard_magics = {
            LEGACY_MAGIC_NUMBER,      # 270001 AMD_SMC
            SR_SHIFT_MAGIC_NUMBER,    # 270002 SR_SHIFT
            EMA_PULL12_MAGIC_NUMBER,  # 270003 EMA_PULL12
        }  # TG_SIGNAL (270004) is intentionally exempt from cross-engine opposite-direction blocking
        max_open_sym = int(getattr(self.config, "MAX_OPEN_POSITIONS_PER_ENGINE_SYMBOL", 1))
        max_open_eng = int(getattr(self.config, "MAX_OPEN_POSITIONS_PER_ENGINE", 2))
        max_open_tot = int(getattr(self.config, "MAX_OPEN_POSITIONS_TOTAL_BOTS", 0))
        max_day_eng = int(getattr(self.config, "MAX_DAILY_TRADES_PER_ENGINE", 4))
        max_day_tot = int(getattr(self.config, "MAX_DAILY_TRADES_TOTAL_BOTS", 0))

        # Optional live config override file (manager/exposure_limits.json)
        try:
            import json as _json
            from pathlib import Path as _Path
            cfg_file = _Path(__file__).resolve().parent / "exposure_limits.json"
            if cfg_file.is_file():
                ov = _json.loads(cfg_file.read_text(encoding="utf-8-sig"))
                if isinstance(ov, dict):
                    max_open_sym = int(ov.get("max_open_per_engine_symbol", max_open_sym))
                    max_open_eng = int(ov.get("max_open_per_engine", max_open_eng))
                    max_open_tot = int(ov.get("max_open_total_bots", max_open_tot))
                    max_day_eng = int(ov.get("max_daily_per_engine", max_day_eng))
                    max_day_tot = int(ov.get("max_daily_total_bots", max_day_tot))
                    per_eng = ov.get("per_engine_daily_caps")
                    if isinstance(per_eng, dict) and str(order_magic) in per_eng:
                        max_day_eng = int(per_eng[str(order_magic)])
        except Exception:
            pass

        try:
            import MetaTrader5 as mt5
            if mt5.terminal_info() is None:
                return None
            positions = mt5.positions_get() or []
            open_eng_sym = 0
            open_eng = 0
            open_tot = 0
            sym_up = str(symbol or "").upper()
            req_dir = str(direction or "").strip().upper()
            opp_conflict: Optional[Tuple[int, int, str]] = None
            for pos in positions:
                pm = int(getattr(pos, "magic", 0) or 0)
                psym = str(getattr(pos, "symbol", "")).upper()
                if pm in bot_magics:
                    open_tot += 1
                    if (
                        int(order_magic) in opposite_guard_magics
                        and psym == sym_up
                        and req_dir in {"BUY", "SELL"}
                        and pm != int(order_magic)
                    ):
                        ptype = int(getattr(pos, "type", -1))
                        pdir = "BUY" if ptype == 0 else ("SELL" if ptype == 1 else "")
                        if pdir and pdir != req_dir:
                            opp_conflict = (pm, int(getattr(pos, "ticket", 0) or 0), pdir)
                if pm == int(order_magic):
                    open_eng += 1
                    if psym == sym_up:
                        open_eng_sym += 1

            if opp_conflict is not None:
                c_magic, c_ticket, c_dir = opp_conflict
                return (
                    f"Blocked by cross-engine opposite-direction guard: {source_engine} ({order_magic}) "
                    f"{req_dir} on {symbol} conflicts with open {c_dir} bot position "
                    f"(magic={c_magic}, ticket={c_ticket})."
                )

            if max_open_sym > 0 and open_eng_sym >= max_open_sym:
                return (
                    f"Blocked by exposure cap: {source_engine} ({order_magic}) already has "
                    f"{open_eng_sym}/{max_open_sym} open position on {symbol}."
                )
            if max_open_eng > 0 and open_eng >= max_open_eng:
                return (
                    f"Blocked by exposure cap: {source_engine} ({order_magic}) reached "
                    f"{open_eng}/{max_open_eng} concurrent open positions."
                )
            if max_open_tot > 0 and open_tot >= max_open_tot:
                return (
                    f"Blocked by exposure cap: Total automated bot open positions reached "
                    f"{open_tot}/{max_open_tot}."
                )

            now_utc = datetime.now(timezone.utc)
            gst_tz = timezone(timedelta(hours=4))
            d_gst = now_utc.astimezone(gst_tz).date()
            day_start = datetime(d_gst.year, d_gst.month, d_gst.day, 0, 0, 0, tzinfo=gst_tz).astimezone(timezone.utc)
            deals = mt5.history_deals_get(day_start, now_utc + timedelta(minutes=2)) or []
            entry_in = int(getattr(mt5, "DEAL_ENTRY_IN", 0))
            day_eng = 0
            day_tot = 0
            for d in deals:
                if int(getattr(d, "entry", -1)) != entry_in:
                    continue
                dm = int(getattr(d, "magic", 0) or 0)
                if dm in bot_magics:
                    day_tot += 1
                if dm == int(order_magic):
                    day_eng += 1

            if max_day_eng > 0 and day_eng >= max_day_eng:
                return (
                    f"Blocked by daily trade cap: {source_engine} ({order_magic}) reached "
                    f"{day_eng}/{max_day_eng} trades today."
                )
            if max_day_tot > 0 and day_tot >= max_day_tot:
                return (
                    f"Blocked by daily trade cap: Total automated bot trades reached "
                    f"{day_tot}/{max_day_tot} today."
                )

            # 60-minute post-harvest same-direction cooldown per symbol
            cooldown_min = int(getattr(self.config, "POST_HARVEST_COOLDOWN_MINUTES", 60) or 60)
            if cooldown_min > 0 and req_dir in {"BUY", "SELL"}:
                entry_out = int(getattr(mt5, "DEAL_ENTRY_OUT", 1))
                deal_buy = int(getattr(mt5, "DEAL_TYPE_BUY", 0))
                deal_sell = int(getattr(mt5, "DEAL_TYPE_SELL", 1))
                cd_start = now_utc - timedelta(minutes=cooldown_min)
                cd_deals = mt5.history_deals_get(cd_start, now_utc + timedelta(minutes=2)) or []
                for d in cd_deals:
                    if int(getattr(d, "entry", -1)) != entry_out:
                        continue
                    if str(getattr(d, "symbol", "")).upper() != sym_up:
                        continue
                    cmt = str(getattr(d, "comment", "") or "").upper()
                    if "STAGNATION_HARVEST" not in cmt:
                        continue
                    dtype = int(getattr(d, "type", -1))
                    harvested_dir = "BUY" if dtype == deal_sell else ("SELL" if dtype == deal_buy else "")
                    if harvested_dir != req_dir:
                        continue
                    close_ts = int(getattr(d, "time", 0) or 0)
                    elapsed_min = max(0.0, (now_utc.timestamp() - close_ts) / 60.0)
                    if elapsed_min < float(cooldown_min):
                        rem_min = max(1, int(round(cooldown_min - elapsed_min)))
                        return (
                            f"Blocked by post-harvest cooldown: {symbol} {req_dir} closed by "
                            f"STAGNATION_HARVEST {elapsed_min:.1f}m ago (wait {rem_min}m / {cooldown_min}m cooldown)."
                        )
        except Exception:
            return None
        return None

    def _apply_amd_smc_forensic_guards(
        self,
        *,
        data: pd.DataFrame,
        symbol: str,
        direction: str,
        decision: Dict[str, Any],
        h1_data: Optional[pd.DataFrame] = None,
        h4_data: Optional[pd.DataFrame] = None,
    ) -> Optional[str]:
        """Pure-rule (zero-scoring) Entry, Context, and SL-floor guards for AMD_SMC (270001)."""
        if direction not in {"BUY", "SELL"} or len(data) < 20:
            return None

        sym_up = str(symbol or "").upper()
        last_bar = data.iloc[-1]
        prev_bar = data.iloc[-2]

        # Compute closed M5 ATR(14)
        highs = data["high"].astype(float)
        lows = data["low"].astype(float)
        closes = data["close"].astype(float)
        prev_closes = closes.shift(1)
        tr = pd.concat(
            [
                (highs - lows).abs(),
                (highs - prev_closes).abs(),
                (lows - prev_closes).abs(),
            ],
            axis=1,
        ).max(axis=1)
        m5_atr = float(tr.tail(14).mean()) if len(tr) >= 14 else float(tr.mean())
        if not (m5_atr > 0):
            return None

        # Gate 1 (Data & Market Context): XAUUSDm active London/NY liquidity hours (07:00-20:00 UTC)
        if "XAU" in sym_up:
            bar_hour_utc = None
            if "time" in data.columns:
                try:
                    ts = pd.Timestamp(last_bar["time"])
                    if ts.tzinfo is None:
                        ts = ts.tz_localize("UTC")
                    else:
                        ts = ts.tz_convert("UTC")
                    bar_hour_utc = int(ts.hour)
                except Exception:
                    bar_hour_utc = None
            if bar_hour_utc is None:
                from datetime import timezone as _tz
                bar_hour_utc = int(datetime.now(_tz.utc).hour)
            if not (7 <= bar_hour_utc < 20):
                return (
                    f"AMD_SMC Session Gate: {symbol} blocked outside London/NY liquidity hours "
                    f"(07:00-20:00 UTC; current={bar_hour_utc:02d}:00 UTC)."
                )

        # Gate 2 (Entry & Confirmation — pure price-action rule, zero scoring):
        # Require a closed M5 displacement candle in the trade direction
        b_open = float(last_bar["open"])
        b_high = float(last_bar["high"])
        b_low = float(last_bar["low"])
        b_close = float(last_bar["close"])
        b_range = max(b_high - b_low, 1e-9)
        body = abs(b_close - b_open)
        min_body = 0.25 * m5_atr

        if direction == "BUY":
            close_pos = (b_close - b_low) / b_range
            broke_prev = b_close > float(prev_bar["high"])
            if not (b_close > b_open and body >= min_body and (close_pos >= 0.60 or broke_prev)):
                return (
                    f"AMD_SMC M5 Displacement Gate: BUY skipped (weak/non-displaced M5 close; "
                    f"body={body:.3f}, min={min_body:.3f}, close_pos={close_pos:.2f})."
                )
        else:
            close_pos = (b_high - b_close) / b_range
            broke_prev = b_close < float(prev_bar["low"])
            if not (b_close < b_open and body >= min_body and (close_pos >= 0.60 or broke_prev)):
                return (
                    f"AMD_SMC M5 Displacement Gate: SELL skipped (weak/non-displaced M5 close; "
                    f"body={body:.3f}, min={min_body:.3f}, close_pos={close_pos:.2f})."
                )

        # Gate 2b (H1 Structure/Trend Alignment — pure rule, no scoring)
        if h1_data is not None and len(h1_data) >= 55 and "close" in h1_data.columns:
            h1_close = h1_data["close"].astype(float)
            ema20 = float(h1_close.ewm(span=20, adjust=False).mean().iloc[-1])
            ema50 = float(h1_close.ewm(span=50, adjust=False).mean().iloc[-1])
            h1_last = float(h1_close.iloc[-1])
            if direction == "BUY" and h1_last < ema50 and ema20 < ema50:
                return (
                    f"AMD_SMC H1 Structure Gate: BUY blocked against confirmed H1 downtrend "
                    f"(H1 close={h1_last:.2f} < EMA50={ema50:.2f}, EMA20={ema20:.2f})."
                )
            if direction == "SELL" and h1_last > ema50 and ema20 > ema50:
                return (
                    f"AMD_SMC H1 Structure Gate: SELL blocked against confirmed H1 uptrend "
                    f"(H1 close={h1_last:.2f} > EMA50={ema50:.2f}, EMA20={ema20:.2f})."
                )

        # Gate 3 (Opposing H4 S/R Zone Gate — skip entries directly into opposing H4 S/R)
        h4_resistances = []
        h4_supports = []
        if h4_data is not None and len(h4_data) >= 15:
            h4_h = h4_data["high"].astype(float).values
            h4_l = h4_data["low"].astype(float).values
            for idx in range(2, len(h4_h) - 2):
                if h4_h[idx] >= max(h4_h[idx - 2], h4_h[idx - 1], h4_h[idx + 1], h4_h[idx + 2]):
                    h4_resistances.append(float(h4_h[idx]))
                if h4_l[idx] <= min(h4_l[idx - 2], h4_l[idx - 1], h4_l[idx + 1], h4_l[idx + 2]):
                    h4_supports.append(float(h4_l[idx]))
        else:
            try:
                import json as _json
                from pathlib import Path as _Path
                bk_path = _Path(__file__).resolve().parent / "modules" / "research_lab" / "reports" / "briefing_knowledge_latest.json"
                if bk_path.is_file():
                    bk = _json.loads(bk_path.read_text(encoding="utf-8-sig"))
                    sym_bk = (bk.get("symbols") or {}).get(symbol) or {}
                    sr = sym_bk.get("support_resistance") or {}
                    for z in (sr.get("resistance") or []):
                        lvl = z.get("level") if isinstance(z, dict) else z
                        if isinstance(lvl, (int, float)):
                            h4_resistances.append(float(lvl))
                    for z in (sr.get("support") or []):
                        lvl = z.get("level") if isinstance(z, dict) else z
                        if isinstance(lvl, (int, float)):
                            h4_supports.append(float(lvl))
            except Exception:
                pass

        sr_buffer = max(0.8 * m5_atr, b_close * 0.0012)
        if direction == "BUY" and h4_resistances:
            overhead = [r for r in h4_resistances if b_close <= r <= b_close + sr_buffer]
            if overhead:
                nearest_r = min(overhead)
                return (
                    f"AMD_SMC H4 S/R Gate: BUY blocked directly into opposing H4 resistance "
                    f"@ {nearest_r:.2f} (price={b_close:.2f}, buf={sr_buffer:.2f})."
                )
        if direction == "SELL" and h4_supports:
            underfoot = [s for s in h4_supports if b_close - sr_buffer <= s <= b_close]
            if underfoot:
                nearest_s = max(underfoot)
                return (
                    f"AMD_SMC H4 S/R Gate: SELL blocked directly into opposing H4 support "
                    f"@ {nearest_s:.2f} (price={b_close:.2f}, buf={sr_buffer:.2f})."
                )

        # Gate 4 (Execution & Risk — Minimum Structural M5 ATR SL Floor >= 1.2x M5 ATR):
        # Prevents stops inside spread/M1 noise without rejecting valid setups.
        report = decision.get("report")
        if not isinstance(report, dict):
            report = {}
            decision["report"] = report

        raw_sl = (
            report.get("stop_loss")
            or report.get("stop")
            or decision.get("stop_loss")
            or decision.get("stop")
        )
        raw_tp = (
            report.get("target")
            or report.get("take_profit")
            or decision.get("take_profit")
            or decision.get("target")
        )
        entry_ref = float(report.get("entry") or decision.get("entry") or b_close)
        min_sl_dist = 1.2 * m5_atr
        target_sl_dist = 1.25 * m5_atr
        if raw_sl is not None:
            try:
                sl_val = float(raw_sl)
                cur_dist = abs(entry_ref - sl_val)
                if cur_dist < min_sl_dist:
                    new_sl = (
                        entry_ref - target_sl_dist
                        if direction == "BUY"
                        else entry_ref + target_sl_dist
                    )
                    report["stop_loss"] = new_sl
                    decision["stop_loss"] = new_sl
                    if raw_tp is not None:
                        tp_val = float(raw_tp)
                        tp_dist = abs(tp_val - entry_ref)
                        if tp_dist < 1.5 * target_sl_dist:
                            new_tp = (
                                entry_ref + 1.8 * target_sl_dist
                                if direction == "BUY"
                                else entry_ref - 1.8 * target_sl_dist
                            )
                            report["target"] = new_tp
                            report["take_profit"] = new_tp
                            decision["take_profit"] = new_tp
                    self._log(
                        f"AMD_SMC ATR SL Floor: widened {symbol} {direction} SL "
                        f"from {sl_val:.3f} (dist={cur_dist:.3f}) to {new_sl:.3f} "
                        f"(>= 1.2x M5 ATR={m5_atr:.3f})."
                    )
            except (TypeError, ValueError):
                pass

        return None

    # ========================================================
    # OPEN POSITION PROTECTION
    # ========================================================

    def manage_open_positions(self) -> Dict[str, Any]:
        """Safely run breakeven/trailing SL protection in verified Demo auto mode."""
        if not self.config.DEMO_ONLY:
            return {
                "success": False,
                "managed": 0,
                "modified": 0,
                "skipped": 0,
                "errors": ["Blocked: DEMO_ONLY must remain True."],
            }

        if not self.config.AUTO_EXECUTE:
            return {
                "success": True,
                "managed": 0,
                "modified": 0,
                "skipped": 0,
                "errors": [],
                "message": "Position protection skipped while AUTO_EXECUTE is False.",
            }

        try:
            return self.execution.manage_open_positions()
        except Exception as exc:
            self._log(f"Position protection error: {exc}")
            return {
                "success": False,
                "managed": 0,
                "modified": 0,
                "skipped": 0,
                "errors": [str(exc)],
            }

    # ========================================================
    # STATUS
    # ========================================================

    def get_status(self) -> Dict[str, Any]:
        return {
            "system": self.config.SYSTEM_NAME,
            "version": self.config.VERSION,
            "running": self.running,
            "strategy_mode": self.config.STRATEGY_MODE,
            "available_strategies": ["AMD", "SMC", "SR_SHIFT", "EMA_PULL12"],
            "demo_only": self.config.DEMO_ONLY,
            "require_ceo_approval": (
                self.config.REQUIRE_CEO_APPROVAL
            ),
            "auto_execute": self.config.AUTO_EXECUTE,
            "dry_run": bool(self.config.DRY_RUN),
            "magic_number": int(self.execution_config.magic_number),
            "order_comment": str(self.execution_config.order_comment),
            "last_result": (
                self.last_result.to_dict()
                if self.last_result
                else None
            ),
        }


# ============================================================
# SAFE STARTUP TEST
# ============================================================

def startup_test() -> bool:

    print()
    print("=" * 65)
    print(" NOUFAL TRADING SYSTEM - STARTUP TEST")
    print("=" * 65)

    try:
        system = SystemManager()

        print("AMD Engine       : READY")
        print("SMC Engine       : READY")
        print("SR+Shift Engine  : READY (Option A: R19B XAUUSDm + R02 BTCUSDm)")
        print("EMA Pull12 Engine: READY (Setup 4 BTC: R2M BTCUSDm | XAU: R2A XAUUSDm)")
        print("Market Analysis  : READY")
        print("CEO Manager      : READY")
        print("Execution Engine : READY")
        print("Telegram Module  : LOADED")

        print()
        print(f"STRATEGY_MODE    : {system.config.STRATEGY_MODE}")
        print(f"DEMO_ONLY        : {system.config.DEMO_ONLY}")
        print(
            f"CEO APPROVAL     : "
            f"{system.config.REQUIRE_CEO_APPROVAL}"
        )
        print(
            f"AUTO_EXECUTE     : "
            f"{system.config.AUTO_EXECUTE}"
        )

        print()
        print("SYSTEM MANAGER LOADED SUCCESSFULLY")
        print("NO TRADE WAS EXECUTED.")
        print("=" * 65)

        return True

    except Exception as exc:
        print()
        print("SYSTEM MANAGER STARTUP ERROR")
        print(f"ERROR: {exc}")
        traceback.print_exc()
        return False


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    startup_test()

