"""
NOUFAL TRADING SYSTEM — STANDALONE ISOLATED TELEGRAM SIGNAL RUNNER

Runs the read-only Telethon user-session listener bound to ONE target Telegram
group/channel. Completely isolated from demo_runner.py, SystemManager, and all
strategy engines (SR_SHIFT, EMA_PULL12, AMD, SMC).

Usage:
    # 1. Start safe DRY-RUN listener pinned ONLY to @XAUUSDGOLDMASTER64 ("XAUUSD GOLD MASTER")
    #    (default; no MT5 orders sent, all other chats strictly ignored):
    py -u -m manager.telegram_signal_runner

    # 2. List your Telegram groups/channels read-only (optional diagnostic):
    py -u -m manager.telegram_signal_runner --list-chats

    # 3. Test the deterministic signal parser offline (no Telegram login required):
    py -u -m manager.telegram_signal_runner --test-parse "BUY XAUUSD @ 3715.5 SL 3705 TP1 3730"

    # 4. Enable MT5 DEMO execution ONLY after verifying dry-run logs (DEMO_ONLY=True enforced):
    py -u -m manager.telegram_signal_runner --execute-demo
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from manager.modules.telegram_signal_listener import (
    TelegramListenerConfig,
    TelethonSignalListener,
    parse_telegram_signal,
)


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="NOUFAL Isolated Read-Only Telethon Signal Listener (Single-Chat, Dry-Run Default)."
    )
    parser.add_argument(
        "--list-chats",
        action="store_true",
        help="List your Telegram groups/channels (exact Chat ID & title) read-only and exit.",
    )
    parser.add_argument(
        "--chat-username",
        type=str,
        default=None,
        help="Exact Telegram @username to monitor (default: @XAUUSDGOLDMASTER64).",
    )
    parser.add_argument(
        "--chat-id",
        type=int,
        default=None,
        help="Optional exact numeric Telegram Chat ID (resolved automatically from @username if omitted).",
    )
    parser.add_argument(
        "--chat-title",
        type=str,
        default=None,
        help='Exact chat title verification (default: "XAUUSD GOLD MASTER").',
    )
    parser.add_argument(
        "--api-id",
        type=int,
        default=None,
        help="Telegram API ID from https://my.telegram.org (overrides NOUFAL_TG_API_ID).",
    )
    parser.add_argument(
        "--api-hash",
        type=str,
        default=None,
        help="Telegram API Hash from https://my.telegram.org (overrides NOUFAL_TG_API_HASH).",
    )
    parser.add_argument(
        "--lot",
        type=float,
        default=None,
        help="Default Demo order volume (default: 0.01).",
    )
    parser.add_argument(
        "--tp-index",
        type=int,
        default=None,
        help="Zero-based TP index when multiple TPs exist (0=TP1, 1=TP2).",
    )
    parser.add_argument(
        "--symbols",
        type=str,
        default=None,
        help="Comma-separated allowed MT5 symbols (default: XAUUSDm,BTCUSDm).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Dry-run logging mode (default: True; no MT5 orders are sent).",
    )
    parser.add_argument(
        "--execute-demo",
        action="store_true",
        default=False,
        help="Explicitly enable verified MT5 DEMO order execution (magic 270004, DEMO_ONLY=True).",
    )
    parser.add_argument(
        "--test-parse",
        type=str,
        default=None,
        help="Offline parser test on a sample signal string (no Telegram or MT5 connection).",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv)
    cfg = TelegramListenerConfig.from_env()

    if args.api_id is not None:
        cfg.api_id = int(args.api_id)
    if args.api_hash is not None:
        cfg.api_hash = args.api_hash.strip()
    if args.chat_username is not None:
        cfg.target_chat_username = args.chat_username.strip().lstrip("@") or None
    if args.chat_id is not None:
        cfg.target_chat_id = int(args.chat_id)
    if args.chat_title is not None:
        cfg.target_chat_title = args.chat_title.strip() or None
    if args.lot is not None and args.lot > 0:
        cfg.default_lot = float(args.lot)
    if args.tp_index is not None and args.tp_index >= 0:
        cfg.tp_index = int(args.tp_index)
    if args.symbols is not None:
        cfg.allowed_symbols = tuple(s.strip() for s in args.symbols.split(",") if s.strip())

    # Safe dry-run default; MT5 Demo execution requires explicit --execute-demo opt-in
    cfg.dry_run = not bool(args.execute_demo)
    cfg.demo_only = True

    if args.test_parse is not None:
        parsed = parse_telegram_signal(
            args.test_parse,
            symbol_map=cfg.symbol_map,
            allowed_symbols=cfg.allowed_symbols,
            tp_index=cfg.tp_index,
            allow_pending_orders=cfg.allow_pending_orders,
            default_symbol=cfg.default_symbol,
        )
        print(json.dumps(parsed.to_dict(), indent=2))
        return 0 if (parsed.valid or parsed.partial) else 2

    listener = TelethonSignalListener(cfg)
    try:
        if args.list_chats:
            rows = asyncio.run(listener.list_dialogs())
            print(f"{'CHAT_ID':<18} | {'TYPE':<8} | TITLE")
            print("-" * 72)
            for r in rows:
                print(f"{r['chat_id']:<18} | {r['kind']:<8} | {r['title']}")
            print(f"\nFound {len(rows)} group(s)/channel(s). Pick ONE exact CHAT_ID to monitor.")
            return 0

        if not cfg.dry_run:
            import threading
            import time as _time
            from manager.modules.stagnation_guard import run_stagnation_guard

            def _tg_stagnation_loop() -> None:
                _time.sleep(15.0)
                while True:
                    try:
                        run_stagnation_guard(
                            managed_magics={int(cfg.magic_number)},
                            shutdown_on_exit=False,
                        )
                    except Exception:
                        pass
                    _time.sleep(60.0)

            threading.Thread(
                target=_tg_stagnation_loop,
                name="noufal_tg_stagnation_guard",
                daemon=True,
            ).start()

        asyncio.run(listener.run_forever())
        return 0
    except KeyboardInterrupt:
        print("\nTelegram signal listener stopped cleanly by user.")
        return 0
    except Exception as exc:
        print(f"[TG_SIGNAL ERROR] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
