"""Standalone DEMO_ONLY=True worker for the top 2 MTF_PASS Shadow Engines on XAUUSDm (H1):

  1. Magic 270005 | NOUFAL_SRBO_H1_SL20_P1R : XAUUSDm_SESSION_RANGE_BO (SL2.0x partial_1r_be) [H1]
  2. Magic 270006 | NOUFAL_SRBO_H1_SL25_FIX : XAUUSDm_SESSION_RANGE_BO (SL2.5x fixed_rr)      [H1]

Safety & Isolation Guarantees:
  - Hard-enforces DEMO_ONLY=True (MT5 account trade_mode == 0) before every check/order.
  - Hard-locks execution to Account B (473214462, Exness-MT5Trial16); Account A (472599021) is hard-blocked.
  - Defaults to DRY-RUN unless --execute-demo is explicitly passed.
  - Enforces 0.50% equity risk cap per trade (min lot 0.01L; blocks if min-lot risk > 0.50% equity).
  - Reuses manager/exposure_limits.json daily cap (default max 3 trades/day per magic, 1 open per magic).
  - Never calls process-global mt5.shutdown() inside running loops.
  - Completely isolated from existing 4 live engines (270001-270004) and their status/journal files.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import MetaTrader5 as mt5
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
MANAGER_DIR = REPO_ROOT / "manager"
EXPOSURE_LIMITS_PATH = MANAGER_DIR / "exposure_limits.json"
STATUS_PATH = MANAGER_DIR / "mtf_session_range_worker_status.json"
JOURNAL_PATH = MANAGER_DIR / "mtf_session_range_journal.jsonl"

GST = timezone(timedelta(hours=4))
ALLOWED_DEMO_LOGIN = 473214462
BLOCKED_READONLY_LOGIN = 472599021
SYMBOL = "XAUUSDm"
MAX_HOLD_HOURS = 12
DEFAULT_RISK_PCT = 0.50  # 0.5% of account equity
DEFAULT_DAILY_CAP = 3    # within 2-4 trades/day per magic


@dataclass(frozen=True)
class EngineProfile:
    key: str
    name: str
    magic: int
    comment: str
    sl_mult: float
    rr: float
    exit_mode: str  # "partial_1r_be" | "fixed_rr"


PROFILES: Tuple[EngineProfile, ...] = (
    EngineProfile(
        key="srbo_h1_sl20_p1r",
        name="XAUUSDm_SESSION_RANGE_BO (SL2.0x partial_1r_be) [H1]",
        magic=270005,
        comment="NOUFAL_SRBO_H1_SL20_P1R",
        sl_mult=2.0,
        rr=2.0,
        exit_mode="partial_1r_be",
    ),
    EngineProfile(
        key="srbo_h1_sl25_fix",
        name="XAUUSDm_SESSION_RANGE_BO (SL2.5x fixed_rr) [H1]",
        magic=270006,
        comment="NOUFAL_SRBO_H1_SL25_FIX",
        sl_mult=2.5,
        rr=2.0,
        exit_mode="fixed_rr",
    ),
)


def _ema(arr: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=np.float64)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 14) -> np.ndarray:
    tr = np.empty_like(c, dtype=np.float64)
    tr[0] = h[0] - l[0]
    for i in range(1, len(c)):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    out = np.empty_like(c, dtype=np.float64)
    out[0] = tr[0]
    alpha = 1.0 / period
    for i in range(1, len(c)):
        out[i] = alpha * tr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _append_journal(event: Dict[str, Any]) -> None:
    event.setdefault("ts_utc", datetime.now(timezone.utc).isoformat())
    with JOURNAL_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")


def _write_status(payload: Dict[str, Any]) -> None:
    payload["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    STATUS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _load_daily_cap(magic: int) -> int:
    try:
        cfg = json.loads(EXPOSURE_LIMITS_PATH.read_text(encoding="utf-8"))
        per_eng = cfg.get("per_engine_daily_caps") or {}
        if str(magic) in per_eng:
            return int(per_eng[str(magic)])
        return int(cfg.get("max_daily_per_engine") or DEFAULT_DAILY_CAP)
    except Exception:
        return DEFAULT_DAILY_CAP


def _verify_demo_account() -> Tuple[bool, str, Optional[Any]]:
    if not mt5.initialize():
        return False, "MT5 initialize failed", None
    acc = mt5.account_info()
    term = mt5.terminal_info()
    if acc is None or term is None:
        return False, "MT5 account/terminal info unavailable", None
    if int(acc.login) == BLOCKED_READONLY_LOGIN:
        return False, f"HARD BLOCK: Account A ({BLOCKED_READONLY_LOGIN}) is strictly read-only", acc
    if int(acc.login) != ALLOWED_DEMO_LOGIN:
        return False, f"HARD BLOCK: Active login {acc.login} != Account B ({ALLOWED_DEMO_LOGIN})", acc
    if int(acc.trade_mode) != 0:
        return False, f"HARD BLOCK: DEMO_ONLY=True violated (trade_mode={acc.trade_mode} != 0)", acc
    if not (bool(acc.trade_expert) and bool(term.trade_allowed)):
        return False, "Algo Trading OFF in MT5 terminal", acc
    return True, "OK", acc


def _count_today_trades(magic: int) -> int:
    now_gst = datetime.now(GST)
    start_gst = now_gst.replace(hour=0, minute=0, second=0, microsecond=0)
    deals = mt5.history_deals_get(start_gst.astimezone(timezone.utc), datetime.now(timezone.utc) + timedelta(minutes=5)) or []
    pos_ids = {int(d.position_id) for d in deals if int(d.magic) == magic and int(d.entry) == 0}
    open_pos = mt5.positions_get(symbol=SYMBOL) or []
    for p in open_pos:
        if int(p.magic) == magic:
            pos_ids.add(int(p.ticket))
    return len(pos_ids)


def _compute_signal_h1(rates: Any) -> Dict[str, Any]:
    """Evaluate exact XAUUSDm_SESSION_RANGE_BO [H1] + CEO Hybrid variant_c_plus_a on latest closed H1 bar."""
    if rates is None or len(rates) < 230:
        return {"status": "WAIT", "reason": "Insufficient H1 bars (<230)"}

    # Use closed bar index i = -2 (bar -1 is currently forming)
    t = np.array([int(r["time"]) for r in rates], dtype=np.int64)
    o = np.array([float(r["open"]) for r in rates], dtype=np.float64)
    h = np.array([float(r["high"]) for r in rates], dtype=np.float64)
    l = np.array([float(r["low"]) for r in rates], dtype=np.float64)
    c = np.array([float(r["close"]) for r in rates], dtype=np.float64)

    ema20 = _ema(c, 20)
    ema50 = _ema(c, 50)
    ema200 = _ema(c, 200)
    atr14 = _atr(h, l, c, 14)

    i = len(t) - 2
    bar_ts = int(t[i])
    next_dt_gst = datetime.fromtimestamp(int(t[i + 1]), tz=timezone.utc).astimezone(GST)
    hm = next_dt_gst.hour * 60 + next_dt_gst.minute
    target_day = next_dt_gst.year * 10000 + next_dt_gst.month * 100 + next_dt_gst.day

    # Session window: 12:00 - 21:00 Oman GST
    if not (12 * 60 <= hm <= 21 * 60):
        return {"status": "WAIT", "bar_ts": bar_ts, "reason": f"Outside session window ({next_dt_gst.strftime('%H:%M')} GST)"}

    # Causal Asian/pre-London range (04:00 - 11:45 GST) for target_day
    asia_highs: List[float] = []
    asia_lows: List[float] = []
    for k in range(max(0, i - 30), i + 1):
        dt_k = datetime.fromtimestamp(int(t[k]), tz=timezone.utc).astimezone(GST)
        dk = dt_k.year * 10000 + dt_k.month * 100 + dt_k.day
        hmk = dt_k.hour * 60 + dt_k.minute
        if dk == target_day and (4 * 60 <= hmk <= 11 * 60 + 45):
            asia_highs.append(float(h[k]))
            asia_lows.append(float(l[k]))

    if not asia_highs:
        return {"status": "WAIT", "bar_ts": bar_ts, "reason": "No Asian range bars found for today"}

    a_hi = max(asia_highs)
    a_lo = min(asia_lows)
    rng = h[i] - l[i]
    if rng <= 1e-9 or atr14[i] <= 1e-9:
        return {"status": "WAIT", "bar_ts": bar_ts, "reason": "Zero bar range/ATR"}

    body_r = abs(c[i] - o[i]) / rng
    bull = c[i] > o[i]
    bear = c[i] < o[i]
    sl_floor = 1.25

    direction = 0
    base_sl = 0.0
    if c[i] > ema200[i] and bull and body_r >= 0.55 and c[i - 1] <= a_hi and c[i] > a_hi:
        direction = 1
        base_sl = min(l[i] - 0.15 * atr14[i], c[i] - sl_floor * atr14[i])
    elif c[i] < ema200[i] and bear and body_r >= 0.55 and c[i - 1] >= a_lo and c[i] < a_lo:
        direction = -1
        base_sl = max(h[i] + 0.15 * atr14[i], c[i] + sl_floor * atr14[i])

    if direction == 0:
        return {"status": "WAIT", "bar_ts": bar_ts, "reason": "No H1 Asia range breakout", "asia_hi": a_hi, "asia_lo": a_lo}

    # Exact CEO Hybrid Gate [XAU variant_c_plus_a] on H1
    is_buy = direction == 1
    mom = c[i] - c[i - 14]
    bull_pts = (1 if c[i] > ema20[i] else 0) + (1 if ema20[i] > ema50[i] else 0) + (1 if ema50[i] > ema200[i] else 0) + (1 if mom > 0 else 0)
    bear_pts = (1 if c[i] <= ema20[i] else 0) + (1 if ema20[i] <= ema50[i] else 0) + (1 if ema50[i] <= ema200[i] else 0) + (1 if mom < 0 else 0)
    tot = max(1, bull_pts + bear_pts)
    aligned = (bull_pts / tot) if is_buy else (bear_pts / tot)
    opp = (bear_pts / tot) if is_buy else (bull_pts / tot)

    if aligned < 0.75 or opp >= 0.60:
        return {"status": "BLOCKED_CEO_HYBRID", "bar_ts": bar_ts, "reason": f"Hybrid gate blocked (aligned={aligned:.2f}, opp={opp:.2f})"}
    if is_buy and (c[i] < ema200[i] or ema50[i] < ema200[i]):
        return {"status": "BLOCKED_CEO_HYBRID", "bar_ts": bar_ts, "reason": "H1 EMA50/Close below EMA200"}
    if (not is_buy) and (c[i] > ema200[i] or ema50[i] > ema200[i]):
        return {"status": "BLOCKED_CEO_HYBRID", "bar_ts": bar_ts, "reason": "H1 EMA50/Close above EMA200"}

    return {
        "status": "SIGNAL",
        "bar_ts": bar_ts,
        "side": "BUY" if is_buy else "SELL",
        "base_sl": float(base_sl),
        "asia_hi": round(a_hi, 3),
        "asia_lo": round(a_lo, 3),
        "atr14": round(float(atr14[i]), 3),
        "body_ratio": round(float(body_r), 3),
    }


def _size_with_risk_cap(equity: float, sl_dist: float, si: Any, risk_pct: float) -> Tuple[Optional[float], str]:
    contract_size = float(si.trade_contract_size or 100.0)
    vol_min = float(si.volume_min or 0.01)
    vol_step = float(si.volume_step or 0.01)
    max_risk_usd = equity * (risk_pct / 100.0)
    min_lot_risk = sl_dist * vol_min * contract_size

    if min_lot_risk > max_risk_usd:
        return None, (
            f"BLOCKED_RISK_CAP: {risk_pct:.2f}% equity cap=${max_risk_usd:.2f} "
            f"< min-lot ({vol_min:.2f}L) SL risk=${min_lot_risk:.2f} (sl_dist={sl_dist:.2f})"
        )

    raw_lot = max_risk_usd / (sl_dist * contract_size)
    lot = math.floor(raw_lot / vol_step) * vol_step
    lot = round(max(vol_min, min(lot, float(si.volume_max or 100.0))), 2)
    return lot, f"OK (lot={lot:.2f}, risk=${lot * sl_dist * contract_size:.2f} <= cap ${max_risk_usd:.2f})"


def _manage_open_positions(execute_demo: bool) -> None:
    """Manage 12h max-hold timeout and partial_1r_be (+1R partial close + BE) for 270005 / 270006."""
    open_pos = mt5.positions_get(symbol=SYMBOL) or []
    si = mt5.symbol_info(SYMBOL)
    tk = mt5.symbol_info_tick(SYMBOL)
    if not open_pos or si is None or tk is None:
        return

    now_ts = time.time()
    spread = float(tk.ask - tk.bid)
    vol_min = float(si.volume_min or 0.01)
    vol_step = float(si.volume_step or 0.01)

    for p in open_pos:
        prof = next((x for x in PROFILES if x.magic == int(p.magic)), None)
        if prof is None:
            continue

        is_buy = int(p.type) == mt5.POSITION_TYPE_BUY
        entry = float(p.price_open)
        cur_sl = float(p.sl)
        cur_tp = float(p.tp)
        cur_px = float(tk.bid if is_buy else tk.ask)
        age_hours = (now_ts - float(p.time)) / 3600.0

        # 1) 12h max hold exit
        if age_hours >= MAX_HOLD_HOURS:
            _append_journal({"action": "MAX_HOLD_EXIT", "magic": prof.magic, "ticket": int(p.ticket), "age_h": round(age_hours, 2), "dry_run": not execute_demo})
            if execute_demo:
                mt5.order_send({
                    "action": mt5.TRADE_ACTION_DEAL,
                    "symbol": SYMBOL,
                    "volume": float(p.volume),
                    "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
                    "position": int(p.ticket),
                    "price": cur_px,
                    "deviation": 30,
                    "magic": prof.magic,
                    "comment": f"{prof.comment}_12H",
                })
            continue

        # 2) partial_1r_be (+1.0R BE + 50% partial close when volume >= 2 * vol_min)
        if prof.exit_mode == "partial_1r_be" and cur_sl > 0 and cur_tp > 0:
            tp_dist = abs(cur_tp - entry)
            one_r = tp_dist / prof.rr
            fav = (cur_px - entry) if is_buy else (entry - cur_px)
            already_be = (cur_sl >= entry) if is_buy else (cur_sl <= entry)
            if (not already_be) and one_r > 0 and fav >= one_r:
                be_sl = round(entry + spread * 1.2 if is_buy else entry - spread * 1.2, int(si.digits))
                _append_journal({"action": "PARTIAL_1R_BE_TRIGGER", "magic": prof.magic, "ticket": int(p.ticket), "be_sl": be_sl, "dry_run": not execute_demo})
                if execute_demo:
                    mt5.order_send({
                        "action": mt5.TRADE_ACTION_SLTP,
                        "symbol": SYMBOL,
                        "position": int(p.ticket),
                        "sl": be_sl,
                        "tp": cur_tp,
                    })
                    half_vol = math.floor((float(p.volume) * 0.5) / vol_step) * vol_step
                    if half_vol >= vol_min and (float(p.volume) - half_vol) >= vol_min:
                        mt5.order_send({
                            "action": mt5.TRADE_ACTION_DEAL,
                            "symbol": SYMBOL,
                            "volume": round(half_vol, 2),
                            "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
                            "position": int(p.ticket),
                            "price": cur_px,
                            "deviation": 30,
                            "magic": prof.magic,
                            "comment": f"{prof.comment}_P50",
                        })


def run_once(
    execute_demo: bool,
    risk_pct: float,
    last_bar_seen: Dict[int, int],
    enabled_magics: Optional[Tuple[int, ...]] = None,
) -> Dict[str, Any]:
    active_magics = set(enabled_magics) if enabled_magics else {270005}
    active_profiles = [p for p in PROFILES if p.magic in active_magics]
    disabled_magics = sorted(p.magic for p in PROFILES if p.magic not in active_magics)

    ok, reason, acc = _verify_demo_account()
    if not ok or acc is None:
        state = {
            "status": "BLOCKED",
            "reason": reason,
            "demo_only": True,
            "execute_demo": execute_demo,
            "mode": "DEMO_EXECUTION" if execute_demo else "DRY_RUN_LOG_ONLY",
            "enabled_magics": sorted(active_magics),
            "disabled_magics": disabled_magics,
        }
        _write_status(state)
        return state

    mt5.symbol_select(SYMBOL, True)
    si = mt5.symbol_info(SYMBOL)
    tk = mt5.symbol_info_tick(SYMBOL)
    rates = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_H1, 0, 260)
    sig = _compute_signal_h1(rates)

    if execute_demo:
        _manage_open_positions(execute_demo=True)

    engine_states: Dict[str, Any] = {}
    open_pos = mt5.positions_get(symbol=SYMBOL) or []

    for prof in active_profiles:
        daily_cap = _load_daily_cap(prof.magic)
        today_cnt = _count_today_trades(prof.magic)
        has_open = any(int(p.magic) == prof.magic for p in open_pos)
        st: Dict[str, Any] = {
            "magic": prof.magic,
            "name": prof.name,
            "today_trades": today_cnt,
            "daily_cap": daily_cap,
            "has_open": has_open,
            "signal_status": sig["status"],
            "action": "IDLE",
        }

        if sig["status"] == "SIGNAL" and si is not None and tk is not None:
            bar_ts = int(sig["bar_ts"])
            if last_bar_seen.get(prof.magic) == bar_ts:
                st["action"] = "ALREADY_PROCESSED_BAR"
            elif has_open:
                st["action"] = "SKIP_OPEN_POSITION"
            elif today_cnt >= daily_cap:
                st["action"] = f"SKIP_DAILY_CAP ({today_cnt}/{daily_cap})"
            else:
                last_bar_seen[prof.magic] = bar_ts
                is_buy = sig["side"] == "BUY"
                entry_px = float(tk.ask if is_buy else tk.bid)
                spread = float(tk.ask - tk.bid)
                base_risk = (entry_px - sig["base_sl"]) if is_buy else (sig["base_sl"] - entry_px)
                if base_risk <= spread * 1.5:
                    st["action"] = "SKIP_INVALID_BASE_RISK"
                else:
                    risk_dist = base_risk * prof.sl_mult
                    sl_px = round((entry_px - risk_dist) if is_buy else (entry_px + risk_dist), int(si.digits))
                    tp_px = round((entry_px + prof.rr * risk_dist) if is_buy else (entry_px - prof.rr * risk_dist), int(si.digits))
                    lot, size_msg = _size_with_risk_cap(float(acc.equity), risk_dist, si, risk_pct)
                    st["sizing"] = size_msg
                    if lot is None:
                        st["action"] = "BLOCKED_RISK_CAP"
                        _append_journal({"engine": prof.key, "magic": prof.magic, "action": "BLOCKED_RISK_CAP", "detail": size_msg, "signal": sig})
                    elif not execute_demo:
                        st["action"] = f"DRY_RUN_SIGNAL ({sig['side']} {lot:.2f}L SL={sl_px} TP={tp_px})"
                        _append_journal({"engine": prof.key, "magic": prof.magic, "action": "DRY_RUN_SIGNAL", "side": sig["side"], "lot": lot, "entry": entry_px, "sl": sl_px, "tp": tp_px})
                    else:
                        req = {
                            "action": mt5.TRADE_ACTION_DEAL,
                            "symbol": SYMBOL,
                            "volume": lot,
                            "type": mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL,
                            "price": entry_px,
                            "sl": sl_px,
                            "tp": tp_px,
                            "deviation": 30,
                            "magic": prof.magic,
                            "comment": prof.comment,
                            "type_time": mt5.ORDER_TIME_GTC,
                            "type_filling": mt5.ORDER_FILLING_IOC,
                        }
                        res = mt5.order_send(req)
                        st["action"] = f"DEMO_ORDER_SENT retcode={getattr(res, 'retcode', None)}"
                        _append_journal({"engine": prof.key, "magic": prof.magic, "action": st["action"], "side": sig["side"], "lot": lot, "entry": entry_px, "sl": sl_px, "tp": tp_px})

        engine_states[str(prof.magic)] = st

    payload = {
        "status": "OK",
        "mode": "DEMO_EXECUTION" if execute_demo else "DRY_RUN_LOG_ONLY",
        "demo_only": True,
        "execute_demo": execute_demo,
        "enabled_magics": sorted(active_magics),
        "disabled_magics": disabled_magics,
        "account_login": int(acc.login),
        "trade_mode": int(acc.trade_mode),
        "equity": round(float(acc.equity), 2),
        "risk_pct": risk_pct,
        "signal_snapshot": sig,
        "engines": engine_states,
    }
    _write_status(payload)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Standalone DEMO_ONLY=True worker for MTF_PASS H1 Session Range BO (270005 / 270006).")
    parser.add_argument("--dry-run", action="store_true", help="Strict LOG_ONLY dry-run mode (zero MT5 orders; overrides --execute-demo).")
    parser.add_argument("--execute-demo", action="store_true", help="Enable verified MT5 DEMO order execution on Account B (473214462).")
    parser.add_argument("--magic", type=str, default="270005", help="Comma-separated enabled magic numbers (default: 270005 only; 270006 disabled).")
    parser.add_argument("--risk-pct", type=float, default=DEFAULT_RISK_PCT, help="Max equity risk %% per trade (default: 0.50).")
    parser.add_argument("--poll-seconds", type=int, default=30, help="Polling interval in seconds (default: 30).")
    parser.add_argument("--once", action="store_true", help="Run a single evaluation cycle and exit.")
    args = parser.parse_args()

    execute_demo = bool(args.execute_demo and not args.dry_run)
    enabled_magics = tuple(sorted({int(x.strip()) for x in str(args.magic or "270005").split(",") if x.strip().isdigit()}))
    if not enabled_magics:
        enabled_magics = (270005,)

    mode = "DEMO_EXECUTION (DEMO_ONLY=True)" if execute_demo else "DRY_RUN_LOG_ONLY (ZERO ORDERS)"
    print(f"[MTF_SRBO_WORKER] Starting in {mode} | Account B={ALLOWED_DEMO_LOGIN} | RiskCap={args.risk_pct:.2f}% | EnabledMagics={list(enabled_magics)}", flush=True)
    last_bar_seen: Dict[int, int] = {}
    last_logged_bar: Optional[int] = None

    while True:
        res = run_once(
            execute_demo=execute_demo,
            risk_pct=args.risk_pct,
            last_bar_seen=last_bar_seen,
            enabled_magics=enabled_magics,
        )
        sig = res.get("signal_snapshot") or {}
        bar_ts = sig.get("bar_ts")
        if bar_ts != last_logged_bar or args.once:
            last_logged_bar = bar_ts
            print(
                f"[MTF_SRBO_270005] mode={res.get('mode')} | status={res.get('status')} | "
                f"signal={sig.get('status')} ({sig.get('reason', 'OK')}) | "
                f"engines={ {k: v.get('action') for k, v in (res.get('engines') or {}).items()} }",
                flush=True,
            )
        if args.once:
            print(json.dumps(res, indent=2))
            break
        time.sleep(max(5, int(args.poll_seconds)))


if __name__ == "__main__":
    main()
