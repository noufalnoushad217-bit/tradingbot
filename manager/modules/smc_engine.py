"""
NOUFAL TRADING SYSTEM
SMC ANALYSIS ENGINE
PHASE 2 - MODULE

Role:
    CEO Manager-ന് Smart Money Concepts (SMC)
    market-structure analysis report നൽകുക.

Included:
    - Swing High / Swing Low
    - BOS (Break of Structure)
    - CHoCH (Change of Character)
    - Liquidity sweep
    - Premium / Discount
    - Order Block reference
    - FVG reference
    - Trend / market structure bias
    - Entry / SL / TP reference
    - Confidence report

IMPORTANT:
    This module does NOT place MT5 orders.
    It only analyzes and reports.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any, List

import pandas as pd
import numpy as np


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass
class SMCConfig:

    swing_left: int = 3
    swing_right: int = 3

    structure_lookback: int = 100

    liquidity_lookback: int = 30

    atr_period: int = 14

    stop_atr_buffer: float = 0.4

    target_multiple: float = 2.0

    min_confidence: int = 60

    use_fvg: bool = True
    use_order_block: bool = True
    use_premium_discount: bool = True


# ============================================================
# RESULT
# ============================================================

@dataclass
class SMCReport:

    symbol: str = ""
    timestamp: Any = None

    valid: bool = False

    direction: Optional[str] = None

    confidence: int = 0

    market_structure: str = "UNKNOWN"

    bos: Optional[str] = None
    choch: Optional[str] = None

    liquidity_sweep: Optional[str] = None

    swing_high: Optional[float] = None
    swing_low: Optional[float] = None

    dealing_range_high: Optional[float] = None
    dealing_range_low: Optional[float] = None

    zone: Optional[str] = None

    order_block: Optional[str] = None

    fvg: Optional[str] = None

    entry: Optional[float] = None
    stop_loss: Optional[float] = None
    target: Optional[float] = None

    risk: Optional[float] = None
    reward: Optional[float] = None
    rr: Optional[float] = None

    reasons: Optional[List[str]] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ============================================================
# SMC ENGINE
# ============================================================

class SMCEngine:

    def __init__(
        self,
        config: Optional[SMCConfig] = None
    ):
        self.cfg = config or SMCConfig()

    # ========================================================
    # VALIDATION
    # ========================================================

    @staticmethod
    def validate_data(
        df: pd.DataFrame
    ) -> None:

        required = {
            "open",
            "high",
            "low",
            "close"
        }

        missing = required - set(df.columns)

        if missing:
            raise ValueError(
                f"SMC Engine missing columns: {sorted(missing)}"
            )

        if len(df) < 20:
            raise ValueError(
                "SMC Engine requires at least 20 candles."
            )

    # ========================================================
    # ATR
    # ========================================================

    @staticmethod
    def calculate_atr(
        df: pd.DataFrame,
        period: int
    ) -> pd.Series:

        previous_close = df["close"].shift(1)

        tr1 = df["high"] - df["low"]

        tr2 = (
            df["high"] - previous_close
        ).abs()

        tr3 = (
            df["low"] - previous_close
        ).abs()

        tr = pd.concat(
            [tr1, tr2, tr3],
            axis=1
        ).max(axis=1)

        return tr.ewm(
            alpha=1 / period,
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
        ).reset_index(drop=True)

        x["atr"] = self.calculate_atr(
            x,
            self.cfg.atr_period
        )

        return x

    # ========================================================
    # SWING HIGH
    # ========================================================

    def find_swing_highs(
        self,
        df: pd.DataFrame
    ) -> List[Dict[str, Any]]:

        left = self.cfg.swing_left
        right = self.cfg.swing_right

        start = max(
            0,
            len(df) - self.cfg.structure_lookback
        )

        highs = df["high"].to_numpy()
        swings = []

        if len(highs) - start < left + right + 1:
            return swings

        for i in range(
            start + left,
            len(highs) - right
        ):
            value = float(highs[i])

            left_max = float(
                highs[i - left:i].max()
            )

            right_max = float(
                highs[i + 1:i + right + 1].max()
            )

            if value > left_max and value > right_max:
                swings.append({
                    "index": i,
                    "price": value
                })

        return swings

    # ========================================================
    # SWING LOW
    # ========================================================

    def find_swing_lows(
        self,
        df: pd.DataFrame
    ) -> List[Dict[str, Any]]:

        left = self.cfg.swing_left
        right = self.cfg.swing_right

        start = max(
            0,
            len(df) - self.cfg.structure_lookback
        )

        lows = df["low"].to_numpy()
        swings = []

        if len(lows) - start < left + right + 1:
            return swings

        for i in range(
            start + left,
            len(lows) - right
        ):
            value = float(lows[i])

            left_min = float(
                lows[i - left:i].min()
            )

            right_min = float(
                lows[i + 1:i + right + 1].min()
            )

            if value < left_min and value < right_min:
                swings.append({
                    "index": i,
                    "price": value
                })

        return swings

    # ========================================================
    # MARKET STRUCTURE
    # ========================================================

    def detect_structure(
        self,
        swing_highs: List[Dict[str, Any]],
        swing_lows: List[Dict[str, Any]]
    ) -> Dict[str, Any]:

        result = {
            "structure": "RANGING",
            "bos": None,
            "choch": None
        }

        if len(swing_highs) < 2 or len(swing_lows) < 2:
            return result

        previous_high = swing_highs[-2]["price"]
        latest_high = swing_highs[-1]["price"]

        previous_low = swing_lows[-2]["price"]
        latest_low = swing_lows[-1]["price"]

        higher_high = latest_high > previous_high
        higher_low = latest_low > previous_low

        lower_high = latest_high < previous_high
        lower_low = latest_low < previous_low

        if higher_high and higher_low:

            result["structure"] = "BULLISH"

        elif lower_high and lower_low:

            result["structure"] = "BEARISH"

        else:

            result["structure"] = "RANGING"

        return result

    # ========================================================
    # BOS / CHOCH
    # ========================================================

    def detect_breaks(
        self,
        df: pd.DataFrame,
        swing_highs: List[Dict[str, Any]],
        swing_lows: List[Dict[str, Any]],
        structure: str = "RANGING",
    ) -> Dict[str, Optional[str]]:

        result = {
            "bos": None,
            "choch": None
        }

        if len(df) < 2:
            return result

        close = float(
            df.iloc[-1]["close"]
        )

        previous_close = float(
            df.iloc[-2]["close"]
        )

        if swing_highs:

            last_high = swing_highs[-1]["price"]

            if (
                previous_close <= last_high
                and close > last_high
            ):
                if structure == "BEARISH":
                    result["choch"] = "BULLISH_CHOCH"
                else:
                    result["bos"] = "BULLISH_BOS"

        if swing_lows:

            last_low = swing_lows[-1]["price"]

            if (
                previous_close >= last_low
                and close < last_low
            ):
                if structure == "BULLISH":
                    result["choch"] = "BEARISH_CHOCH"
                else:
                    result["bos"] = "BEARISH_BOS"

        return result

    # ========================================================
    # LIQUIDITY SWEEP
    # ========================================================

    def detect_liquidity_sweep(
        self,
        df: pd.DataFrame,
        swing_highs: List[Dict[str, Any]],
        swing_lows: List[Dict[str, Any]]
    ) -> Optional[str]:

        if len(df) < 2:
            return None

        candle = df.iloc[-1]

        high = float(candle["high"])
        low = float(candle["low"])
        close = float(candle["close"])

        if swing_highs:

            liquidity_high = swing_highs[-1]["price"]

            if (
                high > liquidity_high
                and close < liquidity_high
            ):
                return "BUY_SIDE_LIQUIDITY_SWEPT"

        if swing_lows:

            liquidity_low = swing_lows[-1]["price"]

            if (
                low < liquidity_low
                and close > liquidity_low
            ):
                return "SELL_SIDE_LIQUIDITY_SWEPT"

        return None

    # ========================================================
    # PREMIUM / DISCOUNT
    # ========================================================

    def premium_discount(
        self,
        high: float,
        low: float,
        price: float
    ) -> str:

        if high <= low:
            return "EQUILIBRIUM"

        midpoint = (
            high + low
        ) / 2.0

        if price > midpoint:
            return "PREMIUM"

        if price < midpoint:
            return "DISCOUNT"

        return "EQUILIBRIUM"

    # ========================================================
    # FVG
    # ========================================================

    def detect_fvg(
        self,
        df: pd.DataFrame
    ) -> Optional[str]:

        if not self.cfg.use_fvg:
            return None

        if len(df) < 3:
            return None

        c1 = df.iloc[-3]
        c3 = df.iloc[-1]

        # Bullish FVG
        if float(c3["low"]) > float(c1["high"]):

            return "BULLISH_FVG"

        # Bearish FVG
        if float(c3["high"]) < float(c1["low"]):

            return "BEARISH_FVG"

        return None

    # ========================================================
    # ORDER BLOCK
    # ========================================================

    def detect_order_block(
        self,
        df: pd.DataFrame
    ) -> Optional[str]:

        if not self.cfg.use_order_block:
            return None

        if len(df) < 4:
            return None

        previous = df.iloc[-2]
        current = df.iloc[-1]

        previous_open = float(
            previous["open"]
        )

        previous_close = float(
            previous["close"]
        )

        current_close = float(
            current["close"]
        )

        # Last bearish candle before bullish displacement
        if (
            previous_close < previous_open
            and current_close > float(previous["high"])
        ):

            return "BULLISH_ORDER_BLOCK"

        # Last bullish candle before bearish displacement
        if (
            previous_close > previous_open
            and current_close < float(previous["low"])
        ):

            return "BEARISH_ORDER_BLOCK"

        return None

    # ========================================================
    # CONFIDENCE
    # ========================================================

    def calculate_confidence(
        self,
        direction: str,
        structure: str,
        bos: Optional[str],
        choch: Optional[str],
        liquidity: Optional[str],
        zone: str,
        fvg: Optional[str],
        order_block: Optional[str]
    ) -> int:

        score = 0

        # Market structure
        if direction == "BUY" and structure == "BULLISH":
            score += 20

        if direction == "SELL" and structure == "BEARISH":
            score += 20

        # BOS
        if direction == "BUY" and bos == "BULLISH_BOS":
            score += 20

        if direction == "SELL" and bos == "BEARISH_BOS":
            score += 20

        # CHOCH (reversal structure shift)
        if direction == "BUY" and choch == "BULLISH_CHOCH":
            score += 25

        if direction == "SELL" and choch == "BEARISH_CHOCH":
            score += 25

        # Liquidity
        if direction == "BUY" and liquidity == "SELL_SIDE_LIQUIDITY_SWEPT":
            score += 25

        if direction == "SELL" and liquidity == "BUY_SIDE_LIQUIDITY_SWEPT":
            score += 25

        # Premium / discount
        if self.cfg.use_premium_discount:
            if direction == "BUY" and zone == "DISCOUNT":
                score += 15

            if direction == "SELL" and zone == "PREMIUM":
                score += 15

        # FVG
        if direction == "BUY" and fvg == "BULLISH_FVG":
            score += 10

        if direction == "SELL" and fvg == "BEARISH_FVG":
            score += 10

        # Order block
        if direction == "BUY" and order_block == "BULLISH_ORDER_BLOCK":
            score += 10

        if direction == "SELL" and order_block == "BEARISH_ORDER_BLOCK":
            score += 10

        return min(score, 100)

    # ========================================================
    # MAIN ANALYSIS
    # ========================================================

    def analyze(
        self,
        df: pd.DataFrame,
        symbol: str = ""
    ) -> SMCReport:

        x = self.prepare_data(df)

        candle = x.iloc[-1]

        close = float(candle["close"])

        atr = max(
            float(candle["atr"]),
            1e-12
        )

        swing_highs = self.find_swing_highs(x)

        swing_lows = self.find_swing_lows(x)

        structure_data = self.detect_structure(
            swing_highs,
            swing_lows
        )

        structure = structure_data["structure"]

        break_data = self.detect_breaks(
            x,
            swing_highs,
            swing_lows,
            structure,
        )

        bos = break_data["bos"]
        choch = break_data["choch"]

        liquidity = self.detect_liquidity_sweep(
            x,
            swing_highs,
            swing_lows
        )

        fvg = self.detect_fvg(x)

        order_block = self.detect_order_block(x)

        # ----------------------------------------------------
        # DEALING RANGE
        # ----------------------------------------------------

        if swing_highs:
            dealing_high = swing_highs[-1]["price"]
        else:
            dealing_high = float(
                x["high"].tail(
                    self.cfg.structure_lookback
                ).max()
            )

        if swing_lows:
            dealing_low = swing_lows[-1]["price"]
        else:
            dealing_low = float(
                x["low"].tail(
                    self.cfg.structure_lookback
                ).min()
            )

        zone = self.premium_discount(
            dealing_high,
            dealing_low,
            close
        )

        report = SMCReport(
            symbol=symbol,
            timestamp=candle.get(
                "time",
                None
            ),
            market_structure=structure,
            bos=bos,
            choch=choch,
            liquidity_sweep=liquidity,
            swing_high=(
                swing_highs[-1]["price"]
                if swing_highs
                else None
            ),
            swing_low=(
                swing_lows[-1]["price"]
                if swing_lows
                else None
            ),
            dealing_range_high=dealing_high,
            dealing_range_low=dealing_low,
            zone=zone,
            order_block=order_block,
            fvg=fvg,
            reasons=[]
        )

        # ====================================================
        # DETERMINE DIRECTION
        # ====================================================

        direction = None

        # BUY setup
        if liquidity == "SELL_SIDE_LIQUIDITY_SWEPT":

            if (
                structure == "BULLISH"
                or bos == "BULLISH_BOS"
                or choch == "BULLISH_CHOCH"
                or (self.cfg.use_premium_discount and zone == "DISCOUNT")
                or fvg == "BULLISH_FVG"
                or order_block == "BULLISH_ORDER_BLOCK"
            ):
                direction = "BUY"

        # SELL setup
        elif liquidity == "BUY_SIDE_LIQUIDITY_SWEPT":

            if (
                structure == "BEARISH"
                or bos == "BEARISH_BOS"
                or choch == "BEARISH_CHOCH"
                or (self.cfg.use_premium_discount and zone == "PREMIUM")
                or fvg == "BEARISH_FVG"
                or order_block == "BEARISH_ORDER_BLOCK"
            ):
                direction = "SELL"

        # ====================================================
        # NO VALID SETUP
        # ====================================================

        if direction is None:

            report.valid = False
            report.confidence = 0

            report.reasons.append(
                "No complete SMC setup confirmed."
            )

            if liquidity is None:
                report.reasons.append(
                    "No confirmed liquidity sweep."
                )

            return report

        # ====================================================
        # CONFIDENCE
        # ====================================================

        confidence = self.calculate_confidence(
            direction=direction,
            structure=structure,
            bos=bos,
            choch=choch,
            liquidity=liquidity,
            zone=zone,
            fvg=fvg,
            order_block=order_block
        )

        report.direction = direction
        report.confidence = confidence

        # ====================================================
        # ENTRY / STOP / TARGET
        # ====================================================

        entry = close

        if direction == "BUY":

            sweep_low = (
                float(candle["low"])
                if liquidity == "SELL_SIDE_LIQUIDITY_SWEPT"
                else (
                    report.swing_low
                    if report.swing_low is not None
                    else close - atr
                )
            )

            stop = (
                sweep_low
                - self.cfg.stop_atr_buffer * atr
            )

            risk = abs(
                entry - stop
            )

            target = (
                entry
                + risk * self.cfg.target_multiple
            )

        else:

            sweep_high = (
                float(candle["high"])
                if liquidity == "BUY_SIDE_LIQUIDITY_SWEPT"
                else (
                    report.swing_high
                    if report.swing_high is not None
                    else close + atr
                )
            )

            stop = (
                sweep_high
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
            target - entry
        )

        rr = (
            reward / risk
            if risk > 0
            else 0
        )

        report.entry = entry
        report.stop_loss = stop
        report.target = target

        report.risk = risk
        report.reward = reward
        report.rr = rr

        # ====================================================
        # REPORT REASONS
        # ====================================================

        report.reasons.append(
            f"SMC direction: {direction}"
        )

        report.reasons.append(
            f"Market structure: {structure}"
        )

        if bos:
            report.reasons.append(
                f"Structure break: {bos}"
            )

        if choch:
            report.reasons.append(
                f"Change of character: {choch}"
            )

        if liquidity:
            report.reasons.append(
                f"Liquidity event: {liquidity}"
            )

        report.reasons.append(
            f"Price zone: {zone}"
        )

        if fvg:
            report.reasons.append(
                f"FVG: {fvg}"
            )

        if order_block:
            report.reasons.append(
                f"Order Block: {order_block}"
            )

        report.reasons.append(
            f"Risk/Reward: 1:{rr:.2f}"
        )

        # ====================================================
        # FINAL VALIDATION
        # ====================================================

        confidence_ok = (
            confidence >= self.cfg.min_confidence
        )

        risk_ok = risk > 0
        reward_ok = reward > 0

        report.valid = (
            confidence_ok
            and risk_ok
            and reward_ok
        )

        # Keep sub-threshold / non-qualifying setups as WAIT (no actionable direction)
        # so CEO Manager does not treat ordinary analysis output as a blocked trade error.
        if not report.valid:
            report.direction = None

        # Record each validation failure accurately.
        if not confidence_ok:
            report.reasons.append(
                f"SMC confidence below minimum threshold: "
                f"{confidence} < {self.cfg.min_confidence}."
            )

        if not risk_ok:
            report.reasons.append(
                f"SMC risk must be greater than zero; "
                f"received {risk}."
            )

        if not reward_ok:
            report.reasons.append(
                f"SMC reward must be greater than zero; "
                f"received {reward}."
            )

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
            "department": "SMC_ENGINE",
            "status": (
                "SIGNAL"
                if report.valid
                else "ANALYSIS"
            ),
            "report": report.to_dict()
        }

    # ========================================================
    # SIGNAL CHECK
    # ========================================================

    def has_signal(
        self,
        df: pd.DataFrame
    ) -> bool:

        return self.analyze(df).valid


# ============================================================
# TEST
# ============================================================

def test_smc_engine():

    print()
    print("=" * 60)
    print("SMC ENGINE TEST")
    print("=" * 60)

    engine = SMCEngine()

    print(
        "SMC Engine loaded successfully."
    )

    print(
        f"Swing left       : "
        f"{engine.cfg.swing_left}"
    )

    print(
        f"Swing right      : "
        f"{engine.cfg.swing_right}"
    )

    print(
        f"ATR period       : "
        f"{engine.cfg.atr_period}"
    )

    print(
        f"Target multiple  : "
        f"{engine.cfg.target_multiple}"
    )

    print(
        f"Min confidence   : "
        f"{engine.cfg.min_confidence}"
    )

    print("=" * 60)


# ============================================================
# DIRECT RUN
# ============================================================

if __name__ == "__main__":
    test_smc_engine()