"""
NOUFAL'S TELEGRAM ENGINE
========================

ROLE:
    Telegram notification department.

FLOW:
    CEO Manager
        ↓
    Telegram Engine
        ↓
    Telegram Bot
        ↓
    User

RESPONSIBILITIES:
    - Send trading signals
    - Send execution results
    - Send error alerts
    - Send system status
    - Send manager decisions

IMPORTANT:
    - This module does NOT generate signals.
    - This module does NOT place MT5 orders.
    - Telegram credentials should be supplied through
      environment variables.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Dict, Any

import os
import requests


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass
class TelegramConfig:

    bot_token: str = ""

    chat_id: str = ""

    timeout_seconds: int = 15

    enabled: bool = True


# ============================================================
# TELEGRAM ENGINE
# ============================================================

class TelegramEngine:

    def __init__(
        self,
        config: Optional[TelegramConfig] = None
    ):

        self.cfg = config or TelegramConfig()

        # Environment variables take priority.
        self.bot_token = str(
            os.getenv("TELEGRAM_BOT_TOKEN")
            or self.cfg.bot_token
            or ""
        ).strip()

        self.chat_id = str(
            os.getenv("TELEGRAM_CHAT_ID")
            or self.cfg.chat_id
            or ""
        ).strip()

    @staticmethod
    def _escape_markdown(value: Any) -> str:
        """Escape special characters for Telegram legacy Markdown text."""
        text = str(value)
        for char in ("_", "*", "`", "["):
            text = text.replace(char, f"\\{char}")
        return text

    @staticmethod
    def _escape_markdown_code(value: Any) -> str:
        """Sanitize text placed inside Telegram inline code spans."""
        return str(value).replace("`", "'")

    @classmethod
    def _format_float(cls, value: Any, decimals: int = 2) -> str:
        try:
            return f"{float(value):.{decimals}f}"
        except (TypeError, ValueError, OverflowError):
            return cls._escape_markdown_code(value)

    # --------------------------------------------------------
    # CONFIGURATION CHECK
    # --------------------------------------------------------

    def is_configured(self) -> bool:

        return bool(
            self.cfg.enabled
            and self.bot_token
            and self.chat_id
        )

    # --------------------------------------------------------
    # TELEGRAM API URL
    # --------------------------------------------------------

    @property
    def api_url(self) -> str:

        return (
            f"https://api.telegram.org/"
            f"bot{self.bot_token}"
        )

    # --------------------------------------------------------
    # SEND MESSAGE
    # --------------------------------------------------------

    def send_message(
        self,
        text: str,
        parse_mode: Optional[str] = None
    ) -> Dict[str, Any]:

        if not self.cfg.enabled:

            return {
                "success": False,
                "status": "DISABLED",
                "message": "Telegram engine is disabled."
            }

        if not self.is_configured():

            return {
                "success": False,
                "status": "NOT_CONFIGURED",
                "message": (
                    "Telegram bot token or chat ID "
                    "is missing."
                )
            }

        if not text or not str(text).strip():

            return {
                "success": False,
                "status": "EMPTY_MESSAGE",
                "message": "Message is empty."
            }

        payload = {
            "chat_id": self.chat_id,
            "text": str(text),
        }

        if parse_mode:

            payload["parse_mode"] = parse_mode

        try:

            response = requests.post(
                f"{self.api_url}/sendMessage",
                json=payload,
                timeout=self.cfg.timeout_seconds
            )

            try:
                data = response.json()
            except ValueError:
                data = None

            if isinstance(data, dict):

                if response.ok and data.get("ok"):

                    return {
                        "success": True,
                        "status": "SENT",
                        "message": "Telegram message sent.",
                        "telegram_response": data
                    }

                return {
                    "success": False,
                    "status": "TELEGRAM_REJECTED",
                    "status_code": response.status_code,
                    "message": data.get(
                        "description",
                        f"Telegram rejected the message (HTTP {response.status_code})."
                    ),
                    "telegram_response": data
                }

            if 400 <= response.status_code < 500:

                return {
                    "success": False,
                    "status": "TELEGRAM_REJECTED",
                    "status_code": response.status_code,
                    "message": (
                        f"Telegram rejected the request (HTTP {response.status_code})."
                    ),
                }

            response.raise_for_status()

            return {
                "success": False,
                "status": "TELEGRAM_REJECTED",
                "status_code": response.status_code,
                "message": "Telegram returned a non-JSON response."
            }

        except requests.RequestException as exc:

            return {
                "success": False,
                "status": "NETWORK_ERROR",
                "message": str(exc)
            }

        except Exception as exc:

            return {
                "success": False,
                "status": "ERROR",
                "message": str(exc)
            }

    # --------------------------------------------------------
    # SYSTEM MESSAGE
    # --------------------------------------------------------

    def send_system_message(
        self,
        message: str
    ) -> Dict[str, Any]:

        text = (
            "🤖 *NOUFAL TRADING SYSTEM*\n\n"
            f"{self._escape_markdown(message)}"
        )

        return self.send_message(
            text,
            parse_mode="Markdown"
        )

    # --------------------------------------------------------
    # MANAGER DECISION
    # --------------------------------------------------------

    def send_manager_decision(
        self,
        decision: str,
        symbol: str,
        confidence: Optional[float] = None,
        reason: Optional[str] = None
    ) -> Dict[str, Any]:

        lines = [
            "🧠 *CEO MANAGER DECISION*",
            "",
            f"📌 Symbol: `{self._escape_markdown_code(symbol)}`",
            f"🎯 Decision: *{self._escape_markdown(decision)}*",
        ]

        if confidence is not None:

            lines.append(
                f"📊 Confidence: `{self._format_float(confidence, 2)}%`"
            )

        if reason:

            lines.extend([
                "",
                f"📝 Reason: {self._escape_markdown(reason)}"
            ])

        return self.send_message(
            "\n".join(lines),
            parse_mode="Markdown"
        )

    # --------------------------------------------------------
    # TRADE SIGNAL
    # --------------------------------------------------------

    def send_trade_signal(
        self,
        action: str,
        symbol: str,
        entry: Optional[float] = None,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        risk_reward: Optional[float] = None,
        confidence: Optional[float] = None
    ) -> Dict[str, Any]:

        action_text = str(action or "").upper()

        lines = [
            "🚨 *TRADE SIGNAL*",
            "",
            f"📌 Symbol: `{self._escape_markdown_code(symbol)}`",
            f"📈 Action: *{self._escape_markdown(action_text)}*",
        ]

        if entry is not None:

            lines.append(
                f"🎯 Entry: `{self._escape_markdown_code(entry)}`"
            )

        if stop_loss is not None:

            lines.append(
                f"🛑 SL: `{self._escape_markdown_code(stop_loss)}`"
            )

        if take_profit is not None:

            lines.append(
                f"💰 TP: `{self._escape_markdown_code(take_profit)}`"
            )

        if risk_reward is not None:

            lines.append(
                f"⚖️ R:R: `1:{self._format_float(risk_reward, 2)}`"
            )

        if confidence is not None:

            lines.append(
                f"📊 Confidence: `{self._format_float(confidence, 2)}%`"
            )

        return self.send_message(
            "\n".join(lines),
            parse_mode="Markdown"
        )

    # --------------------------------------------------------
    # EXECUTION RESULT
    # --------------------------------------------------------

    def send_execution_result(
        self,
        result: Dict[str, Any]
    ) -> Dict[str, Any]:

        success = bool(
            result.get("success", False)
        )

        if success:

            title = "✅ *TRADE EXECUTED*"

        else:

            title = "❌ *TRADE NOT EXECUTED*"

        lines = [
            title,
            "",
            f"📌 Symbol: `{self._escape_markdown_code(result.get('symbol', '-'))}`",
            f"📈 Action: `{self._escape_markdown_code(result.get('action', '-'))}`",
            f"📦 Volume: `{self._escape_markdown_code(result.get('volume', '-'))}`",
        ]

        if result.get("entry_price") is not None:

            lines.append(
                f"🎯 Entry: `{self._escape_markdown_code(result['entry_price'])}`"
            )

        if result.get("stop_loss") is not None:

            lines.append(
                f"🛑 SL: `{self._escape_markdown_code(result['stop_loss'])}`"
            )

        if result.get("take_profit") is not None:

            lines.append(
                f"💰 TP: `{self._escape_markdown_code(result['take_profit'])}`"
            )

        if result.get("ticket") is not None:

            lines.append(
                f"🎫 Ticket: `{self._escape_markdown_code(result['ticket'])}`"
            )

        if result.get("retcode") is not None:

            lines.append(
                f"🔢 Retcode: `{self._escape_markdown_code(result['retcode'])}`"
            )

        if result.get("message"):

            lines.extend([
                "",
                f"📝 {self._escape_markdown(result['message'])}"
            ])

        return self.send_message(
            "\n".join(lines),
            parse_mode="Markdown"
        )

    # --------------------------------------------------------
    # ERROR ALERT
    # --------------------------------------------------------

    def send_error(
        self,
        module: str,
        error: str
    ) -> Dict[str, Any]:

        text = (
            "🚨 *SYSTEM ERROR*\n\n"
            f"📦 Module: `{self._escape_markdown_code(module)}`\n"
            f"❌ Error: `{self._escape_markdown_code(error)}`"
        )

        return self.send_message(
            text,
            parse_mode="Markdown"
        )

    # --------------------------------------------------------
    # STARTUP MESSAGE
    # --------------------------------------------------------

    def send_startup(
        self
    ) -> Dict[str, Any]:

        return self.send_system_message(
            "System startup detected.\n"
            "CEO Manager and trading modules are loading."
        )

    # --------------------------------------------------------
    # SHUTDOWN MESSAGE
    # --------------------------------------------------------

    def send_shutdown(
        self
    ) -> Dict[str, Any]:

        return self.send_system_message(
            "Trading system has been stopped."
        )


# ============================================================
# SIMPLE HELPER
# ============================================================

def send_telegram_message(
    text: str
) -> Dict[str, Any]:

    engine = TelegramEngine()

    return engine.send_message(
        text
    )


# ============================================================
# DIRECT TEST
# ============================================================

if __name__ == "__main__":

    print("=" * 60)
    print("NOUFAL'S TELEGRAM ENGINE")
    print("=" * 60)

    engine = TelegramEngine()

    if engine.is_configured():

        print("Telegram configuration detected.")

    else:

        print(
            "Telegram credentials are not configured."
        )

    print()
    print("Telegram Engine loaded successfully.")
    print("Status: READY")