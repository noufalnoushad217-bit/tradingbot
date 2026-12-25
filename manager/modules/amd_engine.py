"""
NOUFAL TRADING SYSTEM
AMD / PO3 ANALYSIS ENGINE
PHASE 2 - MODULE

Role:
    CEO Manager-ന് AMD / PO3 market analysis report നൽകുക.

Concept:
    Accumulation -> Manipulation -> Distribution

BUY:
    Price sweeps below the accumulation low
    and closes back inside / above the range.

SELL:
    Price sweeps above the accumulation high
    and closes back inside / below the range.

IMPORTANT:
    This module does NOT place MT5 orders.
    It only analyzes and reports.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any, List
from enum import Enum

import math
import threading
import pandas as pd
import numpy as np


# ============================================================
# ENUMS
# ============================================================

class AMDState(str, Enum):
    NO_SETUP = "NO_SETUP"
    ACCUMULATION = "ACCUMULATION"
    MANIPULATION = "MANIPULATION"
    BUY_CONFIRMATION = "BUY_CONFIRMATION"
    SELL_CONFIRMATION = "SELL_CONFIRMATION"


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass
class AMDConfig:

    # Accumulation range
    range_bars: int = 20

    # ATR
    atr_period: int = 14

    # Stop calculation
    stop_atr_buffer: float = 0.4

    # Reference target
    target_multiple: float = 1.5

    # Minimum confirmation requirements
    require_close_return: bool = True

    # Optional filters
    use_ema_filter: bool = False
    ema_period: int = 50

    # Minimum candle body percentage
    min_body_percent: float = 0.0

    # Signal cooldown
    cooldown_bars: int = 5


# ============================================================
# RESULT OBJECT
# ============================================================

@dataclass
class AMDReport:

    symbol: str = ""
    timestamp: Any = None

    state: str = AMDState.NO_SETUP.value

    direction: Optional[str] = None

    confidence: int = 0

    range_high: Optional[float] = None
    range_low: Optional[float] = None
    range_width: Optional[float] = None

    sweep_extreme: Optional[float] = None
    sweep_side: Optional[str] = None

    entry: Optional[float] = None
    stop_loss: Optional[float] = None
    target: Optional[float] = None

    risk: Optional[float] = None
    reward: Optional[float] = None
    rr: Optional[float] = None

    ema_value: Optional[float] = None
    ema_bias: Optional[str] = None

    reasons: Optional[List[str]] = None

    valid: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ============================================================
# AMD ENGINE
# ============================================================

class AMDEngine:
    """
    AMD / PO3 analysis engine.

    CEO Manager sends OHLC data here.

    AMDEngine returns:
        AMDReport
    """

    def __init__(
        self,
        config: Optional[AMDConfig] = None
    ):
        self.cfg = config or AMDConfig()

        self.last_signal_index_by_symbol: Dict[str, int] = {}
        self.last_signal_time_by_symbol: Dict[str, pd.Timestamp] = {}
        self._cooldown_lock = threading.RLock()

    # ========================================================
    # DATA VALIDATION
    # ========================================================

    @staticmethod
    def validate_data(df: pd.DataFrame) -> None:

        required = {
            "open",
            "high",
            "low",
            "close"
        }

        missing = required - set(df.columns)

        if missing:
            raise ValueError(
                f"AMD Engine missing columns: {sorted(missing)}"
            )

        if len(df) < 30:
            raise ValueError(
                "AMD Engine requires at least 30 OHLC candles."
            )

    # ========================================================
    # ATR
    # ========================================================

    @staticmethod
    def calculate_atr(
        df: pd.DataFrame,
        period: int = 14
    ) -> pd.Series:

        previous_close = df["close"].shift(1)

        tr1 = df["high"] - df["low"]

        tr2 = (
            df["high"] - previous_close
        ).abs()

        tr3 = (
            df["low"] - previous_close
        ).abs()

        true_range = pd.concat(
            [tr1, tr2, tr3],
            axis=1
        ).max(axis=1)

        return true_range.ewm(
            alpha=1 / period,
            adjust=False
        ).mean()

    # ========================================================
    # EMA
    # ========================================================

    @staticmethod
    def calculate_ema(
        df: pd.DataFrame,
        period: int
    ) -> pd.Series:

        return df["close"].ewm(
            span=period,
            adjust=False
        ).mean()

    # ========================================================
    # PREPARE DATA
    # ========================================================

    def prepare_data(
        self,
        df: pd.DataFrame
    ) -> pd.DataFrame:

        self.validate_data(df)

        x = df.copy()

        for column in [
            "open",
            "high",
            "low",
            "close"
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
                "close"
            ]
        )
        source_index = x.index
        x = x.reset_index(drop=True)

        x["atr"] = self.calculate_atr(
            x,
            self.cfg.atr_period
        )

        x["ema"] = self.calculate_ema(
            x,
            self.cfg.ema_period
        )

        if len(source_index) > 0 and pd.api.types.is_integer_dtype(source_index):
            x.attrs["_source_last_index"] = int(source_index[-1])
        else:
            x.attrs.pop("_source_last_index", None)

        if isinstance(source_index, pd.DatetimeIndex):
            x.attrs["_source_timestamps"] = tuple(source_index)
        else:
            x.attrs.pop("_source_timestamps", None)

        return x

    # ========================================================
    # BODY FILTER
    # ========================================================

    def body_is_valid(
        self,
        row: pd.Series
    ) -> bool:

        candle_range = float(
            row["high"] - row["low"]
        )

        if candle_range <= 0:
            return False

        body = abs(
            float(row["close"] - row["open"])
        )

        body_percent = (
            body / candle_range
        ) * 100

        return (
            body_percent
            >= self.cfg.min_body_percent
        )

    # ========================================================
    # EMA BIAS
    # ========================================================

    def get_ema_bias(
        self,
        row: pd.Series
    ) -> str:

        close = float(row["close"])
        ema = float(row["ema"])

        if close > ema:
            return "BULLISH"

        if close < ema:
            return "BEARISH"

        return "NEUTRAL"

    # ========================================================
    # RANGE
    # ========================================================

    def get_range(
        self,
        df: pd.DataFrame
    ) -> Dict[str, float]:

        """
        Previous completed candles only.

        The current signal candle is NOT included
        in the accumulation range.
        """

        n = self.cfg.range_bars

        if len(df) < n + 2:
            raise ValueError(
                "Not enough candles for AMD range."
            )

        # Last row = signal candle.
        # Previous n candles = accumulation.
        range_df = df.iloc[-(n + 1):-1]

        range_high = float(
            range_df["high"].max()
        )

        range_low = float(
            range_df["low"].min()
        )

        return {
            "high": range_high,
            "low": range_low,
            "width": range_high - range_low
        }

    # ========================================================
    # COOLDOWN HELPERS
    # ========================================================

    @staticmethod
    def _extract_timestamps(df: pd.DataFrame) -> Optional[pd.Series]:
        raw = None
        if "time" in df.columns:
            raw = df["time"]
        elif "datetime" in df.columns:
            raw = df["datetime"]
        else:
            source_timestamps = df.attrs.get("_source_timestamps")
            if source_timestamps:
                raw = pd.Series(list(source_timestamps), index=df.index)
            elif isinstance(df.index, pd.DatetimeIndex):
                raw = pd.Series(df.index, index=df.index)

        if raw is None or len(raw) == 0:
            return None

        if pd.api.types.is_numeric_dtype(raw):
            numeric = pd.to_numeric(raw, errors="coerce")
            if numeric.isna().any():
                return None
            max_abs = float(numeric.abs().max())
            unit = "ms" if max_abs >= 1e11 else "s"
            parsed = pd.to_datetime(
                numeric,
                unit=unit,
                utc=True,
                errors="coerce"
            )
        else:
            parsed = pd.to_datetime(
                raw,
                utc=True,
                errors="coerce"
            )

        if parsed.isna().any():
            return None

        return parsed

    @staticmethod
    def _resolve_signal_index(df: pd.DataFrame) -> int:
        source_last_index = df.attrs.get("_source_last_index")
        if isinstance(source_last_index, int) and not isinstance(source_last_index, bool):
            return source_last_index
        if len(df.index) > 0 and pd.api.types.is_integer_dtype(df.index):
            return int(df.index[-1])
        return len(df) - 1

    def _is_cooldown_active(
        self,
        symbol: str,
        timestamps: Optional[pd.Series],
        signal_index: int
    ) -> bool:
        if self.cfg.cooldown_bars <= 0:
            return False

        with self._cooldown_lock:
            if timestamps is not None:
                last_time = self.last_signal_time_by_symbol.get(symbol)
                if last_time is None:
                    return False
                current_time = timestamps.iloc[-1]
                if current_time < last_time:
                    return False
                bars_since_last = int((timestamps > last_time).sum())
                return bars_since_last < self.cfg.cooldown_bars

            last_signal_index = self.last_signal_index_by_symbol.get(symbol)
            if last_signal_index is None:
                return False
            if signal_index < last_signal_index:
                return False
            return (signal_index - last_signal_index) < self.cfg.cooldown_bars

    def _record_signal_cooldown(
        self,
        symbol: str,
        timestamps: Optional[pd.Series],
        signal_index: int
    ) -> None:
        with self._cooldown_lock:
            self.last_signal_index_by_symbol[symbol] = signal_index
            if timestamps is not None:
                self.last_signal_time_by_symbol[symbol] = timestamps.iloc[-1]

    # ========================================================
    # MAIN ANALYSIS
    # ========================================================

    def analyze(
        self,
        df: pd.DataFrame,
        symbol: str = "",
        update_cooldown: bool = True
    ) -> AMDReport:

        x = self.prepare_data(df)

        signal = x.iloc[-1]
        timestamps = self._extract_timestamps(x)
        signal_index = self._resolve_signal_index(x)

        if self._is_cooldown_active(symbol, timestamps, signal_index):
            return AMDReport(
                symbol=symbol,
                timestamp=signal.get("time", None),
                state=AMDState.NO_SETUP.value,
                reasons=["Cooldown active after previous AMD signal."],
            )

        range_data = self.get_range(x)

        range_high = range_data["high"]
        range_low = range_data["low"]
        range_width = range_data["width"]

        close = float(signal["close"])
        high = float(signal["high"])
        low = float(signal["low"])

        atr = float(signal["atr"])

        ema = float(signal["ema"])

        report = AMDReport(
            symbol=symbol,
            timestamp=signal.get(
                "time",
                None
            ),
            range_high=range_high,
            range_low=range_low,
            range_width=range_width,
            ema_value=ema,
            reasons=[]
        )

        # ====================================================
        # BASIC VALIDATION
        # ====================================================

        if range_width <= 0:
            report.state = AMDState.NO_SETUP.value
            report.reasons.append(
                "Invalid accumulation range."
            )
            return report

        if not self.body_is_valid(signal):
            report.state = AMDState.NO_SETUP.value
            report.reasons.append(
                "Signal candle body is too weak."
            )
            return report

        # ====================================================
        # DETECT MANIPULATION
        # ====================================================

        swept_low = (
            low < range_low
        )

        swept_high = (
            high > range_high
        )

        # ====================================================
        # TWO-SIDED SWEEP
        # ====================================================

        if swept_low and swept_high:

            report.state = AMDState.NO_SETUP.value

            report.reasons.append(
                "Both sides of range were swept."
            )

            return report

        # ====================================================
        # BUY AMD
        # ====================================================

        if swept_low:

            report.sweep_side = "LOW"
            report.sweep_extreme = low

            # Return confirmation
            returned_inside = (
                close >= range_low
            )

            if self.cfg.require_close_return and not returned_inside:

                report.state = (
                    AMDState.MANIPULATION.value
                )

                report.reasons.append(
                    "Low liquidity sweep detected."
                )

                report.reasons.append(
                    "Price has not returned inside range."
                )

                return report

            # EMA information
            ema_bias = self.get_ema_bias(
                signal
            )

            report.ema_bias = ema_bias

            # Optional EMA filter
            if (
                self.cfg.use_ema_filter
                and ema_bias != "BULLISH"
            ):

                report.state = (
                    AMDState.MANIPULATION.value
                )

                report.reasons.append(
                    "BUY rejected by EMA bias."
                )

                return report

            # --------------------------------------------
            # BUY CONFIRMED
            # --------------------------------------------

            entry = close

            stop = (
                low
                - self.cfg.stop_atr_buffer * atr
            )

            risk = abs(
                entry - stop
            )

            target = (
                entry
                + risk * self.cfg.target_multiple
            )

            reward = abs(
                target - entry
            )

            rr = (
                reward / risk
                if risk > 0
                else 0
            )

            confidence = 70

            if close >= range_high:
                confidence += 10

            if ema_bias == "BULLISH":
                confidence += 10

            confidence = min(
                confidence,
                95
            )

            report.state = (
                AMDState.BUY_CONFIRMATION.value
            )

            report.direction = "BUY"

            report.entry = entry
            report.stop_loss = stop
            report.target = target

            report.risk = risk
            report.reward = reward
            report.rr = rr

            report.confidence = confidence

            report.valid = True
            if update_cooldown:
                self._record_signal_cooldown(symbol, timestamps, signal_index)

            report.reasons.extend([
                "Accumulation range detected.",
                "Sell-side liquidity swept.",
                "Price returned inside range.",
                "AMD BUY manipulation confirmed."
            ])

            if close >= range_high:

                report.reasons.append(
                    "Strong close above accumulation high."
                )

            return report

        # ====================================================
        # SELL AMD
        # ====================================================

        if swept_high:

            report.sweep_side = "HIGH"
            report.sweep_extreme = high

            returned_inside = (
                close <= range_high
            )

            if self.cfg.require_close_return and not returned_inside:

                report.state = (
                    AMDState.MANIPULATION.value
                )

                report.reasons.append(
                    "High liquidity sweep detected."
                )

                report.reasons.append(
                    "Price has not returned inside range."
                )

                return report

            # EMA information
            ema_bias = self.get_ema_bias(
                signal
            )

            report.ema_bias = ema_bias

            # Optional EMA filter
            if (
                self.cfg.use_ema_filter
                and ema_bias != "BEARISH"
            ):

                report.state = (
                    AMDState.MANIPULATION.value
                )

                report.reasons.append(
                    "SELL rejected by EMA bias."
                )

                return report

            # --------------------------------------------
            # SELL CONFIRMED
            # --------------------------------------------

            entry = close

            stop = (
                high
                + self.cfg.stop_atr_buffer * atr
            )

            risk = abs(
                stop - entry
            )

            target = (
                entry
                - risk * self.cfg.target_multiple
            )

            reward = abs(
                entry - target
            )

            rr = (
                reward / risk
                if risk > 0
                else 0
            )

            confidence = 70

            if close <= range_low:
                confidence += 10

            if ema_bias == "BEARISH":
                confidence += 10

            confidence = min(
                confidence,
                95
            )

            report.state = (
                AMDState.SELL_CONFIRMATION.value
            )

            report.direction = "SELL"

            report.entry = entry
            report.stop_loss = stop
            report.target = target

            report.risk = risk
            report.reward = reward
            report.rr = rr

            report.confidence = confidence

            report.valid = True
            if update_cooldown:
                self._record_signal_cooldown(symbol, timestamps, signal_index)

            report.reasons.extend([
                "Accumulation range detected.",
                "Buy-side liquidity swept.",
                "Price returned inside range.",
                "AMD SELL manipulation confirmed."
            ])

            if close <= range_low:

                report.reasons.append(
                    "Strong close below accumulation low."
                )

            return report

        # ====================================================
        # NO MANIPULATION
        # ====================================================

        report.state = AMDState.ACCUMULATION.value

        report.reasons.append(
            "Accumulation range exists."
        )

        report.reasons.append(
            "No valid liquidity sweep detected."
        )

        report.valid = False

        return report

    # ========================================================
    # CEO MANAGER INTERFACE
    # ========================================================

    def get_manager_report(
        self,
        df: pd.DataFrame,
        symbol: str = ""
    ) -> Dict[str, Any]:

        report = self.analyze(
            df=df,
            symbol=symbol
        )

        return {
            "department": "AMD_ENGINE",
            "status": (
                "SIGNAL"
                if report.valid
                else "ANALYSIS"
            ),
            "report": report.to_dict()
        }

    # ========================================================
    # SIMPLE SIGNAL CHECK
    # ========================================================

    def has_signal(
        self,
        df: pd.DataFrame,
        symbol: str = ""
    ) -> bool:

        report = self.analyze(
            df,
            symbol=symbol,
            update_cooldown=False
        )

        return report.valid


# ============================================================
# STANDALONE TEST
# ============================================================

def test_amd_engine():

    print()
    print("=" * 60)
    print("AMD ENGINE TEST")
    print("=" * 60)

    engine = AMDEngine()

    print("AMD Engine loaded successfully.")
    print(
        f"Range candles : {engine.cfg.range_bars}"
    )
    print(
        f"ATR period    : {engine.cfg.atr_period}"
    )
    print(
        f"Target R      : {engine.cfg.target_multiple}"
    )

    print("=" * 60)


# ============================================================
# DIRECT RUN
# ============================================================



if __name__ == "__main__":
    print("AMD Engine module loaded successfully.")