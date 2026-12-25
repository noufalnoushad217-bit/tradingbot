"""Read-only end-to-end pipeline diagnostic check.

Fetches closed MT5 M5 candles (or accepts a supplied DataFrame) and wires them
through SystemManager's AMD, SMC, Market Analysis, and CEO Manager pipeline
with order execution and Telegram alerts strictly disabled.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import MetaTrader5 as mt5
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from manager.system_manager import SystemManager


DEFAULT_SYMBOL = "XAUUSDm"
DEFAULT_CANDLE_COUNT = 250
DEFAULT_MIN_CANDLES = 220


def _normalize_candles(candles: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with numeric Unix 'time' converted to pandas timestamps."""
    df = candles.copy()
    if "time" in df.columns and pd.api.types.is_numeric_dtype(df["time"]):
        df["time"] = pd.to_datetime(df["time"], unit="s")
    return df


def fetch_closed_candles(
    symbol: str = DEFAULT_SYMBOL,
    candle_count: int = DEFAULT_CANDLE_COUNT,
    min_candles: int = DEFAULT_MIN_CANDLES,
) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """Fetch completed M5 candles from an initialized MT5 session (bar 0 excluded)."""
    info = mt5.symbol_info(symbol)
    if info is None:
        return None, f"Symbol unavailable: {symbol} ({mt5.last_error()})"

    if not getattr(info, "visible", True) and not mt5.symbol_select(symbol, True):
        return None, f"Could not select symbol {symbol}: {mt5.last_error()}"

    rates = mt5.copy_rates_from_pos(
        symbol,
        mt5.TIMEFRAME_M5,
        1,
        candle_count,
    )

    if rates is None or len(rates) < min_candles:
        return None, f"Insufficient candle data: {mt5.last_error()}"

    candles = _normalize_candles(pd.DataFrame(rates))
    return candles, None


def run_pipeline_check(
    symbol: str = DEFAULT_SYMBOL,
    candle_count: int = DEFAULT_CANDLE_COUNT,
    min_candles: int = DEFAULT_MIN_CANDLES,
    candles: Optional[pd.DataFrame] = None,
    log_decision: bool = False,
) -> Dict[str, Any]:
    """Wire closed candles through AMD, SMC, Market Analysis, and CEO Manager."""
    system = SystemManager()

    # This diagnostic check must never send orders or Telegram notifications.
    system.config.DEMO_ONLY = True
    system.config.REQUIRE_CEO_APPROVAL = True
    system.config.AUTO_EXECUTE = False
    system.config.TELEGRAM_ENABLED = False
    auto_exec_state = system.config.AUTO_EXECUTE

    mt5_initialized = False
    try:
        if candles is None:
            if not mt5.initialize():
                err = f"MT5 initialization failed: {mt5.last_error()}"
                print(err)
                return {
                    "ok": False,
                    "symbol": symbol,
                    "auto_execute": auto_exec_state,
                    "error": err,
                }
            mt5_initialized = True
            candles, fetch_err = fetch_closed_candles(
                symbol=symbol,
                candle_count=candle_count,
                min_candles=min_candles,
            )
            if fetch_err or candles is None:
                print(fetch_err or "Insufficient candle data.")
                return {
                    "ok": False,
                    "symbol": symbol,
                    "auto_execute": auto_exec_state,
                    "error": fetch_err or "Insufficient candle data.",
                }
        else:
            candles = _normalize_candles(candles)
            required_columns = {"open", "high", "low", "close"}
            missing = required_columns - set(candles.columns)
            if missing:
                err = f"Missing OHLC columns: {sorted(missing)}"
                print(err)
                return {
                    "ok": False,
                    "symbol": symbol,
                    "auto_execute": auto_exec_state,
                    "error": err,
                }
            if len(candles) < min_candles:
                err = (
                    f"Insufficient candle data: received {len(candles)}, "
                    f"need at least {min_candles}"
                )
                print(err)
                return {
                    "ok": False,
                    "symbol": symbol,
                    "auto_execute": auto_exec_state,
                    "error": err,
                }

        print("Symbol:", symbol)
        print("Closed candles:", len(candles))
        print("AUTO_EXECUTE:", auto_exec_state)

        system_result_dict = None
        if log_decision:
            sys_result = system.analyze(candles, symbol)
            system_result_dict = sys_result.to_dict()
            details = sys_result.details if isinstance(sys_result.details, dict) else {}
            module_reports = {
                "AMD": details.get("amd", {}),
                "SMC": details.get("smc", {}),
                "MARKET": details.get("market", {}),
            }
            report_delivery = details.get("report_delivery", {})
            validated = system.ceo.validate_all_strategies()
            decision_dict = details.get("ceo")
            if not isinstance(decision_dict, dict):
                decision_obj = system.ceo.make_final_decision()
                decision_dict = (
                    decision_obj.to_dict()
                    if hasattr(decision_obj, "to_dict")
                    else decision_obj
                )
        else:
            system.ceo.reset_reports()
            amd_report = system._run_module(system.amd, candles, symbol, "AMD")
            smc_report = system._run_module(system.smc, candles, symbol, "SMC")
            market_report = system._run_module(
                system.market, candles, symbol, "MARKET"
            )
            module_reports = {
                "AMD": amd_report,
                "SMC": smc_report,
                "MARKET": market_report,
            }
            report_delivery = {
                "AMD": system.send_to_ceo("AMD", amd_report),
                "SMC": system.send_to_ceo("SMC", smc_report),
                "MARKET": system.send_to_ceo("MARKET", market_report),
            }
            validated = system.ceo.validate_all_strategies()
            decision_obj = system.ceo.make_final_decision()
            decision_dict = (
                decision_obj.to_dict()
                if hasattr(decision_obj, "to_dict")
                else decision_obj
            )

        print("Report delivery:", report_delivery)
        print("Validated strategies:", validated)
        print("Final decision:")
        print(decision_dict)

        return {
            "ok": all(report_delivery.values()) if report_delivery else False,
            "symbol": symbol,
            "candles_count": len(candles),
            "auto_execute": auto_exec_state,
            "report_delivery": report_delivery,
            "module_reports": module_reports,
            "validated": validated,
            "decision": decision_dict,
            "system_result": system_result_dict,
        }

    except Exception as exc:
        print("Pipeline test failed:", repr(exc))
        return {
            "ok": False,
            "symbol": symbol,
            "auto_execute": auto_exec_state,
            "error": repr(exc),
        }

    finally:
        if mt5_initialized:
            mt5.shutdown()


def main() -> Dict[str, Any]:
    return run_pipeline_check()


if __name__ == "__main__":
    main()
