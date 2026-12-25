"""Read-only status adapter for the existing NOUFAL Trading System."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys


BASE_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BASE_DIR.parent

TRADINGBOT_DIR = None

for parent in BASE_DIR.parents:
    if (parent / "manager" / "system_manager.py").is_file():
        TRADINGBOT_DIR = parent
        break

if TRADINGBOT_DIR is not None:
    project_path = str(TRADINGBOT_DIR)
    if project_path not in sys.path:
        sys.path.insert(0, project_path)


def get_status():
    """Return system and MT5 status without sending any trade orders."""

    status = {
        "connected": False,
        "system_running": False,
        "mt5_connected": False,
        "demo_only": True,
        "auto_execute": False,
        "symbol": "XAUUSDm",
        "account_balance": None,
        "account_equity": None,
        "open_positions": None,
        "floating_profit": None,
        "message": "",
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }

    if TRADINGBOT_DIR is None:
        status["message"] = (
            "Trading bot project not found. "
            "Check the Dashboard folder location."
        )
        return status

    try:
        import MetaTrader5 as mt5

        initialized = mt5.initialize()

        if not initialized:
            status["message"] = (
                f"MT5 connection failed: {mt5.last_error()}"
            )
            return status

        try:
            terminal = mt5.terminal_info()
            account = mt5.account_info()

            if terminal is None or account is None:
                status["message"] = (
                    f"Unable to read MT5 terminal/account: "
                    f"{mt5.last_error()}"
                )
                return status

            status["mt5_connected"] = True
            status["connected"] = True

            status["account_balance"] = float(account.balance)
            status["account_equity"] = float(account.equity)

            trade_mode = int(getattr(account, "trade_mode", -1))
            demo_mode = int(
                getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0)
            )
            contest_mode = int(
                getattr(mt5, "ACCOUNT_TRADE_MODE_CONTEST", 1)
            )

            status["demo_only"] = (
                trade_mode in {demo_mode, contest_mode}
            )

            positions = mt5.positions_get()

            if positions is None:
                status["message"] = (
                    "MT5 connected, but positions could not be verified: "
                    f"{mt5.last_error()}"
                )
                status["open_positions"] = None
                status["floating_profit"] = None
            else:
                status["open_positions"] = len(positions)
                status["floating_profit"] = sum(
                    float(getattr(position, "profit", 0.0))
                    for position in positions
                )
                status["message"] = (
                    "MT5 connected. Read-only status retrieved."
                )

            if not status["demo_only"]:
                status["message"] += (
                    " WARNING: MT5 account is not confirmed as Demo."
                )

        finally:
            mt5.shutdown()

    except ImportError:
        status["message"] = (
            "MetaTrader5 Python package is unavailable "
            "in the Dashboard Python environment."
        )

    except Exception as exc:
        status["message"] = (
            f"Status check failed: {type(exc).__name__}: {exc}"
        )

    return status