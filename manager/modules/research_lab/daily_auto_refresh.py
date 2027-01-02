"""
NOUFAL TRADING SYSTEM — AUTOMATIC DAILY RESEARCH LAB & SELF-LEARNING REFRESH
============================================================================
Runs a non-blocking daily refresh (once per UTC day) of:
  1. Free Macro & Cross-Asset Sentiment Feed (macro_sentiment_latest.json)
  2. Self-Predicting News & USD-Gold Bias Engine (news_bias_predictions.json)
  3. 3-Pillar Forensic Self-Learning Advisor (research_lab_proposals.json)

Safety:
  - Runs in a low-priority daemon thread inside dashboard/app.py (never blocks HTTP or trading).
  - Never mutates live trading rules, daily caps, or DEMO_ONLY=True.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict
import json
import threading
import time


LAB_REPORTS_DIR = Path(__file__).resolve().parent / "reports"
DAILY_STATUS_PATH = LAB_REPORTS_DIR / "daily_refresh_status.json"

_DAEMON_STARTED = False
_DAEMON_LOCK = threading.Lock()


def load_daily_refresh_status() -> Dict[str, Any]:
    try:
        if DAILY_STATUS_PATH.is_file():
            d = json.loads(DAILY_STATUS_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return {"status": "PENDING", "last_run_date_utc": None, "schedule": "AUTOMATIC_DAILY_UTC"}


def run_intraday_external_refresh() -> Dict[str, Any]:
    """Refresh external macro, COT, RSS news, and MT5 cross-asset sentiment (every 30m, non-blocking)."""
    t0 = time.time()
    ok_steps = []
    errs = []
    try:
        from manager.modules.research_lab.external_market_feeds import collect_external_market_intel
        collect_external_market_intel()
        ok_steps.append("external_market_feeds")
    except Exception as exc:
        errs.append(f"external_market_feeds: {exc}")
    try:
        from manager.modules.research_lab.macro_sentiment_feed import build_macro_sentiment_snapshot
        build_macro_sentiment_snapshot()
        ok_steps.append("macro_sentiment_feed")
    except Exception as exc:
        errs.append(f"macro_sentiment_feed: {exc}")
    try:
        from manager.modules.research_lab.news_research import compute_self_predicting_news_bias
        compute_self_predicting_news_bias(force_refresh=True)
        ok_steps.append("news_bias_predictions")
    except Exception as exc:
        errs.append(f"news_bias_predictions: {exc}")
    try:
        from manager.modules.research_lab.regime_router import run_regime_router_check
        run_regime_router_check(write_logs=True, shutdown_on_exit=False)
        ok_steps.append("regime_router")
    except Exception as exc:
        errs.append(f"regime_router: {exc}")
    try:
        from manager.modules.research_lab.shadow_self_learner_monitor import run_shadow_self_learner_monitor
        run_shadow_self_learner_monitor()
        ok_steps.append("shadow_self_learner_monitor")
    except Exception as exc:
        errs.append(f"shadow_self_learner_monitor: {exc}")
    return {"steps": ok_steps, "errors": errs, "duration_sec": round(time.time() - t0, 2)}


def run_daily_refresh_if_due(*, force: bool = False) -> Dict[str, Any]:
    """Run the daily Research Lab + External Intel + Self-Learning cycle once per UTC day."""
    now_utc = datetime.now(timezone.utc)
    today_str = now_utc.strftime("%Y-%m-%d")
    prev = load_daily_refresh_status()
    if not force and prev.get("last_run_date_utc") == today_str and prev.get("status") == "OK":
        return prev

    t0 = time.time()
    intra = run_intraday_external_refresh()
    steps_ok = list(intra.get("steps") or [])
    errors = list(intra.get("errors") or [])

    try:
        from manager.modules.research_lab.research_coordinator import ResearchCoordinator
        ResearchCoordinator().run_all_research()
        steps_ok.append("research_coordinator")
    except Exception as exc:
        errors.append(f"research_coordinator: {exc}")

    try:
        from manager.modules.research_lab.strategy_discovery_sandbox import run_strategy_discovery_sandbox
        run_strategy_discovery_sandbox(shutdown_on_exit=False)
        steps_ok.append("strategy_discovery_sandbox")
    except Exception as exc:
        errors.append(f"strategy_discovery_sandbox: {exc}")

    try:
        from manager.modules.research_lab.self_learning_advisor import run_self_learning_advisor
        run_self_learning_advisor()
        steps_ok.append("self_learning_advisor")
    except Exception as exc:
        errors.append(f"self_learning_advisor: {exc}")

    try:
        from manager.modules.research_lab.ustec_shadow_backtest import run_ustec_shadow_backtest
        run_ustec_shadow_backtest(shutdown_on_exit=False)
        steps_ok.append("ustec_shadow_backtest")
    except Exception as exc:
        errors.append(f"ustec_shadow_backtest: {exc}")

    try:
        from manager.modules.research_lab.top4_shadow_comparison import generate_top4_shadow_comparison
        generate_top4_shadow_comparison()
        steps_ok.append("top4_shadow_comparison")
    except Exception as exc:
        errors.append(f"top4_shadow_comparison: {exc}")

    try:
        from manager.modules.research_lab.research_backtest_worker import run_shadow_backtest_worker
        run_shadow_backtest_worker(shutdown_on_exit=False)
        steps_ok.append("research_backtest_worker")
    except Exception as exc:
        errors.append(f"research_backtest_worker: {exc}")

    status_doc = {
        "schedule": "AUTOMATIC_DAILY_UTC_AND_30M_INTRADAY",
        "daemon_active": True,
        "last_run_date_utc": today_str,
        "last_run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "duration_sec": round(time.time() - t0, 2),
        "steps_completed": steps_ok,
        "errors": errors,
        "status": "OK" if not errors else "PARTIAL",
    }
    try:
        LAB_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        DAILY_STATUS_PATH.write_text(json.dumps(status_doc, indent=2), encoding="utf-8")
    except OSError:
        pass
    return status_doc


def start_daily_refresh_daemon() -> bool:
    """Start the non-blocking daily + 30m intraday external intel refresh thread (idempotent)."""
    global _DAEMON_STARTED
    with _DAEMON_LOCK:
        if _DAEMON_STARTED:
            return False
        _DAEMON_STARTED = True

    def _loop() -> None:
        time.sleep(8.0)
        while True:
            try:
                run_daily_refresh_if_due(force=False)
                run_intraday_external_refresh()
            except Exception:
                pass
            time.sleep(1800.0)  # Refresh external intel every 30 minutes; full advisor once/UTC day

    th = threading.Thread(target=_loop, name="noufal_daily_lab_refresh", daemon=True)
    th.start()
    return True


if __name__ == "__main__":
    res = run_daily_refresh_if_due(force=True)
    print(json.dumps(res, indent=2))
