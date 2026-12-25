"""
Deep Research Lab — Knowledge Base

Curated research references for:
- MT5 data integration
- Backtest methodology and overfitting
- Risk and position sizing
- Economic news research
- Market research quality

Local searchable knowledge base.
No trading, no order execution, no automatic strategy changes.
No live web retrieval is performed by this module.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any


CATALOG_REVIEWED = "2026-10-30"

KNOWLEDGE_ENTRIES: list[dict[str, Any]] = [

    # ========================================================
    # 1. MT5 INTEGRATION
    # ========================================================

    {
        "id": "MT5_PYTHON_INTEGRATION",
        "title": "MetaTrader 5 Python Integration",
        "organization": "MetaQuotes / MQL5 Reference",
        "url": "https://www.mql5.com/en/docs/python_metatrader5",
        "category": "MT5_DATA",
        "source_type": "official_documentation",
        "reviewed_date": CATALOG_REVIEWED,
        "topics": [
            "mt5", "market data", "candles", "python",
            "account info", "connection", "execution",
            "ohlc", "historical data",
        ],
        "principles": [
            "Use the official Python integration to communicate "
            "with the installed MT5 terminal.",
            "Check connection results and error information.",
            "Validate returned market data before analysis.",
            "Verify account information before any execution attempt.",
            "MT5 bar indexing starts with zero for the current bar.",
            "Use the correct bar index when excluding an unfinished candle.",
        ],
        "research_use": (
            "Guidance for data ingestion, connection diagnostics, "
            "closed-candle handling and MT5 integration."
        ),
        "limitations": [
            "This documentation does not validate the user's local code.",
            "A successful connection does not prove a strategy is profitable.",
            "Available history depends on the terminal's chart history settings.",
        ],
    },

    # ========================================================
    # 2. BACKTEST OVERFITTING
    # ========================================================

    {
        "id": "BACKTEST_OVERFITTING",
        "title": "The Probability of Backtest Overfitting",
        "organization": (
            "Bailey, Borwein, Lopez de Prado and Zhu"
        ),
        "url": (
            "https://papers.ssrn.com/sol3/"
            "papers.cfm?abstract_id=2326253"
        ),
        "category": "BACKTEST_METHODOLOGY",
        "source_type": "academic_research",
        "reviewed_date": CATALOG_REVIEWED,
        "topics": [
            "backtest", "overfitting", "out of sample",
            "cross validation", "parameter tuning",
            "historical performance", "research quality",
            "strategy optimization", "data snooping",
        ],
        "principles": [
            "Trying many strategy configurations can produce "
            "apparently strong historical results through overfitting.",
            "Do not select a strategy solely because it performed "
            "best on the dataset used to develop it.",
            "Use separate evaluation data and document how "
            "candidate configurations were selected.",
            "Treat repeated optimization on the same sample cautiously.",
            "Consider methods designed to estimate backtest overfitting.",
        ],
        "research_use": (
            "Guide Research Evaluator and Strategy Research when "
            "reviewing proposed strategy changes and historical results."
        ),
        "limitations": [
            "A study's methodology must be applied appropriately "
            "to the actual research design.",
            "A historical result is not a guarantee of future performance.",
            "The paper does not establish that a specific AMD or SMC "
            "strategy is profitable."
        ],
    },

    # ========================================================
    # 3. CFTC TRADING RISK
    # ========================================================

    {
        "id": "CFTC_TRADING_RISK",
        "title": "Customer Advisory: Risks of Forex Trading",
        "organization": (
            "U.S. Commodity Futures Trading Commission"
        ),
        "url": (
            "https://www.cftc.gov/LearnAndProtect/"
            "AdvisoriesAndArticles/"
            "CustomerAdvisory_MustKnowForex.html"
        ),
        "category": "RISK_MANAGEMENT",
        "source_type": "regulatory_guidance",
        "reviewed_date": CATALOG_REVIEWED,
        "topics": [
            "risk", "leverage", "forex", "fees",
            "losses", "broker", "risk management",
            "spread", "commission", "trading costs",
        ],
        "principles": [
            "Leverage can amplify both gains and losses.",
            "Trading costs, commissions and financing charges "
            "can materially affect performance.",
            "Evaluate the risks and terms associated with the broker "
            "and trading account.",
            "Avoid treating projected returns as guaranteed outcomes.",
            "Risk evaluation should include the possibility of losses.",
        ],
        "research_use": (
            "Risk Research should account for trading costs and "
            "consider account, leverage and broker risks."
        ),
        "limitations": [
            "This is general regulatory guidance, not an assessment "
            "of the user's specific broker or account.",
            "Applicable protections depend on jurisdiction and product.",
        ],
    },

    # ========================================================
    # 4. CPI / INFLATION
    # ========================================================

    {
        "id": "BLS_CPI",
        "title": "Consumer Price Index",
        "organization": (
            "U.S. Bureau of Labor Statistics"
        ),
        "url": "https://www.bls.gov/cpi/",
        "category": "ECONOMIC_NEWS",
        "source_type": "official_economic_data",
        "reviewed_date": CATALOG_REVIEWED,
        "topics": [
            "cpi", "inflation", "economic news",
            "news impact", "gold", "xauusd",
            "volatility", "consumer prices",
        ],
        "principles": [
            "Use official release information to identify CPI data "
            "and release details.",
            "Store the release timestamp and timezone explicitly.",
            "Record actual, forecast and previous values separately "
            "when reliable sources provide them.",
            "Measure observed price behaviour around the release "
            "instead of assuming a direction in advance.",
        ],
        "research_use": (
            "News Research can use the official release as a reference "
            "when studying historical CPI reactions."
        ),
        "limitations": [
            "The official CPI page is not a complete historical "
            "market-price dataset.",
            "Observed movement around a release does not prove causation.",
        ],
    },

    # ========================================================
    # 5. EMPLOYMENT DATA
    # ========================================================

    {
        "id": "BLS_EMPLOYMENT",
        "title": "The Employment Situation",
        "organization": (
            "U.S. Bureau of Labor Statistics"
        ),
        "url": "https://www.bls.gov/news.release/empsit.htm",
        "category": "ECONOMIC_NEWS",
        "source_type": "official_economic_data",
        "reviewed_date": CATALOG_REVIEWED,
        "topics": [
            "nfp", "nonfarm payrolls", "employment",
            "jobs report", "economic calendar",
            "news impact", "unemployment",
        ],
        "principles": [
            "Use official employment releases to verify the published "
            "release details.",
            "Record the release timestamp, event name and published "
            "values with source information.",
            "Compare market behaviour around the event using "
            "timestamp-aligned price data.",
        ],
        "research_use": (
            "News Research can use this reference for employment-report "
            "event studies."
        ),
        "limitations": [
            "Employment data alone does not establish a BUY or SELL signal.",
            "Forecast values may require a separate reliable source.",
        ],
    },

    # ========================================================
    # 6. FEDERAL RESERVE
    # ========================================================

    {
        "id": "FED_MONETARY_POLICY",
        "title": "Federal Reserve FOMC Calendars and Information",
        "organization": (
            "Board of Governors of the Federal Reserve System"
        ),
        "url": (
            "https://www.federalreserve.gov/"
            "monetarypolicy/fomccalendars.htm"
        ),
        "category": "ECONOMIC_NEWS",
        "source_type": "official_central_bank",
        "reviewed_date": CATALOG_REVIEWED,
        "topics": [
            "fomc", "interest rate", "federal reserve",
            "monetary policy", "economic news",
            "volatility", "gold", "xauusd",
        ],
        "principles": [
            "Use official Federal Reserve information to identify "
            "scheduled FOMC meetings and statements.",
            "Store event timestamps and distinguish scheduled meetings "
            "from the publication time of a specific statement.",
            "Study observed price reaction without assuming "
            "that every announcement causes the same response.",
        ],
        "research_use": (
            "News Research can use official meeting information "
            "to organize historical event studies."
        ),
        "limitations": [
            "Meeting dates alone do not provide the complete "
            "event-related market data.",
            "Scheduled meeting dates are not necessarily the exact "
            "publication timestamp of every related announcement.",
        ],
    },

    # ========================================================
    # 7. DEFLATED SHARPE RATIO
    # ========================================================

    {
        "id": "DEFLATED_SHARPE_RATIO",
        "title": (
            "The Deflated Sharpe Ratio: Correcting for Selection "
            "Bias, Backtest Overfitting and Non-Normality"
        ),
        "organization": (
            "David H. Bailey and Marcos Lopez de Prado"
        ),
        "url": (
            "https://papers.ssrn.com/sol3/"
            "papers.cfm?abstract_id=2460551"
        ),
        "category": "BACKTEST_METHODOLOGY",
        "source_type": "academic_research",
        "reviewed_date": CATALOG_REVIEWED,
        "topics": [
            "sharpe", "deflated sharpe", "selection bias",
            "multiple testing", "overfitting",
            "backtest", "statistical significance",
            "non normal returns", "strategy optimization",
        ],
        "principles": [
            "Repeatedly testing alternative strategies can inflate "
            "the apparent quality of the best historical result.",
            "Selection bias should be considered when many candidate "
            "strategies or parameter combinations have been tested.",
            "Non-normal return distributions can affect the interpretation "
            "of conventional Sharpe ratios.",
            "A strong historical Sharpe ratio alone is not sufficient "
            "evidence of a robust strategy.",
        ],
        "research_use": (
            "Research Evaluator can use this reference when assessing "
            "performance claims after repeated strategy testing."
        ),
        "limitations": [
            "The Deflated Sharpe Ratio requires appropriate return data "
            "and assumptions.",
            "It does not replace out-of-sample validation.",
            "It does not guarantee future performance.",
        ],
    },

    # ========================================================
    # 8. POSITION SIZING
    # ========================================================

    {
        "id": "CME_PROPER_POSITION_SIZE",
        "title": "Proper Position Size",
        "organization": "CME Group",
        "url": (
            "https://www.cmegroup.com/education/"
            "courses/trade-and-risk-management/"
            "proper-position-size"
        ),
        "category": "RISK_MANAGEMENT",
        "source_type": "exchange_education",
        "reviewed_date": CATALOG_REVIEWED,
        "topics": [
            "position size", "lot size", "stop loss",
            "account risk", "risk per trade",
            "tick value", "capital protection",
            "money management",
        ],
        "principles": [
            "Position size should reflect the distance to the stop "
            "and the amount of account capital at risk.",
            "Stop placement should be based on a logical invalidation "
            "level rather than an arbitrary price distance.",
            "Calculate the monetary risk using the instrument's "
            "actual tick or contract value.",
            "Do not increase position size merely because the broker "
            "allows a larger position.",
        ],
        "research_use": (
            "Risk Research can assess whether historical position sizes "
            "were consistent with stop distance and account risk."
        ),
        "limitations": [
            "CME futures contract examples may not directly match "
            "a broker's XAUUSDm CFD contract specifications.",
            "The examples are educational and are not a universal "
            "recommended risk percentage.",
            "Broker contract size, tick value and margin rules must "
            "be checked separately."
        ],
    },

    # ========================================================
    # 9. POSITION AND RISK MANAGEMENT
    # ========================================================

    {
        "id": "CME_POSITION_RISK_MANAGEMENT",
        "title": "Position and Risk Management",
        "organization": "CME Group",
        "url": (
            "https://www.cmegroup.com/education/"
            "courses/things-to-know-before-trading-cme-futures/"
            "position-and-risk-management"
        ),
        "category": "RISK_MANAGEMENT",
        "source_type": "exchange_education",
        "reviewed_date": CATALOG_REVIEWED,
        "topics": [
            "risk management", "position management",
            "margin", "leverage", "stop loss",
            "contract size", "exposure", "capital",
        ],
        "principles": [
            "Risk depends on the instrument, position size and "
            "stop placement.",
            "Different instruments can have materially different "
            "tick values and volatility.",
            "Position size should be considered against the account's "
            "risk capacity rather than maximum available margin.",
            "Margin requirements and market exposure are related "
            "but are not identical measures of risk.",
        ],
        "research_use": (
            "Risk Research can review position exposure, stop placement "
            "and margin-related risk."
        ),
        "limitations": [
            "CME futures margin rules are not identical to every "
            "retail broker's CFD or forex margin rules.",
            "Exchange education does not verify the user's broker settings.",
        ],
    },
]


# ============================================================
# SEARCH CONFIGURATION
# ============================================================

SEARCH_SYNONYMS = {
    "smc": [
        "market", "structure", "liquidity",
    ],
    "amd": [
        "accumulation", "manipulation", "distribution",
    ],
    "po3": [
        "accumulation", "manipulation", "distribution",
    ],
    "xauusd": [
        "gold", "market", "volatility",
    ],
    "gold": [
        "xauusd", "inflation", "fomc",
    ],
    "nfp": [
        "employment", "payrolls", "jobs",
    ],
    "slippage": [
        "execution", "costs", "spread",
    ],
    "commission": [
        "fees", "costs", "risk",
    ],
    "drawdown": [
        "losses", "risk", "performance",
    ],
    "atr": [
        "volatility", "market",
    ],
}


class KnowledgeBase:
    """
    Search curated research references.

    This module supplies research guidance only.
    It does not generate trading signals or execute orders.
    """

    QUERY_STOPWORDS = {
        "a",
        "about",
        "all",
        "an",
        "base",
        "doc",
        "docs",
        "documentation",
        "find",
        "for",
        "get",
        "give",
        "in",
        "knowledge",
        "list",
        "lookup",
        "me",
        "of",
        "on",
        "please",
        "reference",
        "references",
        "research",
        "search",
        "show",
        "source",
        "sources",
        "the",
        "to",
        "trusted",
    }

    def __init__(self) -> None:
        self.entries = deepcopy(KNOWLEDGE_ENTRIES)

    # --------------------------------------------------------
    # NORMALIZATION
    # --------------------------------------------------------

    @staticmethod
    def _normalise(text: str) -> str:

        return " ".join(
            re.findall(
                r"[a-z0-9]+",
                str(text).lower(),
            )
        )

    @staticmethod
    def _expand_terms(terms: set[str]) -> set[str]:

        expanded = set(terms)

        for term in list(terms):

            expanded.update(
                SEARCH_SYNONYMS.get(term, [])
            )

        return expanded

    # --------------------------------------------------------
    # CATALOG VALIDATION
    # --------------------------------------------------------

    def validate_catalog(self) -> dict[str, Any]:
        """
        Validate local catalog structure.
        This does not fetch or verify external web pages.
        """

        required = {
            "id",
            "title",
            "organization",
            "url",
            "category",
            "source_type",
            "topics",
            "principles",
            "research_use",
            "limitations",
        }

        errors = []
        seen_ids = set()

        for index, entry in enumerate(self.entries):

            missing = required - set(entry.keys())

            if missing:

                errors.append({
                    "entry_index": index,
                    "missing_fields": sorted(missing),
                })

            entry_id = entry.get("id")

            if entry_id in seen_ids:

                errors.append({
                    "entry_index": index,
                    "duplicate_id": entry_id,
                })

            seen_ids.add(entry_id)

            url = str(entry.get("url", ""))

            if not url.startswith("https://"):

                errors.append({
                    "entry_id": entry_id,
                    "problem": "URL must use HTTPS.",
                })

            for field in (
                "topics",
                "principles",
                "limitations",
            ):

                if not isinstance(
                    entry.get(field),
                    list,
                ):

                    errors.append({
                        "entry_id": entry_id,
                        "problem": (
                            f"{field} must be a list."
                        ),
                    })

        return {
            "module": "KNOWLEDGE_BASE",
            "status": (
                "completed"
                if not errors
                else "validation_errors"
            ),
            "research_completed": not errors,
            "source_count": len(self.entries),
            "unique_source_ids": len(seen_ids),
            "errors_found": len(errors),
            "errors": errors,
            "catalog_reviewed": CATALOG_REVIEWED,
            "network_access": False,
            "trading_enabled": False,
            "orders_sent": 0,
        }

    # --------------------------------------------------------
    # LIST SOURCES
    # --------------------------------------------------------

    def list_sources(self) -> dict[str, Any]:
        """Return source metadata without network access."""

        return {
            "module": "KNOWLEDGE_BASE",
            "status": "completed",
            "research_completed": True,
            "source_count": len(self.entries),
            "catalog_reviewed": CATALOG_REVIEWED,
            "sources": [
                {
                    "id": item["id"],
                    "title": item["title"],
                    "organization": item["organization"],
                    "url": item["url"],
                    "category": item["category"],
                    "source_type": item["source_type"],
                    "reviewed_date": item.get(
                        "reviewed_date"
                    ),
                }
                for item in self.entries
            ],
            "network_access": False,
            "trading_enabled": False,
            "orders_sent": 0,
        }

    # --------------------------------------------------------
    # GET SOURCE BY ID
    # --------------------------------------------------------

    def get_entry(
        self,
        entry_id: str,
    ) -> dict[str, Any]:

        wanted = str(
            entry_id
        ).strip().upper()

        for item in self.entries:

            if item["id"] == wanted:

                return {
                    "module": "KNOWLEDGE_BASE",
                    "status": "completed",
                    "research_completed": True,
                    "entry": deepcopy(item),
                    "network_access": False,
                    "trading_enabled": False,
                    "orders_sent": 0,
                }

        return {
            "module": "KNOWLEDGE_BASE",
            "status": "not_found",
            "research_completed": False,
            "message": (
                f"Knowledge entry not found: {entry_id}"
            ),
            "network_access": False,
            "trading_enabled": False,
            "orders_sent": 0,
        }

    # --------------------------------------------------------
    # SEARCH
    # --------------------------------------------------------

    def search(
        self,
        query: str,
    ) -> dict[str, Any]:
        """
        Search titles, categories, topics, principles,
        research use and limitations.

        Results are ranked by relevance.
        """

        if (
            not isinstance(query, str)
            or not query.strip()
        ):

            return {
                "module": "KNOWLEDGE_BASE",
                "status": "invalid_query",
                "research_completed": False,
                "results": [],
                "message": (
                    "Enter a topic or research question."
                ),
                "network_access": False,
                "trading_enabled": False,
                "orders_sent": 0,
            }

        original_terms = set(
            self._normalise(query).split()
        )

        if not original_terms:

            return {
                "module": "KNOWLEDGE_BASE",
                "status": "invalid_query",
                "research_completed": False,
                "results": [],
                "network_access": False,
                "trading_enabled": False,
                "orders_sent": 0,
            }

        topic_query_terms = (
            original_terms - self.QUERY_STOPWORDS
        )

        if not topic_query_terms:

            catalog_results = [
                {
                    "id": entry["id"],
                    "title": entry["title"],
                    "organization": entry["organization"],
                    "url": entry["url"],
                    "category": entry["category"],
                    "source_type": entry["source_type"],
                    "reviewed_date": entry.get(
                        "reviewed_date"
                    ),
                    "relevance_score": 1,
                    "matched_terms": ["catalog_overview"],
                    "principles": entry["principles"],
                    "research_use": entry["research_use"],
                    "limitations": entry["limitations"],
                }
                for entry in self.entries
            ]

            return {
                "module": "KNOWLEDGE_BASE",
                "status": "completed",
                "research_completed": True,
                "query": query,
                "catalog_overview": True,
                "results_found": len(catalog_results),
                "results": catalog_results,
                "catalog_source_count": len(self.entries),
                "catalog_reviewed": CATALOG_REVIEWED,
                "network_access": False,
                "note": (
                    "Returned the full local curated catalog "
                    "because the query requested general "
                    "research references without a narrower "
                    "topic filter. External source pages are "
                    "not fetched or revalidated."
                ),
                "trading_enabled": False,
                "orders_sent": 0,
            }

        search_terms = self._expand_terms(
            topic_query_terms
        )

        results = []

        for entry in self.entries:

            title_terms = set(
                self._normalise(
                    entry["title"]
                ).split()
            )

            category_terms = set(
                self._normalise(
                    entry["category"]
                ).split()
            )

            topic_terms = set(
                self._normalise(
                    " ".join(entry["topics"])
                ).split()
            )

            principle_terms = set(
                self._normalise(
                    " ".join(entry["principles"])
                ).split()
            )

            research_terms = set(
                self._normalise(
                    entry["research_use"]
                ).split()
            )

            limitation_terms = set(
                self._normalise(
                    " ".join(entry["limitations"])
                ).split()
            )

            organization_terms = set(
                self._normalise(
                    entry["organization"]
                ).split()
            )

            matched = (
                search_terms
                & (
                    title_terms
                    | category_terms
                    | topic_terms
                    | principle_terms
                    | research_terms
                    | limitation_terms
                    | organization_terms
                )
            )

            if not matched:
                continue

            # Relevance scoring:
            # Title       = 5 points
            # Topics      = 4 points
            # Category    = 3 points
            # Principles  = 2 points
            # Research use= 2 points
            # Limitations = 1 point
            # Organization= 1 point

            score = (
                len(matched & title_terms) * 5
                + len(matched & topic_terms) * 4
                + len(matched & category_terms) * 3
                + len(matched & principle_terms) * 2
                + len(matched & research_terms) * 2
                + len(matched & limitation_terms)
                + len(matched & organization_terms)
            )

            results.append({
                "id": entry["id"],
                "title": entry["title"],
                "organization": entry["organization"],
                "url": entry["url"],
                "category": entry["category"],
                "source_type": entry["source_type"],
                "reviewed_date": entry.get(
                    "reviewed_date"
                ),
                "relevance_score": score,
                "matched_terms": sorted(matched),
                "principles": entry["principles"],
                "research_use": entry["research_use"],
                "limitations": entry["limitations"],
            })

        results.sort(
            key=lambda item: (
                -item["relevance_score"],
                item["id"],
            )
        )

        return {
            "module": "KNOWLEDGE_BASE",
            "status": "completed",
            "research_completed": True,
            "query": query,
            "results_found": len(results),
            "results": results,
            "catalog_source_count": len(self.entries),
            "catalog_reviewed": CATALOG_REVIEWED,
            "network_access": False,
            "note": (
                "Search uses the local curated catalog. "
                "External source pages are not fetched or "
                "revalidated during this search."
            ),
            "trading_enabled": False,
            "orders_sent": 0,
        }

    # --------------------------------------------------------
    # RESEARCH GUIDELINES
    # --------------------------------------------------------

    def get_research_guidelines(self) -> dict[str, Any]:
        """
        Return general safeguards for research modules.

        These are research-quality rules, not trading instructions.
        """

        guidelines = [
            {
                "id": "CLOSED_CANDLES_ONLY",
                "rule": (
                    "Use completed candles for historical analysis. "
                    "Do not use unfinished candles as confirmed results."
                ),
                "related_sources": [
                    "MT5_PYTHON_INTEGRATION",
                ],
            },
            {
                "id": "NO_LOOKAHEAD_BIAS",
                "rule": (
                    "Do not use future candle information when "
                    "evaluating an earlier signal or event."
                ),
                "related_sources": [
                    "BACKTEST_OVERFITTING",
                ],
            },
            {
                "id": "OUT_OF_SAMPLE_VALIDATION",
                "rule": (
                    "Keep evaluation data separate from data used "
                    "to develop or optimize a strategy."
                ),
                "related_sources": [
                    "BACKTEST_OVERFITTING",
                    "DEFLATED_SHARPE_RATIO",
                ],
            },
            {
                "id": "ACCOUNT_RISK",
                "rule": (
                    "Evaluate stop distance, position size, tick value "
                    "and account risk together."
                ),
                "related_sources": [
                    "CFTC_TRADING_RISK",
                    "CME_PROPER_POSITION_SIZE",
                    "CME_POSITION_RISK_MANAGEMENT",
                ],
            },
            {
                "id": "REALISTIC_COSTS",
                "rule": (
                    "Include relevant spread, commission, financing "
                    "and execution costs when assessing performance."
                ),
                "related_sources": [
                    "CFTC_TRADING_RISK",
                ],
            },
            {
                "id": "NEWS_TIMESTAMP_QUALITY",
                "rule": (
                    "Distinguish scheduled release times from "
                    "verified actual publication timestamps."
                ),
                "related_sources": [
                    "BLS_CPI",
                    "BLS_EMPLOYMENT",
                    "FED_MONETARY_POLICY",
                ],
            },
            {
                "id": "NO_CAUSATION_ASSUMPTION",
                "rule": (
                    "Price movement near an economic release does "
                    "not by itself prove that the release caused it."
                ),
                "related_sources": [
                    "BLS_CPI",
                    "BLS_EMPLOYMENT",
                    "FED_MONETARY_POLICY",
                ],
            },
            {
                "id": "NO_AUTOMATIC_STRATEGY_CHANGE",
                "rule": (
                    "Knowledge references provide research guidance. "
                    "They must not directly modify AMD or SMC rules."
                ),
                "related_sources": [
                    "BACKTEST_OVERFITTING",
                    "DEFLATED_SHARPE_RATIO",
                ],
            },
        ]

        return {
            "module": "KNOWLEDGE_BASE",
            "status": "completed",
            "research_completed": True,
            "guideline_count": len(guidelines),
            "guidelines": guidelines,
            "trading_enabled": False,
            "orders_sent": 0,
        }

    # --------------------------------------------------------
    # COORDINATOR ENTRY POINT
    # --------------------------------------------------------

    def run(
        self,
        command: str = "",
    ) -> dict[str, Any]:

        return self.search(command)


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    import json

    knowledge = KnowledgeBase()

    print("\n--- CATALOG VALIDATION ---")

    print(json.dumps(
        knowledge.validate_catalog(),
        indent=2,
        ensure_ascii=False,
    ))

    print("\n--- SOURCE LIST ---")

    print(json.dumps(
        knowledge.list_sources(),
        indent=2,
        ensure_ascii=False,
    ))

    print("\n--- BACKTEST SEARCH ---")

    print(json.dumps(
        knowledge.search(
            "backtest overfitting out of sample"
        ),
        indent=2,
        ensure_ascii=False,
    ))

    print("\n--- RISK SEARCH ---")

    print(json.dumps(
        knowledge.search(
            "risk management position size stop loss"
        ),
        indent=2,
        ensure_ascii=False,
    ))

    print("\n--- RESEARCH GUIDELINES ---")

    print(json.dumps(
        knowledge.get_research_guidelines(),
        indent=2,
        ensure_ascii=False,
    ))