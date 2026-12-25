"""
Deep Research Lab - Research Coordinator

Coordinates existing research modules and collects their reports.

Safety:
- Research only. No trading signals or order execution.
- Does not change strategy settings.
- Does not rerun historical backtests.
- Research evaluation is never live-trading approval.
- Existing report schemas and module entry points are preserved.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import data_ingestion
from .Market_data_tab import MarketDataTab
from .amd_research import AMDResearch
from .backtest_analysis import BacktestAnalysis
from .command_dispatcher import ResearchCommandDispatcher
from .knowledge_base import KnowledgeBase
from .market_regime import MarketRegimeResearch
from .news_research import NewsResearch
from .pattern_discovery import PatternDiscovery
from .research_evaluator import ResearchEvaluator
from .risk_research import RiskResearch
from .smc_research import SMCResearch
from .strategy_research import StrategyResearch


logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class ResearchCoordinator:
    """Coordinate research modules without executing trading orders."""

    def __init__(self) -> None:
        self.amd_research = AMDResearch()
        self.smc_research = SMCResearch()
        self.news_research = NewsResearch()
        self.pattern_discovery = PatternDiscovery()
        self.market_regime = MarketRegimeResearch()
        self.risk_research = RiskResearch()
        self.strategy_research = StrategyResearch()
        self.backtest_analysis = BacktestAnalysis()
        self.knowledge_base = KnowledgeBase()
        self.market_data_tab = MarketDataTab()
        self.research_evaluator = ResearchEvaluator()

        self.dispatcher = ResearchCommandDispatcher()

        # Keep the latest reports in memory and persist coordinated runs to disk.
        self.last_reports: dict[str, dict[str, Any]] = {}
        self.last_evaluations: dict[str, dict[str, Any]] = {}

        self._register_handlers()

    # =========================================================
    # COMMAND HANDLERS
    # =========================================================

    def _register_handlers(self) -> None:
        handlers: dict[str, Callable[[str], Any]] = {
            "research_coordinator": self._handle_coordinator_command,
            "data_ingestion": self._handle_data_command,
            "amd_research": self._run_amd,
            "smc_research": self._run_smc,
            "news_research": self._run_news,
            "pattern_discovery": self._run_patterns,
            "market_regime": self._run_market_regime,
            "risk_research": self._run_risk,
            "strategy_research": self._run_strategy,
            "backtest_analysis": self._run_backtest_analysis,
            "knowledge_base": self._run_knowledge_base,
            "market_data_tab": self._run_market_data_tab,
            "research_evaluator": self._run_evaluator,
        }

        for module_name, handler in handlers.items():
            self.dispatcher.register_handler(module_name, handler)

    # =========================================================
    # REPORT PERSISTENCE
    # =========================================================

    def _save_latest_report(self, report: dict[str, Any]) -> bool:
        """Atomically save a coordinated research report.

        The previous latest report is copied to a timestamped backup before
        replacement. A persistence failure is logged and reported, but never
        interrupts research execution or changes trading state.
        """
        if (
            not isinstance(report, dict)
            or report.get("module") != "RESEARCH_COORDINATOR"
        ):
            logger.warning(
                "Skipped persistence: result is not a coordinator report."
            )
            return False

        report_dir = (
            PROJECT_ROOT
            / "manager"
            / "modules"
            / "research_lab"
            / "reports"
        )
        report_path = report_dir / "research_lab_latest.json"
        temp_path: Path | None = None

        try:
            report_dir.mkdir(parents=True, exist_ok=True)

            report["research_only"] = True
            report["trading_enabled"] = False
            report["orders_sent"] = 0
            report["live_trading_approved"] = False
            report["backtest_rerun"] = False
            report["strategy_changed"] = False
            report["saved_at_utc"] = datetime.now(timezone.utc).isoformat()
            report["report_saved_to"] = str(
                report_path.relative_to(PROJECT_ROOT)
            )
            report["report_persistence"] = {
                "status": "saved",
                "backup_created": report_path.exists(),
            }

            # Preserve the previous latest report before replacing it.
            if report_path.exists():
                timestamp = datetime.now(timezone.utc).strftime(
                    "%Y%m%dT%H%M%S_%fZ"
                )
                backup_path = report_dir / (
                    f"research_lab_latest.backup_{timestamp}.json"
                )
                shutil.copy2(report_path, backup_path)
                report["report_persistence"]["backup_path"] = str(
                    backup_path.relative_to(PROJECT_ROOT)
                )

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=report_dir,
                prefix="research_lab_latest.",
                suffix=".tmp",
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                json.dump(
                    report,
                    temp_file,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                )
                temp_file.write("\n")
                temp_file.flush()
                os.fsync(temp_file.fileno())

            os.replace(temp_path, report_path)
            temp_path = None
            logger.info("Research report saved to %s", report_path)
            return True

        except Exception as exc:
            logger.exception("Could not persist Research Lab report.")
            report["report_persistence"] = {
                "status": "failed",
                "message": f"{type(exc).__name__}: {exc}",
            }
            return False

        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning(
                        "Could not remove temporary report file: %s",
                        temp_path,
                    )

    # =========================================================
    # SAFETY AND REPORT HELPERS
    # =========================================================

    @staticmethod
    def _apply_research_safety(
        report: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Return a safe report copy.

        A module report can never authorize execution through this
        coordinator. The original module report is not mutated here.
        """
        safe = dict(report)
        safe["trading_enabled"] = False
        safe["orders_sent"] = 0
        safe["live_trading_approved"] = False
        safe["strategy_changed"] = False
        safe["backtest_rerun"] = False
        return safe

    @staticmethod
    def _is_complete_research_report(
        report: dict[str, Any],
    ) -> bool:
        """Return True only for genuinely complete research outputs.

        A module may set research_completed=True while reporting gaps,
        cautions, blockers, or unavailable data. Such reports remain
        useful outputs, but must not count as fully complete.
        """
        if not isinstance(report, dict):
            return False

        if report.get("research_completed") is not True:
            return False

        status = str(report.get("status", "")).strip().lower()
        non_complete_statuses = {
            "completed_with_gaps",
            "completed_with_cautions",
            "completed_with_blockers",
            "insufficient_evidence",
            "insufficient_data",
            "data_unavailable",
            "invalid_data",
            "invalid_event_data",
            "read_error",
            "error",
            "failed",
            "blocked",
            "invalid_report",
        }

        return status not in non_complete_statuses

    @staticmethod
    def _error_report(
        module_name: str,
        exc: Exception,
    ) -> dict[str, Any]:
        logger.exception("%s failed", module_name)

        return {
            "module": module_name.upper(),
            "status": "error",
            "research_completed": False,
            "message": f"{type(exc).__name__}: {exc}",
            "trading_enabled": False,
            "orders_sent": 0,
            "live_trading_approved": False,
        }

    def _record(
        self,
        key: str,
        operation: Callable[[], Any],
    ) -> dict[str, Any]:
        """Run one module and retain a normalized report."""
        try:
            raw_report = operation()

            if not isinstance(raw_report, dict):
                raw_report = {
                    "module": key.upper(),
                    "status": "invalid_report",
                    "research_completed": False,
                    "message": (
                        "The research module did not return a dictionary."
                    ),
                }

            report = self._apply_research_safety(raw_report)

        except Exception as exc:
            report = self._error_report(key, exc)

        report.setdefault("module", key.upper())
        report.setdefault("status", "unknown")
        report.setdefault("research_completed", False)
        report.setdefault("message", "")
        report["trading_enabled"] = False
        report["orders_sent"] = 0
        report["live_trading_approved"] = False

        self.last_reports[key] = report
        return report

    @staticmethod
    def _result_for_dispatch(
        report: dict[str, Any],
        command: str,
    ) -> dict[str, Any]:
        result = dict(report)
        result.setdefault("command", command)

        # Never pass a report through as execution authorization.
        result["trading_enabled"] = False
        result["orders_sent"] = 0
        result["live_trading_approved"] = False

        return result

    # =========================================================
    # INDIVIDUAL MODULE OPERATIONS
    # =========================================================

    def _run_amd(self, command: str) -> dict[str, Any]:
        report = self._record(
            "amd_research",
            lambda: self.amd_research.run(command),
        )
        return self._result_for_dispatch(report, command)

    def _run_smc(self, command: str) -> dict[str, Any]:
        report = self._record(
            "smc_research",
            lambda: self.smc_research.run(command),
        )
        return self._result_for_dispatch(report, command)

    def _run_news(self, command: str) -> dict[str, Any]:
        report = self._record(
            "news_research",
            lambda: self.news_research.run(command),
        )
        return self._result_for_dispatch(report, command)

    def _run_patterns(self, command: str) -> dict[str, Any]:
        report = self._record(
            "pattern_discovery",
            lambda: self.pattern_discovery.run(command),
        )
        return self._result_for_dispatch(report, command)

    def _run_risk(self, command: str) -> dict[str, Any]:
        report = self._record(
            "risk_research",
            lambda: self.risk_research.run(command),
        )
        return self._result_for_dispatch(report, command)

    def _run_strategy(self, command: str) -> dict[str, Any]:
        report = self._record(
            "strategy_research",
            lambda: self.strategy_research.run(command),
        )
        return self._result_for_dispatch(report, command)

    def _run_backtest_analysis(
        self,
        command: str,
    ) -> dict[str, Any]:
        report = self._record(
            "backtest_analysis",
            lambda: self.backtest_analysis.run(command),
        )
        return self._result_for_dispatch(report, command)

    def _run_knowledge_base(
        self,
        command: str,
    ) -> dict[str, Any]:
        report = self._record(
            "knowledge_base",
            lambda: self.knowledge_base.run(command),
        )
        return self._result_for_dispatch(report, command)

    def _run_market_data_tab(
        self,
        command: str,
    ) -> dict[str, Any]:
        report = self._record(
            "market_data_tab",
            lambda: self.market_data_tab.run(command),
        )
        return self._result_for_dispatch(report, command)

    @staticmethod
    def _extract_symbol(
        command: str,
        default: str = "XAUUSDm",
    ) -> str:
        """Extract a requested trading symbol from a research command."""
        text = str(command or "")
        normalized = f" {re.sub(r'[^a-z0-9]+', ' ', text.lower()).strip()} "
        symbol_aliases = (
            ("xauusdm", "XAUUSDm"),
            ("btcusdm", "BTCUSDm"),
            ("ethusdm", "ETHUSDm"),
            ("eurusdm", "EURUSDm"),
            ("gbpusdm", "GBPUSDm"),
            ("usdjpym", "USDJPYm"),
            ("xauusd", "XAUUSDm"),
            ("btcusd", "BTCUSDm"),
            ("ethusd", "ETHUSDm"),
            ("eurusd", "EURUSDm"),
            ("gbpusd", "GBPUSDm"),
            ("usdjpy", "USDJPYm"),
            ("bitcoin", "BTCUSDm"),
            ("btc", "BTCUSDm"),
            ("gold", "XAUUSDm"),
            ("xau", "XAUUSDm"),
        )
        for token, mapped in symbol_aliases:
            if f" {token} " in normalized:
                return mapped

        generic_match = re.search(r"\b([A-Z]{6}m)\b", text)
        if generic_match:
            return generic_match.group(1)

        return default

    @staticmethod
    def _parse_time_series(series: Any, pd_module: Any) -> Any:
        """Parse ISO strings or Unix epoch timestamps (s/ms/us/ns) to UTC."""
        if pd_module.api.types.is_datetime64_any_dtype(series):
            return pd_module.to_datetime(series, utc=True, errors="coerce")

        numeric = pd_module.to_numeric(series, errors="coerce")
        non_null = series.notna()
        if non_null.any() and numeric.loc[non_null].notna().all():
            max_abs = float(numeric.dropna().abs().max())
            if max_abs >= 1e17:
                unit = "ns"
            elif max_abs >= 1e14:
                unit = "us"
            elif max_abs >= 1e11:
                unit = "ms"
            else:
                unit = "s"
            return pd_module.to_datetime(
                numeric,
                unit=unit,
                utc=True,
                errors="coerce",
            )

        parsed = pd_module.to_datetime(series, utc=True, errors="coerce")
        fallback_mask = parsed.isna() & numeric.notna()
        if fallback_mask.any():
            fallback_vals = numeric.loc[fallback_mask]
            ms_mask = fallback_vals.abs() >= 1e11
            if ms_mask.any():
                parsed.loc[fallback_vals.index[ms_mask]] = pd_module.to_datetime(
                    fallback_vals.loc[ms_mask],
                    unit="ms",
                    utc=True,
                    errors="coerce",
                )
            if (~ms_mask).any():
                parsed.loc[fallback_vals.index[~ms_mask]] = pd_module.to_datetime(
                    fallback_vals.loc[~ms_mask],
                    unit="s",
                    utc=True,
                    errors="coerce",
                )
        return parsed

    # =========================================================
    # DATA INVENTORY
    # =========================================================

    def run_inventory(self) -> dict[str, Any]:
        """
        Inventory files only.

        Inventory success is not research completion or data validation.
        """
        try:
            files = data_ingestion.inventory_existing_data()

            report = {
                "module": "DATA_INGESTION",
                "status": "inventory_completed",
                "research_completed": False,
                "files_found": len(files),
                "files": files,
                "message": (
                    "Inventory completed. File contents and data quality "
                    "must be validated before research use."
                ),
                "trading_enabled": False,
                "orders_sent": 0,
                "live_trading_approved": False,
            }

        except Exception as exc:
            report = self._error_report("data_ingestion", exc)

        self.last_reports["data_ingestion"] = report
        return report

    def _handle_data_command(
        self,
        command: str,
    ) -> dict[str, Any]:
        report = dict(self.run_inventory())
        report["command"] = command
        self.last_reports["data_ingestion"] = report
        return report

    # =========================================================
    # MARKET REGIME DATA LOADING
    # =========================================================

    def _load_existing_candles(
        self,
        symbol: str,
    ) -> tuple[Any, str | None]:
        """
        Find a suitable existing OHLC CSV for the requested symbol.

        Does not connect to MT5, download prices, or generate candles.
        """
        try:
            import pandas as pd
        except ImportError as exc:
            raise RuntimeError(
                "pandas is required for market-regime analysis."
            ) from exc

        project_root = PROJECT_ROOT.resolve()
        candidates: list[tuple[int, Any, Path]] = []

        for source in data_ingestion.find_data_files(
            extensions=(".csv",)
        ):
            try:
                path = Path(source).resolve()

                if not path.is_relative_to(project_root):
                    logger.warning(
                        "Skipping source outside project root: %s",
                        path,
                    )
                    continue

                rows = data_ingestion.read_data_file(path)

            except Exception as exc:
                logger.warning(
                    "Skipping unreadable market-data candidate: %s",
                    exc,
                )
                continue

            if not isinstance(rows, list) or not rows:
                continue

            frame = pd.DataFrame(rows)
            frame.columns = [
                str(column).strip().lower()
                for column in frame.columns
            ]

            required = {"open", "high", "low", "close"}
            if not required.issubset(frame.columns):
                continue

            time_key = next(
                (
                    name for name in (
                        "time", "timestamp", "datetime", "date"
                    )
                    if name in frame.columns
                ),
                None,
            )

            if time_key is None:
                continue

            # Do not assume an unlabelled CSV belongs to the requested
            # symbol. Require explicit symbol metadata for this search.
            if "symbol" not in frame.columns:
                continue

            frame = frame[
                frame["symbol"].astype(str).str.strip().str.upper()
                == symbol.upper()
            ].copy()

            if frame.empty:
                continue

            frame = frame.rename(columns={time_key: "time"})

            for column in ("open", "high", "low", "close"):
                frame[column] = pd.to_numeric(
                    frame[column],
                    errors="coerce",
                )

            frame["time"] = self._parse_time_series(frame["time"], pd)

            frame = frame.dropna(
                subset=[
                    "time", "open", "high", "low", "close"
                ]
            )

            # Reject malformed OHLC bars rather than quietly relying
            # on their values.
            valid = (
                (frame["low"] > 0)
                & (frame["high"] >= frame["low"])
                & (frame["high"] >= frame["open"])
                & (frame["high"] >= frame["close"])
                & (frame["low"] <= frame["open"])
                & (frame["low"] <= frame["close"])
            )
            frame = frame.loc[valid].copy()

            frame = frame.sort_values("time").reset_index(drop=True)

            if frame["time"].duplicated().any():
                logger.warning(
                    "Skipping %s: duplicate candle timestamps exist.",
                    path.name,
                )
                continue

            minimum = getattr(
                self.market_regime,
                "MINIMUM_CANDLES",
                210,
            )

            if len(frame) < minimum:
                continue

            # Prefer the most recent eligible dataset; if timestamps
            # tie, prefer the dataset with more rows.
            candidates.append((len(frame), frame, path))

        if not candidates:
            minimum = getattr(
                self.market_regime,
                "MINIMUM_CANDLES",
                210,
            )
            mt5 = None
            initialized_here = False

            try:
                import MetaTrader5 as mt5_module
                mt5 = mt5_module

                if mt5.terminal_info() is None:
                    if not mt5.initialize():
                        logger.warning(
                            "MT5 initialization failed for %s: %s",
                            symbol,
                            mt5.last_error(),
                        )
                        return None, None
                    initialized_here = True

                info = mt5.symbol_info(symbol)
                if info is None or not info.visible:
                    if not mt5.symbol_select(symbol, True):
                        logger.warning("MT5 symbol unavailable: %s", symbol)
                        return None, None

                rates = mt5.copy_rates_from_pos(
                    symbol,
                    mt5.TIMEFRAME_M5,
                    1,
                    max(minimum + 20, 500),
                )

                if rates is None or len(rates) < minimum:
                    logger.warning(
                        "Insufficient closed MT5 M5 candles for %s; "
                        "received %s; required %s.",
                        symbol,
                        0 if rates is None else len(rates),
                        minimum,
                    )
                    return None, None

                frame = pd.DataFrame(rates)
                frame["time"] = pd.to_datetime(
                    frame["time"],
                    unit="s",
                    utc=True,
                    errors="coerce",
                )

                for column in ("open", "high", "low", "close"):
                    frame[column] = pd.to_numeric(
                        frame[column],
                        errors="coerce",
                    )

                frame = frame.dropna(
                    subset=["time", "open", "high", "low", "close"]
                )

                valid = (
                    (frame["low"] > 0)
                    & (frame["high"] >= frame["low"])
                    & (frame["high"] >= frame["open"])
                    & (frame["high"] >= frame["close"])
                    & (frame["low"] <= frame["open"])
                    & (frame["low"] <= frame["close"])
                )
                frame = frame.loc[valid].copy()
                frame = frame.sort_values("time").reset_index(drop=True)

                if (
                    len(frame) < minimum
                    or frame["time"].duplicated().any()
                ):
                    logger.warning(
                        "MT5 candle validation failed for %s.",
                        symbol,
                    )
                    return None, None

                logger.info(
                    "Market Regime loaded %s closed M5 candles from MT5 for %s.",
                    len(frame),
                    symbol,
                )
                return frame, f"MT5:{symbol}:M5"

            except ImportError:
                logger.warning(
                    "MetaTrader5 package unavailable; "
                    "Market Regime data remains unavailable."
                )
                return None, None
            except Exception:
                logger.exception(
                    "Could not load closed MT5 candles for %s.",
                    symbol,
                )
                return None, None
            finally:
                if initialized_here and mt5 is not None:
                    try:
                        mt5.shutdown()
                    except Exception:
                        logger.warning(
                            "Could not shut down MT5 connection cleanly."
                        )

        candidates.sort(
            key=lambda item: (
                item[1]["time"].iloc[-1],
                item[0],
            ),
            reverse=True,
        )

        _, frame, path = candidates[0]

        return frame, str(path.relative_to(project_root))

    def _run_market_regime(
        self,
        command: str,
    ) -> dict[str, Any]:
        symbol = self._extract_symbol(command, default="XAUUSDm")

        try:
            frame, source_path = self._load_existing_candles(symbol)
        except Exception as exc:
            report = self._error_report("market_regime", exc)
            self.last_reports["market_regime"] = report
            return self._result_for_dispatch(report, command)

        if frame is None:
            report = {
                "module": "MARKET_REGIME",
                "status": "data_unavailable",
                "research_completed": False,
                "command": command,
                "symbol": symbol,
                "message": (
                    "No eligible timestamped OHLC CSV with explicit "
                    "matching symbol metadata and enough candles was "
                    "found. No data was fetched or invented."
                ),
                "trading_enabled": False,
                "orders_sent": 0,
                "live_trading_approved": False,
            }
            self.last_reports["market_regime"] = report
            return report

        report = self._record(
            "market_regime",
            lambda: self.market_regime.run(
                command=command,
                data=frame,
                symbol=symbol,
            ),
        )

        report["source"] = source_path
        return self._result_for_dispatch(report, command)

    # =========================================================
    # RESEARCH EVALUATOR
    # =========================================================

    def _run_evaluator(
        self,
        command: str,
    ) -> dict[str, Any]:
        if not self.last_reports:
            return {
                "module": "RESEARCH_EVALUATOR",
                "status": "awaiting_report",
                "research_completed": False,
                "command": command,
                "message": (
                    "No reports exist in this process yet. "
                    "Run a research command first."
                ),
                "live_trading_approved": False,
                "trading_enabled": False,
                "orders_sent": 0,
            }

        normalized = " ".join(command.lower().split())

        aliases = {
            "amd": "amd_research",
            "smc": "smc_research",
            "news": "news_research",
            "pattern": "pattern_discovery",
            "risk": "risk_research",
            "strategy": "strategy_research",
            "backtest": "backtest_analysis",
            "regime": "market_regime",
        }

        selected = None

        # Prefer specific module identifiers to loose substring
        # matching. This avoids accidental matches in unrelated text.
        for keyword, module_key in aliases.items():
            if (
                keyword in normalized
                and module_key in self.last_reports
            ):
                selected = module_key
                break

        targets = (
            {selected: self.last_reports[selected]}
            if selected is not None
            else {
                key: report
                for key, report in self.last_reports.items()
                if key not in {
                    "research_coordinator",
                    "research_evaluator",
                    "data_ingestion",
                    "knowledge_base",
                    "market_data_tab",
                }
            }
        )

        evaluations: dict[str, dict[str, Any]] = {}

        for module_key, report in targets.items():
            try:
                evaluation = self.research_evaluator.evaluate(
                    report=report,
                    module_name=module_key,
                    command=command,
                )

                if isinstance(evaluation, dict):
                    evaluation = dict(evaluation)
                    evaluation["live_trading_approved"] = False
                    evaluation["trading_enabled"] = False
                    evaluation["orders_sent"] = 0
                else:
                    evaluation = {
                        "status": "invalid_report",
                        "research_completed": False,
                        "message": "Evaluator returned a non-dictionary result.",
                        "live_trading_approved": False,
                    }

                evaluations[module_key] = evaluation

            except Exception as exc:
                evaluations[module_key] = {
                    "status": "error",
                    "research_completed": False,
                    "message": f"{type(exc).__name__}: {exc}",
                    "live_trading_approved": False,
                    "trading_enabled": False,
                    "orders_sent": 0,
                }

        self.last_evaluations.update(evaluations)

        evaluation_errors = [
            key for key, item in evaluations.items()
            if item.get("status") in {"error", "invalid_report"}
        ]
        insufficient_reports = [
            key for key, item in evaluations.items()
            if item.get("assessment") == "INSUFFICIENT"
            or item.get("blockers")
        ]
        cautious_reports = [
            key for key, item in evaluations.items()
            if item.get("assessment") in {"PRELIMINARY", "LIMITED"}
            or item.get("status") in {
                "completed_with_gaps",
                "completed_with_cautions",
                "completed_with_blockers",
            }
        ]

        result = {
            "module": "RESEARCH_EVALUATOR",
            "status": (
                "completed_with_gaps"
                if evaluation_errors or insufficient_reports
                else "completed"
                if evaluations
                else "awaiting_report"
            ),
            "research_completed": bool(evaluations) and not evaluation_errors,
            "command": command,
            "evaluations": evaluations,
            "evaluation_errors": evaluation_errors,
            "reports_with_insufficient_evidence": insufficient_reports,
            "reports_with_cautions": cautious_reports,
            "live_trading_approved": False,
            "strategy_changed": False,
            "trading_enabled": False,
            "orders_sent": 0,
        }

        self.last_reports["research_evaluator"] = result
        return result

    # =========================================================
    # COMMAND DISPATCH
    # =========================================================

    def _handle_coordinator_command(
        self,
        command: str,
    ) -> dict[str, Any]:
        normalized = " ".join(command.lower().split())

        if (
            any(
                phrase in normalized
                for phrase in (
                    "inventory",
                    "file list",
                    "data files",
                    "list research files",
                    "research files",
                    "research status",
                )
            )
        ):
            report = dict(self.run_inventory())
            report["command"] = command
            self.last_reports["data_ingestion"] = report
            return report

        return self.run_all_research(command=command)

    def run_command(self, command: str) -> dict[str, Any]:
        """Dispatch a research command and preserve its actual status."""
        if not isinstance(command, str) or not command.strip():
            return {
                "module": "RESEARCH_COORDINATOR",
                "status": "invalid_command",
                "research_completed": False,
                "message": "Please enter a research command.",
                "trading_enabled": False,
                "orders_sent": 0,
                "live_trading_approved": False,
            }

        try:
            dispatch_result = self.dispatcher.dispatch(command)
        except Exception as exc:
            return self._error_report("command_dispatcher", exc)

        if not isinstance(dispatch_result, dict):
            return {
                "module": "RESEARCH_COORDINATOR",
                "status": "invalid_dispatch_result",
                "research_completed": False,
                "message": "Dispatcher returned an invalid result.",
                "trading_enabled": False,
                "orders_sent": 0,
            }

        nested = dispatch_result.get("result")

        if isinstance(nested, dict):
            return self._result_for_dispatch(nested, command)

        return {
            **dispatch_result,
            "research_completed": False,
            "trading_enabled": False,
            "orders_sent": 0,
            "live_trading_approved": False,
        }

    def run(self, command: str = "") -> dict[str, Any]:
        """Entry point for command-based integrations."""
        if not isinstance(command, str) or not command.strip():
            return self.run_inventory()

        return self.run_command(command)

    # =========================================================
    # RUN AVAILABLE RESEARCH
    # =========================================================

    def run_all_research(
        self,
        command: str = "Run all research",
        symbol: str = "XAUUSDm",
    ) -> dict[str, Any]:
        """
        Run existing read-only research operations.

        Does not run historical backtests or place trades.
        """
        logger.info("Starting Research Lab coordination.")
        symbol = self._extract_symbol(command, default=symbol)

        reports: dict[str, dict[str, Any]] = {}

        operations: dict[str, Callable[[], dict[str, Any]]] = {
            "data_ingestion": lambda: self._handle_data_command(
                "inventory existing research data"
            ),
            "amd_research": lambda: self._run_amd(
                "analyze existing AMD backtest results"
            ),
            "smc_research": lambda: self._run_smc(
                "summarize existing SMC research results"
            ),
            "pattern_discovery": lambda: self._run_patterns(
                "analyze existing trade patterns"
            ),
            "risk_research": lambda: self._run_risk(
                "analyze recorded trading risk"
            ),
            "strategy_research": lambda: self._run_strategy(
                "compare available AMD and SMC results"
            ),
            "backtest_analysis": lambda: self._run_backtest_analysis(
                "analyze existing backtest records"
            ),
            "news_research": lambda: self._run_news(
                f"analyze historical news impact on {symbol}"
            ),
            "market_regime": lambda: self._run_market_regime(
                f"analyze available market regime for {symbol}"
            ),
            "knowledge_base": lambda: self._record(
                "knowledge_base",
                lambda: self.knowledge_base.search(
                    "backtest overfitting risk management economic news MT5"
                ),
            ),
        }

        for key, operation in operations.items():
            try:
                report = operation()
                reports[key] = self._apply_research_safety(report)
            except Exception as exc:
                reports[key] = self._error_report(key, exc)

            self.last_reports[key] = reports[key]

        # Evaluate only research outputs, not inventory or the knowledge
        # catalogue. Evaluation cannot authorize trading.
        evaluations: dict[str, dict[str, Any]] = {}

        for key, report in reports.items():
            if key in {"data_ingestion", "knowledge_base"}:
                continue

            try:
                evaluation = self.research_evaluator.evaluate(
                    report=report,
                    module_name=key,
                    command=command,
                )

                if not isinstance(evaluation, dict):
                    evaluation = {
                        "status": "invalid_report",
                        "research_completed": False,
                        "message": "Evaluator returned a non-dictionary result.",
                    }

                evaluation = dict(evaluation)
                evaluation["live_trading_approved"] = False
                evaluation["trading_enabled"] = False
                evaluation["orders_sent"] = 0

            except Exception as exc:
                evaluation = {
                    "status": "error",
                    "research_completed": False,
                    "message": f"{type(exc).__name__}: {exc}",
                    "live_trading_approved": False,
                    "trading_enabled": False,
                    "orders_sent": 0,
                }

            evaluations[key] = evaluation

        self.last_evaluations.update(evaluations)

        # Inventory and the knowledge catalogue are useful supporting
        # outputs, but neither is counted as a completed research module.
        research_reports = {
            key: report
            for key, report in reports.items()
            if key not in {"data_ingestion", "knowledge_base"}
        }

        evaluator_blocking_statuses = {
            "completed_with_blockers",
            "insufficient_evidence",
            "insufficient_data",
            "error",
            "failed",
            "blocked",
            "invalid_report",
        }
        evaluator_caution_statuses = {
            "completed_with_gaps",
            "completed_with_cautions",
        }

        modules_with_evaluator_blockers: list[str] = []
        modules_with_evaluator_cautions: list[str] = []
        completed_modules: list[str] = []
        modules_with_gaps: list[str] = []
        modules_with_cautions: list[str] = []

        for key, report in research_reports.items():
            evaluation = evaluations.get(key)
            report_is_complete = self._is_complete_research_report(report)

            if not isinstance(evaluation, dict):
                modules_with_gaps.append(key)
                modules_with_evaluator_blockers.append(key)
                continue

            evaluation_status = str(
                evaluation.get("status", "")
            ).strip().lower()
            assessment = str(
                evaluation.get("assessment", "")
            ).strip().upper()
            blockers = evaluation.get("blockers")
            has_blockers = isinstance(blockers, list) and bool(blockers)

            evaluator_is_blocking = (
                evaluation_status in evaluator_blocking_statuses
                or assessment == "INSUFFICIENT"
                or has_blockers
                or evaluation.get("research_completed") is not True
            )
            evaluator_is_cautious = (
                evaluation_status in evaluator_caution_statuses
                or assessment in {"PRELIMINARY", "LIMITED"}
            )

            if evaluator_is_blocking:
                modules_with_evaluator_blockers.append(key)
            elif evaluator_is_cautious:
                modules_with_evaluator_cautions.append(key)

            if not report_is_complete or evaluator_is_blocking:
                modules_with_gaps.append(key)
                continue

            if evaluator_is_cautious:
                modules_with_cautions.append(key)
                continue

            # A module counts as fully complete only when both its own
            # report and its independent quality evaluation are complete.
            if (
                report_is_complete
                and self._is_complete_research_report(evaluation)
                and assessment != "INSUFFICIENT"
                and not has_blockers
            ):
                completed_modules.append(key)
            else:
                modules_with_gaps.append(key)

        if modules_with_gaps:
            coordinator_status = (
                "completed_with_gaps"
                if completed_modules or modules_with_cautions
                else "insufficient_data"
            )
        elif modules_with_cautions:
            coordinator_status = "completed_with_cautions"
        else:
            coordinator_status = "completed"

        result = {
            "module": "RESEARCH_COORDINATOR",
            "lab": "Deep Research Lab",
            "status": coordinator_status,
            "research_completed": bool(completed_modules),
            "command": command,
            "symbol": symbol,
            "modules_requested": len(research_reports),
            "modules_with_completed_research": completed_modules,
            "modules_with_data_gaps_or_errors": modules_with_gaps,
            "modules_with_cautions_or_partial_results": modules_with_cautions,
            "modules_with_evaluator_blockers": modules_with_evaluator_blockers,
            "modules_with_evaluator_cautions": modules_with_evaluator_cautions,
            "reports": reports,
            "evaluations": evaluations,
            "backtest_rerun": False,
            "strategy_changed": False,
            "trading_enabled": False,
            "orders_sent": 0,
            "live_trading_approved": False,
            "notes": [
                "The coordinator does not place trading orders.",
                "Missing data and module errors are reported as gaps.",
                "Inventory and the knowledge catalogue are retained as supporting outputs, not counted as completed research modules.",
                "A module counts as complete only when both its report and evaluator assessment are complete.",
                "Evaluator blockers and insufficient evidence prevent a module from counting as complete.",
                "Evaluator cautions are reported separately from completed research.",
                "Existing historical results are reused; backtests are not rerun.",
                "Research evaluation is not live-trading approval.",
                "The latest coordinated report is persisted locally with a timestamped backup.",
            ],
        }

        # Persist the full coordinator result without rerunning backtests.
        # A save failure is recorded in the returned result and does not
        # interrupt the research run or overwrite the previous latest file.
        self._save_latest_report(result)

        self.last_reports["research_coordinator"] = result

        logger.info(
            "Research coordination finished: %d research modules "
            "completed; %d modules have gaps or errors.",
            len(completed_modules),
            len(modules_with_gaps),
        )

        return result

    # =========================================================
    # REPORT PRINTING
    # =========================================================

    def print_report(self) -> dict[str, Any]:
        report = self.run_inventory()

        print("\n" + "=" * 58)
        print("       DEEP RESEARCH LAB - DATA INVENTORY")
        print("=" * 58)
        print(f"Status           : {report['status']}")
        print(f"Data files found : {report.get('files_found', 0)}")
        print("Research executed: No (inventory only)")
        print("Trading enabled  : No")
        print("Orders sent      : 0")

        for item in report.get("files", []):
            print(
                f" - {item.get('path', 'unknown')} "
                f"({item.get('extension', 'unknown')}, "
                f"{item.get('size_bytes', 0)} bytes)"
            )

        print("=" * 58)
        return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    coordinator = ResearchCoordinator()
    result = coordinator.run_all_research()

    print("\n" + "=" * 64)
    print("DEEP RESEARCH LAB - COORDINATED REPORT")
    print("=" * 64)
    print("Status:", result["status"])
    print(
        "Modules with completed research:",
        ", ".join(result["modules_with_completed_research"]) or "None",
    )
    print(
        "Modules with gaps/errors:",
        ", ".join(result["modules_with_data_gaps_or_errors"]) or "None",
    )
    print("Backtest rerun:", result["backtest_rerun"])
    print("Trading enabled:", result["trading_enabled"])
    print("Orders sent:", result["orders_sent"])
    print("=" * 64)