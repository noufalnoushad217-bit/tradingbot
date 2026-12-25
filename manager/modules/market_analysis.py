"""
NOUFAL'S MARKET ANALYSIS ENGINE
================================

ROLE:
    Market-analysis department of the trading system.

PURPOSE:
    Analyse OHLC market data and send a structured report to the CEO Manager.

THIS MODULE DOES NOT:
    - Place MT5 orders
    - Send Telegram messages directly
    - Make the final trading decision
    - Override other modules

ANALYSES:
    - Trend
    - Momentum
    - Volatility
    - Market structure
    - EMA alignment
    - ATR condition
    - Range / trend condition
    - BUY / SELL / NEUTRAL bias
    - Confidence score

The CEO Manager will later combine this report with:
    - SMC Engineering
    - AMD / PO3
    - Liquidity
    - Other future modules
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any

import numpy as np
import pandas as pd


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass
class MarketAnalysisConfig:
    ema_fast: int = 20
    ema_medium: int = 50
    ema_slow: int = 200

    atr_period: int = 14
    momentum_period: int = 14

    range_lookback: int = 20

    min_bars: int = 220

    # ATR relative to price.
    high_volatility_pct: float = 0.012
    low_volatility_pct: float = 0.003

    # Confidence limits.
    minimum_confidence: float = 50.0


# ============================================================
# REPORT
# ============================================================

@dataclass
class MarketAnalysisReport:
    status: str

    direction: str
    bias: str

    confidence: float

    trend: str
    momentum: str
    volatility: str
    market_condition: str

    ema_fast: Optional[float] = None
    ema_medium: Optional[float] = None
    ema_slow: Optional[float] = None

    atr: Optional[float] = None
    atr_percent: Optional[float] = None

    range_high: Optional[float] = None
    range_low: Optional[float] = None

    bullish_points: int = 0
    bearish_points: int = 0

    reasons: Optional[list] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ============================================================
# MARKET ANALYSIS ENGINE
# ============================================================

class MarketAnalysisEngine:

    def __init__(
        self,
        config: Optional[MarketAnalysisConfig] = None
    ):
        self.cfg = config or MarketAnalysisConfig()

    # --------------------------------------------------------
    # VALIDATION
    # --------------------------------------------------------

    @staticmethod
    def _validate_data(df: pd.DataFrame) -> None:

        required = {
            "open",
            "high",
            "low",
            "close",
        }

        missing = required - set(df.columns)

        if missing:
            raise ValueError(
                f"Missing OHLC columns: {sorted(missing)}"
            )

    # --------------------------------------------------------
    # INDICATORS
    # --------------------------------------------------------

    @staticmethod
    def _calculate_atr(
        df: pd.DataFrame,
        period: int
    ) -> pd.Series:

        previous_close = df["close"].shift(1)

        tr1 = df["high"] - df["low"]
        tr2 = (df["high"] - previous_close).abs()
        tr3 = (df["low"] - previous_close).abs()

        true_range = pd.concat(
            [tr1, tr2, tr3],
            axis=1
        ).max(axis=1)

        # Wilder/RMA style smoothing.
        atr = true_range.ewm(
            alpha=1 / period,
            adjust=False,
            min_periods=1
        ).mean()

        return atr

    def _prepare(self, df: pd.DataFrame) -> pd.DataFrame:

        x = df.copy()

        self._validate_data(x)

        for column in [
            "open",
            "high",
            "low",
            "close",
        ]:
            x[column] = pd.to_numeric(
                x[column],
                errors="coerce"
            )

        x = x.dropna(
            subset=[
                "open",
                "high",
                "low",
                "close",
            ]
        ).reset_index(drop=True)

        # EMAs
        x["ema_fast"] = x["close"].ewm(
            span=self.cfg.ema_fast,
            adjust=False
        ).mean()

        x["ema_medium"] = x["close"].ewm(
            span=self.cfg.ema_medium,
            adjust=False
        ).mean()

        x["ema_slow"] = x["close"].ewm(
            span=self.cfg.ema_slow,
            adjust=False
        ).mean()

        # ATR
        x["atr"] = self._calculate_atr(
            x,
            self.cfg.atr_period
        )

        # Momentum
        x["momentum"] = (
            x["close"]
            - x["close"].shift(self.cfg.momentum_period)
        )

        # Recent range
        x["range_high"] = (
            x["high"]
            .rolling(
                self.cfg.range_lookback,
                min_periods=self.cfg.range_lookback
            )
            .max()
        )

        x["range_low"] = (
            x["low"]
            .rolling(
                self.cfg.range_lookback,
                min_periods=self.cfg.range_lookback
            )
            .min()
        )

        return x

    # --------------------------------------------------------
    # TREND
    # --------------------------------------------------------

    def _trend_analysis(
        self,
        row: pd.Series
    ) -> tuple[str, int, int, list]:

        close = float(row["close"])
        fast = float(row["ema_fast"])
        medium = float(row["ema_medium"])
        slow = float(row["ema_slow"])

        bullish = 0
        bearish = 0

        reasons = []

        # Price vs fast EMA
        if close > fast:
            bullish += 1
            reasons.append(
                "Price is above EMA20"
            )
        else:
            bearish += 1
            reasons.append(
                "Price is below EMA20"
            )

        # Fast vs medium
        if fast > medium:
            bullish += 1
            reasons.append(
                "EMA20 is above EMA50"
            )
        else:
            bearish += 1
            reasons.append(
                "EMA20 is below EMA50"
            )

        # Medium vs slow
        if medium > slow:
            bullish += 1
            reasons.append(
                "EMA50 is above EMA200"
            )
        else:
            bearish += 1
            reasons.append(
                "EMA50 is below EMA200"
            )

        if bullish >= 3:
            trend = "BULLISH"

        elif bearish >= 3:
            trend = "BEARISH"

        else:
            trend = "MIXED"

        return trend, bullish, bearish, reasons

    # --------------------------------------------------------
    # MOMENTUM
    # --------------------------------------------------------

    def _momentum_analysis(
        self,
        row: pd.Series
    ) -> tuple[str, int, int, list]:

        momentum = float(row["momentum"])

        if momentum > 0:
            return (
                "BULLISH",
                1,
                0,
                ["Momentum is positive"]
            )

        if momentum < 0:
            return (
                "BEARISH",
                0,
                1,
                ["Momentum is negative"]
            )

        return (
            "NEUTRAL",
            0,
            0,
            ["Momentum is neutral"]
        )

    # --------------------------------------------------------
    # VOLATILITY
    # --------------------------------------------------------

    def _volatility_analysis(
        self,
        row: pd.Series
    ) -> tuple[str, list]:

        close = max(float(row["close"]), 1e-12)
        atr = max(float(row["atr"]), 0.0)

        atr_percent = atr / close

        if atr_percent >= self.cfg.high_volatility_pct:
            volatility = "HIGH"

        elif atr_percent <= self.cfg.low_volatility_pct:
            volatility = "LOW"

        else:
            volatility = "NORMAL"

        reasons = [
            f"ATR is {atr_percent * 100:.3f}% of price"
        ]

        return volatility, reasons

    # --------------------------------------------------------
    # MARKET CONDITION
    # --------------------------------------------------------

    def _market_condition(
        self,
        row: pd.Series
    ) -> tuple[str, list]:

        close = float(row["close"])
        high = float(row["range_high"])
        low = float(row["range_low"])

        if high <= low:
            return (
                "UNKNOWN",
                ["Range data unavailable"]
            )

        width = high - low
        width_pct = width / max(close, 1e-12)

        # Simple range detection.
        if width_pct < 0.008:
            return (
                "RANGING",
                ["Recent 20-bar range is relatively tight"]
            )

        return (
            "TRENDING_OR_EXPANDING",
            ["Recent market range is expanding"]
        )

    # --------------------------------------------------------
    # FINAL BIAS
    # --------------------------------------------------------

    @staticmethod
    def _final_bias(
        bullish: int,
        bearish: int
    ) -> tuple[str, str, float]:

        total = bullish + bearish

        if total <= 0:
            return (
                "NEUTRAL",
                "NEUTRAL",
                0.0
            )

        if bullish > bearish:

            confidence = (
                bullish / total
            ) * 100.0

            if confidence >= 75:
                bias = "STRONG_BUY"

            else:
                bias = "BUY"

            return (
                "BUY",
                bias,
                confidence
            )

        if bearish > bullish:

            confidence = (
                bearish / total
            ) * 100.0

            if confidence >= 75:
                bias = "STRONG_SELL"

            else:
                bias = "SELL"

            return (
                "SELL",
                bias,
                confidence
            )

        return (
            "NEUTRAL",
            "NEUTRAL",
            50.0
        )

    # --------------------------------------------------------
    # MAIN ANALYSIS
    # --------------------------------------------------------

    def analyze(
        self,
        df: pd.DataFrame,
        symbol: str = "",
    ) -> MarketAnalysisReport:

        try:

            x = self._prepare(df)

            if len(x) < self.cfg.min_bars:

                return MarketAnalysisReport(
                    status="INSUFFICIENT_DATA",
                    direction="NEUTRAL",
                    bias="NEUTRAL",
                    confidence=0.0,
                    trend="UNKNOWN",
                    momentum="UNKNOWN",
                    volatility="UNKNOWN",
                    market_condition="UNKNOWN",
                    reasons=[
                        (
                            f"Need at least "
                            f"{self.cfg.min_bars} bars; "
                            f"received {len(x)}."
                        )
                    ]
                )

            # IMPORTANT:
            # Use the latest COMPLETED row supplied to this module.
            row = x.iloc[-1]

            trend, tb, ts, trend_reasons = (
                self._trend_analysis(row)
            )

            momentum, mb, ms, momentum_reasons = (
                self._momentum_analysis(row)
            )

            volatility, volatility_reasons = (
                self._volatility_analysis(row)
            )

            condition, condition_reasons = (
                self._market_condition(row)
            )

            bullish_points = tb + mb
            bearish_points = ts + ms

            direction, bias, confidence = (
                self._final_bias(
                    bullish_points,
                    bearish_points
                )
            )

            reasons = (
                trend_reasons
                + momentum_reasons
                + volatility_reasons
                + condition_reasons
            )

            # Strong volatility does NOT automatically mean BUY/SELL.
            # It is only an environment warning.

            return MarketAnalysisReport(
                status="OK",

                direction=direction,
                bias=bias,

                confidence=round(
                    float(confidence),
                    2
                ),

                trend=trend,
                momentum=momentum,
                volatility=volatility,
                market_condition=condition,

                ema_fast=float(row["ema_fast"]),
                ema_medium=float(row["ema_medium"]),
                ema_slow=float(row["ema_slow"]),

                atr=float(row["atr"]),

                atr_percent=round(
                    float(row["atr"] / max(row["close"], 1e-12) * 100),
                    4
                ),

                range_high=float(row["range_high"]),
                range_low=float(row["range_low"]),

                bullish_points=bullish_points,
                bearish_points=bearish_points,

                reasons=reasons
            )

        except Exception as exc:

            return MarketAnalysisReport(
                status="ERROR",

                direction="NEUTRAL",
                bias="NEUTRAL",

                confidence=0.0,

                trend="UNKNOWN",
                momentum="UNKNOWN",
                volatility="UNKNOWN",
                market_condition="UNKNOWN",

                reasons=[
                    f"Market Analysis Error: {exc}"
                ]
            )


# ============================================================
# SIMPLE HELPER FUNCTION
# ============================================================

def analyze_market(
    df: pd.DataFrame,
    config: Optional[MarketAnalysisConfig] = None
) -> Dict[str, Any]:

    engine = MarketAnalysisEngine(config)

    report = engine.analyze(df)

    return report.to_dict()


# ============================================================
# LOCAL TEST
# ============================================================

if __name__ == "__main__":

    print("=" * 60)
    print("NOUFAL'S MARKET ANALYSIS ENGINE")
    print("=" * 60)
    print()
    print("Module loaded successfully.")
    print()
    print("This module does NOT place trades.")
    print("It only produces a report for the CEO Manager.")
    print()
    print("Status: READY")