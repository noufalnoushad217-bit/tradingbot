
"""
Deep Research Lab — Market Regime Research

Classifies market conditions using supplied OHLC candles.

Safety:
- Does not generate AMD/SMC trading signals.
- Does not connect to MT5 by itself.
- Does not rerun backtests or send orders.
- Uses transparent EMA/ATR-based heuristic rules.
- Reports insufficient or invalid data honestly.
"""

from __future__ import annotations

import math
from typing import Any, Optional

import pandas as pd


class MarketRegimeResearch:
    """Analyze trend, momentum and volatility from supplied candles."""

    MINIMUM_CANDLES = 210
    ATR_PERIOD = 14
    EMA_FAST = 20
    EMA_MEDIUM = 50
    EMA_SLOW = 200
    VOLATILITY_LOOKBACK = 100

    @staticmethod
    def _parse_time_series(series: pd.Series) -> pd.Series:
        """Parse ISO strings or Unix epoch timestamps (s/ms/us/ns) to UTC."""
        if pd.api.types.is_datetime64_any_dtype(series):
            return pd.to_datetime(series, errors="coerce", utc=True)

        numeric = pd.to_numeric(series, errors="coerce")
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
            return pd.to_datetime(
                numeric,
                unit=unit,
                errors="coerce",
                utc=True,
            )

        parsed = pd.to_datetime(series, errors="coerce", utc=True)
        fallback_mask = parsed.isna() & numeric.notna()
        if fallback_mask.any():
            fallback_vals = numeric.loc[fallback_mask]
            ms_mask = fallback_vals.abs() >= 1e11
            if ms_mask.any():
                parsed.loc[fallback_vals.index[ms_mask]] = pd.to_datetime(
                    fallback_vals.loc[ms_mask],
                    unit="ms",
                    errors="coerce",
                    utc=True,
                )
            if (~ms_mask).any():
                parsed.loc[fallback_vals.index[~ms_mask]] = pd.to_datetime(
                    fallback_vals.loc[~ms_mask],
                    unit="s",
                    errors="coerce",
                    utc=True,
                )
        return parsed

    @staticmethod
    def _finite(value: Any) -> Optional[float]:
        try:
            result = float(value)
            return result if math.isfinite(result) else None
        except (TypeError, ValueError, OverflowError):
            return None

    @staticmethod
    def _result(
        status: str,
        message: str,
        *,
        research_completed: bool = False,
        **extra: Any,
    ) -> dict[str, Any]:
        return {
            "module": "MARKET_REGIME",
            "status": status,
            "research_completed": research_completed,
            "message": message,
            "trading_enabled": False,
            "orders_sent": 0,
            **extra,
        }

    def analyze(
        self,
        data: pd.DataFrame,
        symbol: str = "",
        command: str = "",
    ) -> dict[str, Any]:
        """Classify the latest supplied candle data."""

        if not isinstance(data, pd.DataFrame):
            return self._result(
                "invalid_data",
                "Input must be a pandas DataFrame.",
            )

        if data.empty:
            return self._result(
                "data_unavailable",
                "No candle data was supplied.",
            )

        frame = data.copy()
        frame.columns = [
            str(column).strip().lower()
            for column in frame.columns
        ]

        # Duplicate normalized column names can make calculations
        # ambiguous, so reject them rather than guessing.
        if frame.columns.duplicated().any():
            return self._result(
                "invalid_data",
                "Duplicate column names found after normalization.",
            )

        required = {"open", "high", "low", "close"}
        missing = required - set(frame.columns)

        if missing:
            return self._result(
                "invalid_data",
                "Missing OHLC columns: " + ", ".join(sorted(missing)),
            )

        # Convert numeric values; do not silently drop bad rows because
        # doing so could make non-contiguous candles appear contiguous.
        for column in ("open", "high", "low", "close"):
            frame[column] = pd.to_numeric(
                frame[column], errors="coerce"
            )

        prices = frame[["open", "high", "low", "close"]]

        if prices.isna().any().any():
            return self._result(
                "invalid_data",
                "OHLC data contains missing or non-numeric values.",
            )

        if not all(
            math.isfinite(float(value))
            for value in prices.to_numpy().ravel()
        ):
            return self._result(
                "invalid_data",
                "OHLC data contains NaN or infinite prices.",
            )

        if (
            (frame["open"] <= 0).any()
            or (frame["high"] <= 0).any()
            or (frame["low"] <= 0).any()
            or (frame["close"] <= 0).any()
        ):
            return self._result(
                "invalid_data",
                "OHLC prices must be greater than zero.",
            )

        # A valid candle must contain its open and close within its range.
        invalid_candle = (
            (frame["high"] < frame["low"])
            | (frame["high"] < frame["open"])
            | (frame["high"] < frame["close"])
            | (frame["low"] > frame["open"])
            | (frame["low"] > frame["close"])
        )

        if invalid_candle.any():
            return self._result(
                "invalid_data",
                "One or more candles have inconsistent OHLC ranges.",
            )

        # Verify chronological order when timestamps are supplied.
        time_column = next(
            (
                column for column in ("time", "timestamp", "datetime")
                if column in frame.columns
            ),
            None,
        )

        latest_timestamp = None

        if time_column is not None:
            parsed_times = self._parse_time_series(frame[time_column])

            if parsed_times.isna().any():
                return self._result(
                    "invalid_data",
                    f"Invalid or missing timestamps in {time_column}.",
                )

            if parsed_times.duplicated().any():
                return self._result(
                    "invalid_data",
                    "Duplicate candle timestamps found.",
                )

            if not parsed_times.is_monotonic_increasing:
                return self._result(
                    "invalid_data",
                    "Candles must be supplied in chronological order.",
                )

            latest_timestamp = parsed_times.iloc[-1].isoformat()

        if len(frame) < self.MINIMUM_CANDLES:
            return self._result(
                "insufficient_data",
                "More valid candles are required for EMA200 analysis.",
                symbol=symbol,
                candles_available=len(frame),
                candles_required=self.MINIMUM_CANDLES,
            )

        # EMA indicators.
        close = frame["close"]

        frame["ema_fast"] = close.ewm(
            span=self.EMA_FAST,
            adjust=False,
        ).mean()

        frame["ema_medium"] = close.ewm(
            span=self.EMA_MEDIUM,
            adjust=False,
        ).mean()

        frame["ema_slow"] = close.ewm(
            span=self.EMA_SLOW,
            adjust=False,
        ).mean()

        # ATR uses true range and a rolling mean.
        previous_close = close.shift(1)

        true_range = pd.concat(
            [
                frame["high"] - frame["low"],
                (frame["high"] - previous_close).abs(),
                (frame["low"] - previous_close).abs(),
            ],
            axis=1,
        ).max(axis=1)

        frame["atr"] = true_range.rolling(
            self.ATR_PERIOD,
            min_periods=self.ATR_PERIOD,
        ).mean()

        frame["atr_percent"] = frame["atr"] / close * 100

        latest = frame.iloc[-1]
        previous_fast = frame["ema_fast"].iloc[-6]

        price = self._finite(latest["close"])
        ema_fast = self._finite(latest["ema_fast"])
        ema_medium = self._finite(latest["ema_medium"])
        ema_slow = self._finite(latest["ema_slow"])
        atr = self._finite(latest["atr"])
        atr_percent = self._finite(latest["atr_percent"])
        fast_previous = self._finite(previous_fast)

        values = (
            price, ema_fast, ema_medium, ema_slow,
            atr, atr_percent, fast_previous,
        )

        if any(value is None for value in values) or atr <= 0:
            return self._result(
                "insufficient_data",
                "Indicators could not be calculated reliably.",
            )

        # Explicit heuristic trend rules.
        rising_fast = ema_fast > fast_previous
        falling_fast = ema_fast < fast_previous

        if ema_fast > ema_medium > ema_slow and rising_fast:
            trend = "BULLISH"
        elif ema_fast < ema_medium < ema_slow and falling_fast:
            trend = "BEARISH"
        else:
            trend = "MIXED"

        ema_spread_atr = abs(ema_fast - ema_medium) / atr
        fast_slope_atr = abs(ema_fast - fast_previous) / atr

        if (
            trend == "MIXED"
            and ema_spread_atr < 0.5
            and fast_slope_atr < 0.15
        ):
            market_condition = "RANGING"
        elif trend in {"BULLISH", "BEARISH"}:
            market_condition = "TRENDING"
        else:
            market_condition = "TRANSITION"

        # Exclude the latest candle from its volatility reference sample.
        # This prevents the current ATR from influencing its own quartile
        # thresholds. The current ATR is compared with prior observations.
        historical_atr_percent = (
            frame["atr_percent"]
            .iloc[:-1]
            .dropna()
            .tail(self.VOLATILITY_LOOKBACK)
        )

        if len(historical_atr_percent) < 30:
            volatility = "UNKNOWN"
            low_cutoff = None
            high_cutoff = None
        else:
            low_cutoff = float(
                historical_atr_percent.quantile(0.25)
            )
            high_cutoff = float(
                historical_atr_percent.quantile(0.75)
            )

            if atr_percent <= low_cutoff:
                volatility = "LOW"
            elif atr_percent >= high_cutoff:
                volatility = "HIGH"
            else:
                volatility = "NORMAL"

        close_change = None

        if len(frame) >= 6:
            reference_close = self._finite(frame["close"].iloc[-6])

            if reference_close is not None and reference_close > 0:
                close_change = (
                    price / reference_close - 1
                ) * 100

        if close_change is None:
            momentum = "UNKNOWN"
        elif close_change > 0:
            momentum = "BULLISH"
        elif close_change < 0:
            momentum = "BEARISH"
        else:
            momentum = "FLAT"

        return {
            "module": "MARKET_REGIME",
            "status": "completed",
            "research_completed": True,
            "symbol": symbol,
            "command": command,
            "candles_analyzed": len(frame),
            "latest_candle_time": latest_timestamp,
            "latest_close": round(price, 8),
            "trend": trend,
            "market_condition": market_condition,
            "momentum_lookback_candles": 5,
            "momentum": momentum,
            "close_change_pct_5_candles": (
                round(close_change, 5)
                if close_change is not None else None
            ),
            "volatility": volatility,
            "atr": round(atr, 8),
            "atr_percent": round(atr_percent, 6),
            "volatility_reference": {
                "lookback_candles": len(historical_atr_percent),
                "lower_quartile_atr_percent": (
                    round(low_cutoff, 6)
                    if low_cutoff is not None else None
                ),
                "upper_quartile_atr_percent": (
                    round(high_cutoff, 6)
                    if high_cutoff is not None else None
                ),
                "excludes_latest_candle": True,
            },
            "ema": {
                "fast": round(ema_fast, 8),
                "medium": round(ema_medium, 8),
                "slow": round(ema_slow, 8),
            },
            "rules": {
                "ema_fast_period": self.EMA_FAST,
                "ema_medium_period": self.EMA_MEDIUM,
                "ema_slow_period": self.EMA_SLOW,
                "atr_period": self.ATR_PERIOD,
                "trend_method": "EMA alignment and fast EMA slope",
                "range_method": (
                    "Mixed EMA alignment, spread below 0.5 ATR, "
                    "and fast EMA slope below 0.15 ATR"
                ),
                "volatility_method": (
                    "Current ATR percentage compared with historical "
                    "25th and 75th percentiles"
                ),
            },
            "limitations": [
                "Classification is heuristic, not a price prediction.",
                "The caller must supply completed candles only.",
                "Timestamp ordering is checked only when a time column exists.",
                "This module cannot independently verify candle closure.",
                "No MT5 connection, order execution or strategy change occurs.",
            ],
            "trading_enabled": False,
            "orders_sent": 0,
        }

    def run(
        self,
        command: str = "",
        data: Optional[pd.DataFrame] = None,
        symbol: str = "",
    ) -> dict[str, Any]:
        """Integration entry point; candle data must be supplied by caller."""

        if data is None:
            return self._result(
                "data_unavailable",
                "Market candles must be supplied by the existing "
                "data service or Research Coordinator.",
                command=command,
            )

        return self.analyze(
            data=data,
            symbol=symbol,
            command=command,
        )
