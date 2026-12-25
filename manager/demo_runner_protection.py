"""
NOUFAL TRADING SYSTEM
DEMO RUNNER PROTECTION — ANALYSIS ONLY

Safety:
- MT5 DEMO account required.
- DEMO_ONLY must be True.
- AUTO_EXECUTE must be False.
- No trade orders are sent.
- Processes each newly closed M5 candle once.
"""

import json
import os
import sys
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path

import MetaTrader5 as mt5
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from manager.system_manager import SystemManager


SYMBOLS = ("XAUUSDm", "BTCUSDm")
TIMEFRAME = mt5.TIMEFRAME_M5
CANDLE_COUNT = 250
POLL_SECONDS = 5
STATUS_FILE = Path(__file__).resolve().with_name("demo_runner_protection_status.json")

def _read_status():
    try:
        current = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        return current if isinstance(current, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _normalize_candle_key(value):
    if value is None or value == "":
        return ""
    try:
        return pd.Timestamp(value).isoformat()
    except (TypeError, ValueError):
        return str(value)


def _format_symbol_errors(symbol_errors):
    if not symbol_errors:
        return None
    return "; ".join(f"{sym}: {err}" for sym, err in symbol_errors.items())


def _config_bool(system, attr, default):
    if system is None or not hasattr(system, "config"):
        return bool(default)
    return bool(getattr(system.config, attr, default))


def update_status(**updates):
    """Publish protected runner state for the read-only dashboard."""
    current = _read_status()
    current.update(updates)
    current["updated_at"] = datetime.now().astimezone().isoformat()
    temporary = STATUS_FILE.with_name(
        f"{STATUS_FILE.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    )
    try:
        temporary.write_text(
            json.dumps(current, indent=2, default=str),
            encoding="utf-8",
        )
        for attempt in range(8):
            try:
                os.replace(temporary, STATUS_FILE)
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.15 * (attempt + 1))
    except OSError as exc:
        print(f"[WARNING] Could not update runner status: {exc}")
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass



def get_closed_candles(symbol: str):
    """Fetch completed M5 candles only."""

    info = mt5.symbol_info(symbol)

    if info is None:
        print(f"[WARNING] Symbol unavailable: {symbol}")
        return None

    if not info.visible:
        if not mt5.symbol_select(symbol, True):
            print(f"[WARNING] Could not select {symbol}")
            return None

    rates = mt5.copy_rates_from_pos(
        symbol,
        TIMEFRAME,
        1,
        CANDLE_COUNT,
    )

    if rates is None or len(rates) < CANDLE_COUNT:
        print(
            f"[WARNING] Insufficient candles for {symbol}: "
            f"{mt5.last_error()}"
        )
        return None

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")

    return df


def main():
    print("=" * 64)
    print("NOUFAL TRADING SYSTEM — PROTECTED DEMO RUNNER")
    print("=" * 64)

    system = None
    mt5_connected = False
    system_started = False

    try:
        system = SystemManager()
        system.config.AUTO_EXECUTE = False
        require_ceo_flag = _config_bool(system, "REQUIRE_CEO_APPROVAL", True)
        demo_only_flag = _config_bool(system, "DEMO_ONLY", True)

        update_status(
            system_running=False,
            connected=False,
            mt5_connected=False,
            demo_only=demo_only_flag,
            auto_execute=False,
            require_ceo_approval=require_ceo_flag,
            last_error=None,
            symbol_errors={},
        )

        # Mandatory safety checks.
        if getattr(system.config, "DEMO_ONLY", None) is not True:
            message = "[STOP] DEMO_ONLY must be True."
            print(message)
            update_status(last_error=message)
            return

        if getattr(system.config, "AUTO_EXECUTE", None) is not False:
            message = "[STOP] AUTO_EXECUTE must be False."
            print(message)
            update_status(last_error=message)
            return

        if not mt5.initialize():
            message = f"[STOP] MT5 connection failed: {mt5.last_error()}"
            print(message)
            update_status(last_error=message)
            return

        mt5_connected = True

        account = mt5.account_info()

        if account is None:
            message = "[STOP] Cannot verify MT5 account."
            print(message)
            update_status(last_error=message)
            return

        demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", None)
        actual_mode = getattr(account, "trade_mode", None)

        try:
            is_demo = (
                demo_mode is not None
                and actual_mode is not None
                and int(actual_mode) == int(demo_mode)
            )
        except (TypeError, ValueError):
            is_demo = False

        if not is_demo:
            message = "[STOP] Account is not verified as DEMO."
            print(message)
            update_status(last_error=message)
            return

        print("MT5 connected:", account.server)
        print("Account mode: DEMO")
        print("Symbols:", ", ".join(SYMBOLS))
        print("Automatic execution: DISABLED")
        print("Order sending: DISABLED")
        print("Press Ctrl+C to stop.\n")

        saved_status = _read_status()
        saved_candles = saved_status.get("last_candle_times", {})
        last_candle = {}
        if isinstance(saved_candles, dict):
            for sym, c_time in saved_candles.items():
                key = _normalize_candle_key(c_time)
                if key:
                    last_candle[str(sym)] = key
        if not last_candle:
            legacy_symbol = saved_status.get("last_symbol")
            legacy_time = _normalize_candle_key(
                saved_status.get("last_candle_time")
            )
            if legacy_symbol and legacy_time:
                last_candle[str(legacy_symbol)] = legacy_time

        symbol_errors = {}

        system.start()
        system_started = True
        update_status(
            system_running=True,
            connected=True,
            mt5_connected=True,
            demo_only=_config_bool(system, "DEMO_ONLY", True),
            auto_execute=False,
            require_ceo_approval=_config_bool(
                system, "REQUIRE_CEO_APPROVAL", True
            ),
            server=str(getattr(account, "server", "")),
            last_error=None,
            symbol_errors={},
            last_candle_times=dict(last_candle),
        )

        while True:
            for symbol in SYMBOLS:
                try:
                    df = get_closed_candles(symbol)

                    if df is None:
                        continue

                    candle_time = pd.Timestamp(df.iloc[-1]["time"])
                    candle_key = candle_time.isoformat()

                    if last_candle.get(symbol) == candle_key:
                        continue

                    # Persist candle state before analysis to avoid restart replays.
                    last_candle[symbol] = candle_key
                    update_status(
                        system_running=True,
                        connected=True,
                        mt5_connected=True,
                        demo_only=_config_bool(system, "DEMO_ONLY", True),
                        auto_execute=False,
                        require_ceo_approval=_config_bool(
                            system, "REQUIRE_CEO_APPROVAL", True
                        ),
                        last_symbol=symbol,
                        last_candle_time=candle_key,
                        last_candle_times=dict(last_candle),
                    )

                    print("-" * 64)
                    print(
                        f"[CLOSED M5] {symbol} | "
                        f"Time: {candle_time} | "
                        f"Close: {df.iloc[-1]['close']}"
                    )

                    result = system.analyze(df, symbol)
                    symbol_errors.pop(symbol, None)
                    active_error = _format_symbol_errors(symbol_errors)

                    update_status(
                        system_running=True,
                        connected=True,
                        mt5_connected=True,
                        demo_only=_config_bool(system, "DEMO_ONLY", True),
                        auto_execute=False,
                        require_ceo_approval=_config_bool(
                            system, "REQUIRE_CEO_APPROVAL", True
                        ),
                        last_symbol=symbol,
                        last_candle_time=candle_key,
                        last_candle_times=dict(last_candle),
                        last_status=str(result.status),
                        direction=str(result.direction),
                        strategy=str(result.strategy),
                        confidence=str(result.confidence),
                        ceo_approved=bool(result.approved),
                        execution_attempted=bool(result.execution_attempted),
                        execution_success=bool(result.execution_success),
                        last_message=str(result.message),
                        last_error=active_error,
                        symbol_errors=dict(symbol_errors),
                    )

                    print("Status:", result.status)
                    print("Direction:", result.direction)
                    print("Strategy:", result.strategy)
                    print("Confidence:", result.confidence)
                    print("CEO approved:", result.approved)
                    print(
                        "Execution attempted:",
                        result.execution_attempted,
                    )
                    print("Message:", result.message)

                    if result.execution_attempted:
                        critical_msg = (
                            "[CRITICAL] Unexpected execution attempt "
                            "reported by SystemManager."
                        )
                        print(critical_msg)
                        print(
                            "Stopping runner. Check execution settings "
                            "and SystemManager implementation."
                        )
                        update_status(last_error=critical_msg)
                        return

                except KeyboardInterrupt:
                    raise

                except Exception as exc:
                    err_text = f"{type(exc).__name__}: {exc}"
                    print(f"[ERROR] {symbol}: {err_text}")
                    traceback.print_exc()
                    symbol_errors[symbol] = err_text
                    update_status(
                        system_running=True,
                        last_symbol=symbol,
                        last_error=_format_symbol_errors(symbol_errors),
                        symbol_errors=dict(symbol_errors),
                    )

            update_status(
                system_running=True,
                connected=True,
                mt5_connected=True,
                demo_only=_config_bool(system, "DEMO_ONLY", True),
                auto_execute=False,
                require_ceo_approval=_config_bool(
                    system, "REQUIRE_CEO_APPROVAL", True
                ),
                last_error=_format_symbol_errors(symbol_errors),
                symbol_errors=dict(symbol_errors),
                last_candle_times=dict(last_candle),
            )
            time.sleep(POLL_SECONDS)

    except KeyboardInterrupt:
        print("\nStop requested.")

    except Exception as exc:
        fatal_msg = f"{type(exc).__name__}: {exc}"
        print(f"[FATAL] {fatal_msg}")
        traceback.print_exc()
        update_status(
            system_running=False,
            connected=False,
            mt5_connected=False,
            auto_execute=False,
            last_error=fatal_msg,
        )

    finally:
        update_status(
            system_running=False,
            connected=False,
            mt5_connected=False,
            demo_only=_config_bool(system, "DEMO_ONLY", True),
            auto_execute=False,
            require_ceo_approval=_config_bool(
                system, "REQUIRE_CEO_APPROVAL", True
            ),
        )
        if system is not None and system_started:
            try:
                system.stop()
            except Exception as exc:
                print(f"[WARNING] System stop error: {exc}")

        if mt5_connected:
            try:
                mt5.shutdown()
            except Exception as exc:
                print(f"[WARNING] MT5 shutdown error: {exc}")

        print("Protected runner stopped.")


if __name__ == "__main__":
    main()