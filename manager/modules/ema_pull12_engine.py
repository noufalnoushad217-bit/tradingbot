"""
NOUFAL TRADING SYSTEM
PURE-RULE EMA 12 / EMA 200 PULLBACK ENGINE (EMA_PULL12)
SETUP 4 BTC ENGINE (R2M_BTCUSDm) + STANDALONE XAU PROFILE (R2A_XAUUSDm)

Role:
    Provide a deterministic, pure-rule multi-timeframe EMA 12 / EMA 200
    pullback continuation module alongside AMD, SMC, and SR_SHIFT engines,
    with NO scoring system and strict zero-look-ahead causality.

Core Rules:
    - Strictly causal higher-timeframe EMA alignment:
        * Only completed M15 and H1 candles whose full close time is
          <= the current closed M5 candle's close time are visible.
        * H1 trend gate:
            BUY  -> H1 EMA12 > H1 EMA200 AND H1 Close > H1 EMA200
            SELL -> H1 EMA12 < H1 EMA200 AND H1 Close < H1 EMA200
    - Per-symbol pure-rule profiles:
        * BTCUSDm (R2M_BTCUSDm — Setup 4 primary BTC profile):
            - Mode: M15 EMA12 pullback with M5 displacement trigger.
            - M15 EMA12 > M15 EMA200 (BUY) or < (SELL).
            - Price pulls back to touch M15 EMA12 (within 0.25 * ATR_M5)
              during the last 6 closed M5 bars.
            - M5 displacement candle (body >= 40% of range) closes above
              M5 EMA12, M15 EMA12, M15 EMA200, and the prior M5 bar high
              (mirror for SELL).
            - Fixed 3.0R target (no early breakeven).
            - Max 4 trades/day, 6-bar cooldown, London/NY 07:00-19:59 UTC.
        * XAUUSDm (R2A_XAUUSDm — optional standalone EMA profile):
            - Mode: M5 EMA12 pullback in M5 EMA200 + H1 EMA12/200 trend.
            - M5 EMA12 > M5 EMA200, pullback touches M5 EMA12 within last
              6 closed M5 bars without closing below M5 EMA200, displacement
              close above M5 EMA12 & prior M5 bar high (mirror for SELL).
            - 3.0R target + move SL to breakeven at +1.2R (no trailing).
            - Max 4 trades/day, max 2 SLs/day, 6-bar cooldown, 07:00-19:59 UTC.
    - Structural SL:
        * Pullback swing extreme +/- 0.5 * ATR_M5, strictly gated to
          [1.2 * ATR_M5, 4.5 * ATR_M5] to avoid micro-stop spread drag and
          over-extended chasing.

IMPORTANT:
    - Pure boolean rules only — NO scoring system.
    - Strictly causal — ZERO look-ahead bias.
    - Does NOT place MT5 orders; only analyzes and reports to CEO Manager.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Any, Dict, List, Optional, Tuple
import math
import threading

import numpy as np
import pandas as pd


# ============================================================
# CONFIGURATION & PER-SYMBOL PROFILES
# ============================================================

@dataclass
class EMASymbolProfile:
    """Deterministic pure-rule profile for a single symbol (NO scoring)."""

    profile_name: str
    mode: str = "m15_pull12"              # "m15_pull12" | "pull12"
    session_start_utc: int = 7            # inclusive UTC hour (London/NY)
    session_end_utc: int = 20             # exclusive UTC hour (07:00-19:59 UTC)
    min_body_ratio: float = 0.40          # displacement candle body/range
    pullback_lookback: int = 6            # closed M5 bars to check EMA12 tap
    pullback_pad_atr: float = 0.25        # touch tolerance around EMA12
    sl_pad_atr: float = 0.50              # buffer beyond pullback swing extreme
    min_sl_atr: float = 1.20              # minimum SL distance (blocks micro-stops)
    max_sl_atr: float = 4.50              # maximum SL distance (blocks chasing)
    rr_target: float = 3.0                # fixed RR target
    be_trigger_r: float = 0.0             # 0.0 = fixed SL/TP; 1.2 = BE at +1.2R
    cooldown_bars: int = 6                # minimum M5 bars between signals
    max_trades_per_day: int = 4           # daily UTC trade cap
    max_daily_losses: int = 0             # 0 = disabled; 2 = max 2 SLs/day


def default_ema_pull12_profiles() -> Dict[str, EMASymbolProfile]:
    """Verified pure-rule EMA 12 / EMA 200 profiles from scratch research."""
    return {
        "BTCUSDm": EMASymbolProfile(
            profile_name="R2M_BTCUSDm",
            mode="m15_pull12",
            session_start_utc=7,
            session_end_utc=20,
            min_body_ratio=0.40,
            pullback_lookback=6,
            pullback_pad_atr=0.25,
            sl_pad_atr=0.50,
            min_sl_atr=1.20,
            max_sl_atr=4.50,
            rr_target=3.0,
            be_trigger_r=0.0,
            cooldown_bars=6,
            max_trades_per_day=4,
            max_daily_losses=0,
        ),
        "XAUUSDm": EMASymbolProfile(
            profile_name="R2A_XAUUSDm",
            mode="pull12",
            session_start_utc=7,
            session_end_utc=20,
            min_body_ratio=0.40,
            pullback_lookback=6,
            pullback_pad_atr=0.25,
            sl_pad_atr=0.50,
            min_sl_atr=1.20,
            max_sl_atr=4.50,
            rr_target=3.0,
            be_trigger_r=1.2,
            cooldown_bars=6,
            max_trades_per_day=4,
            max_daily_losses=2,
        ),
    }


@dataclass
class EMAPull12Config:
    """Engine-wide settings for the pure-rule EMA 12 / EMA 200 engine."""

    ema_fast_period: int = 12
    ema_slow_period: int = 200
    atr_period: int = 14
    min_m5_bars: int = 220
    min_m15_bars: int = 205
    min_h1_bars: int = 205
    m5_bar_minutes: int = 5
    m15_bar_minutes: int = 15
    h1_bar_minutes: int = 60
    profiles: Dict[str, EMASymbolProfile] = field(
        default_factory=default_ema_pull12_profiles
    )


# ============================================================
# REPORT SCHEMA (COMPATIBLE WITH CEOManager & SystemManager)
# ============================================================

@dataclass
class EMAPull12Report:
    """Structured analysis report emitted by EMAPull12Engine."""

    symbol: str = ""
    timestamp: Any = None
    profile: str = ""

    valid: bool = False
    direction: Optional[str] = None
    setup_type: Optional[str] = None  # "M15_EMA12_PULLBACK" | "M5_EMA12_PULLBACK"

    # Pure boolean architecture marker: NO scoring system.
    # Binary confidence (100 on rule pass, 0 otherwise) solely for CEO schema.
    uses_scoring_system: bool = False
    rule_pass: bool = False
    confidence: int = 0

    entry: Optional[float] = None
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    take_profit: Optional[float] = None
    risk_reward: Optional[float] = None
    be_trigger_r: float = 0.0

    ema_aligned: bool = False
    pullback_touched: bool = False
    h1_trend: str = "NEUTRAL"
    m15_trend: str = "NEUTRAL"
    ema12: Optional[float] = None
    ema200: Optional[float] = None
    m15_ema12: Optional[float] = None
    m15_ema200: Optional[float] = None
    h1_ema12: Optional[float] = None
    h1_ema200: Optional[float] = None
    atr_m5: Optional[float] = None

    trades_today: int = 0
    losses_today: int = 0
    reasons: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ============================================================
# STRICTLY CAUSAL MATH HELPERS
# ============================================================

def _parse_utc_ns(series: pd.Series) -> np.ndarray:
    """Convert a time column into UTC int64 nanoseconds cleanly (pandas 2/3 safe)."""
    if pd.api.types.is_numeric_dtype(series):
        arr = pd.to_numeric(series, errors="coerce")
        med = float(np.nanmedian(arr.to_numpy(dtype=np.float64)))
        if med > 1e17:
            dt = pd.to_datetime(arr, unit="ns", utc=True, errors="coerce")
        elif med > 1e14:
            dt = pd.to_datetime(arr, unit="us", utc=True, errors="coerce")
        elif med > 1e11:
            dt = pd.to_datetime(arr, unit="ms", utc=True, errors="coerce")
        else:
            dt = pd.to_datetime(arr, unit="s", utc=True, errors="coerce")
    else:
        dt = pd.to_datetime(series, utc=True, errors="coerce")
    return dt.dt.as_unit("ns").astype("int64").to_numpy()


def _normalize_ohlc_frame(df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    """Return a clean, sorted, finite OHLC DataFrame with UTC int64 `_time_ns`."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None
    required = {"open", "high", "low", "close"}
    if not required.issubset(df.columns):
        return None

    work = df.copy()
    if "time" in work.columns:
        t_ns = _parse_utc_ns(work["time"])
    elif isinstance(work.index, pd.DatetimeIndex):
        t_ns = _parse_utc_ns(pd.Series(work.index, index=work.index))
    else:
        return None

    for col in ("open", "high", "low", "close"):
        work[col] = pd.to_numeric(work[col], errors="coerce")

    work["_time_ns"] = t_ns
    valid_mask = (
        (work["_time_ns"] > 0)
        & np.isfinite(work["open"].to_numpy(dtype=np.float64))
        & np.isfinite(work["high"].to_numpy(dtype=np.float64))
        & np.isfinite(work["low"].to_numpy(dtype=np.float64))
        & np.isfinite(work["close"].to_numpy(dtype=np.float64))
    )
    work = work.loc[valid_mask]
    if work.empty:
        return None

    work = (
        work.sort_values("_time_ns")
        .drop_duplicates(subset=["_time_ns"], keep="last")
        .reset_index(drop=True)
    )
    return work


def _resample_completed_tf_from_m5(
    m5: pd.DataFrame,
    tf_minutes: int,
    cutoff_close_ns: int,
) -> pd.DataFrame:
    """Strictly causal fallback: build completed M15/H1 bars from closed M5 bars."""
    tf_ns = int(tf_minutes * 60 * 1_000_000_000)
    buckets = (m5["_time_ns"].to_numpy(dtype=np.int64) // tf_ns) * tf_ns
    tmp = pd.DataFrame(
        {
            "_bucket": buckets,
            "open": m5["open"].to_numpy(dtype=np.float64),
            "high": m5["high"].to_numpy(dtype=np.float64),
            "low": m5["low"].to_numpy(dtype=np.float64),
            "close": m5["close"].to_numpy(dtype=np.float64),
        }
    )
    agg = (
        tmp.groupby("_bucket", sort=True)
        .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
        .reset_index()
        .rename(columns={"_bucket": "_time_ns"})
    )
    agg = agg.loc[(agg["_time_ns"] + tf_ns) <= cutoff_close_ns].reset_index(drop=True)
    return agg


def _wilder_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < period or period <= 0:
        return out
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        hl = high[i] - low[i]
        hc = abs(high[i] - close[i - 1])
        lc = abs(low[i] - close[i - 1])
        tr[i] = max(hl, hc, lc)
    out[period - 1] = float(np.mean(tr[:period]))
    alpha = 1.0 / period
    for i in range(period, n):
        out[i] = out[i - 1] * (1.0 - alpha) + tr[i] * alpha
    return out


def _ema(values: np.ndarray, period: int) -> np.ndarray:
    n = len(values)
    out = np.empty(n, dtype=np.float64)
    if n == 0:
        return out
    out[0] = float(values[0])
    k = 2.0 / (period + 1.0)
    for i in range(1, n):
        out[i] = float(values[i]) * k + out[i - 1] * (1.0 - k)
    return out


# ============================================================
# MAIN PURE-RULE EMA 12 / EMA 200 ENGINE
# ============================================================

class EMAPull12Engine:
    """Deterministic pure-rule EMA 12 / EMA 200 pullback engine (NO scoring)."""

    def __init__(self, config: Optional[EMAPull12Config] = None) -> None:
        self.cfg = config or EMAPull12Config()
        self._lock = threading.Lock()
        self._state: Dict[str, Dict[str, Any]] = {}

    def get_profile(self, symbol: str) -> EMASymbolProfile:
        sym = str(symbol or "").strip()
        if sym in self.cfg.profiles:
            return self.cfg.profiles[sym]
        upper = sym.upper()
        for k, v in self.cfg.profiles.items():
            if k.upper() == upper:
                return v
        return self.cfg.profiles.get("BTCUSDm", EMASymbolProfile(profile_name="R2M_DEFAULT"))

    def get_execution_protection_overrides(self) -> Dict[str, Dict[str, Any]]:
        """Per-symbol ExecutionEngine protection overrides aligned with each profile."""
        overrides: Dict[str, Dict[str, Any]] = {}
        for sym, prof in self.cfg.profiles.items():
            if prof.be_trigger_r > 0:
                overrides[sym] = {
                    "enabled": True,
                    "breakeven_trigger_r": float(prof.be_trigger_r),
                    "trailing_enabled": False,
                    "tp_r_multiple": float(prof.rr_target),
                }
            else:
                overrides[sym] = {
                    "enabled": False,
                    "tp_r_multiple": float(prof.rr_target),
                }
        return overrides

    def reset_state(self, symbol: Optional[str] = None) -> None:
        """Reset cooldown and daily tracking state (useful between backtest runs)."""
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
        """Synchronize daily executed trade/loss counts (e.g. from MT5 history)."""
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
        """Record a closed trade outcome so daily SL caps stay exact."""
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

    def _analyze_core(
        self,
        df: pd.DataFrame,
        symbol: str = "BTCUSDm",
        *,
        m15_df: Optional[pd.DataFrame] = None,
        h1_df: Optional[pd.DataFrame] = None,
        update_state: bool = True,
    ) -> EMAPull12Report:
        profile = self.get_profile(symbol)
        report = EMAPull12Report(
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
        m15_ns = int(self.cfg.m15_bar_minutes * 60 * 1_000_000_000)
        h1_ns = int(self.cfg.h1_bar_minutes * 60 * 1_000_000_000)

        times_ns = m5["_time_ns"].to_numpy(dtype=np.int64)
        close_times_ns = times_ns + m5_ns
        last_time_ns = int(times_ns[-1])
        cutoff_close_ns = int(close_times_ns[-1])
        last_ts = pd.Timestamp(last_time_ns, unit="ns", tz="UTC")
        report.timestamp = last_ts.isoformat()

        day_ns = 86400 * 1_000_000_000
        day_id = int(last_time_ns // day_ns)
        hour_utc = int(last_ts.hour)

        # Work on an isolated copy of symbol state so read-only calls never mutate
        with self._lock:
            st = dict(self._get_symbol_state(symbol, day_id))

        report.trades_today = int(st["trades_today"])
        report.losses_today = int(st["losses_today"])

        # 1. Pure boolean daily risk, cooldown & session gates
        if st["trades_today"] >= profile.max_trades_per_day:
            report.reasons.append(
                f"Daily trade limit reached ({st['trades_today']}/{profile.max_trades_per_day})."
            )
            return report

        if profile.max_daily_losses > 0 and st["losses_today"] >= profile.max_daily_losses:
            report.reasons.append(
                f"Daily loss limit reached ({st['losses_today']}/{profile.max_daily_losses})."
            )
            return report

        last_sig_ns = st["last_signal_ns"]
        if last_sig_ns is not None and last_time_ns > int(last_sig_ns):
            bars_since = (last_time_ns - int(last_sig_ns)) / float(m5_ns)
            if bars_since < profile.cooldown_bars:
                report.reasons.append(
                    f"Cooldown active ({bars_since:.1f} < {profile.cooldown_bars} M5 bars since last signal)."
                )
                return report

        if not (profile.session_start_utc <= hour_utc < profile.session_end_utc):
            report.reasons.append(
                f"Outside active London/NY session ({hour_utc:02d}:00 UTC; allowed {profile.session_start_utc:02d}:00-{profile.session_end_utc:02d}:00 UTC)."
            )
            return report

        # 2. Strictly causal M5 EMA 12 / EMA 200 & ATR
        o = m5["open"].to_numpy(dtype=np.float64)
        h = m5["high"].to_numpy(dtype=np.float64)
        l = m5["low"].to_numpy(dtype=np.float64)
        c = m5["close"].to_numpy(dtype=np.float64)
        n = len(c)

        atr_arr = _wilder_atr(h, l, c, self.cfg.atr_period)
        a = float(atr_arr[-1])
        if not (math.isfinite(a) and a > 0):
            report.reasons.append("M5 ATR is unavailable or non-positive.")
            return report

        e12 = _ema(c, self.cfg.ema_fast_period)
        e200 = _ema(c, self.cfg.ema_slow_period)
        report.atr_m5 = a
        report.ema12 = float(e12[-1])
        report.ema200 = float(e200[-1])

        # Displacement candle check on latest closed M5 bar
        i = n - 1
        rng = float(h[i] - l[i])
        body = abs(float(c[i] - o[i]))
        if rng <= 0 or (body / rng) < profile.min_body_ratio:
            report.reasons.append(
                f"Latest closed M5 candle failed displacement body check (< {int(profile.min_body_ratio * 100)}%)."
            )
            return report

        is_bull_bar = bool(c[i] > o[i])
        is_bear_bar = bool(c[i] < o[i])
        if not (is_bull_bar or is_bear_bar):
            report.reasons.append("Latest closed M5 candle is neutral (doji).")
            return report

        # 3. Strictly causal H1 EMA 12 / EMA 200 trend gate
        h1_norm = _normalize_ohlc_frame(h1_df) if h1_df is not None else None
        if h1_norm is not None:
            h1_t = h1_norm["_time_ns"].to_numpy(dtype=np.int64)
            h1 = h1_norm.loc[(h1_t + h1_ns) <= cutoff_close_ns].reset_index(drop=True)
        else:
            h1 = _resample_completed_tf_from_m5(m5, self.cfg.h1_bar_minutes, cutoff_close_ns)

        if len(h1) < self.cfg.min_h1_bars:
            report.reasons.append(
                f"Insufficient completed H1 history for EMA 200 (have {len(h1)}, need >= {self.cfg.min_h1_bars})."
            )
            return report

        h1_c = h1["close"].to_numpy(dtype=np.float64)
        h1_e12 = _ema(h1_c, self.cfg.ema_fast_period)
        h1_e200 = _ema(h1_c, self.cfg.ema_slow_period)
        h1_last_c = float(h1_c[-1])
        h1_last_12 = float(h1_e12[-1])
        h1_last_200 = float(h1_e200[-1])
        report.h1_ema12 = h1_last_12
        report.h1_ema200 = h1_last_200

        h1_dir = 0
        if h1_last_12 > h1_last_200 and h1_last_c > h1_last_200:
            h1_dir = 1
            report.h1_trend = "BULLISH"
        elif h1_last_12 < h1_last_200 and h1_last_c < h1_last_200:
            h1_dir = -1
            report.h1_trend = "BEARISH"
        else:
            report.h1_trend = "NEUTRAL"
            report.reasons.append("H1 EMA 12 / EMA 200 trend gate is neutral.")
            return report

        # 4. Strictly causal M15 EMA 12 / EMA 200 (required for m15_pull12, informative for pull12)
        m15_norm = _normalize_ohlc_frame(m15_df) if m15_df is not None else None
        if m15_norm is not None:
            m15_t = m15_norm["_time_ns"].to_numpy(dtype=np.int64)
            m15 = m15_norm.loc[(m15_t + m15_ns) <= cutoff_close_ns].reset_index(drop=True)
        else:
            m15 = _resample_completed_tf_from_m5(m5, self.cfg.m15_bar_minutes, cutoff_close_ns)

        m15_e12_aligned: Optional[np.ndarray] = None
        m15_e200_aligned: Optional[np.ndarray] = None
        if len(m15) >= self.cfg.min_m15_bars:
            m15_c = m15["close"].to_numpy(dtype=np.float64)
            m15_ct = m15["_time_ns"].to_numpy(dtype=np.int64) + m15_ns
            m15_e12_raw = _ema(m15_c, self.cfg.ema_fast_period)
            m15_e200_raw = _ema(m15_c, self.cfg.ema_slow_period)
            m15_idx = np.searchsorted(m15_ct, close_times_ns, side="right") - 1
            m15_e12_aligned = np.full(n, np.nan, dtype=np.float64)
            m15_e200_aligned = np.full(n, np.nan, dtype=np.float64)
            ok = m15_idx >= self.cfg.ema_slow_period
            m15_e12_aligned[ok] = m15_e12_raw[m15_idx[ok]]
            m15_e200_aligned[ok] = m15_e200_raw[m15_idx[ok]]
            if math.isfinite(m15_e12_aligned[-1]) and math.isfinite(m15_e200_aligned[-1]):
                report.m15_ema12 = float(m15_e12_aligned[-1])
                report.m15_ema200 = float(m15_e200_aligned[-1])
                if report.m15_ema12 > report.m15_ema200:
                    report.m15_trend = "BULLISH"
                elif report.m15_ema12 < report.m15_ema200:
                    report.m15_trend = "BEARISH"

        # 5. Pure-rule pullback & displacement trigger
        pad = profile.pullback_pad_atr * a
        lb_start = max(0, i - profile.pullback_lookback)
        direction: Optional[str] = None
        setup_type: Optional[str] = None
        sl_price = math.nan

        if profile.mode == "m15_pull12":
            if m15_e12_aligned is None or m15_e200_aligned is None:
                report.reasons.append(
                    f"Insufficient completed M15 history for EMA 200 (have {len(m15)}, need >= {self.cfg.min_m15_bars})."
                )
                return report
            m15_12_now = float(m15_e12_aligned[i])
            m15_200_now = float(m15_e200_aligned[i])
            if not (math.isfinite(m15_12_now) and math.isfinite(m15_200_now)):
                report.reasons.append("Causal M15 EMA 12 / EMA 200 not yet warmed up.")
                return report

            if (
                h1_dir == 1
                and is_bull_bar
                and m15_12_now > m15_200_now
                and c[i] > e12[i]
                and c[i] > m15_12_now
                and c[i] > m15_200_now
                and c[i] > h[i - 1]
            ):
                report.ema_aligned = True
                touched = False
                pb_low = float(l[i])
                for k in range(lb_start, i + 1):
                    if math.isfinite(m15_e12_aligned[k]) and l[k] <= m15_e12_aligned[k] + pad:
                        touched = True
                    if l[k] < pb_low:
                        pb_low = float(l[k])
                report.pullback_touched = touched
                if touched:
                    direction = "BUY"
                    setup_type = "M15_EMA12_PULLBACK"
                    sl_price = pb_low - profile.sl_pad_atr * a
            elif (
                h1_dir == -1
                and is_bear_bar
                and m15_12_now < m15_200_now
                and c[i] < e12[i]
                and c[i] < m15_12_now
                and c[i] < m15_200_now
                and c[i] < l[i - 1]
            ):
                report.ema_aligned = True
                touched = False
                pb_high = float(h[i])
                for k in range(lb_start, i + 1):
                    if math.isfinite(m15_e12_aligned[k]) and h[k] >= m15_e12_aligned[k] - pad:
                        touched = True
                    if h[k] > pb_high:
                        pb_high = float(h[k])
                report.pullback_touched = touched
                if touched:
                    direction = "SELL"
                    setup_type = "M15_EMA12_PULLBACK"
                    sl_price = pb_high + profile.sl_pad_atr * a
        else:
            # mode == "pull12" (M5 EMA12 pullback in M5 EMA200 + H1 EMA12/200 trend)
            if (
                h1_dir == 1
                and is_bull_bar
                and e12[i] > e200[i]
                and c[i] > e12[i]
                and c[i] > e200[i]
                and c[i] > h[i - 1]
            ):
                report.ema_aligned = True
                touched = False
                below_200 = False
                pb_low = float(l[i])
                for k in range(lb_start, i + 1):
                    if l[k] <= e12[k] + pad:
                        touched = True
                    if c[k] < e200[k]:
                        below_200 = True
                    if l[k] < pb_low:
                        pb_low = float(l[k])
                report.pullback_touched = touched and not below_200
                if touched and not below_200:
                    direction = "BUY"
                    setup_type = "M5_EMA12_PULLBACK"
                    sl_price = pb_low - profile.sl_pad_atr * a
            elif (
                h1_dir == -1
                and is_bear_bar
                and e12[i] < e200[i]
                and c[i] < e12[i]
                and c[i] < e200[i]
                and c[i] < l[i - 1]
            ):
                report.ema_aligned = True
                touched = False
                above_200 = False
                pb_high = float(h[i])
                for k in range(lb_start, i + 1):
                    if h[k] >= e12[k] - pad:
                        touched = True
                    if c[k] > e200[k]:
                        above_200 = True
                    if h[k] > pb_high:
                        pb_high = float(h[k])
                report.pullback_touched = touched and not above_200
                if touched and not above_200:
                    direction = "SELL"
                    setup_type = "M5_EMA12_PULLBACK"
                    sl_price = pb_high + profile.sl_pad_atr * a

        if direction is None or not math.isfinite(sl_price):
            report.reasons.append(
                f"No valid {profile.profile_name} EMA 12 / EMA 200 pullback trigger on latest closed candle."
            )
            return report

        # 6. Structural SL distance gate
        entry = float(c[i])
        dist = (entry - sl_price) if direction == "BUY" else (sl_price - entry)
        if not (profile.min_sl_atr * a <= dist <= profile.max_sl_atr * a):
            report.reasons.append(
                f"Structural SL distance ({dist / a:.2f} ATR) outside allowed [{profile.min_sl_atr}, {profile.max_sl_atr}] ATR."
            )
            return report

        tp_price = (
            entry + dist * profile.rr_target
            if direction == "BUY"
            else entry - dist * profile.rr_target
        )

        # 7. Commit state on valid signal (unless read-only has_signal())
        st["last_signal_ns"] = last_time_ns
        st["trades_today"] += 1
        if update_state:
            with self._lock:
                self._state[str(symbol or "").strip().upper()] = st

        report.valid = True
        report.rule_pass = True
        report.confidence = 100
        report.direction = direction
        report.setup_type = setup_type
        report.entry = entry
        report.stop_loss = float(sl_price)
        report.target = float(tp_price)
        report.take_profit = float(tp_price)
        report.risk_reward = float(profile.rr_target)
        report.trades_today = int(st["trades_today"])
        report.losses_today = int(st["losses_today"])
        report.reasons.extend(
            [
                f"Profile {profile.profile_name} ({setup_type}) — pure boolean EMA 12/200 rules passed (no scoring).",
                f"H1 trend={report.h1_trend} (EMA12={report.h1_ema12:.2f}, EMA200={report.h1_ema200:.2f}) | M15 trend={report.m15_trend}.",
                f"Displacement {direction} bar (body={(body / rng) * 100:.1f}%) reclaimed EMA12 after pullback | SL={dist / a:.2f} ATR | RR={profile.rr_target:.1f}R | BE={profile.be_trigger_r:.1f}R.",
            ]
        )
        return report

    # ========================================================
    # PUBLIC ENTRY POINTS (MATCHING AMD / SMC / SR_SHIFT)
    # ========================================================

    def analyze(
        self,
        df: pd.DataFrame,
        symbol: str = "BTCUSDm",
        *,
        m15_df: Optional[pd.DataFrame] = None,
        h1_df: Optional[pd.DataFrame] = None,
    ) -> EMAPull12Report:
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
        symbol: str = "BTCUSDm",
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
        symbol: str = "BTCUSDm",
        *,
        m15_df: Optional[pd.DataFrame] = None,
        h1_df: Optional[pd.DataFrame] = None,
    ) -> Dict[str, Any]:
        """Manager-ready dictionary payload for SystemManager / CEOManager."""
        report = self.analyze(df, symbol=symbol, m15_df=m15_df, h1_df=h1_df)
        return {
            "department": "EMA_PULL12",
            "status": "SIGNAL" if report.valid else "ANALYSIS",
            "report": report.to_dict(),
        }
