
"""Read-only MT5 market data adapter for the Dashboard."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys


# ============================================================
# PROJECT PATH
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[1]
TRADINGBOT_DIR = None

for parent in BASE_DIR.parents:
    if (parent / "manager" / "system_manager.py").is_file():
        TRADINGBOT_DIR = parent
        break

if TRADINGBOT_DIR is not None:
    project_path = str(TRADINGBOT_DIR)

    if project_path not in sys.path:
        sys.path.insert(0, project_path)


# ============================================================
# CONFIGURATION
# ============================================================

DEFAULT_SYMBOLS = {
    "GOLD": "XAUUSDm",
    "BTC": "BTCUSDm",
}

DEFAULT_TIMEFRAME = "M5"
DEFAULT_CANDLE_COUNT = 100


# ============================================================
# MT5 CONNECTION HELPERS
# ============================================================

def _get_mt5():
    """Import MetaTrader5 safely."""

    try:
        import MetaTrader5 as mt5
        return mt5, None

    except ImportError:
        return None, (
            "MetaTrader5 package is unavailable in this Python environment."
        )


def _open_mt5_session(mt5):
    """
    Reuse an existing MT5 terminal session where possible.

    Returns:
        (success, initialized_here, error_message)
    """

    try:
        terminal = mt5.terminal_info()

        if terminal is None:
            if not mt5.initialize():
                return (
                    False,
                    False,
                    f"MT5 initialization failed: {mt5.last_error()}",
                )

            initialized_here = True

        else:
            initialized_here = False

        account = mt5.account_info()

        if account is None or mt5.terminal_info() is None:
            message = (
                f"MT5 account/terminal unavailable: {mt5.last_error()}"
            )

            if initialized_here:
                mt5.shutdown()

            return False, False, message

        return True, initialized_here, ""

    except Exception as exc:
        return (
            False,
            False,
            f"MT5 connection error: {type(exc).__name__}: {exc}",
        )


def _ensure_symbol(mt5, symbol):
    """Ensure that a broker symbol is available in Market Watch."""

    info = mt5.symbol_info(symbol)

    if info is None:
        return None, f"Symbol not found: {symbol}"

    if not info.visible:
        if not mt5.symbol_select(symbol, True):
            return (
                None,
                f"Could not select {symbol} in Market Watch.",
            )

        info = mt5.symbol_info(symbol)

        if info is None:
            return None, f"Symbol information unavailable: {symbol}"

    return info, ""


# ============================================================
# LIVE MARKET DATA
# Existing function retained
# ============================================================

def get_market_data(symbols=None):
    """Fetch live MT5 prices without placing or modifying orders."""

    result = {
        "connected": False,
        "symbols": {},
        "message": "",
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }

    if TRADINGBOT_DIR is None:
        result["message"] = (
            "Trading bot project directory not found."
        )
        return result

    mt5, import_error = _get_mt5()

    if mt5 is None:
        result["message"] = import_error
        return result

    initialized_here = False

    try:
        success, initialized_here, error = _open_mt5_session(mt5)

        if not success:
            result["message"] = error
            return result

        result["connected"] = True

        requested_symbols = symbols or DEFAULT_SYMBOLS

        for label, symbol in requested_symbols.items():

            info, error = _ensure_symbol(mt5, symbol)

            if info is None:
                result["symbols"][label] = {
                    "symbol": symbol,
                    "available": False,
                    "message": error,
                }
                continue

            tick = mt5.symbol_info_tick(symbol)

            if (
                tick is None
                or tick.bid <= 0
                or tick.ask <= 0
            ):
                result["symbols"][label] = {
                    "symbol": symbol,
                    "available": False,
                    "message": (
                        "Valid tick data is not available."
                    ),
                }
                continue

            result["symbols"][label] = {
                "symbol": symbol,
                "available": True,
                "bid": float(tick.bid),
                "ask": float(tick.ask),
                "spread": float(tick.ask - tick.bid),
                "digits": int(info.digits),
                "time": int(tick.time),
            }

        result["message"] = (
            "Read-only MT5 market data retrieved."
        )

    except Exception as exc:
        result["message"] = (
            f"Market data error: {type(exc).__name__}: {exc}"
        )

    finally:
        if initialized_here:
            mt5.shutdown()

    return result


# ============================================================
# HISTORICAL CANDLE DATA
# New function
# ============================================================

def get_historical_candles(
    symbols=None,
    timeframe="M5",
    count=DEFAULT_CANDLE_COUNT,
):
    """
    Fetch completed historical MT5 candles.

    The latest candle at position zero is excluded because it
    may still be forming.

    This function is read-only. It does not place, modify, or
    close trading orders.

    Returns:
        {
            "connected": bool,
            "timeframe": str,
            "count": int,
            "symbols": {
                "GOLD": {
                    "symbol": "XAUUSDm",
                    "available": True,
                    "candles": [...]
                }
            },
            "message": str,
            "checked_at": str
        }
    """

    result = {
        "connected": False,
        "timeframe": str(timeframe),
        "count": 0,
        "symbols": {},
        "message": "",
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }

    if TRADINGBOT_DIR is None:
        result["message"] = (
            "Trading bot project directory not found."
        )
        return result

    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        result["message"] = (
            "Candle count must be a positive integer."
        )
        return result

    mt5, import_error = _get_mt5()

    if mt5 is None:
        result["message"] = import_error
        return result

    timeframe_map = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
        "H1": mt5.TIMEFRAME_H1,
        "H4": mt5.TIMEFRAME_H4,
        "D1": mt5.TIMEFRAME_D1,
    }

    timeframe_key = str(timeframe).upper()

    if timeframe_key not in timeframe_map:
        result["message"] = (
            f"Unsupported timeframe: {timeframe}. "
            f"Supported values: {', '.join(timeframe_map)}"
        )
        return result

    initialized_here = False

    try:
        success, initialized_here, error = _open_mt5_session(mt5)

        if not success:
            result["message"] = error
            return result

        result["connected"] = True

        requested_symbols = symbols or DEFAULT_SYMBOLS
        mt5_timeframe = timeframe_map[timeframe_key]

        for label, symbol in requested_symbols.items():

            info, error = _ensure_symbol(mt5, symbol)

            if info is None:
                result["symbols"][label] = {
                    "symbol": symbol,
                    "available": False,
                    "candles": [],
                    "message": error,
                }
                continue

            # Position zero is the currently forming candle.
            # Start at position 1 so MT5 returns completed candles only.
            rates = mt5.copy_rates_from_pos(
                symbol,
                mt5_timeframe,
                1,
                count,
            )

            if rates is None:
                result["symbols"][label] = {
                    "symbol": symbol,
                    "available": False,
                    "candles": [],
                    "message": (
                        "MT5 did not return candle history: "
                        f"{mt5.last_error()}"
                    ),
                }
                continue

            if len(rates) == 0:
                result["symbols"][label] = {
                    "symbol": symbol,
                    "available": False,
                    "candles": [],
                    "message": (
                        "Insufficient candle history. "
                        "Check MT5 history availability."
                    ),
                }
                continue

            # All returned bars start at position 1 (completed candles only).
            completed_rates = rates

            candles = []

            for rate in completed_rates:

                candle = {
                    "time": int(rate["time"]),
                    "datetime": datetime.fromtimestamp(
                        int(rate["time"])
                    ).isoformat(timespec="seconds"),
                    "open": float(rate["open"]),
                    "high": float(rate["high"]),
                    "low": float(rate["low"]),
                    "close": float(rate["close"]),
                    "tick_volume": int(rate["tick_volume"]),
                    "spread": int(rate["spread"]),
                    "real_volume": int(rate["real_volume"]),
                }

                candles.append(candle)

            # Ensure chronological order: oldest first.
            candles.sort(key=lambda item: item["time"])

            result["symbols"][label] = {
                "symbol": symbol,
                "available": bool(candles),
                "timeframe": timeframe_key,
                "count": len(candles),
                "candles": candles,
                "message": (
                    "Completed candle history retrieved."
                    if candles
                    else "No completed candles available."
                ),
            }

        result["count"] = sum(
            len(item.get("candles", []))
            for item in result["symbols"].values()
        )

        result["message"] = (
            "Read-only historical candle data retrieved."
        )

    except Exception as exc:
        result["message"] = (
            f"Historical data error: {type(exc).__name__}: {exc}"
        )

    finally:
        if initialized_here:
            mt5.shutdown()

    return result


# ============================================================
# SIMPLE TREND SUMMARY
# This is a basic descriptive calculation, not a trade signal.
# ============================================================

def get_basic_trend(candles):
    """
    Calculate a simple descriptive trend from completed candles.

    Uses only the candle data supplied to this function.
    This is not a trading recommendation or entry signal.
    """

    result = {
        "available": False,
        "trend": "PENDING",
        "change_percent": None,
        "candle_count": 0,
        "message": "",
    }

    if not isinstance(candles, (list, tuple)) or len(candles) < 2:
        result["message"] = (
            "At least two completed candles are required."
        )
        return result

    try:
        closes = [
            float(candle["close"])
            for candle in candles
        ]

        if any(price <= 0 for price in closes):
            result["message"] = (
                "Invalid closing price in candle data."
            )
            return result

        first_close = closes[0]
        last_close = closes[-1]

        change_percent = (
            (last_close - first_close)
            / first_close
        ) * 100.0

        if change_percent > 0:
            trend = "BULLISH"

        elif change_percent < 0:
            trend = "BEARISH"

        else:
            trend = "SIDEWAYS"

        result.update({
            "available": True,
            "trend": trend,
            "change_percent": round(change_percent, 5),
            "candle_count": len(closes),
            "message": (
                "Basic trend calculated from completed candles. "
                "This is descriptive only, not a validated signal."
            ),
        })

    except (KeyError, TypeError, ValueError) as exc:
        result["message"] = (
            f"Invalid candle data: {exc}"
        )

    return result
