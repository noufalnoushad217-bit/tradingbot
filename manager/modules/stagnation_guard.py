"""
NOUFAL TRADING SYSTEM — STAGNATION / TIME-DECAY PROFIT-HARVEST GUARD
====================================================================
Pure rule-based (ZERO scoring system) open-position guard for Account B
(473214462, DEMO_ONLY=True, TradeMode=0) covering ALL 4 bot magics
(NO exemptions):
  - 270001 AMD_SMC
  - 270002 SR_SHIFT
  - 270003 EMA_PULL12
  - 270004 TG_SIGNAL

Rules:
  1. Stagnation Detection:
     - Tracks hold duration (minutes), TP progress %, and MFE/MAE since open.
     - Activates only after configurable minimum hold age
       (default: XAUUSDm >= 75m, BTCUSDm >= 105m) when TP progress < 45%.
  2. Lightweight Market-Structure Reversal Check (Pure Boolean):
     - Opposite M15 momentum shift (opposing closed M15 candle + close beyond M15 EMA12), OR
     - Opposite H1 momentum (opposing closed H1 candle + close beyond H1 EMA20)
       combined with a recent M15 rejection wick (>= 45% range) or opposing H4 S/R wall.
  3. Profit-Harvest vs. Advisory-Only:
     - If stagnant AND reversal risk rising AND net floating P&L > buffer ($0.25):
       close the position via MT5 to lock profit instead of riding into SL.
     - If stagnant AND reversal risk rising AND net floating P&L <= buffer:
       DO NOT force-close (leave existing SL/BE rules in charge) and log a
       rate-limited advisory to journal + optional Telegram alert.

Strict Safety:
  - Enforces DEMO_ONLY=True (TradeMode == 0), Account B (473214462) only,
    blocks Account A (472599021), and ignores manual/unmanaged magic=0 positions.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

ALL_BOT_MAGICS: Set[int] = {270001, 270002, 270003, 270004}
MAGIC_TO_ENGINE: Dict[int, str] = {
    270001: "AMD_SMC",
    270002: "SR_SHIFT",
    270003: "EMA_PULL12",
    270004: "TG_SIGNAL",
}

MANAGER_DIR = Path(__file__).resolve().parents[1]
JOURNAL_PATH = MANAGER_DIR / "stagnation_guard_journal.jsonl"
STATUS_PATH = MANAGER_DIR / "stagnation_guard_status.json"
ACCOUNTS_CFG_PATH = MANAGER_DIR / "demo_accounts_config.json"
BRIEFING_PATH = MANAGER_DIR / "modules" / "research_lab" / "reports" / "briefing_knowledge_latest.json"

_ADVISORY_COOLDOWN_LOCK = threading.Lock()
_LAST_ADVISORY_BY_TICKET: Dict[int, float] = {}


@dataclass
class StagnationConfig:
    demo_only: bool = True
    primary_target_login: int = 473214462
    legacy_readonly_login: int = 472599021
    min_hold_minutes_by_symbol: Dict[str, float] = field(
        default_factory=lambda: {
            "XAUUSDm": 75.0,   # 60-90m window
            "BTCUSDm": 105.0,  # 90-120m window
        }
    )
    default_min_hold_minutes: float = 75.0
    max_tp_progress_for_stagnant: float = 0.45
    min_profit_buffer_usd: float = 0.25
    advisory_cooldown_minutes: float = 30.0
    deviation_points: int = 30


def _ema(values: Sequence[float], period: int) -> float:
    if not values:
        return 0.0
    alpha = 2.0 / (period + 1.0)
    cur = float(values[0])
    for v in values[1:]:
        cur = alpha * float(v) + (1.0 - alpha) * cur
    return cur


def _atr(bars: Sequence[Dict[str, float]], period: int = 14) -> float:
    if len(bars) < 2:
        return 0.0
    trs: List[float] = []
    for i in range(1, len(bars)):
        hi = float(bars[i]["high"])
        lo = float(bars[i]["low"])
        pc = float(bars[i - 1]["close"])
        trs.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
    win = trs[-period:] if len(trs) >= period else trs
    return sum(win) / len(win) if win else 0.0


def _load_h4_sr_levels(symbol: str) -> Tuple[List[float], List[float]]:
    """Return (resistance_levels, support_levels) from briefing_knowledge_latest.json if available."""
    res_lvls: List[float] = []
    sup_lvls: List[float] = []
    try:
        if not BRIEFING_PATH.is_file():
            return res_lvls, sup_lvls
        data = json.loads(BRIEFING_PATH.read_text(encoding="utf-8", errors="ignore"))
        for sym_obj in data.get("symbols") or []:
            if isinstance(sym_obj, dict) and str(sym_obj.get("symbol", "")).upper() == symbol.upper():
                sr = sym_obj.get("support_resistance") or {}
                for r in sr.get("resistance") or []:
                    px = r.get("price") if isinstance(r, dict) else r
                    if px is not None:
                        res_lvls.append(float(px))
                for s in sr.get("support") or []:
                    px = s.get("price") if isinstance(s, dict) else s
                    if px is not None:
                        sup_lvls.append(float(px))
    except Exception:
        pass
    return res_lvls, sup_lvls


def _send_telegram_alert(text: str) -> bool:
    """Best-effort Telegram alert if bot token + chat_id exist in env (never raises)."""
    token = os.environ.get("NOUFAL_TG_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("NOUFAL_TG_ALERT_CHAT_ID") or os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return int(getattr(resp, "status", 0)) == 200
    except Exception:
        return False


def _append_journal(record: Dict[str, Any]) -> None:
    try:
        JOURNAL_PATH.parent.mkdir(parents=True, exist_ok=True)
        with JOURNAL_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _write_status(snapshot: Dict[str, Any]) -> None:
    try:
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATUS_PATH.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _verify_account_b_demo(mt5_mod: Any, cfg: StagnationConfig) -> Tuple[bool, str, int]:
    """Verify DEMO_ONLY=True (TradeMode==0), Account B (473214462), not Account A (472599021)."""
    if cfg.demo_only is not True:
        return False, "Blocked: demo_only must be True.", 0
    ai = mt5_mod.account_info()
    if ai is None:
        return False, "Blocked: MT5 account_info unavailable.", 0
    demo_mode = int(getattr(mt5_mod, "ACCOUNT_TRADE_MODE_DEMO", 0))
    actual_mode = int(getattr(ai, "trade_mode", -1))
    login = int(getattr(ai, "login", 0) or 0)
    if actual_mode != demo_mode:
        return False, f"Blocked: non-demo TradeMode={actual_mode}.", login

    # Load dual-account config overrides if present
    primary_login = cfg.primary_target_login
    legacy_login = cfg.legacy_readonly_login
    try:
        if ACCOUNTS_CFG_PATH.is_file():
            dac = json.loads(ACCOUNTS_CFG_PATH.read_text(encoding="utf-8", errors="ignore"))
            primary_login = int((dac.get("account_b_primary_target") or {}).get("login") or primary_login)
            legacy_login = int((dac.get("account_a_legacy_readonly") or {}).get("login") or legacy_login)
    except Exception:
        pass

    if legacy_login and login == legacy_login:
        return False, f"Blocked: Account {login} is LEGACY_READ_ONLY_MONITOR.", login
    if primary_login and login != primary_login:
        return False, f"Blocked: Active login {login} != primary target {primary_login}.", login
    return True, f"Verified DEMO Account B ({login}).", login


def evaluate_stagnation_rules(
    *,
    symbol: str,
    side: str,
    entry_price: float,
    current_price: float,
    stop_loss: float,
    take_profit: float,
    hold_minutes: float,
    net_pnl_usd: float,
    m15_bars: Sequence[Dict[str, float]],
    h1_bars: Sequence[Dict[str, float]],
    m5_since_open: Sequence[Dict[str, float]] = (),
    cfg: Optional[StagnationConfig] = None,
) -> Dict[str, Any]:
    """Pure deterministic rule evaluation (zero scoring) for stagnation + reversal harvest."""
    c = cfg or StagnationConfig()
    is_buy = str(side).upper() == "BUY"
    min_hold = float(c.min_hold_minutes_by_symbol.get(symbol, c.default_min_hold_minutes))

    # 1. Progress toward TP vs SL + MFE/MAE
    tp_dist = (take_profit - entry_price) if (is_buy and take_profit > entry_price) else (
        (entry_price - take_profit) if ((not is_buy) and take_profit > 0 and take_profit < entry_price) else 0.0
    )
    sl_dist = (entry_price - stop_loss) if (is_buy and stop_loss > 0 and stop_loss < entry_price) else (
        (stop_loss - entry_price) if ((not is_buy) and stop_loss > entry_price) else 0.0
    )
    favorable_move = (current_price - entry_price) if is_buy else (entry_price - current_price)
    tp_progress_pct = (favorable_move / tp_dist) if tp_dist > 0 else 0.0

    mfe_move = favorable_move
    mae_move = favorable_move
    if m5_since_open:
        if is_buy:
            mfe_move = max(float(b["high"]) - entry_price for b in m5_since_open)
            mae_move = min(float(b["low"]) - entry_price for b in m5_since_open)
        else:
            mfe_move = max(entry_price - float(b["low"]) for b in m5_since_open)
            mae_move = min(entry_price - float(b["high"]) for b in m5_since_open)

    is_aged = hold_minutes >= min_hold
    is_stalled = tp_progress_pct < c.max_tp_progress_for_stagnant
    is_stagnant = bool(is_aged and is_stalled)

    # 2. Lightweight Market-Structure Reversal Check (Pure Boolean, Zero Scoring)
    m15_opp_momentum = False
    h1_opp_momentum = False
    rejection_or_sr_wall = False
    reasons: List[str] = []

    if len(m15_bars) >= 15:
        # Use last closed M15 bar (-2 if live bar included, else -1; caller passes closed bars)
        last_m15 = m15_bars[-1]
        m15_closes = [float(b["close"]) for b in m15_bars]
        m15_ema12 = _ema(m15_closes, 12)
        o15, h15, l15, c15 = float(last_m15["open"]), float(last_m15["high"]), float(last_m15["low"]), float(last_m15["close"])
        rng15 = max(1e-9, h15 - l15)
        body15_ratio = abs(c15 - o15) / rng15

        if is_buy and c15 < o15 and body15_ratio >= 0.35 and c15 < m15_ema12:
            m15_opp_momentum = True
            reasons.append(f"M15 bearish momentum shift (close {c15:.2f} < EMA12 {m15_ema12:.2f})")
        elif (not is_buy) and c15 > o15 and body15_ratio >= 0.35 and c15 > m15_ema12:
            m15_opp_momentum = True
            reasons.append(f"M15 bullish momentum shift (close {c15:.2f} > EMA12 {m15_ema12:.2f})")

        # Rejection wick check on last 2 closed M15 bars
        for b in m15_bars[-2:]:
            bo, bh, bl, bc = float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"])
            br = max(1e-9, bh - bl)
            upper_wick = (bh - max(bo, bc)) / br
            lower_wick = (min(bo, bc) - bl) / br
            if is_buy and upper_wick >= 0.45:
                rejection_or_sr_wall = True
                reasons.append(f"M15 upper rejection wick ({upper_wick*100:.0f}% of bar)")
                break
            if (not is_buy) and lower_wick >= 0.45:
                rejection_or_sr_wall = True
                reasons.append(f"M15 lower rejection wick ({lower_wick*100:.0f}% of bar)")
                break

    h1_atr_val = _atr(h1_bars, 14) if len(h1_bars) >= 5 else 0.0
    if len(h1_bars) >= 22:
        last_h1 = h1_bars[-1]
        h1_closes = [float(b["close"]) for b in h1_bars]
        h1_ema20 = _ema(h1_closes, 20)
        oh1, ch1 = float(last_h1["open"]), float(last_h1["close"])
        if is_buy and ch1 < oh1 and ch1 < h1_ema20:
            h1_opp_momentum = True
            reasons.append(f"H1 bearish momentum (close {ch1:.2f} < EMA20 {h1_ema20:.2f})")
        elif (not is_buy) and ch1 > oh1 and ch1 > h1_ema20:
            h1_opp_momentum = True
            reasons.append(f"H1 bullish momentum (close {ch1:.2f} > EMA20 {h1_ema20:.2f})")

    # Opposing H4 S/R wall proximity check
    if not rejection_or_sr_wall and h1_atr_val > 0:
        res_lvls, sup_lvls = _load_h4_sr_levels(symbol)
        buf = 0.35 * h1_atr_val
        if is_buy:
            for rpx in res_lvls:
                if abs(rpx - current_price) <= buf and rpx >= current_price - buf * 0.5:
                    rejection_or_sr_wall = True
                    reasons.append(f"Stalled at opposing H4 resistance @ {rpx:.2f}")
                    break
        else:
            for spx in sup_lvls:
                if abs(current_price - spx) <= buf and spx <= current_price + buf * 0.5:
                    rejection_or_sr_wall = True
                    reasons.append(f"Stalled at opposing H4 support @ {spx:.2f}")
                    break

    reversal_risk_rising = bool(m15_opp_momentum or (h1_opp_momentum and rejection_or_sr_wall))

    # 3. Decision: Harvest ONLY when positive (> buffer), else advisory-only!
    positive_above_buffer = float(net_pnl_usd) > float(c.min_profit_buffer_usd)
    if not is_aged:
        decision = "HOLD_YOUNG"
    elif not is_stalled:
        decision = "HOLD_PROGRESSING_TO_TP"
    elif not reversal_risk_rising:
        decision = "HOLD_STAGNANT_NO_REVERSAL"
    elif positive_above_buffer:
        decision = "HARVEST_CLOSE_PROFIT"
    else:
        decision = "ADVISORY_NEGATIVE_OR_FLAT_DO_NOT_FORCE_CLOSE"

    return {
        "decision": decision,
        "should_close": decision == "HARVEST_CLOSE_PROFIT",
        "should_advise": decision == "ADVISORY_NEGATIVE_OR_FLAT_DO_NOT_FORCE_CLOSE",
        "is_aged": is_aged,
        "is_stalled": is_stalled,
        "is_stagnant": is_stagnant,
        "reversal_risk_rising": reversal_risk_rising,
        "positive_above_buffer": positive_above_buffer,
        "hold_minutes": round(hold_minutes, 1),
        "min_hold_minutes": min_hold,
        "tp_progress_pct": round(tp_progress_pct * 100.0, 1),
        "mfe_move": round(mfe_move, 3),
        "mae_move": round(mae_move, 3),
        "sl_dist": round(sl_dist, 3),
        "tp_dist": round(tp_dist, 3),
        "net_pnl_usd": round(float(net_pnl_usd), 2),
        "min_profit_buffer_usd": c.min_profit_buffer_usd,
        "flags": {
            "m15_opp_momentum": m15_opp_momentum,
            "h1_opp_momentum": h1_opp_momentum,
            "rejection_or_sr_wall": rejection_or_sr_wall,
        },
        "reasons": reasons,
    }


def _rates_to_dicts(rates: Any, drop_forming: bool = True) -> List[Dict[str, float]]:
    if rates is None or len(rates) == 0:
        return []
    seq = rates[:-1] if (drop_forming and len(rates) > 1) else rates
    return [
        {
            "time": float(r["time"]),
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
        }
        for r in seq
    ]


def _close_position_mt5(mt5_mod: Any, position: Any, cfg: StagnationConfig) -> Tuple[bool, int, str]:
    symbol = str(getattr(position, "symbol", ""))
    ticket = int(getattr(position, "ticket", 0) or 0)
    volume = float(getattr(position, "volume", 0.0) or 0.0)
    pos_magic = int(getattr(position, "magic", 0) or 0)
    pos_type = int(getattr(position, "type", -1))
    tick = mt5_mod.symbol_info_tick(symbol)
    if tick is None:
        return False, -1, f"No tick available to close {symbol}"

    buy_type = int(getattr(mt5_mod, "POSITION_TYPE_BUY", 0))
    if pos_type == buy_type:
        order_type = int(getattr(mt5_mod, "ORDER_TYPE_SELL", 1))
        price = float(getattr(tick, "bid", 0.0) or 0.0)
    else:
        order_type = int(getattr(mt5_mod, "ORDER_TYPE_BUY", 0))
        price = float(getattr(tick, "ask", 0.0) or 0.0)

    if price <= 0:
        return False, -1, f"Invalid close price for {symbol}"

    request = {
        "action": int(getattr(mt5_mod, "TRADE_ACTION_DEAL", 1)),
        "symbol": symbol,
        "volume": volume,
        "type": order_type,
        "position": ticket,
        "price": price,
        "deviation": int(cfg.deviation_points),
        "magic": pos_magic,
        "comment": "NOUFAL_STAGNATION_HARVEST",
        "type_time": int(getattr(mt5_mod, "ORDER_TIME_GTC", 0)),
        "type_filling": int(getattr(mt5_mod, "ORDER_FILLING_IOC", 1)),
    }
    res = mt5_mod.order_send(request)
    done_code = int(getattr(mt5_mod, "TRADE_RETCODE_DONE", 10009))
    if res is not None and int(getattr(res, "retcode", -1)) == done_code:
        return True, done_code, f"Closed ticket {ticket} @ {price}"
    ret = int(getattr(res, "retcode", -1)) if res is not None else -1
    cmt = str(getattr(res, "comment", "unknown")) if res is not None else "None result"
    return False, ret, f"Close failed retcode={ret} ({cmt})"


def run_stagnation_guard(
    *,
    mt5_module: Any = None,
    managed_magics: Optional[Iterable[int]] = None,
    cfg: Optional[StagnationConfig] = None,
    shutdown_on_exit: bool = False,
) -> Dict[str, Any]:
    """Evaluate open bot positions on Account B (473214462) and harvest stagnant positive trades."""
    c = cfg or StagnationConfig()
    own_init = False
    mt5_mod = mt5_module
    if mt5_mod is None:
        import MetaTrader5 as mt5_mod  # type: ignore
        if mt5_mod.terminal_info() is None:
            if not mt5_mod.initialize():
                return {"success": False, "error": f"MT5 init failed: {mt5_mod.last_error()}"}
            own_init = True

    now_utc = datetime.now(timezone.utc)
    target_magics = {int(m) for m in managed_magics} if managed_magics is not None else set(ALL_BOT_MAGICS)
    summary: Dict[str, Any] = {
        "updated_at_utc": now_utc.isoformat(timespec="seconds"),
        "demo_only": True,
        "managed_magics": sorted(target_magics),
        "checked": 0,
        "harvested": 0,
        "advisories": 0,
        "evaluations": [],
        "errors": [],
    }

    try:
        ok_acc, acc_msg, login = _verify_account_b_demo(mt5_mod, c)
        summary["account_login"] = login
        summary["account_check"] = acc_msg
        if not ok_acc:
            summary["success"] = False
            summary["errors"].append(acc_msg)
            return summary

        positions = mt5_mod.positions_get() or []
        now_ts = time.time()

        for pos in positions:
            pm = int(getattr(pos, "magic", 0) or 0)
            if pm not in target_magics or pm not in ALL_BOT_MAGICS:
                continue

            summary["checked"] += 1
            ticket = int(getattr(pos, "ticket", 0) or 0)
            symbol = str(getattr(pos, "symbol", ""))
            engine_name = MAGIC_TO_ENGINE.get(pm, f"MAGIC_{pm}")
            buy_type = int(getattr(mt5_mod, "POSITION_TYPE_BUY", 0))
            side = "BUY" if int(getattr(pos, "type", -1)) == buy_type else "SELL"
            entry_px = float(getattr(pos, "price_open", 0.0) or 0.0)
            cur_px = float(getattr(pos, "price_current", 0.0) or 0.0)
            sl_px = float(getattr(pos, "sl", 0.0) or 0.0)
            tp_px = float(getattr(pos, "tp", 0.0) or 0.0)
            open_ts = float(getattr(pos, "time", 0.0) or 0.0)
            net_pnl = (
                float(getattr(pos, "profit", 0.0) or 0.0)
                + float(getattr(pos, "swap", 0.0) or 0.0)
                + float(getattr(pos, "commission", 0.0) or 0.0)
            )

            # Use latest tick time if available (matches broker server clock), else UTC epoch
            tick = mt5_mod.symbol_info_tick(symbol)
            ref_ts = float(getattr(tick, "time", 0.0) or 0.0) if tick is not None else now_ts
            if ref_ts <= 0:
                ref_ts = now_ts
            hold_minutes = max(0.0, (ref_ts - open_ts) / 60.0) if open_ts > 0 else 0.0

            m15_rates = mt5_mod.copy_rates_from_pos(symbol, getattr(mt5_mod, "TIMEFRAME_M15", 15), 0, 26)
            h1_rates = mt5_mod.copy_rates_from_pos(symbol, getattr(mt5_mod, "TIMEFRAME_H1", 16385), 0, 30)
            m5_count = min(120, max(10, int(hold_minutes / 5.0) + 2))
            m5_rates = mt5_mod.copy_rates_from_pos(symbol, getattr(mt5_mod, "TIMEFRAME_M5", 5), 0, m5_count)
            m5_since = [
                b for b in _rates_to_dicts(m5_rates, drop_forming=False)
                if b["time"] >= (open_ts - 300.0)
            ]

            ev = evaluate_stagnation_rules(
                symbol=symbol,
                side=side,
                entry_price=entry_px,
                current_price=cur_px,
                stop_loss=sl_px,
                take_profit=tp_px,
                hold_minutes=hold_minutes,
                net_pnl_usd=net_pnl,
                m15_bars=_rates_to_dicts(m15_rates, drop_forming=True),
                h1_bars=_rates_to_dicts(h1_rates, drop_forming=True),
                m5_since_open=m5_since,
                cfg=c,
            )
            ev["ticket"] = ticket
            ev["symbol"] = symbol
            ev["side"] = side
            ev["magic"] = pm
            ev["engine"] = engine_name
            ev["account_login"] = login
            ev["evaluated_at_utc"] = now_utc.isoformat(timespec="seconds")

            if ev["should_close"]:
                closed_ok, retcode, close_msg = _close_position_mt5(mt5_mod, pos, c)
                ev["action"] = "HARVEST_CLOSED" if closed_ok else "HARVEST_CLOSE_FAILED"
                ev["close_retcode"] = retcode
                ev["close_message"] = close_msg
                if closed_ok:
                    summary["harvested"] += 1
                    _send_telegram_alert(
                        f"[STAGNATION HARVEST] Closed {engine_name} ({pm}) {symbol} {side} #{ticket} "
                        f"after {ev['hold_minutes']}m | Locked P&L: ${net_pnl:+.2f} | Reasons: {'; '.join(ev['reasons'])}"
                    )
                else:
                    summary["errors"].append(f"#{ticket}: {close_msg}")
                _append_journal(ev)

            elif ev["should_advise"]:
                should_log_adv = False
                with _ADVISORY_COOLDOWN_LOCK:
                    last_t = _LAST_ADVISORY_BY_TICKET.get(ticket, 0.0)
                    if (now_ts - last_t) >= (c.advisory_cooldown_minutes * 60.0):
                        _LAST_ADVISORY_BY_TICKET[ticket] = now_ts
                        should_log_adv = True
                ev["action"] = "ADVISORY_LOGGED" if should_log_adv else "ADVISORY_COOLDOWN"
                if should_log_adv:
                    summary["advisories"] += 1
                    _append_journal(ev)
                    _send_telegram_alert(
                        f"[STAGNATION ADVISORY] {engine_name} ({pm}) {symbol} {side} #{ticket} stalled {ev['hold_minutes']}m "
                        f"(P&L ${net_pnl:+.2f} <= buffer; NOT force-closed). Reasons: {'; '.join(ev['reasons'])}"
                    )
            else:
                ev["action"] = "HOLD"

            summary["evaluations"].append(ev)

        summary["success"] = True
        if summary["checked"] > 0 or not STATUS_PATH.is_file():
            _write_status(summary)
        return summary
    except Exception as exc:
        summary["success"] = False
        summary["errors"].append(f"{type(exc).__name__}: {exc}")
        return summary
    finally:
        if own_init and shutdown_on_exit:
            try:
                mt5_mod.shutdown()
            except Exception:
                pass
