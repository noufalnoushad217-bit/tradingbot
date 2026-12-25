"""Historical, signal-only backtest for the existing AMD and SMC engines.

Run from the tradingbot project root:
    py manager/backtest_engine.py

This script reads historical MT5 candles and never sends trade orders.
Results are estimates from OHLC candles; same-candle TP/SL collisions are
reported as AMBIGUOUS rather than assumed to be wins.
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import uuid
from dataclasses import dataclass, asdict, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd

# Allows `py manager/backtest_engine.py` from the project root or manager/.
MANAGER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = MANAGER_DIR.parent
PROJECT_DIR = MANAGER_DIR  # Preserved alias for backwards compatibility.
DEFAULT_CSV_PATH = MANAGER_DIR / "backtest_trades.csv"

for _path in (str(MANAGER_DIR), str(PROJECT_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

try:
    from modules.amd_engine import AMDEngine
    from modules.smc_engine import SMCEngine
    from modules.sr_structure_shift_engine import SRStructureShiftEngine
    from modules.ema_pull12_engine import EMAPull12Engine
except Exception as exc:
    raise SystemExit(
        "Could not import the existing AMD/SMC/SR_SHIFT/EMA_PULL12 engines. Run this from the "
        f"project root and check manager/modules. Details: {exc}"
    )


# ------------------------- USER SETTINGS -------------------------
SYMBOL = "XAUUSDm"
TIMEFRAME_NAME = "M5"
BARS_TO_FETCH = 5000       # Change later if you want a longer history.
MIN_WARMUP_BARS = 120      # Enough history for the current engines' lookbacks.
MAX_HOLD_BARS = 120        # Mark trades still open after this as OPEN.
LOT_SIZE = 0.01            # Informational only; P/L is reported in price/R units.
# -----------------------------------------------------------------


@dataclass
class TradeResult:
    strategy: str
    signal_time: str
    entry_time: str
    direction: str
    signal_entry: float
    entry: float
    stop_loss: float
    take_profit: float
    outcome: str
    exit_time: str | None
    exit_price: float | None
    pnl_price: float | None
    r_multiple: float | None
    bars_held: int
    confidence: float
    note: str = ""


def _time_text(value: Any) -> str:
    try:
        return pd.Timestamp(value).isoformat()
    except Exception:
        return str(value)


def fetch_mt5_timeframe_data(
    symbol: str,
    timeframe_name: str = "M5",
    bars: int = BARS_TO_FETCH,
) -> pd.DataFrame:
    """Fetch closed MT5 candles for any supported timeframe without touching active sessions."""
    try:
        import MetaTrader5 as mt5
    except ImportError as exc:
        raise RuntimeError(
            "MetaTrader5 Python package is missing. Install it in the same "
            "Python environment used by VS Code: py -m pip install MetaTrader5 pandas"
        ) from exc

    tf_map = {
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "H1": mt5.TIMEFRAME_H1,
    }
    tf_key = str(timeframe_name or "M5").strip().upper()
    if tf_key not in tf_map:
        raise ValueError(f"Unsupported timeframe: {timeframe_name}")

    initialized_here = False
    if mt5.terminal_info() is None:
        if not mt5.initialize():
            code, message = mt5.last_error()
            raise RuntimeError(
                f"MT5 initialize failed ({code}: {message}). Open the MT5 terminal, "
                "log in to your demo account, and enable Algo Trading if required."
            )
        initialized_here = True

    try:
        symbol_info = mt5.symbol_info(symbol)
        if symbol_info is None:
            raise RuntimeError(
                f"MT5 symbol {symbol!r} was not found. Check the exact broker symbol name."
            )
        if not symbol_info.visible and not mt5.symbol_select(symbol, True):
            raise RuntimeError(f"Could not select MT5 symbol {symbol!r}.")

        # Start at position 1: exclude the currently forming candle.
        rates = mt5.copy_rates_from_pos(symbol, tf_map[tf_key], 1, int(bars))
        if rates is None or len(rates) == 0:
            raise RuntimeError(
                f"MT5 returned no historical {tf_key} candles for {symbol}. Open its chart "
                "and load history, then retry."
            )
        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
        needed = ["time", "open", "high", "low", "close"]
        df = df[needed].dropna().drop_duplicates(subset=["time"]).sort_values("time")
        df = df.reset_index(drop=True)
        return df
    finally:
        if initialized_here:
            mt5.shutdown()


def fetch_mt5_data() -> pd.DataFrame:
    df = fetch_mt5_timeframe_data(SYMBOL, TIMEFRAME_NAME, BARS_TO_FETCH)
    if len(df) < MIN_WARMUP_BARS + 5:
        raise RuntimeError(
            f"Only {len(df)} candles loaded; need at least {MIN_WARMUP_BARS + 5}. "
            "Load more MT5 chart history and retry."
        )
    return df


def _get_report(engine: Any, prefix: pd.DataFrame, symbol: str) -> Any:
    # Existing engines expect OHLC and use the final row as the signal candle.
    return engine.analyze(prefix, symbol=symbol)


def run_strategy(
    name: str,
    engine_factory: Callable[[], Any],
    data: pd.DataFrame,
) -> list[TradeResult]:
    trades: list[TradeResult] = []
    last_exit_index = -1
    n = len(data)
    engine = engine_factory()

    # Each signal is calculated only from candles up to and including that
    # closed signal candle. Entry is assumed at the NEXT candle's open, and
    # no overlapping concurrent trade is opened until strictly after exit_i.
    for signal_i in range(MIN_WARMUP_BARS, n - 1):
        if signal_i <= last_exit_index:
            continue

        if signal_i == MIN_WARMUP_BARS or signal_i % 500 == 0:
            print(f"[INFO] {name} scanning candle {signal_i}/{n - 1}...", flush=True)

        prefix = data.iloc[: signal_i + 1]
        try:
            report = _get_report(engine, prefix, SYMBOL)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            print(f"[WARN] {name} skipped candle {_time_text(data.iloc[signal_i]['time'])}: {exc}")
            continue

        if not bool(getattr(report, "valid", False)):
            continue
        direction = str(getattr(report, "direction", "") or "").upper()
        if direction not in {"BUY", "SELL"}:
            continue

        signal_entry = getattr(report, "entry", None)
        sl0 = getattr(report, "stop_loss", None)
        tp0 = getattr(report, "target", None)
        try:
            signal_entry, sl0, tp0 = float(signal_entry), float(sl0), float(tp0)
        except (TypeError, ValueError):
            continue
        if not (
            math.isfinite(signal_entry)
            and math.isfinite(sl0)
            and math.isfinite(tp0)
        ):
            continue

        if direction == "BUY":
            if not (sl0 < signal_entry < tp0):
                continue
        else:
            if not (tp0 < signal_entry < sl0):
                continue

        entry_i = signal_i + 1
        entry_bar = data.iloc[entry_i]
        try:
            entry = float(entry_bar["open"])
        except (TypeError, ValueError):
            continue
        if not math.isfinite(entry):
            continue

        # Evaluate the signal's actual stop-loss and take-profit prices rather
        # than shifting them around entry_bar["open"]. If the next-bar open has
        # already gapped past SL or TP, skip entering an invalidated setup.
        stop_loss = sl0
        take_profit = tp0
        if direction == "BUY":
            if not (stop_loss < entry < take_profit):
                continue
            risk = entry - stop_loss
        else:
            if not (take_profit < entry < stop_loss):
                continue
            risk = stop_loss - entry

        if risk <= 0 or not math.isfinite(risk):
            continue

        outcome = "OPEN"
        exit_time = None
        exit_price = None
        pnl_price = None
        r_multiple = None
        bars_held = 0
        note = "No SL/TP hit within the configured holding window."
        end_i = min(n - 1, entry_i + MAX_HOLD_BARS - 1)
        exit_i = end_i

        for j in range(entry_i, end_i + 1):
            bar = data.iloc[j]
            high, low = float(bar["high"]), float(bar["low"])
            if not (math.isfinite(high) and math.isfinite(low)):
                continue
            bars_held = j - entry_i + 1
            if direction == "BUY":
                hit_sl = low <= stop_loss
                hit_tp = high >= take_profit
            else:
                hit_sl = high >= stop_loss
                hit_tp = low <= take_profit

            if hit_sl and hit_tp:
                outcome = "AMBIGUOUS"
                exit_i = j
                exit_time = _time_text(bar["time"])
                note = "Both SL and TP were inside the same OHLC candle; intrabar order is unknown."
                break
            if hit_sl:
                outcome, exit_i, exit_time, exit_price = (
                    "SL",
                    j,
                    _time_text(bar["time"]),
                    stop_loss,
                )
                pnl_price = (exit_price - entry) if direction == "BUY" else (entry - exit_price)
                r_multiple = pnl_price / risk
                note = "Stop-loss hit at actual signal SL. Costs/slippage are not included."
                break
            if hit_tp:
                outcome, exit_i, exit_time, exit_price = (
                    "TP",
                    j,
                    _time_text(bar["time"]),
                    take_profit,
                )
                pnl_price = (exit_price - entry) if direction == "BUY" else (entry - exit_price)
                r_multiple = pnl_price / risk
                note = "Take-profit hit at actual signal TP. Costs/slippage are not included."
                break

        if outcome == "OPEN" and end_i == n - 1:
            note = "Data ended before SL/TP; result is unresolved, not counted as a win/loss."

        trades.append(TradeResult(
            strategy=name,
            signal_time=_time_text(data.iloc[signal_i]["time"]),
            entry_time=_time_text(entry_bar["time"]),
            direction=direction,
            signal_entry=signal_entry,
            entry=entry,
            stop_loss=stop_loss,
            take_profit=take_profit,
            outcome=outcome,
            exit_time=exit_time,
            exit_price=exit_price,
            pnl_price=pnl_price,
            r_multiple=r_multiple,
            bars_held=bars_held,
            confidence=float(getattr(report, "confidence", 0) or 0),
            note=note,
        ))
        # Advance past the exit bar (or end of holding window) so trades never overlap.
        last_exit_index = exit_i

    return trades


def run_sr_shift_strategy(
    symbol: str,
    m5_data: pd.DataFrame,
    *,
    m15_data: pd.DataFrame | None = None,
    h1_data: pd.DataFrame | None = None,
    engine_factory: Callable[[], Any] = SRStructureShiftEngine,
    warmup_bars: int = 250,
) -> list[TradeResult]:
    """Run pure-rule Option A SRStructureShiftEngine causally with BE & daily loss cap support."""
    trades: list[TradeResult] = []
    n = len(m5_data)
    start_bar = max(MIN_WARMUP_BARS, min(warmup_bars, max(0, n - 2)))
    engine = engine_factory()
    if hasattr(engine, "reset_state"):
        engine.reset_state(symbol)

    # Pre-index HTF timestamps strictly for fast causal slicing (no future rows passed)
    m5_times_ns = pd.to_datetime(m5_data["time"], utc=True).dt.as_unit("ns").astype("int64").to_numpy()
    m5_ns = 5 * 60 * 1_000_000_000
    m15_close_ns = None
    if m15_data is not None and not m15_data.empty:
        m15_close_ns = (
            pd.to_datetime(m15_data["time"], utc=True).dt.as_unit("ns").astype("int64").to_numpy()
            + 15 * 60 * 1_000_000_000
        )
    h1_close_ns = None
    if h1_data is not None and not h1_data.empty:
        h1_close_ns = (
            pd.to_datetime(h1_data["time"], utc=True).dt.as_unit("ns").astype("int64").to_numpy()
            + 60 * 60 * 1_000_000_000
        )

    last_exit_index = -1
    for signal_i in range(start_bar, n - 1):
        if signal_i == start_bar or signal_i % 500 == 0:
            print(f"[INFO] SR_SHIFT ({symbol}) scanning candle {signal_i}/{n - 1}...", flush=True)

        cutoff_ns = int(m5_times_ns[signal_i]) + m5_ns
        m5_slice = m5_data.iloc[max(0, signal_i - 320) : signal_i + 1]
        m15_slice = None
        if m15_data is not None and m15_close_ns is not None:
            m15_end = int(m15_close_ns.searchsorted(cutoff_ns, side="right"))
            if m15_end > 0:
                m15_slice = m15_data.iloc[max(0, m15_end - 220) : m15_end]
        h1_slice = None
        if h1_data is not None and h1_close_ns is not None:
            h1_end = int(h1_close_ns.searchsorted(cutoff_ns, side="right"))
            if h1_end > 0:
                h1_slice = h1_data.iloc[max(0, h1_end - 600) : h1_end]

        if signal_i <= last_exit_index:
            # Continue updating causal zone-tap state while a trade is open (matches live runner)
            if hasattr(engine, "observe"):
                try:
                    engine.observe(m5_slice, symbol=symbol, m15_df=m15_slice, h1_df=h1_slice)
                except (ValueError, KeyError, IndexError, TypeError):
                    pass
            continue

        try:
            report = engine.analyze(
                m5_slice,
                symbol=symbol,
                m15_df=m15_slice,
                h1_df=h1_slice,
            )
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            print(f"[WARN] SR_SHIFT skipped candle {_time_text(m5_data.iloc[signal_i]['time'])}: {exc}")
            continue

        if not bool(getattr(report, "valid", False)):
            continue
        direction = str(getattr(report, "direction", "") or "").upper()
        if direction not in {"BUY", "SELL"}:
            continue

        try:
            signal_entry = float(getattr(report, "entry"))
            sl0 = float(getattr(report, "stop_loss"))
            tp0 = float(getattr(report, "target"))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(signal_entry) and math.isfinite(sl0) and math.isfinite(tp0)):
            continue

        entry_i = signal_i + 1
        entry_bar = m5_data.iloc[entry_i]
        try:
            entry = float(entry_bar["open"])
        except (TypeError, ValueError):
            continue
        if not math.isfinite(entry):
            continue

        stop_loss = sl0
        take_profit = tp0
        if direction == "BUY":
            if not (stop_loss < entry < take_profit):
                continue
            risk = entry - stop_loss
        else:
            if not (take_profit < entry < stop_loss):
                continue
            risk = stop_loss - entry
        if risk <= 0 or not math.isfinite(risk):
            continue

        be_trigger_r = float(getattr(report, "be_trigger_r", 0.0) or 0.0)
        cur_sl = stop_loss
        be_active = False
        best_r = 0.0

        outcome = "OPEN"
        exit_time = None
        exit_price = None
        pnl_price = None
        r_multiple = None
        bars_held = 0
        note = f"SR_SHIFT {getattr(report, 'profile', '')} ({getattr(report, 'setup_type', '')})."
        end_i = min(n - 1, entry_i + MAX_HOLD_BARS - 1)
        exit_i = end_i

        for j in range(entry_i, end_i + 1):
            bar = m5_data.iloc[j]
            high, low = float(bar["high"]), float(bar["low"])
            if not (math.isfinite(high) and math.isfinite(low)):
                continue
            bars_held = j - entry_i + 1

            if direction == "BUY":
                hit_sl = low <= cur_sl
                hit_tp = high >= take_profit
            else:
                hit_sl = high >= cur_sl
                hit_tp = low <= take_profit

            if hit_sl and hit_tp:
                if be_active:
                    outcome, exit_i, exit_time, exit_price = "BE", j, _time_text(bar["time"]), entry
                    pnl_price, r_multiple = 0.0, 0.0
                else:
                    outcome, exit_i, exit_time = "AMBIGUOUS", j, _time_text(bar["time"])
                break
            if hit_sl:
                if be_active and abs(cur_sl - entry) <= 1e-9:
                    outcome, exit_i, exit_time, exit_price = "BE", j, _time_text(bar["time"]), entry
                    pnl_price, r_multiple = 0.0, 0.0
                else:
                    outcome, exit_i, exit_time, exit_price = "SL", j, _time_text(bar["time"]), cur_sl
                    pnl_price = (exit_price - entry) if direction == "BUY" else (entry - exit_price)
                    r_multiple = pnl_price / risk
                break
            if hit_tp:
                outcome, exit_i, exit_time, exit_price = "TP", j, _time_text(bar["time"]), take_profit
                pnl_price = (exit_price - entry) if direction == "BUY" else (entry - exit_price)
                r_multiple = pnl_price / risk
                break

            # Advance breakeven stop AFTER checking current bar's SL (zero intrabar look-ahead)
            if be_trigger_r > 0 and not be_active:
                bar_r = ((high - entry) / risk) if direction == "BUY" else ((entry - low) / risk)
                if bar_r > best_r:
                    best_r = bar_r
                if best_r >= be_trigger_r:
                    cur_sl = entry
                    be_active = True

        trades.append(TradeResult(
            strategy="SR_SHIFT",
            signal_time=_time_text(m5_data.iloc[signal_i]["time"]),
            entry_time=_time_text(entry_bar["time"]),
            direction=direction,
            signal_entry=signal_entry,
            entry=entry,
            stop_loss=stop_loss,
            take_profit=take_profit,
            outcome=outcome,
            exit_time=exit_time,
            exit_price=exit_price,
            pnl_price=pnl_price,
            r_multiple=r_multiple,
            bars_held=bars_held,
            confidence=float(getattr(report, "confidence", 0) or 0),
            note=note,
        ))
        if hasattr(engine, "record_trade_outcome") and exit_time is not None:
            engine.record_trade_outcome(symbol, exit_time, outcome)
        last_exit_index = exit_i

    return trades


def run_ema_pull12_strategy(
    symbol: str,
    m5_data: pd.DataFrame,
    *,
    m15_data: pd.DataFrame | None = None,
    h1_data: pd.DataFrame | None = None,
    engine_factory: Callable[[], Any] = EMAPull12Engine,
    warmup_bars: int = 250,
) -> list[TradeResult]:
    """Run pure-rule EMA 12 / EMA 200 pullback engine causally with BE & daily cap support."""
    trades: list[TradeResult] = []
    n = len(m5_data)
    start_bar = max(MIN_WARMUP_BARS, min(warmup_bars, max(0, n - 2)))
    engine = engine_factory()
    if hasattr(engine, "reset_state"):
        engine.reset_state(symbol)

    m5_times_ns = pd.to_datetime(m5_data["time"], utc=True).dt.as_unit("ns").astype("int64").to_numpy()
    m5_ns = 5 * 60 * 1_000_000_000
    m15_close_ns = None
    if m15_data is not None and not m15_data.empty:
        m15_close_ns = (
            pd.to_datetime(m15_data["time"], utc=True).dt.as_unit("ns").astype("int64").to_numpy()
            + 15 * 60 * 1_000_000_000
        )
    h1_close_ns = None
    if h1_data is not None and not h1_data.empty:
        h1_close_ns = (
            pd.to_datetime(h1_data["time"], utc=True).dt.as_unit("ns").astype("int64").to_numpy()
            + 60 * 60 * 1_000_000_000
        )

    last_exit_index = -1
    for signal_i in range(start_bar, n - 1):
        if signal_i == start_bar or signal_i % 500 == 0:
            print(f"[INFO] EMA_PULL12 ({symbol}) scanning candle {signal_i}/{n - 1}...", flush=True)

        if signal_i <= last_exit_index:
            continue

        cutoff_ns = int(m5_times_ns[signal_i]) + m5_ns
        m5_slice = m5_data.iloc[max(0, signal_i - 500) : signal_i + 1]
        m15_slice = None
        if m15_data is not None and m15_close_ns is not None:
            m15_end = int(m15_close_ns.searchsorted(cutoff_ns, side="right"))
            if m15_end > 0:
                m15_slice = m15_data.iloc[max(0, m15_end - 500) : m15_end]
        h1_slice = None
        if h1_data is not None and h1_close_ns is not None:
            h1_end = int(h1_close_ns.searchsorted(cutoff_ns, side="right"))
            if h1_end > 0:
                h1_slice = h1_data.iloc[max(0, h1_end - 600) : h1_end]

        try:
            report = engine.analyze(
                m5_slice,
                symbol=symbol,
                m15_df=m15_slice,
                h1_df=h1_slice,
            )
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            print(f"[WARN] EMA_PULL12 skipped candle {_time_text(m5_data.iloc[signal_i]['time'])}: {exc}")
            continue

        if not bool(getattr(report, "valid", False)):
            continue
        direction = str(getattr(report, "direction", "") or "").upper()
        if direction not in {"BUY", "SELL"}:
            continue

        try:
            signal_entry = float(getattr(report, "entry"))
            sl0 = float(getattr(report, "stop_loss"))
            tp0 = float(getattr(report, "target"))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(signal_entry) and math.isfinite(sl0) and math.isfinite(tp0)):
            continue

        entry_i = signal_i + 1
        entry_bar = m5_data.iloc[entry_i]
        try:
            entry = float(entry_bar["open"])
        except (TypeError, ValueError):
            continue
        if not math.isfinite(entry):
            continue

        stop_loss = sl0
        take_profit = tp0
        if direction == "BUY":
            if not (stop_loss < entry < take_profit):
                continue
            risk = entry - stop_loss
        else:
            if not (take_profit < entry < stop_loss):
                continue
            risk = stop_loss - entry
        if risk <= 0 or not math.isfinite(risk):
            continue

        be_trigger_r = float(getattr(report, "be_trigger_r", 0.0) or 0.0)
        cur_sl = stop_loss
        be_active = False
        best_r = 0.0

        outcome = "OPEN"
        exit_time = None
        exit_price = None
        pnl_price = None
        r_multiple = None
        bars_held = 0
        note = f"EMA_PULL12 {getattr(report, 'profile', '')} ({getattr(report, 'setup_type', '')})."
        end_i = min(n - 1, entry_i + MAX_HOLD_BARS - 1)
        exit_i = end_i

        for j in range(entry_i, end_i + 1):
            bar = m5_data.iloc[j]
            high, low = float(bar["high"]), float(bar["low"])
            if not (math.isfinite(high) and math.isfinite(low)):
                continue
            bars_held = j - entry_i + 1

            if direction == "BUY":
                hit_sl = low <= cur_sl
                hit_tp = high >= take_profit
            else:
                hit_sl = high >= cur_sl
                hit_tp = low <= take_profit

            if hit_sl and hit_tp:
                if be_active:
                    outcome, exit_i, exit_time, exit_price = "BE", j, _time_text(bar["time"]), entry
                    pnl_price, r_multiple = 0.0, 0.0
                else:
                    outcome, exit_i, exit_time = "AMBIGUOUS", j, _time_text(bar["time"])
                break
            if hit_sl:
                if be_active and abs(cur_sl - entry) <= 1e-9:
                    outcome, exit_i, exit_time, exit_price = "BE", j, _time_text(bar["time"]), entry
                    pnl_price, r_multiple = 0.0, 0.0
                else:
                    outcome, exit_i, exit_time, exit_price = "SL", j, _time_text(bar["time"]), cur_sl
                    pnl_price = (exit_price - entry) if direction == "BUY" else (entry - exit_price)
                    r_multiple = pnl_price / risk
                break
            if hit_tp:
                outcome, exit_i, exit_time, exit_price = "TP", j, _time_text(bar["time"]), take_profit
                pnl_price = (exit_price - entry) if direction == "BUY" else (entry - exit_price)
                r_multiple = pnl_price / risk
                break

            if be_trigger_r > 0 and not be_active:
                bar_r = ((high - entry) / risk) if direction == "BUY" else ((entry - low) / risk)
                if bar_r > best_r:
                    best_r = bar_r
                if best_r >= be_trigger_r:
                    cur_sl = entry
                    be_active = True

        trades.append(TradeResult(
            strategy="EMA_PULL12",
            signal_time=_time_text(m5_data.iloc[signal_i]["time"]),
            entry_time=_time_text(entry_bar["time"]),
            direction=direction,
            signal_entry=signal_entry,
            entry=entry,
            stop_loss=stop_loss,
            take_profit=take_profit,
            outcome=outcome,
            exit_time=exit_time,
            exit_price=exit_price,
            pnl_price=pnl_price,
            r_multiple=r_multiple,
            bars_held=bars_held,
            confidence=float(getattr(report, "confidence", 0) or 0),
            note=note,
        ))
        if hasattr(engine, "record_trade_outcome") and exit_time is not None:
            engine.record_trade_outcome(symbol, exit_time, outcome)
        last_exit_index = exit_i

    return trades


def _max_drawdown_r(rs: list[float]) -> float:
    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    for r in rs:
        equity += r
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    return max_dd


def _normalize_outcome(value: Any) -> str:
    label = str(value or "").strip().upper().replace(" ", "_")
    if label in {"TP", "WIN", "WON", "TAKE_PROFIT", "TARGET_HIT"}:
        return "TP"
    if label in {"SL", "LOSS", "LOST", "STOP_LOSS", "STOPPED_OUT"}:
        return "SL"
    if label in {"BE", "BREAKEVEN", "BREAK_EVEN", "FLAT", "SCRATCH"}:
        return "BE"
    if label in {"AMBIGUOUS", "COLLISION", "BOTH_HIT"}:
        return "AMBIGUOUS"
    if label in {"OPEN", "UNRESOLVED", "PENDING", "UNKNOWN", ""}:
        return "OPEN"
    return label


def summarize(name: str, trades: list[TradeResult]) -> dict[str, Any]:
    wins = 0
    losses = 0
    breakeven = 0
    ambiguous = 0
    open_unresolved = 0
    resolved_rs: list[float] = []
    conservative_rs: list[float] = []
    optimistic_rs: list[float] = []

    for t in trades:
        outcome = _normalize_outcome(t.outcome)
        r_val = None
        if t.r_multiple is not None:
            try:
                parsed = float(t.r_multiple)
                if math.isfinite(parsed):
                    r_val = parsed
            except (TypeError, ValueError):
                r_val = None

        if outcome == "TP":
            wins += 1
            if r_val is not None:
                resolved_rs.append(r_val)
                conservative_rs.append(r_val)
                optimistic_rs.append(r_val)
        elif outcome == "SL":
            losses += 1
            if r_val is not None:
                resolved_rs.append(r_val)
                conservative_rs.append(r_val)
                optimistic_rs.append(r_val)
        elif outcome == "BE":
            breakeven += 1
            be_r = r_val if r_val is not None else 0.0
            resolved_rs.append(be_r)
            conservative_rs.append(be_r)
            optimistic_rs.append(be_r)
        elif outcome == "AMBIGUOUS":
            ambiguous += 1
            conservative_rs.append(-1.0)
            try:
                risk_i = abs(float(t.entry) - float(t.stop_loss))
                reward_i = abs(float(t.take_profit) - float(t.entry))
                opt_r = (
                    (reward_i / risk_i)
                    if (math.isfinite(risk_i) and risk_i > 0 and math.isfinite(reward_i))
                    else 0.0
                )
            except (TypeError, ValueError):
                opt_r = 0.0
            optimistic_rs.append(opt_r)
        else:
            open_unresolved += 1

    resolved_count = wins + losses + breakeven
    tp_sl_count = wins + losses
    resolved_plus_amb = resolved_count + ambiguous
    total_signals = len(trades)
    net_r = sum(resolved_rs)
    net_r_cons = sum(conservative_rs)
    net_r_opt = sum(optimistic_rs)

    return {
        "strategy": name,
        "signals_traded": total_signals,
        "closed_trades": resolved_count,
        "wins": wins,
        "losses": losses,
        "breakeven": breakeven,
        "win_rate_pct": (wins / resolved_count * 100.0) if resolved_count else 0.0,
        "win_rate_tp_sl_only_pct": (wins / tp_sl_count * 100.0) if tp_sl_count else 0.0,
        "ambiguous": ambiguous,
        "ambiguous_rate_pct": (ambiguous / total_signals * 100.0) if total_signals else 0.0,
        "open_unresolved": open_unresolved,
        "net_R_before_costs": net_r,
        "expectancy_R_per_closed_trade": (net_r / resolved_count) if resolved_count else 0.0,
        "max_drawdown_R_approx": _max_drawdown_r(resolved_rs),
        "win_rate_conservative_incl_ambiguous_pct": (
            (wins / resolved_plus_amb * 100.0) if resolved_plus_amb else 0.0
        ),
        "net_R_conservative_ambiguous_as_sl": net_r_cons,
        "expectancy_R_conservative": (
            (net_r_cons / resolved_plus_amb) if resolved_plus_amb else 0.0
        ),
        "max_drawdown_R_conservative": _max_drawdown_r(conservative_rs),
        "net_R_optimistic_ambiguous_as_tp": net_r_opt,
    }


def _write_trades_csv(all_trades: list[TradeResult], out_path: Path) -> None:
    columns = [f.name for f in fields(TradeResult)]
    rows = [asdict(t) for t in all_trades]
    df_out = pd.DataFrame(rows, columns=columns)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(
        f"{out_path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    )
    try:
        df_out.to_csv(tmp_path, index=False)
        os.replace(tmp_path, out_path)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def print_report(
    data: pd.DataFrame,
    all_trades: list[TradeResult],
    out_path: Path | None = None,
    strategies: tuple[str, ...] | None = None,
) -> None:
    print("\n" + "=" * 76)
    print("NOUFAL TRADING BOT | HISTORICAL BACKTEST REPORT")
    print("=" * 76)
    print(f"Symbol / timeframe : {SYMBOL} / {TIMEFRAME_NAME}")
    print(f"Closed candles     : {len(data)}")
    print(f"Data period (UTC)  : {_time_text(data.iloc[0]['time'])} to {_time_text(data.iloc[-1]['time'])}")
    print("Entry assumption   : next closed-candle open after signal (non-overlapping)")
    print("SL / TP levels     : actual signal stop-loss and take-profit prices")
    print("Execution          : BACKTEST ONLY — no orders sent")
    print("Costs              : spread/commission/slippage not included")
    print("P/L units          : R multiples and price movement; not account-currency USD")
    print("-" * 76)

    if strategies is None:
        present = {t.strategy for t in all_trades}
        ordered = [s for s in ("AMD", "SMC", "SR_SHIFT", "EMA_PULL12") if s in present]
        strategy_names = tuple(ordered) if ordered else ("AMD", "SMC")
    else:
        strategy_names = strategies

    summaries = []
    for name in strategy_names:
        subset = [t for t in all_trades if t.strategy == name]
        s = summarize(name, subset)
        summaries.append(s)

        print(f"\n{name}")
        print(f"  Signals traded                  : {s['signals_traded']}")
        print(f"  Closed trades (TP/SL/BE)        : {s['closed_trades']}")
        print(f"  Wins / Losses / Breakeven       : {s['wins']} / {s['losses']} / {s['breakeven']}")
        print(f"  Win rate (resolved TP/SL/BE)    : {s['win_rate_pct']:.2f}%")
        if s["breakeven"] > 0:
            print(f"  Win rate (TP/SL only, excl. BE) : {s['win_rate_tp_sl_only_pct']:.2f}%")
        print(f"  Ambiguous same-candle           : {s['ambiguous']} ({s['ambiguous_rate_pct']:.2f}%)")
        print(f"  Open / unresolved               : {s['open_unresolved']}")
        print(f"  Net R before costs (resolved)   : {s['net_R_before_costs']:.2f}R")
        print(f"  Expectancy (resolved)           : {s['expectancy_R_per_closed_trade']:.3f}R/trade")
        print(f"  Approx. max drawdown (resolved) : {s['max_drawdown_R_approx']:.2f}R")
        if s["ambiguous"] > 0:
            print(
                f"  Conservative (AMBIGUOUS = SL)   : win rate "
                f"{s['win_rate_conservative_incl_ambiguous_pct']:.2f}% | "
                f"net {s['net_R_conservative_ambiguous_as_sl']:.2f}R | "
                f"exp {s['expectancy_R_conservative']:.3f}R | "
                f"DD {s['max_drawdown_R_conservative']:.2f}R"
            )
            print(
                f"  AMBIGUOUS sensitivity band      : "
                f"{s['net_R_conservative_ambiguous_as_sl']:.2f}R to "
                f"{s['net_R_optimistic_ambiguous_as_tp']:.2f}R (intrabar order unknown)"
            )

    print("\nRECENT TRADE DETAILS (latest 12)")
    print("-" * 76)
    for t in all_trades[-12:]:
        pnl = f"{t.r_multiple:+.2f}R" if t.r_multiple is not None else "n/a"
        print(f"{t.strategy:3} | {t.direction:4} | {t.outcome:10} | entry={t.entry:.3f} "
              f"SL={t.stop_loss:.3f} TP={t.take_profit:.3f} | {pnl} | {t.entry_time}")

    print("\nIMPORTANT: These are historical estimates, not a promise of future performance.")
    print("Use a separate out-of-sample period and include realistic costs before drawing conclusions.")
    print("=" * 76)

    target_path = Path(out_path) if out_path is not None else DEFAULT_CSV_PATH
    _write_trades_csv(all_trades, target_path)
    print(f"Detailed trades saved to: {target_path}")


def main(argv: list[str] | None = None) -> int:
    global SYMBOL, BARS_TO_FETCH

    parser = argparse.ArgumentParser(
        description="NOUFAL historical signal-only backtest (no orders sent)."
    )
    parser.add_argument(
        "--strategy",
        choices=["amd_smc", "sr_shift", "ema_pull12", "setup4", "all"],
        default="amd_smc",
        help="Strategies to backtest (default: amd_smc).",
    )
    parser.add_argument(
        "--symbol",
        default=SYMBOL,
        help=f"MT5 symbol to backtest (default: {SYMBOL}).",
    )
    parser.add_argument(
        "--bars",
        type=int,
        default=BARS_TO_FETCH,
        help=f"Closed M5 bars to fetch (default: {BARS_TO_FETCH}).",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Optional CSV output path (defaults to manager/backtest_trades.csv).",
    )
    args = parser.parse_args(argv)
    SYMBOL = str(args.symbol)
    BARS_TO_FETCH = int(args.bars)

    print(
        f"Loading historical MT5 M5 candles for {SYMBOL} "
        f"(strategy={args.strategy}, no orders will be sent)..."
    )
    try:
        data = fetch_mt5_data()
        print(f"Loaded {len(data)} candles for {SYMBOL}.")
        all_trades: list[TradeResult] = []
        ran_strategies: list[str] = []

        if args.strategy in {"amd_smc", "all"}:
            all_trades.extend(run_strategy("AMD", AMDEngine, data))
            all_trades.extend(run_strategy("SMC", SMCEngine, data))
            ran_strategies.extend(["AMD", "SMC"])

        need_sr = args.strategy in {"sr_shift", "all"} or (
            args.strategy == "setup4" and SYMBOL.upper() != "BTCUSDM"
        )
        need_ema = args.strategy in {"ema_pull12", "all"} or (
            args.strategy == "setup4" and SYMBOL.upper() == "BTCUSDM"
        )
        if need_sr or need_ema:
            m15_bars = max(600, int(len(data) // 3) + 400)
            h1_bars = max(600, int(len(data) // 12) + 450)
            m15_df = fetch_mt5_timeframe_data(SYMBOL, "M15", m15_bars)
            h1_df = fetch_mt5_timeframe_data(SYMBOL, "H1", h1_bars)
            if need_sr:
                all_trades.extend(
                    run_sr_shift_strategy(
                        SYMBOL,
                        data,
                        m15_data=m15_df,
                        h1_data=h1_df,
                    )
                )
                ran_strategies.append("SR_SHIFT")
            if need_ema:
                all_trades.extend(
                    run_ema_pull12_strategy(
                        SYMBOL,
                        data,
                        m15_data=m15_df,
                        h1_data=h1_df,
                    )
                )
                ran_strategies.append("EMA_PULL12")

        out_path = Path(args.out) if args.out else None
        print_report(
            data,
            all_trades,
            out_path=out_path,
            strategies=tuple(ran_strategies),
        )
        return 0
    except Exception as exc:
        print(f"BACKTEST FAILED: {exc}")
        print("No trade orders were sent.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())



