"""
NOUFAL TRADING SYSTEM — SR_SHIFT DRY-RUN PAPER LEDGER

Role:
    Track CEO-approved SR_SHIFT (Option A) signals as *virtual* paper trades
    during a Demo dry-run, so the engine's real-time behaviour can be judged
    BEFORE live auto-execution is enabled.

Safety:
    - Never sends, modifies, or closes MT5 orders (read-only use of ticks).
    - Writes ONLY to its own files:
        manager/sr_shift_journal.jsonl      (append-only, every event)
        manager/sr_shift_paper_state.json   (open paper trades, restart-safe)
    - Existing historical/backtest/shadow files are never touched.

Resolution rules (mirror backtest_engine.run_sr_shift_strategy):
    - Entry = live executable tick at signal time (Ask for BUY, Bid for SELL),
      falling back to the signal candle close when no tick is available.
    - Bars are resolved only after they close (zero look-ahead).
    - SL checked before TP inside a bar; SL+TP in the same bar = AMBIGUOUS
      (or BE when breakeven is already active).
    - Breakeven (profile be_trigger_r > 0) is armed only AFTER the bar's SL
      check, exactly like the backtest.
    - SELL exits use Bid candles + recorded spread (Ask side) when available.
"""

from __future__ import annotations

import json
import math
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

MANAGER_DIR = Path(__file__).resolve().parent
JOURNAL_FILE = MANAGER_DIR / "sr_shift_journal.jsonl"
STATE_FILE = MANAGER_DIR / "sr_shift_paper_state.json"
SOURCE_ENGINE = "SR_SHIFT"
MAX_HOLD_BARS = 288  # 24h of M5 bars; safety cap for stale paper trades


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finite(value: Any) -> Optional[float]:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _ts(value: Any) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return ts.tz_convert("UTC")


class SRShiftPaperLedger:
    """Virtual (paper) trade ledger for SR_SHIFT dry-runs. Never touches MT5 orders."""

    def __init__(
        self,
        journal_file: Path = JOURNAL_FILE,
        state_file: Path = STATE_FILE,
        run_id: Optional[str] = None,
    ) -> None:
        self.journal_file = Path(journal_file)
        self.state_file = Path(state_file)
        self.run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self._lock = threading.Lock()
        self.open_trades: Dict[str, Dict[str, Any]] = {}
        self.closed_trades: List[Dict[str, Any]] = []
        self._load_state()

    # --------------------------------------------------------
    # PERSISTENCE
    # --------------------------------------------------------

    def _load_state(self) -> None:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        opened = data.get("open_trades")
        if isinstance(opened, dict):
            self.open_trades = {str(k): dict(v) for k, v in opened.items() if isinstance(v, dict)}
        closed = data.get("closed_trades")
        if isinstance(closed, list):
            self.closed_trades = [dict(t) for t in closed if isinstance(t, dict)][-500:]

    def _save_state(self) -> None:
        payload = {
            "source_engine": SOURCE_ENGINE,
            "updated_at": _now_iso(),
            "open_trades": self.open_trades,
            "closed_trades": self.closed_trades[-500:],
        }
        tmp = self.state_file.with_name(
            f"{self.state_file.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
        )
        try:
            tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
            for attempt in range(8):
                try:
                    os.replace(tmp, self.state_file)
                    return
                except PermissionError:
                    if attempt == 7:
                        raise
                    import time
                    time.sleep(0.15 * (attempt + 1))
        except OSError as exc:
            print(f"[SR_SHIFT PAPER WARNING] State save failed; continuing: {exc}")
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def journal(self, event_type: str, **fields: Any) -> Dict[str, Any]:
        """Append one SR_SHIFT event (signal / paper_open / paper_close / skip)."""
        record = {
            "event_type": event_type,
            "source_engine": SOURCE_ENGINE,
            "run_id": self.run_id,
            "logged_at": _now_iso(),
        }
        record.update(fields)
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self._lock:
            try:
                with self.journal_file.open("a", encoding="utf-8", newline="\n") as fh:
                    fh.write(line + "\n")
            except OSError as exc:
                print(f"[SR_SHIFT PAPER WARNING] Journal write failed: {exc}")
        return record

    # --------------------------------------------------------
    # QUERIES
    # --------------------------------------------------------

    def has_open(self, symbol: str) -> bool:
        return str(symbol) in self.open_trades

    def daily_stats(self, symbol: str, now_utc: Optional[datetime] = None) -> Dict[str, int]:
        """Paper trades opened today and paper SL losses today (UTC) for a symbol."""
        now_utc = now_utc or datetime.now(timezone.utc)
        today = now_utc.date().isoformat()
        trades = 0
        losses = 0
        for trade in list(self.closed_trades) + list(self.open_trades.values()):
            if trade.get("symbol") != symbol:
                continue
            if str(trade.get("signal_time", ""))[:10] == today:
                trades += 1
            if trade.get("outcome") == "SL" and str(trade.get("exit_time", ""))[:10] == today:
                losses += 1
        return {"trades_today": trades, "losses_today": losses}

    def summary(self) -> Dict[str, Any]:
        per_symbol: Dict[str, Dict[str, Any]] = {}
        for trade in self.closed_trades:
            sym = str(trade.get("symbol"))
            s = per_symbol.setdefault(sym, {
                "closed": 0, "tp": 0, "sl": 0, "be": 0, "ambiguous": 0,
                "timeout": 0, "net_r": 0.0, "open": 0,
            })
            s["closed"] += 1
            outcome = str(trade.get("outcome", "")).upper()
            key = {"TP": "tp", "SL": "sl", "BE": "be", "AMBIGUOUS": "ambiguous",
                   "TIMEOUT": "timeout"}.get(outcome)
            if key:
                s[key] += 1
            r = _finite(trade.get("r_multiple"))
            if r is not None:
                s["net_r"] = round(s["net_r"] + r, 3)
        for sym in self.open_trades:
            per_symbol.setdefault(sym, {
                "closed": 0, "tp": 0, "sl": 0, "be": 0, "ambiguous": 0,
                "timeout": 0, "net_r": 0.0, "open": 0,
            })["open"] += 1
        total_r = round(sum(v["net_r"] for v in per_symbol.values()), 3)
        return {
            "source_engine": SOURCE_ENGINE,
            "mode": "DRY_RUN_PAPER",
            "per_symbol": per_symbol,
            "total_closed": sum(v["closed"] for v in per_symbol.values()),
            "total_open": len(self.open_trades),
            "total_net_r": total_r,
        }

    # --------------------------------------------------------
    # OPEN
    # --------------------------------------------------------

    def open_trade(
        self,
        *,
        symbol: str,
        direction: str,
        signal_time: Any,
        signal_close: Any,
        stop_loss: Any,
        take_profit: Any,
        be_trigger_r: Any = 0.0,
        profile: Optional[str] = None,
        setup_type: Optional[str] = None,
        magic_number: Optional[int] = None,
        order_comment: Optional[str] = None,
        tick_bid: Any = None,
        tick_ask: Any = None,
    ) -> Dict[str, Any]:
        """Open a virtual trade; returns the journal record (paper_open or paper_reject)."""
        direction = str(direction or "").upper()
        base = {
            "symbol": symbol,
            "direction": direction,
            "signal_time": _ts(signal_time).isoformat(),
            "strategy_profile": profile,
            "setup_type": setup_type,
            "magic_number": magic_number,
            "order_comment": order_comment,
        }
        if self.has_open(symbol):
            return self.journal("paper_skip", reason="Paper position already open for symbol.", **base)

        sl = _finite(stop_loss)
        tp = _finite(take_profit)
        bid = _finite(tick_bid)
        ask = _finite(tick_ask)
        close = _finite(signal_close)
        entry = (ask if direction == "BUY" else bid)
        entry_source = "LIVE_TICK"
        if entry is None or entry <= 0:
            entry, entry_source = close, "SIGNAL_CLOSE"
        if direction not in {"BUY", "SELL"} or None in (sl, tp, entry):
            return self.journal("paper_reject", reason="Missing direction/SL/TP/entry.", **base)
        if direction == "BUY" and not (sl < entry < tp):
            return self.journal(
                "paper_reject", reason="Live entry outside SL/TP (BUY).",
                entry=entry, stop_loss=sl, take_profit=tp, **base,
            )
        if direction == "SELL" and not (tp < entry < sl):
            return self.journal(
                "paper_reject", reason="Live entry outside SL/TP (SELL).",
                entry=entry, stop_loss=sl, take_profit=tp, **base,
            )
        risk = (entry - sl) if direction == "BUY" else (sl - entry)
        if risk <= 0:
            return self.journal("paper_reject", reason="Non-positive risk.", **base)

        trade = dict(base)
        trade.update({
            "paper_id": f"{symbol}-{uuid.uuid4().hex[:10]}",
            "run_id": self.run_id,
            "source_engine": SOURCE_ENGINE,
            "entry": entry,
            "entry_source": entry_source,
            "stop_loss": sl,
            "take_profit": tp,
            "current_sl": sl,
            "risk": risk,
            "be_trigger_r": float(_finite(be_trigger_r) or 0.0),
            "be_active": False,
            "best_r": 0.0,
            "bars_held": 0,
            "last_bar_time": _ts(signal_time).isoformat(),
            "opened_at": _now_iso(),
        })
        self.open_trades[symbol] = trade
        self._save_state()
        return self.journal("paper_open", **trade)

    # --------------------------------------------------------
    # UPDATE / RESOLVE
    # --------------------------------------------------------

    def update(
        self,
        symbol: str,
        closed_df: pd.DataFrame,
        point: float = 0.0,
    ) -> Optional[Dict[str, Any]]:
        """Resolve an open paper trade using newly CLOSED M5 bars. Returns close record."""
        trade = self.open_trades.get(symbol)
        if trade is None or closed_df is None or closed_df.empty:
            return None

        last_seen = _ts(trade["last_bar_time"])
        times = pd.to_datetime(closed_df["time"], utc=True)
        new_bars = closed_df.loc[times > last_seen]
        if new_bars.empty:
            return None

        direction = trade["direction"]
        entry = float(trade["entry"])
        risk = float(trade["risk"])
        tp = float(trade["take_profit"])
        cur_sl = float(trade["current_sl"])
        be_trigger = float(trade.get("be_trigger_r") or 0.0)
        outcome = None
        exit_price = None
        exit_time = None

        for _, bar in new_bars.iterrows():
            high = _finite(bar.get("high"))
            low = _finite(bar.get("low"))
            if high is None or low is None:
                continue
            spread_px = 0.0
            if direction == "SELL" and point and "spread" in bar:
                spread_px = float(_finite(bar.get("spread")) or 0.0) * float(point)
            bar_time = _ts(bar["time"]).isoformat()
            trade["bars_held"] = int(trade.get("bars_held", 0)) + 1
            trade["last_bar_time"] = bar_time

            if direction == "BUY":
                hit_sl = low <= cur_sl
                hit_tp = high >= tp
            else:
                hit_sl = (high + spread_px) >= cur_sl
                hit_tp = (low + spread_px) <= tp

            if hit_sl and hit_tp:
                if trade.get("be_active"):
                    outcome, exit_price = "BE", entry
                else:
                    outcome, exit_price = "AMBIGUOUS", None
                exit_time = bar_time
                break
            if hit_sl:
                if trade.get("be_active") and abs(cur_sl - entry) <= 1e-9:
                    outcome, exit_price = "BE", entry
                else:
                    outcome, exit_price = "SL", cur_sl
                exit_time = bar_time
                break
            if hit_tp:
                outcome, exit_price, exit_time = "TP", tp, bar_time
                break

            if be_trigger > 0 and not trade.get("be_active"):
                bar_r = ((high - entry) / risk) if direction == "BUY" else ((entry - (low + spread_px)) / risk)
                trade["best_r"] = max(float(trade.get("best_r", 0.0)), bar_r)
                if trade["best_r"] >= be_trigger:
                    cur_sl = entry
                    trade["current_sl"] = entry
                    trade["be_active"] = True
                    self.journal(
                        "paper_breakeven", symbol=symbol, paper_id=trade["paper_id"],
                        bar_time=bar_time, be_trigger_r=be_trigger,
                        strategy_profile=trade.get("strategy_profile"),
                    )

            if trade["bars_held"] >= MAX_HOLD_BARS:
                last_close = _finite(bar.get("close"))
                outcome, exit_price, exit_time = "TIMEOUT", last_close, bar_time
                break

        if outcome is None:
            self._save_state()
            return None

        if exit_price is not None:
            pnl = (exit_price - entry) if direction == "BUY" else (entry - exit_price)
            r_multiple = round(pnl / risk, 4) if outcome != "BE" else 0.0
        else:
            r_multiple = None  # AMBIGUOUS: reported separately (conservative = -1R)

        trade.update({
            "outcome": outcome,
            "exit_price": exit_price,
            "exit_time": exit_time,
            "r_multiple": r_multiple,
            "conservative_r": (-1.0 if outcome == "AMBIGUOUS" else r_multiple),
            "closed_at": _now_iso(),
        })
        self.open_trades.pop(symbol, None)
        self.closed_trades.append(trade)
        self._save_state()
        return self.journal("paper_close", **trade)
