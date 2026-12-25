"""
NOUFAL TRADING SYSTEM
PURE-RULE SUPPORT/RESISTANCE + STRUCTURE SHIFT ENGINE
OPTION A: R19B (XAUUSDm) + R02 (BTCUSDm)

Role:
    Provide a deterministic, pure-rule multi-timeframe Support/Resistance
    + M5 Structure Shift analysis module alongside the existing AMD and SMC
    engines, with NO scoring system.

Core Rules (Option A):
    - Strictly causal multi-timeframe S/R zones:
        * Latest 12 confirmed H1 swing highs/lows (L=2, R=2; confirmed only
          after bar p+2 closes).
        * Latest 12 confirmed M15 swing highs/lows (L=2, R=2; confirmed only
          after bar p+2 closes).
        * Previous completed UTC day High / Low (PDH / PDL).
        * Clustered within max(1.2 * ATR_M5, 0.25 * ATR_H1).
    - Zone interaction + M5 Structure Shift (CHoCH):
        * Price taps a confirmed S/R zone within 0.6 * ATR_M5 during the last
          10 closed M5 bars.
        * Bullish shift: displacement candle (body >= 40% of range) closes
          above the last confirmed causal M5 swing high (L=2, R=2).
        * Bearish shift: displacement candle (body >= 40% of range) closes
          below the last confirmed causal M5 swing low (L=2, R=2).
    - Per-symbol Option A profiles:
        * XAUUSDm (R19B):
            - H1 EMA trend-aligned S/R pullbacks (H1 close > EMA50 > EMA200
              for BUY; < for SELL) targeting 2.5R.
            - Counter-trend shifts allowed ONLY at 3+ touch confluence S/R
              zones, targeting 2.0R.
            - Max 4 trades/day, max 2 stop-losses/day, fixed SL/TP (no early BE).
        * BTCUSDm (R02):
            - H1 EMA trend-aligned S/R pullbacks ONLY (no counter-trend fades),
              targeting 3.0R.
            - Move SL to breakeven at +1.2R (no premature trailing).
            - Max 4 trades/day.
    - Active London/NY session gate: 07:00-19:59 UTC.
    - Structural SL: beyond zone-tap swing extreme +/- 0.5 * ATR_M5, gated to
      [1.2 * ATR_M5, 4.5 * ATR_M5] to prevent micro-stop spread drag and
      over-extended chasing.

IMPORTANT:
    - Pure boolean rules only — NO scoring system.
    - Strictly causal — ZERO look-ahead bias.
    - Does NOT place MT5 orders; only analyzes and reports to CEO Manager.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import math
import threading

import numpy as np
import pandas as pd


# ============================================================
# CONFIGURATION & PER-SYMBOL PROFILES
# ============================================================

@dataclass
class SRSymbolProfile:
    """Pure boolean rule configuration for one symbol (NO scoring system)."""

    profile_name: str
    mode: str = "trend_pullback"  # "trend_pullback" | "dual_trend_rev"
    zone_sources: Tuple[str, ...] = ("H1", "M15", "PD")
    zone_lookback_h1: int = 12
    zone_lookback_m15: int = 12
    zone_tol_atr_mult: float = 0.60
    min_zone_touches: int = 1
    rev_min_touches: int = 3
    touch_lookback: int = 10
    shift_swing_left: int = 2
    shift_swing_right: int = 2
    min_body_ratio: float = 0.40
    trend_filter: str = "H1_EMA"
    session_hours_utc: Optional[Tuple[int, int]] = (7, 20)
    sl_buffer_atr: float = 0.50
    min_sl_atr: float = 1.20
    max_sl_atr: float = 4.50
    rr_target: float = 2.5
    rev_rr_target: float = 2.0
    be_trigger_r: float = 0.0
    trailing_enabled: bool = False
    cooldown_bars: int = 6
    max_trades_per_day: int = 4
    max_daily_losses: int = 0
    atr_period: int = 14


def default_option_a_profiles() -> Dict[str, SRSymbolProfile]:
    """Option A verified profiles: R19B on XAUUSDm + R02 on BTCUSDm."""
    return {
        "XAUUSDM": SRSymbolProfile(
            profile_name="R19B_XAUUSDm",
            mode="dual_trend_rev",
            zone_sources=("H1", "M15", "PD"),
            zone_lookback_h1=12,
            zone_lookback_m15=12,
            zone_tol_atr_mult=0.60,
            min_zone_touches=1,
            rev_min_touches=3,
            touch_lookback=10,
            shift_swing_left=2,
            shift_swing_right=2,
            min_body_ratio=0.40,
            trend_filter="H1_EMA",
            session_hours_utc=(7, 20),
            sl_buffer_atr=0.50,
            min_sl_atr=1.20,
            max_sl_atr=4.50,
            rr_target=2.5,
            rev_rr_target=2.0,
            be_trigger_r=0.0,
            trailing_enabled=False,
            cooldown_bars=6,
            max_trades_per_day=4,
            max_daily_losses=2,
        ),
        "BTCUSDM": SRSymbolProfile(
            profile_name="R02_BTCUSDm",
            mode="trend_pullback",
            zone_sources=("H1", "M15", "PD"),
            zone_lookback_h1=12,
            zone_lookback_m15=12,
            zone_tol_atr_mult=0.60,
            min_zone_touches=1,
            rev_min_touches=3,
            touch_lookback=10,
            shift_swing_left=2,
            shift_swing_right=2,
            min_body_ratio=0.40,
            trend_filter="H1_EMA",
            session_hours_utc=(7, 20),
            sl_buffer_atr=0.50,
            min_sl_atr=1.20,
            max_sl_atr=4.50,
            rr_target=3.0,
            rev_rr_target=2.0,
            be_trigger_r=1.2,
            trailing_enabled=False,
            cooldown_bars=6,
            max_trades_per_day=4,
            max_daily_losses=0,
        ),
    }


@dataclass
class SRShiftConfig:
    """Top-level configuration for SRStructureShiftEngine."""

    profiles: Dict[str, SRSymbolProfile] = field(
        default_factory=default_option_a_profiles
    )
    default_profile: SRSymbolProfile = field(
        default_factory=lambda: SRSymbolProfile(
            profile_name="DEFAULT_R02_TREND_ONLY",
            mode="trend_pullback",
            rr_target=2.5,
            be_trigger_r=1.2,
            trailing_enabled=False,
            max_trades_per_day=4,
            max_daily_losses=2,
        )
    )
    min_m5_bars: int = 60
    min_h1_bars: int = 60
    m5_bar_minutes: int = 5
    m15_bar_minutes: int = 15
    h1_bar_minutes: int = 60


# ============================================================
# REPORT DATACLASS
# ============================================================

@dataclass
class SRShiftReport:
    """Analysis report emitted by SRStructureShiftEngine (NO scoring system)."""

    symbol: str = ""
    timestamp: Any = None
    profile: str = ""

    valid: bool = False
    direction: Optional[str] = None
    setup_type: Optional[str] = None  # "TREND_PULLBACK" | "MULTITOUCH_REVERSAL"

    # Pure boolean architecture marker:
    # uses_scoring_system is always False; confidence is strictly binary
    # (100 when all deterministic boolean rules pass, 0 otherwise) solely for
    # downstream CEO schema compatibility.
    uses_scoring_system: bool = False
    rule_pass: bool = False
    confidence: int = 0

    entry: Optional[float] = None
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    take_profit: Optional[float] = None
    risk_reward: Optional[float] = None
    be_trigger_r: float = 0.0

    h1_trend: str = "NEUTRAL"
    structure_shift: bool = False
    shift_level: Optional[float] = None
    zone_low: Optional[float] = None
    zone_high: Optional[float] = None
    zone_touches: int = 0
    zone_source: str = ""
    atr_m5: Optional[float] = None
    atr_h1: Optional[float] = None

    trades_today: int = 0
    losses_today: int = 0
    reasons: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ============================================================
# STRICTLY CAUSAL MATH & MARKET-STRUCTURE HELPERS
# ============================================================

def _parse_utc_ns(series: pd.Series) -> np.ndarray:
    """Parse ISO strings, datetime64, or Unix epoch timestamps strictly to UTC int64 ns."""
    if pd.api.types.is_datetime64_any_dtype(series):
        parsed = pd.to_datetime(series, utc=True, errors="coerce")
    else:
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
            parsed = pd.to_datetime(numeric, unit=unit, utc=True, errors="coerce")
        else:
            parsed = pd.to_datetime(series, utc=True, errors="coerce")
    return parsed.dt.as_unit("ns").astype("int64").to_numpy()


def _normalize_ohlc_frame(df: pd.DataFrame) -> Optional[pd.DataFrame]:
    """Validate and sort a closed-candle OHLC DataFrame without mutating the caller's copy."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None

    frame = df.copy()
    frame.columns = [str(col).strip().lower() for col in frame.columns]

    required = {"open", "high", "low", "close"}
    if not required.issubset(frame.columns):
        return None

    if "time" not in frame.columns:
        if isinstance(frame.index, pd.DatetimeIndex):
            frame["time"] = frame.index
        else:
            return None

    for col in ("open", "high", "low", "close"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")

    times_ns = _parse_utc_ns(frame["time"])
    # NaT in int64 ns is -9223372036854775808
    nat_val = np.iinfo(np.int64).min
    valid_mask = (
        (times_ns != nat_val)
        & np.isfinite(frame["open"].to_numpy(dtype=np.float64))
        & np.isfinite(frame["high"].to_numpy(dtype=np.float64))
        & np.isfinite(frame["low"].to_numpy(dtype=np.float64))
        & np.isfinite(frame["close"].to_numpy(dtype=np.float64))
        & (frame["low"].to_numpy(dtype=np.float64) > 0)
        & (frame["high"].to_numpy(dtype=np.float64) >= frame["low"].to_numpy(dtype=np.float64))
    )
    frame = frame.loc[valid_mask].copy()
    if frame.empty:
        return None

    frame["_time_ns"] = times_ns[valid_mask]
    frame = (
        frame.drop_duplicates(subset=["_time_ns"], keep="last")
        .sort_values("_time_ns")
        .reset_index(drop=True)
    )
    return frame


def _resample_completed_tf_from_m5(
    m5_frame: pd.DataFrame,
    tf_minutes: int,
    cutoff_close_ns: int,
) -> pd.DataFrame:
    """Build strictly completed higher-timeframe OHLC bars causally from closed M5 bars."""
    tf_ns = int(tf_minutes * 60 * 1_000_000_000)
    m5_ns = int(5 * 60 * 1_000_000_000)
    t_ns = m5_frame["_time_ns"].to_numpy(dtype=np.int64)
    # Only include M5 bars whose close time <= cutoff_close_ns
    eligible = m5_frame.loc[(t_ns + m5_ns) <= cutoff_close_ns]
    if eligible.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "_time_ns"])

    buckets = (eligible["_time_ns"].to_numpy(dtype=np.int64) // tf_ns) * tf_ns
    tmp = eligible[["open", "high", "low", "close"]].copy()
    tmp["_bucket"] = buckets
    grouped = (
        tmp.groupby("_bucket", sort=True, as_index=False)
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
        )
        .rename(columns={"_bucket": "_time_ns"})
    )
    # Keep ONLY HTF bars whose full period has closed by cutoff_close_ns!
    closed_mask = (grouped["_time_ns"].to_numpy(dtype=np.int64) + tf_ns) <= cutoff_close_ns
    return grouped.loc[closed_mask].reset_index(drop=True)


def _wilder_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    if n == 0:
        return np.array([], dtype=np.float64)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        hl = high[i] - low[i]
        hc = abs(high[i] - close[i - 1])
        lc = abs(low[i] - close[i - 1])
        tr[i] = max(hl, hc, lc)
    atr = np.full(n, np.nan, dtype=np.float64)
    if n >= period:
        atr[period - 1] = float(np.mean(tr[:period]))
        alpha = 1.0 / period
        for i in range(period, n):
            atr[i] = atr[i - 1] * (1.0 - alpha) + tr[i] * alpha
    return atr


def _ema(values: np.ndarray, period: int) -> np.ndarray:
    n = len(values)
    if n == 0:
        return np.array([], dtype=np.float64)
    out = np.empty(n, dtype=np.float64)
    out[0] = values[0]
    k = 2.0 / (period + 1.0)
    for i in range(1, n):
        out[i] = values[i] * k + out[i - 1] * (1.0 - k)
    return out


def _causal_swings(
    times_ns: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    tf_minutes: int,
    cutoff_close_ns: int,
    left: int = 2,
    right: int = 2,
) -> Tuple[List[float], List[float]]:
    """Return confirmed swing highs and lows whose confirmation bar closed <= cutoff_close_ns."""
    n = len(high)
    tf_ns = int(tf_minutes * 60 * 1_000_000_000)
    sh: List[float] = []
    sl: List[float] = []
    for p in range(left, n - right):
        confirm_ns = int(times_ns[p + right]) + tf_ns
        if confirm_ns > cutoff_close_ns:
            break
        hv = float(high[p])
        lv = float(low[p])

        ok_h = True
        for k in range(p - left, p + right + 1):
            if k == p:
                continue
            if high[k] > hv or (k < p and high[k] >= hv):
                ok_h = False
                break
        if ok_h:
            sh.append(hv)

        ok_l = True
        for k in range(p - left, p + right + 1):
            if k == p:
                continue
            if low[k] < lv or (k < p and low[k] <= lv):
                ok_l = False
                break
        if ok_l:
            sl.append(lv)
    return sh, sl


def _cluster_zones(
    levels: List[float],
    cluster_tol: float,
    min_touches: int = 1,
) -> List[Tuple[float, float, int]]:
    """Cluster nearby causal S/R levels into (zone_low, zone_high, touches)."""
    if not levels:
        return []
    sorted_lvls = sorted(levels)
    clusters: List[List[float]] = [[sorted_lvls[0]]]
    for lvl in sorted_lvls[1:]:
        if lvl - clusters[-1][-1] <= cluster_tol:
            clusters[-1].append(lvl)
        else:
            clusters.append([lvl])
    return [
        (cl[0], cl[-1], len(cl))
        for cl in clusters
        if len(cl) >= min_touches
    ]


def _previous_completed_day_hl(
    current_day_id: int,
    h1_frame: Optional[pd.DataFrame],
    m5_frame: pd.DataFrame,
    cutoff_close_ns: int,
) -> Tuple[Optional[float], Optional[float]]:
    """Extract strictly completed prior UTC day's High and Low (PDH / PDL)."""
    day_ns = 86400 * 1_000_000_000

    # Prefer closed H1 bars (covers many days even when M5 slice is short)
    for frame, tf_min in ((h1_frame, 60), (m5_frame, 5)):
        if frame is None or frame.empty:
            continue
        tf_ns = tf_min * 60 * 1_000_000_000
        t_ns = frame["_time_ns"].to_numpy(dtype=np.int64)
        closed = frame.loc[(t_ns + tf_ns) <= cutoff_close_ns]
        if closed.empty:
            continue
        days = closed["_time_ns"].to_numpy(dtype=np.int64) // day_ns
        prior_days = days[days < current_day_id]
        if len(prior_days) == 0:
            continue
        prev_day = int(prior_days[-1])
        day_bars = closed.loc[days == prev_day]
        if not day_bars.empty:
            return float(day_bars["high"].max()), float(day_bars["low"].min())
    return None, None


# ============================================================
# SR STRUCTURE SHIFT ENGINE
# ============================================================

class SRStructureShiftEngine:
    """Pure-rule multi-TF Support/Resistance + M5 Structure Shift Engine.

    Implements Option A:
        - XAUUSDm -> R19B (Dual: H1 EMA trend pullbacks @ 2.5R + 3-touch
          confluence reversals @ 2.0R; max 2 SLs/day; fixed SL/TP).
        - BTCUSDm -> R02 (Trend-only: H1 EMA trend pullbacks @ 3.0R +
          move SL to breakeven at +1.2R).

    Zero scoring system. Zero look-ahead bias. Thread-safe per-symbol state.
    """

    def __init__(self, config: Optional[SRShiftConfig] = None) -> None:
        self.cfg = config or SRShiftConfig()
        self._lock = threading.RLock()
        # Per-symbol causal runtime state keyed by uppercase symbol
        self._state: Dict[str, Dict[str, Any]] = {}

    def get_profile(self, symbol: str) -> SRSymbolProfile:
        key = str(symbol or "").strip().upper()
        if key in self.cfg.profiles:
            return self.cfg.profiles[key]
        # Match stripped broker suffix fallback (e.g., XAUUSD -> XAUUSDM)
        if f"{key}M" in self.cfg.profiles:
            return self.cfg.profiles[f"{key}M"]
        return self.cfg.default_profile

    def get_execution_protection_overrides(self) -> Dict[str, Dict[str, Any]]:
        """Return per-symbol ExecutionEngine protection overrides aligned with Option A."""
        overrides: Dict[str, Dict[str, Any]] = {}
        for sym_key, prof in self.cfg.profiles.items():
            # Expose clean canonical symbol casing (XAUUSDm, BTCUSDm) plus uppercase key
            canonical = f"{sym_key[:-1]}m" if sym_key.endswith("M") and len(sym_key) == 7 else sym_key
            rule = {
                "enabled": bool(prof.be_trigger_r > 0 or prof.trailing_enabled),
                "breakeven_trigger_r": float(prof.be_trigger_r) if prof.be_trigger_r > 0 else 999.0,
                "trailing_enabled": bool(prof.trailing_enabled),
                "tp_r_multiple": float(prof.rr_target),
            }
            overrides[canonical] = dict(rule)
            overrides[sym_key] = dict(rule)
        return overrides

    def reset_state(self, symbol: Optional[str] = None) -> None:
        """Reset cooldown and daily tracking state (useful between independent backtest runs)."""
        with self._lock:
            if symbol is None:
                self._state.clear()
            else:
                self._state.pop(str(symbol).strip().upper(), None)

    def _get_symbol_state(self, symbol: str, day_id: int) -> Dict[str, Any]:
        key = str(symbol or "").strip().upper()
        st = self._state.get(key)
        if st is None:
            st = {
                "day_id": day_id,
                "trades_today": 0,
                "losses_today": 0,
                "last_signal_ns": None,
                "last_bar_ns": None,
                "sup_tap_ns": None,
                "sup_low_ext": math.inf,
                "sup_zone": None,
                "res_tap_ns": None,
                "res_high_ext": -math.inf,
                "res_zone": None,
                "sup2_tap_ns": None,
                "sup2_low_ext": math.inf,
                "sup2_zone": None,
                "res2_tap_ns": None,
                "res2_high_ext": -math.inf,
                "res2_zone": None,
            }
            self._state[key] = st
        elif st["day_id"] != day_id:
            st["day_id"] = day_id
            st["trades_today"] = 0
            st["losses_today"] = 0
        return st

    def sync_daily_stats(
        self,
        symbol: str,
        utc_date: Any,
        trades_today: int,
        losses_today: int,
    ) -> None:
        """Synchronize daily executed trade/loss counts (e.g. from MT5 history on restart)."""
        ts = pd.Timestamp(utc_date)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        else:
            ts = ts.tz_convert("UTC")
        day_id = int(ts.as_unit("ns").value // (86400 * 1_000_000_000))
        with self._lock:
            st = self._get_symbol_state(symbol, day_id)
            st["trades_today"] = max(st["trades_today"], max(0, int(trades_today)))
            st["losses_today"] = max(st["losses_today"], max(0, int(losses_today)))

    def record_trade_outcome(
        self,
        symbol: str,
        timestamp: Any,
        outcome: str,
    ) -> None:
        """Record a closed trade outcome so daily loss caps (e.g. R19B max 2 SLs/day) stay exact."""
        ts = pd.Timestamp(timestamp)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        else:
            ts = ts.tz_convert("UTC")
        day_id = int(ts.as_unit("ns").value // (86400 * 1_000_000_000))
        norm = str(outcome or "").strip().upper()
        with self._lock:
            st = self._get_symbol_state(symbol, day_id)
            if norm in {"SL", "LOSS", "STOP_LOSS", "AMBIGUOUS"}:
                st["losses_today"] += 1

    def _build_zones_at_cutoff(
        self,
        profile: SRSymbolProfile,
        cutoff_close_ns: int,
        day_id: int,
        atr_m5: float,
        atr_h1: float,
        h1_frame: pd.DataFrame,
        m15_frame: pd.DataFrame,
        m5_frame: pd.DataFrame,
    ) -> Tuple[
        List[Tuple[float, float, int]],
        List[Tuple[float, float, int]],
        List[Tuple[float, float, int]],
        float,
    ]:
        """Build strictly causal S/R zones using ONLY swings & PDH/PDL confirmed <= cutoff_close_ns."""
        sup_lvls: List[float] = []
        res_lvls: List[float] = []

        if "H1" in profile.zone_sources and not h1_frame.empty:
            h1_sh, h1_sl = _causal_swings(
                h1_frame["_time_ns"].to_numpy(dtype=np.int64),
                h1_frame["high"].to_numpy(dtype=np.float64),
                h1_frame["low"].to_numpy(dtype=np.float64),
                self.cfg.h1_bar_minutes,
                cutoff_close_ns,
                left=2,
                right=2,
            )
            res_lvls.extend(h1_sh[-profile.zone_lookback_h1 :])
            sup_lvls.extend(h1_sl[-profile.zone_lookback_h1 :])

        if "M15" in profile.zone_sources and not m15_frame.empty:
            m15_sh, m15_sl = _causal_swings(
                m15_frame["_time_ns"].to_numpy(dtype=np.int64),
                m15_frame["high"].to_numpy(dtype=np.float64),
                m15_frame["low"].to_numpy(dtype=np.float64),
                self.cfg.m15_bar_minutes,
                cutoff_close_ns,
                left=2,
                right=2,
            )
            res_lvls.extend(m15_sh[-profile.zone_lookback_m15 :])
            sup_lvls.extend(m15_sl[-profile.zone_lookback_m15 :])

        if "PD" in profile.zone_sources:
            pdh, pdl = _previous_completed_day_hl(day_id, h1_frame, m5_frame, cutoff_close_ns)
            if pdh is not None and math.isfinite(pdh):
                res_lvls.append(pdh)
            if pdl is not None and math.isfinite(pdl):
                sup_lvls.append(pdl)

        cluster_tol = max(atr_m5 * 1.2, atr_h1 * 0.25)
        all_zones = _cluster_zones(sup_lvls + res_lvls, cluster_tol, min_touches=profile.min_zone_touches)
        strong_sup = _cluster_zones(sup_lvls, cluster_tol, min_touches=profile.rev_min_touches)
        strong_res = _cluster_zones(res_lvls, cluster_tol, min_touches=profile.rev_min_touches)
        return all_zones, strong_sup, strong_res, cluster_tol

    @staticmethod
    def _update_tap_state_for_bar(
        st: Dict[str, Any],
        profile: SRSymbolProfile,
        bar_ns: int,
        m5_ns: int,
        h_val: float,
        l_val: float,
        c_val: float,
        atr_val: float,
        all_zones: List[Tuple[float, float, int]],
        strong_sup: List[Tuple[float, float, int]],
        strong_res: List[Tuple[float, float, int]],
    ) -> None:
        """Advance causal zone-interaction episode state for one newly closed M5 bar."""
        pad = atr_val * profile.zone_tol_atr_mult
        max_gap_ns = int(profile.touch_lookback * m5_ns)

        for z in all_zones:
            z_lo, z_hi, _ = z
            if l_val <= z_hi + pad and h_val >= z_lo - pad and c_val >= z_lo - pad * 0.5:
                prev_ns = st["sup_tap_ns"]
                if prev_ns is None or (bar_ns - int(prev_ns)) > max_gap_ns:
                    st["sup_low_ext"] = l_val
                else:
                    st["sup_low_ext"] = min(float(st["sup_low_ext"]), l_val)
                st["sup_tap_ns"] = bar_ns
                st["sup_zone"] = z
                break

        for z in all_zones:
            z_lo, z_hi, _ = z
            if h_val >= z_lo - pad and l_val <= z_hi + pad and c_val <= z_hi + pad * 0.5:
                prev_ns = st["res_tap_ns"]
                if prev_ns is None or (bar_ns - int(prev_ns)) > max_gap_ns:
                    st["res_high_ext"] = h_val
                else:
                    st["res_high_ext"] = max(float(st["res_high_ext"]), h_val)
                st["res_tap_ns"] = bar_ns
                st["res_zone"] = z
                break

        if profile.mode == "dual_trend_rev":
            for z in strong_sup:
                z_lo, z_hi, _ = z
                if l_val <= z_hi + pad and h_val >= z_lo - pad and c_val >= z_lo - pad * 0.5:
                    prev_ns = st["sup2_tap_ns"]
                    if prev_ns is None or (bar_ns - int(prev_ns)) > max_gap_ns:
                        st["sup2_low_ext"] = l_val
                    else:
                        st["sup2_low_ext"] = min(float(st["sup2_low_ext"]), l_val)
                    st["sup2_tap_ns"] = bar_ns
                    st["sup2_zone"] = z
                    break

            for z in strong_res:
                z_lo, z_hi, _ = z
                if h_val >= z_lo - pad and l_val <= z_hi + pad and c_val <= z_hi + pad * 0.5:
                    prev_ns = st["res2_tap_ns"]
                    if prev_ns is None or (bar_ns - int(prev_ns)) > max_gap_ns:
                        st["res2_high_ext"] = h_val
                    else:
                        st["res2_high_ext"] = max(float(st["res2_high_ext"]), h_val)
                    st["res2_tap_ns"] = bar_ns
                    st["res2_zone"] = z
                    break

        st["last_bar_ns"] = bar_ns

    def _analyze_core(
        self,
        df: pd.DataFrame,
        symbol: str = "XAUUSDm",
        *,
        m15_df: Optional[pd.DataFrame] = None,
        h1_df: Optional[pd.DataFrame] = None,
        update_state: bool = True,
        allow_signal: bool = True,
    ) -> SRShiftReport:
        profile = self.get_profile(symbol)
        report = SRShiftReport(
            symbol=symbol,
            profile=profile.profile_name,
            uses_scoring_system=False,
            be_trigger_r=float(profile.be_trigger_r),
        )

        m5 = _normalize_ohlc_frame(df)
        if m5 is None or len(m5) < self.cfg.min_m5_bars:
            report.reasons.append(
                f"Insufficient valid closed M5 candles (need >= {self.cfg.min_m5_bars})."
            )
            return report

        m5_ns = int(self.cfg.m5_bar_minutes * 60 * 1_000_000_000)
        times_ns = m5["_time_ns"].to_numpy(dtype=np.int64)
        last_time_ns = int(times_ns[-1])
        cutoff_close_ns = last_time_ns + m5_ns
        last_ts = pd.Timestamp(last_time_ns, unit="ns", tz="UTC")
        report.timestamp = last_ts.isoformat()

        day_ns = 86400 * 1_000_000_000
        day_id = int(last_time_ns // day_ns)
        hour_utc = int(last_ts.hour)

        # Work on an isolated copy of symbol state so read-only calls never mutate
        with self._lock:
            st = dict(self._get_symbol_state(symbol, day_id))

        # 1. Prepare strictly causal M15 and H1 closed bars (cutoff <= current M5 close)
        h1_ns = int(self.cfg.h1_bar_minutes * 60 * 1_000_000_000)
        m15_ns = int(self.cfg.m15_bar_minutes * 60 * 1_000_000_000)

        h1_norm = _normalize_ohlc_frame(h1_df) if h1_df is not None else None
        if h1_norm is not None:
            h1_t = h1_norm["_time_ns"].to_numpy(dtype=np.int64)
            h1 = h1_norm.loc[(h1_t + h1_ns) <= cutoff_close_ns].reset_index(drop=True)
        else:
            h1 = _resample_completed_tf_from_m5(m5, self.cfg.h1_bar_minutes, cutoff_close_ns)

        m15_norm = _normalize_ohlc_frame(m15_df) if m15_df is not None else None
        if m15_norm is not None:
            m15_t = m15_norm["_time_ns"].to_numpy(dtype=np.int64)
            m15 = m15_norm.loc[(m15_t + m15_ns) <= cutoff_close_ns].reset_index(drop=True)
        else:
            m15 = _resample_completed_tf_from_m5(m5, self.cfg.m15_bar_minutes, cutoff_close_ns)

        if len(h1) < self.cfg.min_h1_bars:
            report.reasons.append(
                f"Insufficient closed H1 history ({len(h1)} < {self.cfg.min_h1_bars} bars) for causal H1 trend and S/R zones."
            )
            return report

        # 2. Compute causal M5 & H1 ATR and H1 EMA50/EMA200 trend bias.
        m5_win = m5.iloc[-300:] if len(m5) > 300 else m5
        n_win = len(m5_win)
        times_win = m5_win["_time_ns"].to_numpy(dtype=np.int64)
        m5_o = m5_win["open"].to_numpy(dtype=np.float64)
        m5_h = m5_win["high"].to_numpy(dtype=np.float64)
        m5_l = m5_win["low"].to_numpy(dtype=np.float64)
        m5_c = m5_win["close"].to_numpy(dtype=np.float64)
        atr_m5_arr = _wilder_atr(m5_h, m5_l, m5_c, profile.atr_period)
        atr_m5 = float(atr_m5_arr[-1])

        h1_h = h1["high"].to_numpy(dtype=np.float64)
        h1_l = h1["low"].to_numpy(dtype=np.float64)
        h1_c = h1["close"].to_numpy(dtype=np.float64)
        h1_t_arr = h1["_time_ns"].to_numpy(dtype=np.int64)
        h1_close_arr = h1_t_arr + h1_ns
        atr_h1_arr = _wilder_atr(h1_h, h1_l, h1_c, profile.atr_period)
        atr_h1 = float(atr_h1_arr[-1])

        if not (math.isfinite(atr_m5) and atr_m5 > 0 and math.isfinite(atr_h1) and atr_h1 > 0):
            report.reasons.append("ATR unavailable or non-positive.")
            return report

        report.atr_m5 = round(atr_m5, 5)
        report.atr_h1 = round(atr_h1, 5)

        h1_ema50 = float(_ema(h1_c, 50)[-1])
        h1_ema200 = float(_ema(h1_c, 200)[-1])
        h1_last_close = float(h1_c[-1])

        if h1_last_close > h1_ema50 and h1_ema50 > h1_ema200:
            h1_trend = "BULLISH"
        elif h1_last_close < h1_ema50 and h1_ema50 < h1_ema200:
            h1_trend = "BEARISH"
        else:
            h1_trend = "NEUTRAL"
        report.h1_trend = h1_trend

        # 3. Advance causal forward zone-tap state for any unprocessed closed M5 bars
        # (including cold-start warmup over up to 80 preceding bars so restarts match live state).
        last_bar_ns = st["last_bar_ns"]
        all_zones_now: List[Tuple[float, float, int]] = []
        strong_sup_now: List[Tuple[float, float, int]] = []
        strong_res_now: List[Tuple[float, float, int]] = []
        cluster_tol_now = max(atr_m5 * 1.2, atr_h1 * 0.25)

        if last_bar_ns is None or last_bar_ns > last_time_ns:
            # Cold start (or non-monotonic historical jump): warm up causally forward over last <= 80 bars
            warmup_start = max(profile.atr_period, n_win - 80)
            for k in range(warmup_start, n_win):
                bar_k_ns = int(times_win[k])
                bar_k_close = bar_k_ns + m5_ns
                ak = float(atr_m5_arr[k])
                if not (math.isfinite(ak) and ak > 0):
                    continue
                h1_pos = int(np.searchsorted(h1_close_arr, bar_k_close, side="right")) - 1
                ah1_k = float(atr_h1_arr[h1_pos]) if h1_pos >= 0 else atr_h1
                if not (math.isfinite(ah1_k) and ah1_k > 0):
                    continue
                az, ss, sr, ctol = self._build_zones_at_cutoff(
                    profile, bar_k_close, int(bar_k_ns // day_ns), ak, ah1_k, h1, m15, m5
                )
                self._update_tap_state_for_bar(
                    st, profile, bar_k_ns, m5_ns, float(m5_h[k]), float(m5_l[k]), float(m5_c[k]), ak, az, ss, sr
                )
                if k == n_win - 1:
                    all_zones_now, strong_sup_now, strong_res_now, cluster_tol_now = az, ss, sr, ctol
        elif last_bar_ns < last_time_ns:
            # Incremental forward catch-up (usually just the single new bar k = n_win - 1!)
            start_k = int(np.searchsorted(times_win, int(last_bar_ns), side="right"))
            start_k = max(start_k, profile.atr_period, n_win - 80)
            for k in range(start_k, n_win):
                bar_k_ns = int(times_win[k])
                bar_k_close = bar_k_ns + m5_ns
                ak = float(atr_m5_arr[k])
                if not (math.isfinite(ak) and ak > 0):
                    continue
                h1_pos = int(np.searchsorted(h1_close_arr, bar_k_close, side="right")) - 1
                ah1_k = float(atr_h1_arr[h1_pos]) if h1_pos >= 0 else atr_h1
                if not (math.isfinite(ah1_k) and ah1_k > 0):
                    continue
                az, ss, sr, ctol = self._build_zones_at_cutoff(
                    profile, bar_k_close, int(bar_k_ns // day_ns), ak, ah1_k, h1, m15, m5
                )
                self._update_tap_state_for_bar(
                    st, profile, bar_k_ns, m5_ns, float(m5_h[k]), float(m5_l[k]), float(m5_c[k]), ak, az, ss, sr
                )
                if k == n_win - 1:
                    all_zones_now, strong_sup_now, strong_res_now, cluster_tol_now = az, ss, sr, ctol
        else:
            all_zones_now, strong_sup_now, strong_res_now, cluster_tol_now = (
                self._build_zones_at_cutoff(
                    profile, cutoff_close_ns, day_id, atr_m5, atr_h1, h1, m15, m5
                )
            )

        # Persist updated bar/tap observation state even if signal gates block execution
        def commit_state() -> None:
            if update_state:
                with self._lock:
                    self._state[str(symbol or "").strip().upper()] = dict(st)

        report.trades_today = int(st["trades_today"])
        report.losses_today = int(st["losses_today"])

        if not allow_signal:
            commit_state()
            report.reasons.append("Observation-only bar update while position is open.")
            return report

        # 4. Pure boolean daily risk, cooldown & session gates
        if st["trades_today"] >= profile.max_trades_per_day:
            commit_state()
            report.reasons.append(
                f"Daily trade limit reached ({st['trades_today']}/{profile.max_trades_per_day})."
            )
            return report

        if profile.max_daily_losses > 0 and st["losses_today"] >= profile.max_daily_losses:
            commit_state()
            report.reasons.append(
                f"Daily loss limit reached ({st['losses_today']}/{profile.max_daily_losses})."
            )
            return report

        last_sig_ns = st["last_signal_ns"]
        if last_sig_ns is not None:
            bars_since = (last_time_ns - int(last_sig_ns)) / float(m5_ns)
            if bars_since < profile.cooldown_bars:
                commit_state()
                report.reasons.append(
                    f"Cooldown active ({bars_since:.1f} < {profile.cooldown_bars} M5 bars since last signal)."
                )
                return report

        if profile.session_hours_utc is not None:
            h_start, h_end = profile.session_hours_utc
            in_session = (
                (h_start <= hour_utc < h_end)
                if h_start <= h_end
                else (hour_utc >= h_start or hour_utc < h_end)
            )
            if not in_session:
                commit_state()
                report.reasons.append(
                    f"Outside active London/NY UTC window ({h_start:02d}:00-{h_end:02d}:00 UTC; current={hour_utc:02d}:00)."
                )
                return report

        # 5. Check strictly causal M5 Structure Shift (CHoCH) on the latest closed candle
        m5_sh, m5_sl = _causal_swings(
            times_win,
            m5_h,
            m5_l,
            self.cfg.m5_bar_minutes,
            cutoff_close_ns,
            left=profile.shift_swing_left,
            right=profile.shift_swing_right,
        )
        if not m5_sh or not m5_sl:
            commit_state()
            report.reasons.append("No confirmed causal M5 swing structure yet.")
            return report

        last_m5_sh = float(m5_sh[-1])
        last_m5_sl = float(m5_sl[-1])

        o_i = float(m5_o[-1])
        h_i = float(m5_h[-1])
        l_i = float(m5_l[-1])
        c_i = float(m5_c[-1])
        prev_c = float(m5_c[-2])
        rng = h_i - l_i
        body_ratio = abs(c_i - o_i) / rng if rng > 0 else 0.0

        bull_shift = (
            prev_c <= last_m5_sh
            and c_i > last_m5_sh
            and c_i > o_i
            and body_ratio >= profile.min_body_ratio
        )
        bear_shift = (
            prev_c >= last_m5_sl
            and c_i < last_m5_sl
            and c_i < o_i
            and body_ratio >= profile.min_body_ratio
        )

        if not bull_shift and not bear_shift:
            commit_state()
            report.reasons.append("No confirmed M5 displacement structure shift on latest closed candle.")
            return report

        # 6. Evaluate causal zone-tap recency & structural SL bounds
        max_gap_ns = int(profile.touch_lookback * m5_ns)

        def seg_low_since(tap_ns: int) -> float:
            pos = int(np.searchsorted(times_win, tap_ns, side="left"))
            pos = max(0, min(pos, n_win - 1))
            return float(np.min(m5_l[pos:n_win]))

        def seg_high_since(tap_ns: int) -> float:
            pos = int(np.searchsorted(times_win, tap_ns, side="left"))
            pos = max(0, min(pos, n_win - 1))
            return float(np.max(m5_h[pos:n_win]))

        direction: Optional[str] = None
        setup_type: Optional[str] = None
        stop_loss: Optional[float] = None
        shift_level: Optional[float] = None
        matched_zone: Optional[Tuple[float, float, int]] = None
        use_rr = float(profile.rr_target)

        # Path 1: H1 Trend-Aligned S/R Pullback + M5 Structure Shift
        if (
            bull_shift
            and h1_trend == "BULLISH"
            and st["sup_tap_ns"] is not None
            and 0 <= (last_time_ns - int(st["sup_tap_ns"])) <= max_gap_ns
            and st["sup_zone"] is not None
        ):
            sl_cand = min(seg_low_since(int(st["sup_tap_ns"])), float(st["sup_low_ext"])) - atr_m5 * profile.sl_buffer_atr
            dist = c_i - sl_cand
            if profile.min_sl_atr * atr_m5 <= dist <= profile.max_sl_atr * atr_m5:
                direction = "BUY"
                setup_type = "TREND_PULLBACK"
                stop_loss = sl_cand
                shift_level = last_m5_sh
                matched_zone = st["sup_zone"]
                use_rr = float(profile.rr_target)
        elif (
            bear_shift
            and h1_trend == "BEARISH"
            and st["res_tap_ns"] is not None
            and 0 <= (last_time_ns - int(st["res_tap_ns"])) <= max_gap_ns
            and st["res_zone"] is not None
        ):
            sl_cand = max(seg_high_since(int(st["res_tap_ns"])), float(st["res_high_ext"])) + atr_m5 * profile.sl_buffer_atr
            dist = sl_cand - c_i
            if profile.min_sl_atr * atr_m5 <= dist <= profile.max_sl_atr * atr_m5:
                direction = "SELL"
                setup_type = "TREND_PULLBACK"
                stop_loss = sl_cand
                shift_level = last_m5_sl
                matched_zone = st["res_zone"]
                use_rr = float(profile.rr_target)

        # Path 2 (R19B on XAUUSDm): Counter-trend ONLY at 3+ touch confluence S/R zone + M5 Shift
        if direction is None and profile.mode == "dual_trend_rev":
            if (
                bull_shift
                and st["sup2_tap_ns"] is not None
                and 0 <= (last_time_ns - int(st["sup2_tap_ns"])) <= max_gap_ns
                and st["sup2_zone"] is not None
            ):
                sl_cand = min(seg_low_since(int(st["sup2_tap_ns"])), float(st["sup2_low_ext"])) - atr_m5 * profile.sl_buffer_atr
                dist = c_i - sl_cand
                if profile.min_sl_atr * atr_m5 <= dist <= profile.max_sl_atr * atr_m5:
                    direction = "BUY"
                    setup_type = "MULTITOUCH_REVERSAL"
                    stop_loss = sl_cand
                    shift_level = last_m5_sh
                    matched_zone = st["sup2_zone"]
                    use_rr = float(profile.rev_rr_target)
            elif (
                bear_shift
                and st["res2_tap_ns"] is not None
                and 0 <= (last_time_ns - int(st["res2_tap_ns"])) <= max_gap_ns
                and st["res2_zone"] is not None
            ):
                sl_cand = max(seg_high_since(int(st["res2_tap_ns"])), float(st["res2_high_ext"])) + atr_m5 * profile.sl_buffer_atr
                dist = sl_cand - c_i
                if profile.min_sl_atr * atr_m5 <= dist <= profile.max_sl_atr * atr_m5:
                    direction = "SELL"
                    setup_type = "MULTITOUCH_REVERSAL"
                    stop_loss = sl_cand
                    shift_level = last_m5_sl
                    matched_zone = st["res2_zone"]
                    use_rr = float(profile.rev_rr_target)

        if direction is None or stop_loss is None or matched_zone is None:
            commit_state()
            report.reasons.append(
                "Structure shift occurred, but S/R zone confluence, H1 trend gate, or structural SL range did not pass."
            )
            return report

        risk = (c_i - stop_loss) if direction == "BUY" else (stop_loss - c_i)
        if not (math.isfinite(risk) and risk > 0):
            commit_state()
            report.reasons.append("Invalid structural risk distance.")
            return report

        target_price = (
            c_i + risk * use_rr
            if direction == "BUY"
            else c_i - risk * use_rr
        )

        # Consume zone taps & update daily/cooldown counters
        st["last_signal_ns"] = last_time_ns
        st["trades_today"] += 1
        if direction == "BUY":
            st["sup_tap_ns"] = None
            st["sup_low_ext"] = math.inf
            st["sup2_tap_ns"] = None
            st["sup2_low_ext"] = math.inf
        else:
            st["res_tap_ns"] = None
            st["res_high_ext"] = -math.inf
            st["res2_tap_ns"] = None
            st["res2_high_ext"] = -math.inf

        commit_state()
        report.trades_today = int(st["trades_today"])
        report.losses_today = int(st["losses_today"])

        report.valid = True
        report.direction = direction
        report.setup_type = setup_type
        report.rule_pass = True
        report.confidence = 100
        report.entry = float(c_i)
        report.stop_loss = float(stop_loss)
        report.target = float(target_price)
        report.take_profit = float(target_price)
        report.risk_reward = float(use_rr)
        report.be_trigger_r = float(profile.be_trigger_r)
        report.structure_shift = True
        report.shift_level = float(shift_level) if shift_level is not None else None
        report.zone_low = float(matched_zone[0])
        report.zone_high = float(matched_zone[1])
        report.zone_touches = int(matched_zone[2])
        report.zone_source = "+".join(profile.zone_sources)
        report.reasons = [
            f"Profile {profile.profile_name} ({setup_type}) — pure boolean rules passed (no scoring).",
            f"Multi-TF S/R zone [{matched_zone[0]:.3f}, {matched_zone[1]:.3f}] ({matched_zone[2]} touch(es)) tapped within {profile.touch_lookback} bars.",
            f"Causal M5 {direction} displacement shift (body={body_ratio * 100:.1f}%) closed beyond {shift_level:.3f}.",
            f"H1 trend={h1_trend} | RR={use_rr:.1f}R | BE trigger={profile.be_trigger_r:.1f}R.",
        ]
        report.meta = {
            "body_ratio": round(body_ratio, 4),
            "h1_ema50": round(h1_ema50, 5),
            "h1_ema200": round(h1_ema200, 5),
            "cluster_tol": round(cluster_tol_now, 5),
            "zones_active": len(all_zones_now),
            "strong_support_zones": len(strong_sup_now),
            "strong_resistance_zones": len(strong_res_now),
        }
        return report

    def observe(
        self,
        df: pd.DataFrame,
        symbol: str = "XAUUSDm",
        *,
        m15_df: Optional[pd.DataFrame] = None,
        h1_df: Optional[pd.DataFrame] = None,
    ) -> SRShiftReport:
        """Advance causal zone-interaction state on a closed bar without emitting a signal."""
        return self._analyze_core(
            df,
            symbol=symbol,
            m15_df=m15_df,
            h1_df=h1_df,
            update_state=True,
            allow_signal=False,
        )

    # ========================================================
    # PUBLIC ENTRY POINTS (MATCHING AMD/SMC INTERFACES)
    # ========================================================

    def analyze(
        self,
        df: pd.DataFrame,
        symbol: str = "XAUUSDm",
        *,
        m15_df: Optional[pd.DataFrame] = None,
        h1_df: Optional[pd.DataFrame] = None,
    ) -> SRShiftReport:
        """Analyze closed M5 candles (with optional causal M15/H1 frames)."""
        return self._analyze_core(
            df,
            symbol=symbol,
            m15_df=m15_df,
            h1_df=h1_df,
            update_state=True,
        )

    def has_signal(
        self,
        df: pd.DataFrame,
        symbol: str = "XAUUSDm",
        *,
        m15_df: Optional[pd.DataFrame] = None,
        h1_df: Optional[pd.DataFrame] = None,
    ) -> bool:
        """Read-only signal check that NEVER mutates cooldown or daily counters."""
        report = self._analyze_core(
            df,
            symbol=symbol,
            m15_df=m15_df,
            h1_df=h1_df,
            update_state=False,
        )
        return bool(report.valid and report.direction in {"BUY", "SELL"})

    def get_manager_report(
        self,
        df: pd.DataFrame,
        symbol: str = "XAUUSDm",
        *,
        m15_df: Optional[pd.DataFrame] = None,
        h1_df: Optional[pd.DataFrame] = None,
    ) -> Dict[str, Any]:
        """Manager-ready dictionary payload for SystemManager / CEOManager."""
        report = self.analyze(df, symbol=symbol, m15_df=m15_df, h1_df=h1_df)
        return {
            "department": "SR_SHIFT",
            "status": "SIGNAL" if report.valid else "ANALYSIS",
            "report": report.to_dict(),
        }
