"""
NOUFAL TRADING SYSTEM — ISOLATED PER-ENGINE MT5 DEMO WORKER

Allows running additional strategy modes (e.g. EMA_PULL12 / magic 270003,
AMD_SMC / magic 270001) concurrently alongside the primary SR_SHIFT Demo runner
without colliding on demo_runner.lock or demo_runner_status.json.

Safety:
    - Exact MT5 DEMO account required; Live and Contest accounts are blocked.
    - DEMO_ONLY = True and REQUIRE_CEO_APPROVAL = True strictly enforced.
    - Closed M5 candles only; restart-safe per-engine lock & status files.
    - Isolated by magic number (270001 AMD/SMC, 270003 EMA_PULL12).
"""

from __future__ import annotations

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

MANAGER_DIR = Path(__file__).resolve().parent
SYMBOLS = ("XAUUSDm", "BTCUSDm")
TIMEFRAME = mt5.TIMEFRAME_M5
CANDLE_COUNT = 250
M15_CANDLE_COUNT = 400
H1_CANDLE_COUNT = 500
POLL_SECONDS = 5


def _acquire_lock(lock_file: Path):
    try:
        import msvcrt
    except ImportError:
        return None
    handle = lock_file.open("a+b")
    try:
        if lock_file.stat().st_size == 0:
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


def _release_lock(handle) -> None:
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


def _is_verified_demo(account) -> bool:
    demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", None)
    actual_mode = getattr(account, "trade_mode", None) if account is not None else None
    if demo_mode is None or actual_mode is None:
        return False
    try:
        return int(actual_mode) == int(demo_mode)
    except (TypeError, ValueError):
        return False


def _save_status(status_file: Path, **updates) -> None:
    data = {}
    try:
        loaded = json.loads(status_file.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError):
        pass
    data.update(updates)
    data["updated_at"] = datetime.now().astimezone().isoformat()
    tmp = status_file.with_name(f"{status_file.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        for attempt in range(8):
            try:
                os.replace(tmp, status_file)
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.15 * (attempt + 1))
    except OSError as exc:
        print(f"[WARNING] Status write failed ({status_file.name}): {exc}")
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _get_closed_candles(symbol: str, timeframe: int, count: int):
    info = mt5.symbol_info(symbol)
    if info is None:
        return None
    if not info.visible and not mt5.symbol_select(symbol, True):
        return None
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 1, int(count))
    if rates is None or len(rates) == 0:
        return None
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    return df


def _sync_ema_daily_stats(system: SystemManager, symbol: str) -> None:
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
            et = int(getattr(deal, "entry", -1))
            if et == entry_in:
                trades_today += 1
            elif et == entry_out and float(getattr(deal, "profit", 0.0) or 0.0) < 0:
                losses_today += 1
        system.ema_pull12.sync_daily_stats(symbol, now_utc, trades_today, losses_today)
    except Exception as exc:
        print(f"[WARNING] Daily EMA_PULL12 sync failed ({symbol}): {exc}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Isolated per-engine MT5 Demo worker.")
    parser.add_argument("--strategy", required=True, choices=["amd_smc", "ema_pull12", "sr_shift", "setup4"])
    parser.add_argument("--lot", type=float, default=0.01, help="Small test lot size (default: 0.01).")
    parser.add_argument("--dry-run", action="store_true", default=False)
    args = parser.parse_args(argv)

    mode = args.strategy.upper()
    slug = args.strategy.lower()
    lock_file = MANAGER_DIR / f"demo_runner_{slug}.lock"
    status_file = MANAGER_DIR / f"demo_runner_{slug}_status.json"
    stop_file = MANAGER_DIR / f"demo_runner_{slug}.stop"

    lock = _acquire_lock(lock_file)
    if lock is None:
        print(f"Worker for {mode} is already active; duplicate start blocked.")
        return 0

    mt5_ok = False
    system = None
    started = False
    try:
        stop_file.unlink(missing_ok=True)
        system = SystemManager(strategy_mode=mode)
        system.config.DEFAULT_VOLUME = float(args.lot)
        system.execution_config.default_lot = float(args.lot)
        system.config.DRY_RUN = bool(args.dry_run)

        if system.config.DEMO_ONLY is not True or getattr(system.execution_config, "demo_only", None) is not True:
            raise RuntimeError("STOPPED: DEMO_ONLY must be strictly True.")
        if system.config.REQUIRE_CEO_APPROVAL is not True:
            raise RuntimeError("STOPPED: REQUIRE_CEO_APPROVAL must be strictly True.")

        if not mt5.initialize():
            raise RuntimeError(f"MT5 initialization failed: {mt5.last_error()}")
        mt5_ok = True

        account = mt5.account_info()
        if not _is_verified_demo(account):
            raise RuntimeError("STOPPED: Exact MT5 DEMO account could not be verified (Live/Contest blocked).")

        system.config.AUTO_EXECUTE = not bool(args.dry_run)
        run_mode = "DRY_RUN" if args.dry_run else "DEMO_AUTO"

        saved = {}
        try:
            saved = json.loads(status_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        last_candles = dict(saved.get("last_candle_times") or {}) if isinstance(saved, dict) else {}
        symbol_errors = {}

        print("=" * 64)
        print(f"NOUFAL ISOLATED DEMO WORKER — {mode}")
        print("=" * 64)
        print(f"MT5 connected    : {getattr(account, 'server', 'verified DEMO')}")
        print("Account mode     : DEMO (exact mode verified; Live/Contest BLOCKED)")
        print(f"Run mode         : {run_mode} | AUTO_EXECUTE={system.config.AUTO_EXECUTE}")
        print(f"CEO approval     : REQUIRED ({system.config.REQUIRE_CEO_APPROVAL})")
        print(f"Attribution      : magic={system.execution_config.magic_number} | comment={system.execution_config.order_comment}")
        print(f"Lot size         : {system.config.DEFAULT_VOLUME}")
        print(f"Symbols          : {', '.join(SYMBOLS)}")
        print(f"Status file      : {status_file.name}")
        print("=" * 64)

        _save_status(
            status_file,
            system_running=True,
            mt5_connected=True,
            demo_only=True,
            require_ceo_approval=True,
            auto_execute=bool(system.config.AUTO_EXECUTE),
            dry_run=bool(args.dry_run),
            run_mode=run_mode,
            strategy_mode=mode,
            magic_number=int(system.execution_config.magic_number),
            order_comment=str(system.execution_config.order_comment),
            lot_size=float(system.config.DEFAULT_VOLUME),
            server=str(getattr(account, "server", "")),
            pid=os.getpid(),
            last_error=None,
            symbol_errors={},
            last_candle_times=dict(last_candles),
        )

        system.start()
        started = True

        while not stop_file.exists():
            if not _is_verified_demo(mt5.account_info()):
                raise RuntimeError("MT5 account is no longer verifiably DEMO; worker stopped.")

            if system.config.AUTO_EXECUTE:
                try:
                    system.manage_open_positions()
                except Exception as exc:
                    print(f"[{mode} PROTECTION WARNING] {exc}")

            for symbol in SYMBOLS:
                if stop_file.exists():
                    break
                try:
                    df = _get_closed_candles(symbol, TIMEFRAME, CANDLE_COUNT)
                    if df is None or len(df) < CANDLE_COUNT:
                        continue
                    candle_key = pd.Timestamp(df.iloc[-1]["time"]).isoformat()
                    if last_candles.get(symbol) == candle_key:
                        continue
                    last_candles[symbol] = candle_key

                    m15_df = None
                    h1_df = None
                    h4_df = None
                    if mode in {"EMA_PULL12", "SR_SHIFT", "SETUP4"}:
                        m15_df = _get_closed_candles(symbol, mt5.TIMEFRAME_M15, M15_CANDLE_COUNT)
                        h1_df = _get_closed_candles(symbol, mt5.TIMEFRAME_H1, H1_CANDLE_COUNT)
                        if mode == "EMA_PULL12":
                            _sync_ema_daily_stats(system, symbol)
                    elif mode == "AMD_SMC":
                        h1_df = _get_closed_candles(symbol, mt5.TIMEFRAME_H1, 150)
                        h4_df = _get_closed_candles(symbol, mt5.TIMEFRAME_H4, 120)

                    result = system.analyze(df, symbol, m15_data=m15_df, h1_data=h1_df, h4_data=h4_df)
                    print(
                        f"[{mode}] {symbol} {candle_key} | Status={result.status} | Dir={result.direction} "
                        f"| Engine={result.source_engine} | Magic={result.magic_number} "
                        f"| Exec={result.execution_attempted}/{result.execution_success}"
                    )
                    symbol_errors.pop(symbol, None)
                    _save_status(
                        status_file,
                        system_running=True,
                        last_symbol=symbol,
                        last_candle_time=candle_key,
                        last_status=str(result.status),
                        direction=str(result.direction),
                        source_engine=result.source_engine,
                        magic_number=int(result.magic_number or system.execution_config.magic_number),
                        order_comment=str(result.order_comment or system.execution_config.order_comment),
                        ceo_approved=bool(result.approved),
                        execution_attempted=bool(result.execution_attempted),
                        execution_success=bool(result.execution_success),
                        last_message=str(result.message),
                        last_error=None if not symbol_errors else str(symbol_errors),
                        symbol_errors=dict(symbol_errors),
                        last_candle_times=dict(last_candles),
                    )
                except Exception as exc:
                    symbol_errors[symbol] = f"{type(exc).__name__}: {exc}"
                    print(f"[{mode} ERROR] {symbol}: {symbol_errors[symbol]}")
                    traceback.print_exc()
                    _save_status(status_file, last_error=str(symbol_errors), symbol_errors=dict(symbol_errors))

            for _ in range(POLL_SECONDS * 2):
                if stop_file.exists():
                    break
                time.sleep(0.5)
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"[{mode} FATAL] {type(exc).__name__}: {exc}")
        _save_status(status_file, system_running=False, auto_execute=False, last_error=f"{type(exc).__name__}: {exc}")
        return 1
    finally:
        _save_status(status_file, system_running=False, auto_execute=False)
        if system is not None and started:
            try:
                system.stop()
            except Exception:
                pass
        if mt5_ok:
            try:
                mt5.shutdown()
            except Exception:
                pass
        stop_file.unlink(missing_ok=True)
        _release_lock(lock)


if __name__ == "__main__":
    raise SystemExit(main())
