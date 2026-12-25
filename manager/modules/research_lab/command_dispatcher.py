
"""
Deep Research Lab — Command Dispatcher

Routes user research commands to the correct research module.

Integration:
    User Command
        -> ResearchCommandDispatcher
        -> ResearchCoordinator handler
        -> Research Module
        -> Actual Research Report

Safety:
- Never places MT5 orders.
- Never modifies trading strategies.
- Does not rerun backtests by itself.
- Does not report successful research merely because a command
  was recognized or dispatched.
"""

from __future__ import annotations

import re
from typing import Any, Callable


ResearchHandler = Callable[[str], Any]


class ResearchCommandDispatcher:
    """Recognize commands and route them to registered handlers."""

    MODULE_RULES = {
        "research_coordinator": [
            "run all research",
            "coordinate research",
            "all modules",
            "run all",
            "research status",
        ],
        "research_evaluator": [
            "evaluate research",
            "evaluate report",
            "validate findings",
            "research quality",
            "evaluate evidence",
        ],
        "knowledge_base": [
            "knowledge base",
            "research sources",
            "research references",
            "trusted sources",
            "find references",
            "research documentation",
        ],
        "strategy_research": [
            "strategy research",
            "compare strategies",
            "compare amd and smc",
            "amd versus smc",
            "amd vs smc",
            "strategy comparison",
            "strategy improvement",
        ],
        "news_research": [
            "cpi",
            "nfp",
            "ppi",
            "fomc",
            "pce",
            "gdp",
            "nonfarm payrolls",
            "economic news",
            "news impact",
            "news research",
            "employment report",
            "inflation release",
        ],
        "pattern_discovery": [
            "pattern discovery",
            "recurring patterns",
            "find patterns",
            "liquidity sweep patterns",
            "repeated trade patterns",
        ],
        "market_regime": [
            "market regime",
            "market conditions",
            "trending market",
            "ranging market",
            "market volatility",
            "market regime research",
            "analyze market conditions",
        ],
        "risk_research": [
            "risk research",
            "drawdown",
            "risk analysis",
            "risk reward",
            "risk management",
            "losing streak",
            "risk report",
        ],
        "backtest_analysis": [
            "backtest analysis",
            "backtest report",
            "backtesting",
            "win rate",
            "historical performance",
            "existing backtest results",
            "analyze backtest",
        ],
        "amd_research": [
            "amd research",
            "amd strategy",
            "amd performance",
            "analyze amd",
            "amd results",
        ],
        "smc_research": [
            "smc research",
            "smc strategy",
            "smc performance",
            "analyze smc",
            "smc results",
            "smart money concepts",
        ],
        "data_ingestion": [
            "data collection",
            "import market data",
            "data availability",
            "inspect market data",
            "market data files",
            "available data",
            "research inventory",
            "data inventory",
            "list research files",
        ],
        "market_data_tab": [
            "market data lab",
            "market data tab",
            "inspect csv",
            "classify csv",
            "csv inventory",
            "inspect csv files",
            "market csv report",
        ],
    }

    def __init__(self) -> None:
        self.handlers: dict[str, ResearchHandler] = {}

    # ========================================================
    # COMMAND NORMALIZATION
    # ========================================================

    @staticmethod
    def _normalize(command: str) -> str:
        """Normalize case, spaces and punctuation for matching."""
        text = str(command).lower()
        text = re.sub(r"[^a-z0-9]+", " ", text)
        return " ".join(text.split())

    @staticmethod
    def _contains_phrase(text: str, phrase: str) -> bool:
        """Match complete normalized words, not accidental substrings."""
        padded_text = f" {text} "
        padded_phrase = f" {phrase} "
        return padded_phrase in padded_text

    # ========================================================
    # REGISTER HANDLERS
    # ========================================================

    def register_handler(
        self,
        module_name: str,
        handler: ResearchHandler,
    ) -> None:
        """Register an implemented handler supplied by the Coordinator."""
        if module_name not in self.MODULE_RULES:
            raise ValueError(
                f"Unknown research module: {module_name}"
            )

        if not callable(handler):
            raise TypeError(
                "Research handler must be callable."
            )

        self.handlers[module_name] = handler

    def unregister_handler(self, module_name: str) -> bool:
        """Disconnect a handler without changing the research module."""
        if module_name in self.handlers:
            del self.handlers[module_name]
            return True

        return False

    def get_registered_modules(self) -> list[str]:
        """Return the actual connected handlers."""
        return sorted(self.handlers)

    # ========================================================
    # IDENTIFY COMMAND
    # ========================================================

    def identify_module(self, command: str) -> str | None:
        """
        Identify the intended research module.

        Specific intents are handled before more general ones so,
        for example, an AMD/SMC comparison is routed to Strategy
        Research rather than only AMD Research.
        """
        if not isinstance(command, str) or not command.strip():
            return None

        text = self._normalize(command)

        # Comparison requests take priority over individual strategies.
        has_amd = self._contains_phrase(text, "amd")
        has_smc = self._contains_phrase(text, "smc")

        comparison_terms = (
            "compare",
            "comparison",
            "versus",
            "vs",
        )

        has_comparison = any(
            self._contains_phrase(text, term)
            for term in comparison_terms
        )

        if has_amd and has_smc and has_comparison:
            return "strategy_research"

        # Explicit intents that should take precedence over keywords
        # appearing inside a longer command.
        priority_order = (
            "research_coordinator",
            "research_evaluator",
            "knowledge_base",
        )

        for module_name in priority_order:
            if any(
                self._contains_phrase(text, phrase)
                for phrase in self.MODULE_RULES[module_name]
            ):
                return module_name

        # Economic-event names should route to News Research even
        # when the wording does not explicitly say "news".
        event_terms = {
            "cpi",
            "nfp",
            "ppi",
            "fomc",
            "pce",
            "gdp",
        }

        if any(
            self._contains_phrase(text, event)
            for event in event_terms
        ):
            return "news_research"

        # Route remaining commands through the declared rules.
        for module_name, phrases in self.MODULE_RULES.items():
            if module_name in priority_order:
                continue

            if any(
                self._contains_phrase(text, phrase)
                for phrase in phrases
            ):
                return module_name

        return None

    # ========================================================
    # DISPATCH COMMAND
    # ========================================================

    def dispatch(self, command: str) -> dict[str, Any]:
        """
        Execute the registered handler and preserve its real status.

        Successful routing is not the same as successful research.
        The module's own research_completed field is respected.
        """
        if not isinstance(command, str) or not command.strip():
            return {
                "status": "invalid_command",
                "research_completed": False,
                "message": "Please enter a research command.",
                "trading_enabled": False,
                "orders_sent": 0,
            }

        normalized_command = " ".join(command.split())
        module_name = self.identify_module(normalized_command)

        if module_name is None:
            return {
                "status": "unrecognized",
                "command": normalized_command,
                "module": None,
                "research_completed": False,
                "message": (
                    "Command not recognized. Specify a research task, "
                    "such as AMD performance, CPI impact or Risk Analysis."
                ),
                "trading_enabled": False,
                "orders_sent": 0,
            }

        handler = self.handlers.get(module_name)

        if handler is None:
            return {
                "status": "recognized_not_connected",
                "command": normalized_command,
                "module": module_name,
                "research_completed": False,
                "message": (
                    "The command was recognized, but no working "
                    "handler is registered for this module."
                ),
                "trading_enabled": False,
                "orders_sent": 0,
            }

        try:
            result = handler(normalized_command)

        except Exception as exc:
            return {
                "status": "error",
                "command": normalized_command,
                "module": module_name,
                "research_completed": False,
                "message": f"{type(exc).__name__}: {exc}",
                "trading_enabled": False,
                "orders_sent": 0,
            }

        if not isinstance(result, dict):
            return {
                "status": "invalid_handler_result",
                "command": normalized_command,
                "module": module_name,
                "research_completed": False,
                "message": (
                    "The handler did not return a dictionary report."
                ),
                "trading_enabled": False,
                "orders_sent": 0,
            }

        # Respect the actual module report; do not automatically mark
        # research complete merely because a handler returned.
        research_completed = (
            result.get("research_completed") is True
        )

        return {
            "status": (
                result.get("status", "completed_with_gaps")
            ),
            "command": normalized_command,
            "module": module_name,
            "result": result,
            "research_completed": research_completed,
            "trading_enabled": False,
            "orders_sent": 0,
        }


if __name__ == "__main__":
    dispatcher = ResearchCommandDispatcher()

    examples = [
        "Run all research",
        "Research CPI impact on XAUUSD",
        "Analyze AMD strategy performance",
        "Compare AMD and SMC",
        "Find recurring liquidity sweep patterns",
        "Analyze drawdown risk",
        "Show existing backtest results",
        "Find research sources about overfitting",
    ]

    print("Research Lab Command Recognition")
    print("=" * 52)

    for command in examples:
        print(f"{command} -> {dispatcher.identify_module(command)}")

    print("\nHandlers registered:", dispatcher.get_registered_modules())
    print("This demonstration only identifies commands.")
    print("No research was executed and no orders were sent.")
