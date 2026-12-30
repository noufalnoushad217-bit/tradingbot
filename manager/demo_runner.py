"""
NOUFAL TRADING SYSTEM — CONTINUOUS DEMO RUNNER

MT5 closed M5 candles -> SystemManager -> AMD/SMC/MARKET -> CEO

Runtime policy:
- Exact MT5 DEMO account required; Live and Contest are blocked.
- AUTO_EXECUTE is enabled only after DEMO account verification.
- CEO approval remains mandatory for every order.
- Closed M5 candles only; one analysis per new candle per symbol.
- Last processed candle times are persisted to prevent restart replays.
"""

import argparse
import json
import os
import sys
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import MetaTrader5 as mt5
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from manager.system_manager import SystemManager
from manager.sr_shift_paper_ledger import SRShiftPaperLedger


SYMBOLS = ("XAUUSDm", "BTCUSDm")
TIMEFRAME = mt5.TIMEFRAME_M5
CANDLE_COUNT = 250
M15_CANDLE_COUNT = 400
H1_CANDLE_COUNT = 500
POLL_SECONDS = 5

# Explicitly enabled by the user's request, but applied only after DEMO verification.
ENABLE_DEMO_AUTO_EXECUTION = True

STATUS_FILE = Path(__file__).resolve().with_name("demo_runner_status.json")
LOCK_FILE = Path(__file__).resolve().with_name("demo_runner.lock")
STARTING_FILE = Path(__file__).resolve().with_name("demo_runner.starting")
STOP_FILE = Path(__file__).resolve().with_name("demo_runner.stop")


def acquire_runner_lock():
    """Keep one runner process at a time on Windows."""
    try:
        import msvcrt
    except ImportError:
        return None
    handle = LOCK_FILE.open("a+b")
    try:
        if LOCK_FILE.stat().st_size == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        try:
            handle.close()
        except OSError:
            pass
        return None
    return handle


def release_runner_lock(handle):
    """Safely unlock and close the cross-process runner lock."""
    if handle is None:
        return
    try:
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    except (ImportError, OSError, ValueError):
        pass
    try:
        handle.close()
    except OSError:
        pass


def _read_status():
    try:
        value = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _format_symbol_errors(symbol_errors):
    if not symbol_errors:
        return None
    return "; ".join(f"{sym}: {err}" for sym, err in symbol_errors.items())


def _sleep_with_stop_check(seconds):
    """Sleep in short slices so STOP_FILE is honored promptly without busy-waiting."""
    if seconds <= 0:
        return
    steps = max(1, int(seconds / 0.5))
    step_sleep = seconds / steps
    for _ in range(steps):
        if STOP_FILE.exists():
            break
        time.sleep(step_sleep)


def save_runner_status(**updates):
    """Persist runner status for the read-only dashboard."""
    data = _read_status()
    data.update(updates)
    data["updated_at"] = datetime.now().astimezone().isoformat()

    temp_file = STATUS_FILE.with_name(
        f"{STATUS_FILE.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    )
    try:
        temp_file.write_text(
            json.dumps(data, indent=2, default=str),
            encoding="utf-8",
        )
        for attempt in range(8):
            try:
                os.replace(temp_file, STATUS_FILE)
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.15 * (attempt + 1))
    except OSError as exc:
        # A transient OneDrive/file-indexer lock must not stop Demo analysis.
        print(f"[WARNING] Runner status update failed; continuing safely: {exc}")
        try:
            temp_file.unlink(missing_ok=True)
        except OSError:
            pass


def _is_verified_demo_account(account):
    """Accept only the exact MT5 DEMO trade mode; never Contest or Live."""
    demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", None)
    actual_mode = getattr(account, "trade_mode", None) if account is not None else None

    if demo_mode is None or actual_mode is None:
        return False

    try:
        return int(actual_mode) == int(demo_mode)
    except (TypeError, ValueError):
        return False


def get_closed_candles(symbol: str):
    """Fetch completed M5 candles only; position 0 (forming candle) is excluded."""
    info = mt5.symbol_info(symbol)

    if info is None:
        print(f"[WARNING] Symbol unavailable: {symbol}")
        return None

    if not info.visible and not mt5.symbol_select(symbol, True):
        print(f"[WARNING] Could not select {symbol}")
        return None

    rates = mt5.copy_rates_from_pos(
        symbol,
        TIMEFRAME,
        1,
        CANDLE_COUNT,
    )

    if rates is None or len(rates) < CANDLE_COUNT:
        print(
            f"[WARNING] Insufficient candles for {symbol}: "
            f"{mt5.last_error()}"
        )
        return None

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    return df


def get_closed_htf_candles(symbol: str, timeframe: int, count: int):
    """Fetch completed higher-timeframe candles (position 1 excludes forming bar)."""
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 1, int(count))
    if rates is None or len(rates) == 0:
        return None
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    return df


def sync_sr_shift_daily_stats(system: SystemManager, symbol: str) -> None:
    """Sync today's Oman GST (UTC+4) executed trades & closed SL losses from MT5 Demo history."""
    try:
        now_utc = datetime.now(timezone.utc)
        gst_tz = timezone(timedelta(hours=4))
        d_gst = now_utc.astimezone(gst_tz).date()
        day_start = datetime(d_gst.year, d_gst.month, d_gst.day, 0, 0, 0, tzinfo=gst_tz).astimezone(timezone.utc)
        deals = mt5.history_deals_get(day_start, now_utc + timedelta(minutes=2))
        if not deals:
            return
        magic = int(system._magic_number_for("SR_SHIFT", symbol))
        entry_in = int(getattr(mt5, "DEAL_ENTRY_IN", 0))
        entry_out = int(getattr(mt5, "DEAL_ENTRY_OUT", 1))
        trades_today = 0
        losses_today = 0
        for deal in deals:
            if str(getattr(deal, "symbol", "")).upper() != symbol.upper():
                continue
            if int(getattr(deal, "magic", -1) or -1) != magic:
                continue
            entry_type = int(getattr(deal, "entry", -1))
            if entry_type == entry_in:
                trades_today += 1
            elif entry_type == entry_out:
                profit = float(getattr(deal, "profit", 0.0) or 0.0)
                if profit < 0:
                    losses_today += 1
        system.sr_shift.sync_daily_stats(symbol, now_utc, trades_today, losses_today)
    except Exception as exc:
        print(f"[WARNING] Could not sync daily SR_SHIFT stats for {symbol}: {exc}")


def sync_ema_pull12_daily_stats(system: SystemManager, symbol: str) -> None:
    """Sync today's Oman GST (UTC+4) executed EMA_PULL12 trades & closed SL losses (magic 270003)."""
    try:
        now_utc = datetime.now(timezone.utc)
        gst_tz = timezone(timedelta(hours=4))
        d_gst = now_utc.astimezone(gst_tz).date()
        day_start = datetime(d_gst.year, d_gst.month, d_gst.day, 0, 0, 0, tzinfo=gst_tz).astimezone(timezone.utc)
        deals = mt5.history_deals_get(day_start, now_utc + timedelta(minutes=2))
        if not deals:
            return
        magic = int(system._magic_number_for("EMA_PULL12", symbol))
        entry_in = int(getattr(mt5, "DEAL_ENTRY_IN", 0))
        entry_out = int(getattr(mt5, "DEAL_ENTRY_OUT", 1))
        trades_today = 0
        losses_today = 0
        for deal in deals:
            if str(getattr(deal, "symbol", "")).upper() != symbol.upper():
                continue
            if int(getattr(deal, "magic", -1) or -1) != magic:
                continue
            entry_type = int(getattr(deal, "entry", -1))
            if entry_type == entry_in:
                trades_today += 1
            elif entry_type == entry_out:
                profit = float(getattr(deal, "profit", 0.0) or 0.0)
                if profit < 0:
                    losses_today += 1
        system.ema_pull12.sync_daily_stats(symbol, now_utc, trades_today, losses_today)
    except Exception as exc:
        print(f"[WARNING] Could not sync daily EMA_PULL12 stats for {symbol}: {exc}")


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="NOUFAL Demo Runner (MT5 verified DEMO account only)."
    )
    parser.add_argument(
        "--strategy",
        choices=["amd_smc", "sr_shift", "ema_pull12", "setup4", "all"],
        default=None,
        help="Active strategy mode (default: NOUFAL_STRATEGY_MODE env or amd_smc).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help=(
            "Analyze on the verified MT5 DEMO account but NEVER send orders. "
            "CEO-approved SR_SHIFT signals are tracked as paper trades "
            "(also enabled by NOUFAL_DRY_RUN=1)."
        ),
    )
    return parser.parse_args(argv)


def _engine_snapshot(result):
    """Compact per-engine view of the latest analysis for logs/status."""
    snapshot = {}
    details = result.details if isinstance(result.details, dict) else {}
    for key, name in (
        ("amd", "AMD"),
        ("smc", "SMC"),
        ("sr_shift", "SR_SHIFT"),
        ("ema_pull12", "EMA_PULL12"),
    ):
        module = details.get(key)
        if not isinstance(module, dict):
            continue
        rep = module.get("report") if isinstance(module.get("report"), dict) else {}
        snapshot[name] = {
            "status": module.get("status"),
            "valid": bool(rep.get("valid")),
            "direction": rep.get("direction"),
            "profile": rep.get("profile"),
            "setup_type": rep.get("setup_type"),
            "error": module.get("error"),
        }
    return snapshot


def _handle_sr_shift_signal(system, ledger, result, symbol, df, dry_run):
    """Journal SR_SHIFT signals and open dry-run paper trades. Never sends orders."""
    details = result.details if isinstance(result.details, dict) else {}
    module = details.get("sr_shift")
    if not isinstance(module, dict):
        return None
    rep = module.get("report") if isinstance(module.get("report"), dict) else {}
    if not rep.get("valid"):
        return None

    candle = df.iloc[-1]
    selected = str(result.source_engine or "").upper()
    approved_for_sr = bool(result.approved) and selected == "SR_SHIFT"
    if approved_for_sr and dry_run:
        action = "DRY_RUN_PAPER_TRADE"
    elif approved_for_sr and result.execution_attempted:
        action = "DEMO_ORDER_SENT" if result.execution_success else "DEMO_ORDER_FAILED"
    elif approved_for_sr:
        action = "APPROVED_NOT_EXECUTED"
    else:
        action = "NOT_APPROVED"

    ledger.journal(
        "signal",
        symbol=symbol,
        candle_time=pd.Timestamp(candle["time"]).isoformat(),
        direction=rep.get("direction"),
        strategy_profile=rep.get("profile"),
        setup_type=rep.get("setup_type"),
        entry=rep.get("entry"),
        stop_loss=rep.get("stop_loss"),
        take_profit=rep.get("target"),
        risk_reward=rep.get("risk_reward"),
        be_trigger_r=rep.get("be_trigger_r"),
        zone_low=rep.get("zone_low"),
        zone_high=rep.get("zone_high"),
        zone_touches=rep.get("zone_touches"),
        h1_trend=rep.get("h1_trend"),
        ceo_status=result.status,
        ceo_approved=bool(result.approved),
        ceo_selected_engine=result.source_engine,
        ceo_message=result.message,
        action=action,
        dry_run=bool(dry_run),
        magic_number=result.magic_number,
        order_comment=result.order_comment,
        execution=details.get("execution"),
    )
    print(
        f"[SR_SHIFT SIGNAL] {symbol} {rep.get('direction')} | profile={rep.get('profile')} "
        f"| setup={rep.get('setup_type')} | SL={rep.get('stop_loss')} TP={rep.get('target')} "
        f"| CEO={result.status} | action={action}"
    )

    if action != "DRY_RUN_PAPER_TRADE":
        return None

    tick = mt5.symbol_info_tick(symbol)
    record = ledger.open_trade(
        symbol=symbol,
        direction=str(rep.get("direction") or ""),
        signal_time=candle["time"],
        signal_close=candle["close"],
        stop_loss=rep.get("stop_loss"),
        take_profit=rep.get("target"),
        be_trigger_r=rep.get("be_trigger_r"),
        profile=rep.get("profile"),
        setup_type=rep.get("setup_type"),
        magic_number=result.magic_number,
        order_comment=result.order_comment,
        tick_bid=getattr(tick, "bid", None) if tick is not None else None,
        tick_ask=getattr(tick, "ask", None) if tick is not None else None,
    )
    print(
        f"[SR_SHIFT PAPER] {record.get('event_type')} {symbol} "
        f"{record.get('direction')} entry={record.get('entry')} "
        f"SL={record.get('stop_loss')} TP={record.get('take_profit')} "
        f"{record.get('reason') or ''}".rstrip()
    )
    return record


def main(argv=None):
    args = _parse_args(argv)
    requested_mode = (
        args.strategy.upper()
        if args.strategy
        else os.environ.get("NOUFAL_STRATEGY_MODE", "AMD_SMC").strip().upper()
    )
    dry_run = bool(args.dry_run) or (
        os.environ.get("NOUFAL_DRY_RUN", "").strip().lower() in {"1", "true", "yes"}
    )
    run_mode = "DRY_RUN" if dry_run else "DEMO_AUTO"

    print("=" * 64)
    print("NOUFAL TRADING SYSTEM — CONTINUOUS DEMO RUNNER")
    print("=" * 64)

    runner_lock = acquire_runner_lock()
    if runner_lock is None:
        print("A Demo runner is already active; duplicate start blocked.")
        return

    system = None
    mt5_initialized = False
    system_started = False

    try:
        STARTING_FILE.unlink(missing_ok=True)

        system = SystemManager(strategy_mode=requested_mode)
        system.config.DRY_RUN = bool(dry_run)
        ledger = SRShiftPaperLedger()
        engine_signals = {}

        save_runner_status(
            system_running=False,
            connected=False,
            mt5_connected=False,
            strategy_mode=system.config.STRATEGY_MODE,
            run_mode=run_mode,
            dry_run=bool(dry_run),
            magic_number=int(system.execution_config.magic_number),
            order_comment=str(system.execution_config.order_comment),
            paper_summary=ledger.summary(),
            demo_only=bool(system.config.DEMO_ONLY),
            auto_execute=False,
            require_ceo_approval=bool(system.config.REQUIRE_CEO_APPROVAL),
            last_error=None,
            symbol_errors={},
        )

        if system.config.DEMO_ONLY is not True:
            message = "STOPPED: DEMO_ONLY must be exactly True."
            print(message)
            save_runner_status(last_error=message)
            return

        if system.config.REQUIRE_CEO_APPROVAL is not True:
            message = "STOPPED: CEO approval must remain mandatory."
            print(message)
            save_runner_status(last_error=message)
            return

        if not mt5.initialize():
            error = f"MT5 connection failed: {mt5.last_error()}"
            print(error)
            save_runner_status(last_error=error)
            return

        mt5_initialized = True
        account = mt5.account_info()

        if not _is_verified_demo_account(account):
            message = (
                "STOPPED: exact MT5 DEMO account could not be verified. "
                "Live, Contest, and unknown account modes are blocked."
            )
            print(message)
            save_runner_status(
                system_running=False,
                connected=False,
                mt5_connected=True,
                demo_only=bool(system.config.DEMO_ONLY),
                auto_execute=False,
                last_error=message,
            )
            return

        # Confirm that the execution engine itself is configured demo-only.
        if getattr(system.execution_config, "demo_only", None) is not True:
            message = "STOPPED: ExecutionConfig.demo_only is not exactly True."
            print(message)
            save_runner_status(last_error=message, auto_execute=False)
            return

        # This is the only place AUTO_EXECUTE is enabled:
        # after the live MT5 account_info() has confirmed exact DEMO mode.
        # In DRY_RUN mode AUTO_EXECUTE stays False and no order is ever sent.
        if dry_run:
            system.config.AUTO_EXECUTE = False
        else:
            system.config.AUTO_EXECUTE = bool(ENABLE_DEMO_AUTO_EXECUTION)

            if system.config.AUTO_EXECUTE is not True:
                message = "STOPPED: Demo auto-execution switch is disabled."
                print(message)
                save_runner_status(last_error=message, auto_execute=False)
                return

        saved_status = _read_status()
        saved_candles = saved_status.get("last_candle_times", {})
        if not isinstance(saved_candles, dict):
            saved_candles = {}
        last_candle_times = {
            str(symbol): str(candle_time)
            for symbol, candle_time in saved_candles.items()
        }
        symbol_errors = {}

        save_runner_status(
            system_running=True,
            connected=True,
            mt5_connected=True,
            demo_only=bool(system.config.DEMO_ONLY),
            auto_execute=bool(system.config.AUTO_EXECUTE),
            require_ceo_approval=bool(system.config.REQUIRE_CEO_APPROVAL),
            server=str(getattr(account, "server", "")),
            last_error=None,
            symbol_errors={},
            last_candle_times=dict(last_candle_times),
            strategy_mode=system.config.STRATEGY_MODE,
            run_mode=run_mode,
            dry_run=bool(dry_run),
            magic_number=int(system.execution_config.magic_number),
            order_comment=str(system.execution_config.order_comment),
            paper_summary=ledger.summary(),
            run_started_at=datetime.now().astimezone().isoformat(),
            run_id=ledger.run_id,
        )

        print("MT5 connected:", getattr(account, "server", "verified DEMO"))
        print("Account mode: DEMO (exact mode verified)")
        print("Live account orders: BLOCKED")
        print("Contest account orders: BLOCKED")
        if dry_run:
            print("Automatic execution: DISABLED (DRY-RUN — no MT5 orders are sent)")
            print("SR_SHIFT approved signals: tracked as paper trades in manager/sr_shift_journal.jsonl")
        else:
            print("Automatic execution: ENABLED (DEMO ONLY)")
        print("CEO approval: REQUIRED")
        print("Strategy mode:", system.config.STRATEGY_MODE)
        print(
            "Source attribution: magic=",
            system.execution_config.magic_number,
            "| comment=",
            system.execution_config.order_comment,
        )
        print("Symbols:", ", ".join(SYMBOLS))
        print("Timeframe: M5 | Closed candles only")
        print("Polling interval:", POLL_SECONDS, "seconds")
        print("Press Ctrl+C to stop.")
        print()

        system.start()
        system_started = True

        while True:
            if STOP_FILE.exists():
                print("Dashboard requested a stop; stopping runner cleanly.")
                break

            # Re-verify account mode during runtime; stop on any uncertainty/change.
            current_account = mt5.account_info()
            if not _is_verified_demo_account(current_account):
                raise RuntimeError(
                    "MT5 account is no longer verifiably DEMO; runner stopped."
                )

            # Run breakeven / trailing SL protection for this engine's open Demo positions.
            try:
                protection = system.manage_open_positions()
                if protection.get("modified", 0) > 0:
                    print(
                        f"[PROTECTION] Updated SL on {protection['modified']} "
                        f"of {protection.get('managed', 0)} managed Demo position(s)."
                    )
                for prot_error in protection.get("errors") or []:
                    print(f"[PROTECTION WARNING] {prot_error}")
            except Exception as exc:
                print(f"[PROTECTION WARNING] {type(exc).__name__}: {exc}")

            stop_requested = False
            for symbol in SYMBOLS:
                if STOP_FILE.exists():
                    print("Dashboard requested a stop; stopping runner cleanly.")
                    stop_requested = True
                    break
                try:
                    df = get_closed_candles(symbol)
                    if df is None:
                        continue

                    candle_time = pd.Timestamp(df.iloc[-1]["time"])
                    candle_key = candle_time.isoformat()

                    # Restart-safe duplicate-candle protection.
                    if last_candle_times.get(symbol) == candle_key:
                        continue

                    if STOP_FILE.exists():
                        print("Dashboard requested a stop; stopping runner cleanly.")
                        stop_requested = True
                        break

                    # Persist before analysis to avoid replay after a crash/restart.
                    last_candle_times[symbol] = candle_key
                    save_runner_status(
                        last_candle_times=dict(last_candle_times),
                        last_symbol=symbol,
                        last_candle_time=candle_key,
                        system_running=True,
                        connected=True,
                        mt5_connected=True,
                        demo_only=bool(system.config.DEMO_ONLY),
                        auto_execute=bool(system.config.AUTO_EXECUTE),
                        require_ceo_approval=bool(system.config.REQUIRE_CEO_APPROVAL),
                    )

                    print("-" * 64)
                    print(
                        f"[CLOSED CANDLE] {symbol} | "
                        f"{candle_time} | Close={df.iloc[-1]['close']}"
                    )

                    m15_df = None
                    h1_df = None
                    mode_upper = system.config.STRATEGY_MODE
                    sr_active = mode_upper in {"SR_SHIFT", "ALL"} or (
                        mode_upper == "SETUP4"
                        and system._setup4_engine_for_symbol(symbol) == "SR_SHIFT"
                    )
                    ema_active = mode_upper in {"EMA_PULL12", "ALL"} or (
                        mode_upper == "SETUP4"
                        and system._setup4_engine_for_symbol(symbol) == "EMA_PULL12"
                    )
                    if sr_active or ema_active:
                        # Resolve open dry-run paper trades on newly closed bars first.
                        if dry_run and sr_active:
                            info = mt5.symbol_info(symbol)
                            point = float(getattr(info, "point", 0.0) or 0.0) if info else 0.0
                            closed = ledger.update(symbol, df, point=point)
                            if closed is not None:
                                system.sr_shift.record_trade_outcome(
                                    symbol, closed.get("exit_time"), closed.get("outcome")
                                )
                                print(
                                    f"[SR_SHIFT PAPER] CLOSED {symbol} {closed.get('direction')} "
                                    f"| outcome={closed.get('outcome')} | R={closed.get('r_multiple')} "
                                    f"| profile={closed.get('strategy_profile')}"
                                )
                                save_runner_status(last_paper_event=closed)
                        m15_df = get_closed_htf_candles(
                            symbol, mt5.TIMEFRAME_M15, M15_CANDLE_COUNT
                        )
                        h1_df = get_closed_htf_candles(
                            symbol, mt5.TIMEFRAME_H1, H1_CANDLE_COUNT
                        )
                        if sr_active:
                            sync_sr_shift_daily_stats(system, symbol)
                            if dry_run:
                                paper_stats = ledger.daily_stats(symbol)
                                system.sr_shift.sync_daily_stats(
                                    symbol,
                                    datetime.now(timezone.utc),
                                    paper_stats["trades_today"],
                                    paper_stats["losses_today"],
                                )
                        if ema_active:
                            sync_ema_pull12_daily_stats(system, symbol)

                    result = system.analyze(
                        df,
                        symbol,
                        m15_data=m15_df,
                        h1_data=h1_df,
                    )

                    print("Status:", result.status)
                    print("Direction:", result.direction)
                    print("Strategy:", result.strategy)
                    print(
                        "Source engine:",
                        result.source_engine or "-",
                        "| profile:", result.strategy_profile or "-",
                        "| magic:", result.magic_number,
                        "| comment:", result.order_comment or "-",
                        "| run mode:", run_mode,
                    )
                    print("Confidence:", result.confidence)
                    print("CEO approved:", result.approved)
                    print("Execution attempted:", result.execution_attempted)
                    print("Execution success:", result.execution_success)
                    print("Message:", result.message)

                    engine_signals[symbol] = {
                        "candle_time": candle_key,
                        "engines": _engine_snapshot(result),
                        "selected_engine": result.source_engine,
                    }
                    paper_event = None
                    if sr_active:
                        paper_event = _handle_sr_shift_signal(
                            system, ledger, result, symbol, df, dry_run
                        )

                    symbol_errors.pop(symbol, None)
                    active_error = _format_symbol_errors(symbol_errors)
                    stop_requested = STOP_FILE.exists()

                    save_runner_status(
                        system_running=not stop_requested,
                        connected=not stop_requested,
                        mt5_connected=not stop_requested,
                        demo_only=bool(system.config.DEMO_ONLY),
                        strategy_mode=system.config.STRATEGY_MODE,
                        auto_execute=(
                            bool(system.config.AUTO_EXECUTE) and not stop_requested
                        ),
                        require_ceo_approval=bool(system.config.REQUIRE_CEO_APPROVAL),
                        last_symbol=symbol,
                        last_candle_time=candle_key,
                        last_status=str(result.status),
                        direction=str(result.direction),
                        strategy=str(result.strategy),
                        confidence=str(result.confidence),
                        ceo_approved=bool(result.approved),
                        execution_attempted=bool(result.execution_attempted),
                        execution_success=bool(result.execution_success),
                        last_message=str(result.message),
                        last_error=active_error,
                        symbol_errors=dict(symbol_errors),
                        last_candle_times=dict(last_candle_times),
                        run_mode=run_mode,
                        dry_run=bool(dry_run),
                        source_engine=result.source_engine,
                        strategy_profile=result.strategy_profile,
                        setup_type=result.setup_type,
                        magic_number=result.magic_number,
                        order_comment=result.order_comment,
                        engine_signals=dict(engine_signals),
                        paper_summary=ledger.summary(),
                        **({"last_paper_event": paper_event} if paper_event else {}),
                    )

                    if stop_requested:
                        print("Dashboard requested a stop; stopping runner cleanly.")
                        break

                except KeyboardInterrupt:
                    raise
                except Exception as exc:
                    err_text = f"{type(exc).__name__}: {exc}"
                    print(f"[ERROR] {symbol}: {err_text}")
                    traceback.print_exc()
                    symbol_errors[symbol] = err_text
                    active_error = _format_symbol_errors(symbol_errors)
                    stop_requested = STOP_FILE.exists()
                    save_runner_status(
                        system_running=not stop_requested,
                        last_symbol=symbol,
                        last_error=active_error,
                        symbol_errors=dict(symbol_errors),
                    )
                    if stop_requested:
                        print("Dashboard requested a stop; stopping runner cleanly.")
                        break

            if stop_requested or STOP_FILE.exists():
                if not stop_requested:
                    print("Dashboard requested a stop; stopping runner cleanly.")
                break

            save_runner_status(
                system_running=True,
                connected=True,
                mt5_connected=True,
                demo_only=bool(system.config.DEMO_ONLY),
                auto_execute=bool(system.config.AUTO_EXECUTE),
                require_ceo_approval=bool(system.config.REQUIRE_CEO_APPROVAL),
                last_error=_format_symbol_errors(symbol_errors),
                symbol_errors=dict(symbol_errors),
            )
            _sleep_with_stop_check(POLL_SECONDS)

    except KeyboardInterrupt:
        print("\nStop requested by user.")

    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {exc}"
        print(f"[FATAL] {error_msg}")
        traceback.print_exc()
        save_runner_status(
            system_running=False,
            connected=False,
            mt5_connected=False,
            auto_execute=False,
            last_error=error_msg,
        )

    finally:
        demo_only_flag = (
            bool(system.config.DEMO_ONLY) if system is not None else True
        )
        require_ceo_flag = (
            bool(system.config.REQUIRE_CEO_APPROVAL)
            if system is not None
            else True
        )
        save_runner_status(
            system_running=False,
            connected=False,
            mt5_connected=False,
            demo_only=demo_only_flag,
            auto_execute=False,
            require_ceo_approval=require_ceo_flag,
        )
        if system is not None and system_started:
            try:
                system.stop()
            except Exception as exc:
                print(f"[WARNING] System stop error: {exc}")
        if mt5_initialized:
            try:
                mt5.shutdown()
            except Exception as exc:
                print(f"[WARNING] MT5 shutdown error: {exc}")
        for marker in (STOP_FILE, STARTING_FILE):
            try:
                marker.unlink(missing_ok=True)
            except OSError:
                pass
        release_runner_lock(runner_lock)
        print("Demo runner stopped by request or system exit.")


if __name__ == "__main__":
    main()

