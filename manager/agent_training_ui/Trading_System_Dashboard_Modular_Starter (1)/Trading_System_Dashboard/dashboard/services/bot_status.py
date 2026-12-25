"""Read exact MT5 Demo runner status and read-only Demo positions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import sys

BASE_DIR = Path(__file__).resolve().parents[1]
TRADINGBOT_DIR = None
for parent in BASE_DIR.parents:
    if (parent / "manager" / "system_manager.py").is_file():
        TRADINGBOT_DIR = parent
        break
if TRADINGBOT_DIR is not None and str(TRADINGBOT_DIR) not in sys.path:
    sys.path.insert(0, str(TRADINGBOT_DIR))

try:
    from dashboard.services.engine_attribution import (
        build_engine_boxes,
        classify_trade_source,
        summarize_by_engine,
    )
except ImportError:
    from services.engine_attribution import (
        build_engine_boxes,
        classify_trade_source,
        summarize_by_engine,
    )


def _source_label(magic, comment="", strategy=""):
    """Engine attribution label from unified engine_attribution registry."""
    return classify_trade_source(magic, comment, strategy)


def _tail_jsonl(path, limit=25):
    """Read the latest JSONL events from an append-only journal read-only."""
    if not path.is_file():
        return []
    try:
        with path.open("rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 256 * 1024))
            chunk = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    events = []
    for line in chunk.splitlines()[-limit * 2:]:
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            events.append(item)
    return events[-limit:]


def _tail_sr_shift_journal(limit=25):
    """Read the latest SR_SHIFT journal events (signals / paper trades) read-only."""
    if TRADINGBOT_DIR is None:
        return []
    return _tail_jsonl(TRADINGBOT_DIR / "manager" / "sr_shift_journal.jsonl", limit=limit)


def _read_tg_signal_state(limit=20):
    """Read isolated Telegram signal listener status and recent journal events read-only."""
    if TRADINGBOT_DIR is None:
        return None, []
    mgr = TRADINGBOT_DIR / "manager"
    tg_status = None
    st_path = mgr / "tg_signal_status.json"
    if st_path.is_file():
        try:
            parsed = json.loads(st_path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                tg_status = parsed
        except (OSError, ValueError):
            tg_status = None
    tg_events = _tail_jsonl(mgr / "tg_signal_journal.jsonl", limit=limit)
    return tg_status, tg_events


def get_status():
    """Return runner heartbeat and positions; never place or alter orders."""
    status = {
        "connected": False,
        "system_running": False,
        "mt5_connected": False,
        "demo_only": False,
        "auto_execute": False,
        "symbol": "XAUUSDm",
        "account_balance": None,
        "account_equity": None,
        "account_server": None,
        "open_positions": None,
        "positions": None,
        "floating_profit": None,
        "message": "",
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "runner_last_seen": None,
        "last_symbol": None,
        "last_status": None,
        "direction": None,
        "strategy": None,
        "confidence": None,
        "ceo_approved": None,
        "execution_attempted": None,
        "execution_success": None,
        "last_message": None,
        "last_error": None,
        "strategy_mode": None,
        "run_mode": None,
        "dry_run": None,
        "source_engine": None,
        "strategy_profile": None,
        "setup_type": None,
        "magic_number": None,
        "order_comment": None,
        "engine_signals": None,
        "paper_summary": None,
        "last_paper_event": None,
        "sr_shift_events": [],
        "tg_signal_status": None,
        "tg_signal_events": [],
        "engine_attribution_summary": [],
        "engine_boxes": [],
    }
    if TRADINGBOT_DIR is None:
        status["message"] = "Trading bot project was not found."
        return status

    runner_file = TRADINGBOT_DIR / "manager" / "demo_runner_status.json"
    if runner_file.is_file():
        try:
            runner = json.loads(runner_file.read_text(encoding="utf-8"))
            if isinstance(runner, dict):
                updated_at = runner.get("updated_at")
                status["runner_last_seen"] = updated_at
                age = float("inf")
                if updated_at:
                    seen = datetime.fromisoformat(str(updated_at))
                    if seen.tzinfo is None:
                        seen = seen.replace(tzinfo=timezone.utc)
                    age = (datetime.now(timezone.utc) - seen.astimezone(timezone.utc)).total_seconds()
                active = runner.get("system_running") is True and 0 <= age <= 20
                status["system_running"] = active
                status["auto_execute"] = active and runner.get("auto_execute") is True
                for key in (
                    "last_symbol", "last_status", "direction", "strategy",
                    "confidence", "ceo_approved", "execution_attempted",
                    "execution_success", "last_message", "last_error",
                    "strategy_mode", "run_mode", "dry_run", "source_engine",
                    "strategy_profile", "setup_type", "magic_number",
                    "order_comment", "engine_signals", "paper_summary",
                    "last_paper_event",
                ):
                    if key in runner:
                        status[key] = runner[key]
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            status["message"] = f"Runner status could not be read: {exc}"

    status["sr_shift_events"] = _tail_sr_shift_journal()
    tg_status, tg_events = _read_tg_signal_state()
    status["tg_signal_status"] = tg_status
    status["tg_signal_events"] = tg_events

    try:
        import MetaTrader5 as mt5
    except ImportError:
        status["message"] = "MetaTrader5 is unavailable in the dashboard Python environment."
        return status

    if not mt5.initialize():
        status["message"] = f"MT5 connection failed: {mt5.last_error()}"
        return status

    try:
        terminal = mt5.terminal_info()
        account = mt5.account_info()
        if terminal is None or account is None:
            status["message"] = f"MT5 account could not be verified: {mt5.last_error()}"
            return status

        status["mt5_connected"] = True
        status["connected"] = True
        demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", None)
        try:
            demo_verified = demo_mode is not None and int(account.trade_mode) == int(demo_mode)
        except (AttributeError, TypeError, ValueError):
            demo_verified = False
        status["demo_only"] = demo_verified
        if not demo_verified:
            status["connected"] = False
            status["account_balance"] = None
            status["account_equity"] = None
            status["open_positions"] = None
            status["positions"] = None
            status["message"] = "MT5 is not on an exact Demo account. Account and position details are hidden."
            return status

        status["account_server"] = str(getattr(account, "server", ""))
        status["account_balance"] = float(account.balance)
        status["account_equity"] = float(account.equity)
        positions = mt5.positions_get()
        if positions is None:
            status["message"] = f"Demo positions could not be verified: {mt5.last_error()}"
            return status

        buy_type = int(getattr(mt5, "POSITION_TYPE_BUY", 0))
        status["positions"] = [
            {
                "ticket": int(getattr(position, "ticket", 0)),
                "magic": int(getattr(position, "magic", 0)),
                "comment": str(getattr(position, "comment", "") or ""),
                "source": _source_label(getattr(position, "magic", 0), getattr(position, "comment", "")),
                "symbol": str(getattr(position, "symbol", "")),
                "side": "BUY" if int(getattr(position, "type", -1)) == buy_type else "SELL",
                "volume": float(getattr(position, "volume", 0.0)),
                "price_open": float(getattr(position, "price_open", 0.0)),
                "stop_loss": float(getattr(position, "sl", 0.0)),
                "take_profit": float(getattr(position, "tp", 0.0)),
                "profit": float(getattr(position, "profit", 0.0)),
            }
            for position in positions
        ]
        status["open_positions"] = len(positions)
        status["floating_profit"] = sum(float(getattr(position, "profit", 0.0)) for position in positions)
        status["trade_history"] = []
        try:
            end_time = datetime.now()
            start_time = end_time - timedelta(days=7)
            order_sltp = {}
            try:
                hist_orders = mt5.history_orders_get(start_time, end_time)
                for ho in hist_orders or ():
                    pid = int(getattr(ho, "position_id", 0) or getattr(ho, "ticket", 0) or 0)
                    if pid <= 0:
                        continue
                    sl_v = float(getattr(ho, "sl", 0.0) or 0.0)
                    tp_v = float(getattr(ho, "tp", 0.0) or 0.0)
                    if sl_v > 0 or tp_v > 0:
                        prev = order_sltp.get(pid) or {}
                        if sl_v > 0:
                            prev["sl"] = sl_v
                        if tp_v > 0:
                            prev["tp"] = tp_v
                        order_sltp[pid] = prev
            except Exception:
                order_sltp = {}

            deals = mt5.history_deals_get(start_time, end_time)
            if deals is not None:
                buy_deal = int(getattr(mt5, "DEAL_TYPE_BUY", 0))
                entry_in = int(getattr(mt5, "DEAL_ENTRY_IN", 0))
                entry_out = int(getattr(mt5, "DEAL_ENTRY_OUT", 1))
                reason_tp = int(getattr(mt5, "DEAL_REASON_TP", 5))
                reason_sl = int(getattr(mt5, "DEAL_REASON_SL", 4))
                for deal in reversed(list(deals)[-50:]):
                    deal_type = int(getattr(deal, "type", -1))
                    if deal_type not in {buy_deal, int(getattr(mt5, "DEAL_TYPE_SELL", 1))}:
                        continue
                    entry_code = int(getattr(deal, "entry", -1))
                    reason_code = int(getattr(deal, "reason", -1))
                    gross = float(getattr(deal, "profit", 0.0))
                    commission = float(getattr(deal, "commission", 0.0))
                    swap = float(getattr(deal, "swap", 0.0))
                    fee = float(getattr(deal, "fee", 0.0))
                    deal_time = int(getattr(deal, "time", 0))
                    pid = int(getattr(deal, "position_id", 0) or 0)
                    sltp = order_sltp.get(pid) or {}
                    status["trade_history"].append({
                        "ticket": int(getattr(deal, "ticket", 0)),
                        "magic": int(getattr(deal, "magic", 0)),
                        "comment": str(getattr(deal, "comment", "") or ""),
                        "source": _source_label(getattr(deal, "magic", 0), getattr(deal, "comment", "")),
                        "order": int(getattr(deal, "order", 0)),
                        "position_id": pid,
                        "time": datetime.fromtimestamp(deal_time, timezone.utc).astimezone().isoformat(timespec="seconds") if deal_time else "",
                        "symbol": str(getattr(deal, "symbol", "")),
                        "side": "BUY" if deal_type == buy_deal else "SELL",
                        "entry": "OPEN" if entry_code == entry_in else "CLOSE" if entry_code == entry_out else "OTHER",
                        "reason": "TP" if reason_code == reason_tp else "SL" if reason_code == reason_sl else "",
                        "stop_loss": sltp.get("sl"),
                        "take_profit": sltp.get("tp"),
                        "volume": float(getattr(deal, "volume", 0.0)),
                        "price": float(getattr(deal, "price", 0.0)),
                        "profit": gross + commission + swap + fee,
                    })
        except Exception as exc:
            status["history_message"] = f"Demo deal history could not be read: {type(exc).__name__}: {exc}"
        status["engine_attribution_summary"] = summarize_by_engine(
            status["positions"],
            status["trade_history"],
        )
        status["engine_boxes"] = build_engine_boxes(
            status["positions"],
            status["trade_history"],
            sr_events=status["sr_shift_events"],
            tg_events=status["tg_signal_events"],
        )
        status["message"] = "Verified Demo account. Positions and recent fills are shown read-only."
        return status
    finally:
        mt5.shutdown()



