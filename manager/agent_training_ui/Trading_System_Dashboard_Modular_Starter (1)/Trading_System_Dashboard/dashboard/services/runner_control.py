"""Local dashboard controls for the verified-Demo runner."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import json
import subprocess
import sys
import time


TRADINGBOT_DIR = Path(__file__).resolve().parents[6]
MANAGER_DIR = TRADINGBOT_DIR / "manager"
RUNNER = MANAGER_DIR / "demo_runner.py"
STATUS_FILE = MANAGER_DIR / "demo_runner_status.json"
LOCK_FILE = MANAGER_DIR / "demo_runner.lock"
STARTING_FILE = MANAGER_DIR / "demo_runner.starting"
STOP_FILE = MANAGER_DIR / "demo_runner.stop"


def _status():
    try:
        result = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def _lock_is_held():
    """Probe the runner's cross-process lock without taking it over."""
    try:
        import msvcrt
    except ImportError:
        return False
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_FILE.open("a+b") as handle:
        if LOCK_FILE.stat().st_size == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return True
        else:
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            return False


def _verified_demo():
    try:
        import MetaTrader5 as mt5
    except ImportError as exc:
        return False, "Dashboard Python environment does not include the MT5 connector."
    if not mt5.initialize():
        return False, f"MT5 connection failed: {mt5.last_error()}"
    try:
        account = mt5.account_info()
        terminal = mt5.terminal_info()
        demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", None)
        is_demo = (
            account is not None
            and demo_mode is not None
            and int(getattr(account, "trade_mode", -1)) == int(demo_mode)
        )
        if not is_demo:
            return False, "പ്രവർത്തനം തടഞ്ഞു: MT5-ൽ കൃത്യമായ Demo അക്കൗണ്ട് ഉറപ്പായിട്ടില്ല."
        if terminal is None:
            return False, f"MT5 terminal വിവരങ്ങൾ ലഭിച്ചില്ല: {mt5.last_error()}"
        if getattr(terminal, "trade_allowed", None) is not True:
            return False, "MT5-ൽ Algo Trading ഓഫ് ആണ്. MT5-യിലെ ആ സ്വിച്ച് ഓൺ ചെയ്തശേഷം വീണ്ടും ശ്രമിക്കുക."
        return True, ""
    except (AttributeError, TypeError, ValueError) as exc:
        return False, f"MT5 Demo നില പരിശോധിക്കാൻ കഴിഞ്ഞില്ല: {exc}"
    finally:
        mt5.shutdown()


def start_demo_runner():
    if not RUNNER.is_file():
        return False, f"Demo runner ഫയൽ കണ്ടെത്താനായില്ല: {RUNNER}"
    try:
        status = _status()
        if status.get("system_running") is True and _lock_is_held():
            return True, "Demo runner ഇതിനകം പ്രവർത്തിക്കുന്നു."
        if _lock_is_held():
            return True, "Demo runner പ്രവർത്തിക്കുന്നുണ്ട്; നില പുതുക്കിക്കൊണ്ടിരിക്കുന്നു."
        if STARTING_FILE.exists():
            age = time.time() - STARTING_FILE.stat().st_mtime
            if age < 90:
                return True, "Demo runner ആരംഭിക്കുന്നു; കുറച്ച് നിമിഷങ്ങൾക്കകം നില പുതുക്കും."
            STARTING_FILE.unlink(missing_ok=True)

        ok, message = _verified_demo()
        if not ok:
            return False, message

        STOP_FILE.unlink(missing_ok=True)
        STARTING_FILE.write_text(datetime.now().astimezone().isoformat(), encoding="utf-8")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = (MANAGER_DIR / f"demo_runner_dashboard_{stamp}.log").open("a", encoding="utf-8")
        err = (MANAGER_DIR / f"demo_runner_dashboard_{stamp}.err.log").open("a", encoding="utf-8")
        try:
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(
                [sys.executable, "-u", "-m", "manager.demo_runner"],
                cwd=str(TRADINGBOT_DIR),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                creationflags=flags,
                close_fds=True,
            )
        except Exception:
            STARTING_FILE.unlink(missing_ok=True)
            raise
        finally:
            out.close()
            err.close()
        return True, "Demo runner ആരംഭിച്ചു. അക്കൗണ്ട്, MT5 അനുമതി, CEO പരിശോധനകൾ പാസായാൽ മാത്രമേ ഓർഡർ അയക്കൂ."
    except Exception as exc:
        STARTING_FILE.unlink(missing_ok=True)
        return False, f"Runner ആരംഭിച്ചില്ല: {type(exc).__name__}: {exc}"


def request_runner_stop():
    if not _lock_is_held():
        return True, "Demo runner ഇപ്പോൾ പ്രവർത്തിക്കുന്നില്ല."
    STOP_FILE.write_text(datetime.now().astimezone().isoformat(), encoding="utf-8")
    return True, "നിർത്താനുള്ള അഭ്യർത്ഥന നൽകി. നിലവിലെ വിശകലനം പൂർത്തിയായാൽ runner നിൽക്കും."

