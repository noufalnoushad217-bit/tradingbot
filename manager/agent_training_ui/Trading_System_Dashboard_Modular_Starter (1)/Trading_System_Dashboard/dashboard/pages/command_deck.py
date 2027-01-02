"""NOUFAL 3D Holographic Zero-Scroll Command Deck (/command-deck) — Obsidian & Burnt-Orange Edition.

Preview-only read-only interface (100vw x 100vh) featuring:
  - Obsidian / Charcoal dark theme (#0D0A09 / #161210) with Burnt-Orange / Amber
    glowing gradients (#FF6B1A / #FF8C42) and Emerald Green (#22C55E) positive metrics.
  - Sleek Left Vertical Icon Navigation Rail for one-click switching between:
      1. Command Deck (4-engine hologram cards + 3D Neural Core + Voice Briefing & Q&A)
      2. Balance & Equity (Live MT5 Balance, Equity area curve, Free Margin, Positions, Deals)
      3. Live Trade & 4-Box Engine View (2x2 separated boxes + /live-trade & /engine-popup links)
      4. Backtest & Self-Learner Lab (backtest metrics + 7 Self-Learner diagnostics + CEO log)
      5. Classic Dashboard (/)
  - Click-to-open dedicated full-screen views for each of the 4 engines (270001-270004).
  - Clickable Voice Briefing & AI Report Note cards (Web Speech TTS) + Q&A box.
  - Front-most @XAUUSDGOLDMASTER64 live pop-up alerts (/api/tg-alerts).
"""

from __future__ import annotations

import csv
import ctypes
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

try:
    from dashboard.services.bot_status import get_status
    from dashboard.services.engine_attribution import build_engine_boxes
    from dashboard.services.report_loader import get_latest_reports
    from dashboard.pages.live_trade import render_tg_live_alert_widget
except ImportError:
    from services.bot_status import get_status
    from services.engine_attribution import build_engine_boxes
    from services.report_loader import get_latest_reports
    from pages.live_trade import render_tg_live_alert_widget


try:
    from manager.modules.research_lab.briefing_knowledge_bridge import (
        analyze_market_levels_and_liquidity,
        get_live_chart_tutor_data,
        load_briefing_knowledge_meta,
        save_briefing_snapshot_to_research_lab,
    )
except Exception:
    analyze_market_levels_and_liquidity = None
    get_live_chart_tutor_data = None
    load_briefing_knowledge_meta = None
    save_briefing_snapshot_to_research_lab = None

try:
    from manager.modules.research_lab.self_learning_advisor import build_15_module_details, load_latest_proposals
except Exception:
    build_15_module_details = None
    load_latest_proposals = None

try:
    from manager.modules.research_lab.economic_news_feed import load_economic_news_summary
except Exception:
    load_economic_news_summary = None

try:
    from manager.modules.research_lab.news_research import compute_self_predicting_news_bias
except Exception:
    compute_self_predicting_news_bias = None

BASE_DIR = Path(__file__).resolve().parents[1]
TRADINGBOT_DIR = None
for _p in BASE_DIR.parents:
    if (_p / "manager" / "system_manager.py").is_file():
        TRADINGBOT_DIR = _p
        break


def _read_live_windows_power() -> Dict[str, Any]:
    """Read live Windows battery % and AC charging status directly via kernel32 (zero subprocesses)."""
    try:
        class _SYSTEM_POWER_STATUS(ctypes.Structure):
            _fields_ = [
                ("ACLineStatus", ctypes.c_byte),
                ("BatteryFlag", ctypes.c_byte),
                ("BatteryLifePercent", ctypes.c_byte),
                ("SystemStatusFlag", ctypes.c_byte),
                ("BatteryLifeTime", ctypes.c_ulong),
                ("BatteryFullLifeTime", ctypes.c_ulong),
            ]
        sps = _SYSTEM_POWER_STATUS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
            pct = int(sps.BatteryLifePercent)
            bat_pct = pct if 0 <= pct <= 100 else None
            ac = int(sps.ACLineStatus) == 1
            if ac:
                state = "AC_FULL" if (bat_pct is not None and bat_pct >= 99) else "AC_CHARGING"
            elif int(sps.ACLineStatus) == 0:
                state = "ON_BATTERY"
            else:
                state = "AC_POWER"
            return {
                "battery_pct": bat_pct,
                "ac_plugged": ac,
                "charging_state": state,
                "live_power_ok": True,
            }
    except Exception:
        pass
    return {"live_power_ok": False}


def _read_json_safe(path: Path) -> Dict[str, Any]:
    try:
        val = json.loads(path.read_text(encoding="utf-8"))
        return val if isinstance(val, dict) else {}
    except (OSError, ValueError):
        return {}


def _read_backtest_csv_summary(root: Path) -> Dict[str, Any]:
    """Read real summary metrics from manager/backtest_trades.csv without modifying it."""
    csv_path = root / "manager" / "backtest_trades.csv"
    if not csv_path.is_file():
        return {"available": False, "path": str(csv_path)}
    by_strat: Dict[str, Dict[str, Any]] = {}
    total = 0
    try:
        with csv_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                total += 1
                strat = str(row.get("strategy") or "UNKNOWN").strip().upper()
                b = by_strat.setdefault(strat, {"trades": 0, "tp": 0, "sl": 0, "be": 0, "net_r": 0.0})
                b["trades"] += 1
                out = str(row.get("outcome") or "").strip().upper()
                if out == "TP":
                    b["tp"] += 1
                elif out == "SL":
                    b["sl"] += 1
                elif out == "BE":
                    b["be"] += 1
                try:
                    rv = float(row.get("r_multiple"))
                    b["net_r"] = round(b["net_r"] + rv, 2)
                except (TypeError, ValueError):
                    pass
    except OSError as exc:
        return {"available": False, "error": str(exc)}
    for b in by_strat.values():
        dec = b["tp"] + b["sl"]
        b["wr_pct"] = round(b["tp"] / dec * 100.0, 1) if dec > 0 else 0.0
    return {"available": True, "total_rows": total, "by_strategy": by_strat}


def _read_mt5_account_and_markets() -> Dict[str, Any]:
    """Read real MT5 Demo margin/account extras and live XAUUSDm/BTCUSDm market levels."""
    extras: Dict[str, Any] = {"margin": None, "margin_free": None, "margin_level": None, "leverage": None, "currency": "USD"}
    markets: List[Dict[str, Any]] = []
    try:
        import MetaTrader5 as mt5
    except ImportError:
        return {"extras": extras, "markets": markets}
    if not mt5.initialize():
        return {"extras": extras, "markets": markets}
    try:
        acc = mt5.account_info()
        demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", None)
        if acc is not None and demo_mode is not None and int(getattr(acc, "trade_mode", -1)) == int(demo_mode):
            extras["margin"] = round(float(getattr(acc, "margin", 0.0) or 0.0), 2)
            extras["margin_free"] = round(float(getattr(acc, "margin_free", 0.0) or 0.0), 2)
            extras["margin_level"] = round(float(getattr(acc, "margin_level", 0.0) or 0.0), 1)
            extras["leverage"] = int(getattr(acc, "leverage", 0) or 0)
            extras["currency"] = str(getattr(acc, "currency", "USD") or "USD")
        for sym in ("XAUUSDm", "BTCUSDm"):
            info = mt5.symbol_info(sym)
            tick = mt5.symbol_info_tick(sym)
            if info is None or tick is None:
                continue
            bid = float(getattr(tick, "bid", 0.0) or 0.0)
            ask = float(getattr(tick, "ask", 0.0) or 0.0)
            digits = int(getattr(info, "digits", 2) or 2)
            spread = round(ask - bid, digits) if (ask > 0 and bid > 0) else None
            d_rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_D1, 0, 2)
            day_hi = day_lo = prev_hi = prev_lo = None
            if d_rates is not None and len(d_rates) >= 1:
                day_hi = round(float(d_rates[-1]["high"]), digits)
                day_lo = round(float(d_rates[-1]["low"]), digits)
                if len(d_rates) >= 2:
                    prev_hi = round(float(d_rates[-2]["high"]), digits)
                    prev_lo = round(float(d_rates[-2]["low"]), digits)
            markets.append(
                {
                    "symbol": sym,
                    "bid": round(bid, digits),
                    "ask": round(ask, digits),
                    "spread": spread,
                    "day_high": day_hi,
                    "day_low": day_lo,
                    "pdh": prev_hi,
                    "pdl": prev_lo,
                }
            )
    except Exception:
        pass
    finally:
        mt5.shutdown()
    return {"extras": extras, "markets": markets}


def _build_real_equity_curve(balance: Any, equity: Any, trade_history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Construct a real chronological equity series from closed MT5 Demo deals (zero fabrication)."""
    if not isinstance(balance, (int, float)):
        return []
    closed = [
        d for d in (trade_history or [])
        if isinstance(d, dict) and str(d.get("entry", "")).upper() == "CLOSE"
    ]
    closed_sorted = sorted(closed, key=lambda d: str(d.get("time") or ""))
    net_closed = sum(float(d.get("profit", 0.0) or 0.0) for d in closed_sorted)
    start_val = round(float(balance) - net_closed, 2)
    pts: List[Dict[str, Any]] = [{"label": "7d Start", "value": start_val}]
    running = start_val
    for d in closed_sorted[-24:]:
        running = round(running + float(d.get("profit", 0.0) or 0.0), 2)
        t_lbl = str(d.get("time") or "")[5:16] or str(d.get("symbol") or "Deal")
        pts.append({"label": t_lbl, "value": running})
    cur_eq = round(float(equity if isinstance(equity, (int, float)) else balance), 2)
    pts.append({"label": "Live Equity", "value": cur_eq})
    return pts


def _build_dual_demo_accounts(acc_dict: Dict[str, Any], positions: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Read-only dual Exness Demo account monitor (Account A 472599021 Legacy Read-Only + Account B 473214462 Primary Target)."""
    cfg_path = (TRADINGBOT_DIR / "manager" / "demo_accounts_config.json") if TRADINGBOT_DIR else None
    cfg = _read_json_safe(cfg_path) if cfg_path else {}
    leg_cfg = cfg.get("account_a_legacy_readonly") if isinstance(cfg.get("account_a_legacy_readonly"), dict) else {}
    pri_cfg = cfg.get("account_b_primary_target") if isinstance(cfg.get("account_b_primary_target"), dict) else {}

    legacy_login = int(leg_cfg.get("login") or 472599021)
    legacy_server = str(leg_cfg.get("server") or "Exness-MT5Trial16")
    primary_login = int(pri_cfg.get("login") or 473214462)
    primary_server = str(pri_cfg.get("server") or "Exness-MT5Trial16")

    live_login = None
    live_server = None
    live_mode = None
    live_bal = acc_dict.get("balance")
    live_eq = acc_dict.get("equity")
    live_fp = acc_dict.get("floating_profit")
    algo_on = None
    tradeapi_disabled = None
    broker_expert_on = None
    sym_xau = None
    sym_btc = None

    try:
        import MetaTrader5 as mt5  # type: ignore

        if mt5.initialize():
            try:
                ai = mt5.account_info()
                ti = mt5.terminal_info()
                if ai is not None:
                    live_login = int(getattr(ai, "login", 0) or 0)
                    live_server = str(getattr(ai, "server", "") or "")
                    live_mode = int(getattr(ai, "trade_mode", -1))
                    live_bal = float(getattr(ai, "balance", 0.0) or 0.0)
                    live_eq = float(getattr(ai, "equity", 0.0) or 0.0)
                    live_fp = float(getattr(ai, "profit", 0.0) or 0.0)
                    broker_expert_on = bool(getattr(ai, "trade_expert", False))
                if ti is not None:
                    algo_on = bool(getattr(ti, "trade_allowed", False))
                    tradeapi_disabled = bool(getattr(ti, "tradeapi_disabled", False))
                xi = mt5.symbol_info("XAUUSDm")
                bi = mt5.symbol_info("BTCUSDm")
                sym_xau = bool(xi is not None and getattr(xi, "visible", False))
                sym_btc = bool(bi is not None and getattr(bi, "visible", False))
            finally:
                mt5.shutdown()
    except Exception:
        pass

    # Account A: Legacy / Read-Only Monitor (472599021)
    snap_a = leg_cfg.get("last_verified_snapshot") if isinstance(leg_cfg.get("last_verified_snapshot"), dict) else {}
    a_is_active = (live_login == legacy_login)
    unmanaged_a = snap_a.get("unmanaged_positions") if isinstance(snap_a.get("unmanaged_positions"), list) else []
    if a_is_active:
        unmanaged_a = [
            {
                "ticket": p.get("ticket"),
                "symbol": p.get("symbol"),
                "side": p.get("side"),
                "magic": p.get("magic", 0),
                "volume": p.get("volume"),
                "price_open": p.get("price_open"),
                "price_current": p.get("price_current"),
                "profit": p.get("profit"),
            }
            for p in positions
        ]

    account_a = {
        "key": "account_a_legacy_readonly",
        "label": str(leg_cfg.get("label") or "Account A · Legacy Demo (Read-Only)"),
        "login": legacy_login,
        "server": live_server if a_is_active and live_server else legacy_server,
        "role": "LEGACY_READ_ONLY_MONITOR",
        "allow_execution": False,
        "is_active_mt5_login": a_is_active,
        "status": "LIVE READ-ONLY" if a_is_active else "READ-ONLY SNAPSHOT",
        "trade_mode": live_mode if a_is_active else int(snap_a.get("trade_mode", 0)),
        "balance": live_bal if a_is_active else snap_a.get("balance"),
        "equity": live_eq if a_is_active else snap_a.get("equity"),
        "floating_profit": live_fp if a_is_active else snap_a.get("floating_profit"),
        "open_positions_count": len(unmanaged_a),
        "unmanaged_positions": unmanaged_a,
        "snapshot_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds") if a_is_active else snap_a.get("snapshot_at_utc"),
    }

    # Account B: New Primary Demo Target (473214462)
    b_is_active = (live_login == primary_login)
    demo_ok = (live_mode == 0) if b_is_active else None
    symbols_ok = bool(sym_xau and sym_btc) if b_is_active else False
    api_enabled = (tradeapi_disabled is False) if b_is_active else None
    routing_ready = bool(b_is_active and demo_ok and algo_on and api_enabled and (broker_expert_on is not False) and symbols_ok)
    if b_is_active:
        if routing_ready:
            b_status = "ACTIVE · READY"
        elif algo_on is False:
            b_status = "ACTIVE · ALGO OFF IN MT5"
        elif tradeapi_disabled is True:
            b_status = "ACTIVE · API DISABLED"
        else:
            b_status = "ACTIVE · CHECK SYMBOLS"
    else:
        b_status = "STANDBY (NOT ACTIVE LOGIN)"

    account_b = {
        "key": "account_b_primary_target",
        "label": str(pri_cfg.get("label") or "Account B · Primary Demo Target"),
        "login": primary_login,
        "server": live_server if b_is_active and live_server else primary_server,
        "role": "PRIMARY_DEMO_TARGET",
        "allow_execution": True,
        "is_active_mt5_login": b_is_active,
        "status": b_status,
        "trade_mode": live_mode if b_is_active else 0,
        "demo_verified": bool(demo_ok) if b_is_active else False,
        "algo_trading_on": algo_on if b_is_active else None,
        "broker_expert_on": broker_expert_on if b_is_active else None,
        "tradeapi_enabled": api_enabled,
        "symbols_ready": {"XAUUSDm": sym_xau, "BTCUSDm": sym_btc},
        "routing_ready": routing_ready,
        "balance": live_bal if b_is_active else None,
        "equity": live_eq if b_is_active else None,
        "floating_profit": live_fp if b_is_active else None,
        "open_positions_count": len(positions) if b_is_active else 0,
        "routed_engines": pri_cfg.get("routed_engines") or [
            "AMD_SMC (270001)",
            "SR_SHIFT (270002)",
            "EMA_PULL12 (270003)",
            "TG_SIGNAL (270004)",
        ],
    }

    return {
        "demo_only": True,
        "active_mt5_login": live_login,
        "active_mt5_server": live_server,
        "account_a": account_a,
        "account_b": account_b,
    }


def _build_shadow_engines_leaderboard() -> Dict[str, Any]:
    """Delegate to the read-only shadow_self_learner_monitor so /command-deck,
    /shadow-engines, and the daily report share one MTF_PASS-aware leaderboard.
    """
    try:
        from manager.modules.research_lab.shadow_self_learner_monitor import (
            build_shadow_engines_leaderboard as _monitor_build,
        )
        return _monitor_build(repo_root=TRADINGBOT_DIR)
    except Exception:
        return {"total": 0, "mtf_pass": 0, "active_shadow": 0, "quarantined": 0, "sources_scanned": 0, "rows": []}


def _legacy_build_shadow_engines_leaderboard_unused() -> Dict[str, Any]:
    """Dynamically discover and aggregate ALL backtest/shadow engines from
    manager/modules/research_lab/reports/*.json and shadow leaderboard telemetry.
    Sorted descending by (recovery_factor, net_pnl_usd, win_rate_pct).
    """
    if not TRADINGBOT_DIR:
        return {"total": 0, "active_shadow": 0, "quarantined": 0, "sources_scanned": 0, "rows": []}

    reports_dir = TRADINGBOT_DIR / "manager" / "modules" / "research_lab" / "reports"
    eval_batch = _read_json_safe(TRADINGBOT_DIR / "manager" / "evaluation_batch_dec28_jan04.json") or {}

    quarantined_ids = set()
    active_ids = set()
    if isinstance(eval_batch, dict):
        for q in (eval_batch.get("quarantined_backtest_only") or []):
            if isinstance(q, dict):
                nm = str(q.get("engine") or q.get("candidate_id") or "").strip().upper()
                if nm:
                    quarantined_ids.add(nm)
        for a in (eval_batch.get("active_4_engine_demo_shadow_set") or []):
            if isinstance(a, dict):
                nm = str(a.get("engine") or a.get("candidate_id") or "").strip().upper()
                if nm:
                    active_ids.add(nm)

    def _fnum(val: Any) -> Optional[float]:
        if val is None or isinstance(val, bool):
            return None
        try:
            v = float(val)
            return v if (v == v and abs(v) != float("inf")) else None
        except Exception:
            return None

    def _inum(val: Any) -> Optional[int]:
        v = _fnum(val)
        return int(round(v)) if v is not None else None

    rows_by_key: Dict[str, Dict[str, Any]] = {}
    sources_scanned = 0

    def _add_entry(
        name: str,
        source_file: str,
        tp: Optional[int],
        sl: Optional[int],
        wr: Optional[float],
        net_pnl: Optional[float],
        max_dd_pct: Optional[float],
        max_dd_usd: Optional[float] = None,
        rf: Optional[float] = None,
        trades: Optional[int] = None,
        breached_zero: bool = False,
        explicit_status: Optional[str] = None,
    ) -> None:
        clean_name = str(name or "").strip()
        if not clean_name:
            return
        if net_pnl is None and wr is None and trades is None:
            return
        net_v = float(net_pnl) if net_pnl is not None else 0.0
        wr_v = float(wr) if wr is not None else 0.0
        dd_pct_v = float(max_dd_pct) if max_dd_pct is not None else None
        dd_usd_v = float(max_dd_usd) if max_dd_usd is not None else None
        if rf is None:
            if dd_usd_v is not None and dd_usd_v > 1e-6:
                rf_v = round(net_v / dd_usd_v, 2)
            elif dd_pct_v is not None and dd_pct_v > 1e-6:
                rf_v = round(net_v / (dd_pct_v * 5.0), 2)
            else:
                rf_v = round(net_v / 100.0, 2)
        else:
            rf_v = round(float(rf), 2)

        upper = clean_name.upper()
        is_quar = False
        if explicit_status and "QUARANTIN" in str(explicit_status).upper():
            is_quar = True
        elif any(q and (q == upper or q in upper) for q in quarantined_ids):
            is_quar = True
        elif breached_zero or net_v < 0.0 or (dd_pct_v is not None and dd_pct_v > 35.0):
            is_quar = True

        badge = "QUARANTINED" if is_quar else "ACTIVE_SHADOW"
        rec = {
            "name": clean_name,
            "source": source_file,
            "trades": trades,
            "tp": tp,
            "sl": sl,
            "win_rate_pct": round(wr_v, 1),
            "net_pnl_usd": round(net_v, 2),
            "max_dd_pct": round(dd_pct_v, 1) if dd_pct_v is not None else None,
            "recovery_factor": rf_v,
            "badge": badge,
        }
        key = upper
        prev = rows_by_key.get(key)
        if prev is None or (rec["recovery_factor"], rec["net_pnl_usd"], rec["win_rate_pct"]) > (
            prev["recovery_factor"], prev["net_pnl_usd"], prev["win_rate_pct"]
        ):
            rows_by_key[key] = rec

    # 1) Dynamically scan ALL JSON files under manager/modules/research_lab/reports/*.json
    if reports_dir.is_dir():
        for jf in sorted(reports_dir.glob("*.json")):
            try:
                doc = _read_json_safe(jf)
                if not isinstance(doc, dict):
                    continue
                sources_scanned += 1
                fname = jf.name

                # strategy_sweep_500.json
                if isinstance(doc.get("all_passed_ranked"), list) or isinstance(doc.get("top_5_near_misses"), list):
                    for item in (doc.get("all_passed_ranked") or []) + (doc.get("top_5_near_misses") or []):
                        if isinstance(item, dict):
                            _add_entry(
                                name=str(item.get("engine_id") or ""),
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                rf=_fnum(item.get("recovery_factor")),
                                trades=_inum(item.get("trades")),
                            )
                    continue

                # range_lot_matrix_backtest.json
                if isinstance(doc.get("ranked_all_15"), list):
                    for item in doc.get("ranked_all_15") or []:
                        if isinstance(item, dict):
                            nm = f"MATRIX:{item.get('mode')} [{item.get('lot_risk')}]"
                            _add_entry(
                                name=nm,
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits") or item.get("reversals_to_sl")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                rf=_fnum(item.get("recovery_factor")),
                                trades=_inum(item.get("trades")),
                                breached_zero=bool(item.get("breached_zero")),
                            )
                    continue

                # ceo_gate_upgrade_sim.json & mtf_walkforward_validation.json
                if isinstance(doc.get("results"), list) and doc.get("results"):
                    for item in doc["results"]:
                        if not isinstance(item, dict):
                            continue
                        if item.get("variant"):
                            _add_entry(
                                name=f"CEO_GATE:{item.get('variant')}",
                                source_file=fname,
                                tp=_inum(item.get("tp")),
                                sl=_inum(item.get("sl")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                trades=_inum(item.get("approved")),
                            )
                        elif item.get("candidate"):
                            _add_entry(
                                name=f"MTF:{item.get('candidate')} [{item.get('tf')}]",
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                rf=_fnum(item.get("recovery_factor")),
                                trades=_inum(item.get("trades")),
                                explicit_status="ACTIVE_SHADOW" if item.get("verdict") == "PASS" else "",
                            )
                    continue

                # ceo_hybrid_plus_btc_sim.json
                if isinstance(doc.get("part1_hybrid_portfolio"), dict) or isinstance(doc.get("part2_btcusdm_ceo_gates"), dict):
                    for k, item in (doc.get("part1_hybrid_portfolio") or {}).items():
                        if isinstance(item, dict):
                            _add_entry(
                                name=f"HYBRID:{k}",
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                trades=_inum(item.get("trades")),
                                breached_zero=(_fnum(item.get("min_equity_usd")) or 1.0) <= 0.0,
                            )
                    for k, item in (doc.get("part2_btcusdm_ceo_gates") or {}).items():
                        if isinstance(item, dict):
                            _add_entry(
                                name=f"BTCUSDm_CAND_EMA12_LONDON_NY_RR30_STAG ({k})",
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                trades=_inum(item.get("trades")),
                                breached_zero=(_fnum(item.get("min_equity_usd")) or 1.0) <= 0.0,
                                explicit_status="QUARANTINED",
                            )
                    continue

                # sl_distance_test_hybrid_ca.json & fund_protection_backtest_hybrid_ca.json
                res_obj = doc.get("results")
                if isinstance(res_obj, dict):
                    if isinstance(res_obj.get("combined_portfolio"), dict):
                        for k, item in res_obj["combined_portfolio"].items():
                            if isinstance(item, dict):
                                _add_entry(
                                    name=f"SHIELD:{k}",
                                    source_file=fname,
                                    tp=_inum(item.get("tp_hits")),
                                    sl=_inum(item.get("sl_hits")),
                                    wr=_fnum(item.get("win_rate_pct")),
                                    net_pnl=_fnum(item.get("net_pnl_usd")),
                                    max_dd_pct=_fnum(item.get("max_dd_pct")),
                                    max_dd_usd=_fnum(item.get("max_dd_usd")),
                                    rf=_fnum(item.get("recovery_factor")),
                                    trades=_inum(item.get("trades_taken")),
                                )
                        continue
                    for sym_k, mode_map in res_obj.items():
                        if isinstance(mode_map, dict):
                            for mk, item in mode_map.items():
                                if isinstance(item, dict) and ("net_pnl_usd" in item or "win_rate_pct" in item):
                                    _add_entry(
                                        name=f"{sym_k}_{mk}",
                                        source_file=fname,
                                        tp=_inum(item.get("tp_hits")),
                                        sl=_inum(item.get("sl_hits")),
                                        wr=_fnum(item.get("win_rate_pct")),
                                        net_pnl=_fnum(item.get("net_pnl_usd")),
                                        max_dd_pct=_fnum(item.get("max_dd_pct")),
                                        max_dd_usd=_fnum(item.get("max_dd_usd")),
                                        trades=_inum(item.get("trades")),
                                    )
                    continue

                # five_year_ceo_approved_only.json & per_engine dict reports
                if isinstance(doc.get("per_engine"), dict):
                    for ek, item in doc["per_engine"].items():
                        if isinstance(item, dict):
                            target = item.get("mode_b_risk_cap_05pct") if isinstance(item.get("mode_b_risk_cap_05pct"), dict) else item
                            if isinstance(target, dict) and ("net_pnl_usd" in target or "win_rate_pct" in target):
                                _add_entry(
                                    name=str(ek),
                                    source_file=fname,
                                    tp=_inum(target.get("tp_hits")),
                                    sl=_inum(target.get("sl_hits")),
                                    wr=_fnum(target.get("win_rate_pct")),
                                    net_pnl=_fnum(target.get("net_pnl_usd")),
                                    max_dd_pct=_fnum(target.get("max_dd_pct")),
                                    max_dd_usd=_fnum(target.get("max_dd_usd")),
                                    trades=_inum(target.get("trades")),
                                )
                    continue

                # ustec_shadow_backtest_latest.json
                if isinstance(doc.get("engines"), dict):
                    for ek, item in doc["engines"].items():
                        if isinstance(item, dict) and "win_rate_pct" in item:
                            _add_entry(
                                name=f"USTECm_SHADOW:{ek}",
                                source_file=fname,
                                tp=_inum(item.get("tp_hits") or item.get("wins")),
                                sl=_inum(item.get("sl_hits") or item.get("losses")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd") or item.get("net_r")),
                                max_dd_pct=_fnum(item.get("max_dd_pct") or item.get("max_drawdown_r")),
                                trades=_inum(item.get("total_trades")),
                            )
            except Exception:
                continue

    # 2) Existing shadow/backtest leaderboard telemetry
    try:
        lb_doc = _read_json_safe(TRADINGBOT_DIR / "manager" / "research_backtest_leaderboard.json")
        if isinstance(lb_doc, dict):
            sources_scanned += 1
            for item in (lb_doc.get("leaderboard") or lb_doc.get("candidates") or []):
                if isinstance(item, dict):
                    _add_entry(
                        name=str(item.get("candidate_id") or item.get("engine_id") or item.get("name") or ""),
                        source_file="research_backtest_leaderboard.json",
                        tp=_inum(item.get("tp_hits") or item.get("wins")),
                        sl=_inum(item.get("sl_hits") or item.get("losses")),
                        wr=_fnum(item.get("win_rate_pct")),
                        net_pnl=_fnum(item.get("net_pnl_usd") or item.get("virtual_delta_usd")),
                        max_dd_pct=_fnum(item.get("max_dd_pct") or item.get("max_drawdown_pct")),
                        max_dd_usd=_fnum(item.get("max_dd_usd") or item.get("max_drawdown_usd")),
                        trades=_inum(item.get("trades") or item.get("oos_trades")),
                        explicit_status=str(item.get("status") or ""),
                    )
    except Exception:
        pass

    try:
        cand_doc = _read_json_safe(TRADINGBOT_DIR / "manager" / "research_lab_candidates.json")
        if isinstance(cand_doc, dict):
            sources_scanned += 1
            v100 = cand_doc.get("virtual_100_tracker")
            if isinstance(v100, dict) and v100.get("candidate_id"):
                _add_entry(
                    name=str(v100.get("candidate_id")),
                    source_file="research_lab_candidates.json",
                    tp=_inum(v100.get("wins")),
                    sl=_inum(v100.get("losses")),
                    wr=_fnum(v100.get("win_rate_pct")),
                    net_pnl=_fnum(v100.get("virtual_delta_usd")),
                    max_dd_pct=_fnum(v100.get("max_drawdown_pct")),
                    max_dd_usd=_fnum(v100.get("max_drawdown_usd")),
                    trades=_inum(v100.get("oos_trades")),
                )
    except Exception:
        pass

    sorted_rows = sorted(
        rows_by_key.values(),
        key=lambda r: (
            1 if r["badge"] == "ACTIVE_SHADOW" else 0,
            float(r["recovery_factor"]),
            float(r["net_pnl_usd"]),
            float(r["win_rate_pct"]),
        ),
        reverse=True,
    )
    for idx, r in enumerate(sorted_rows, 1):
        r["rank"] = idx

    act_cnt = sum(1 for r in sorted_rows if r["badge"] == "ACTIVE_SHADOW")
    quar_cnt = len(sorted_rows) - act_cnt
    return {
        "total": len(sorted_rows),
        "active_shadow": act_cnt,
        "quarantined": quar_cnt,
        "sources_scanned": sources_scanned,
        "rows": sorted_rows,
    }


def build_command_deck_payload() -> Dict[str, Any]:
    """Assemble real-only live telemetry, 4-engine data, equity curve, research findings, and voice notes."""
    status = get_status()
    positions = status.get("positions") if isinstance(status.get("positions"), list) else []
    history = status.get("trade_history") if isinstance(status.get("trade_history"), list) else []
    boxes = status.get("engine_boxes")
    if not isinstance(boxes, list) or not boxes:
        boxes = build_engine_boxes(
            positions,
            history,
            sr_events=status.get("sr_shift_events"),
            tg_events=status.get("tg_signal_events"),
        )

    mgr = (TRADINGBOT_DIR / "manager") if TRADINGBOT_DIR is not None else None
    worker_status: Dict[str, Dict[str, Any]] = {}
    if mgr is not None:
        worker_status = {
            "NOUFAL_SR_SHIFT": _read_json_safe(mgr / "demo_runner_status.json"),
            "NOUFAL_EMA_12_200": _read_json_safe(mgr / "demo_runner_ema_pull12_status.json"),
            "NOUFAL_TG_SIGNAL": _read_json_safe(mgr / "tg_signal_status.json"),
            "NOUFAL": _read_json_safe(mgr / "demo_runner_amd_smc_status.json"),
        }

    for b in boxes:
        ws = worker_status.get(b["source"]) or {}
        running = bool(ws.get("system_running") is True or ws.get("listener_running") is True)
        b["runner_active"] = running
        b["run_mode"] = ws.get("run_mode") or ("DEMO_AUTO" if ws.get("auto_execute") else "IDLE")
        b["updated_at"] = ws.get("updated_at")
        b["last_symbol"] = ws.get("last_symbol") or ws.get("target_chat_username")
        b["last_status"] = ws.get("last_status") or ws.get("last_event") or ("LISTENING" if running else "IDLE")
        b["last_error"] = ws.get("last_error")

    rep_bundle = get_latest_reports()
    research = rep_bundle.get("research") if isinstance(rep_bundle, dict) else None
    mgr_log = rep_bundle.get("manager_log") if isinstance(rep_bundle, dict) else None
    recent_decisions = []
    if isinstance(mgr_log, list):
        for item in mgr_log[-10:]:
            if not isinstance(item, dict):
                continue
            res = item.get("result") if isinstance(item.get("result"), dict) else {}
            recent_decisions.append(
                {
                    "time": item.get("logged_at") or res.get("timestamp"),
                    "symbol": res.get("symbol") or item.get("symbol"),
                    "status": res.get("status") or item.get("decision"),
                    "engine": res.get("source_engine") or res.get("strategy") or res.get("strategy_mode") or "—",
                    "direction": res.get("direction"),
                    "magic": res.get("magic_number") or (item.get("safety") or {}).get("magic_number"),
                    "message": res.get("message") or item.get("reason"),
                }
            )

    bt_summary = _read_backtest_csv_summary(TRADINGBOT_DIR) if TRADINGBOT_DIR is not None else {"available": False}
    mt5_live = _read_mt5_account_and_markets()
    extras = mt5_live["extras"]
    markets = mt5_live["markets"]
    market_context = (
        analyze_market_levels_and_liquidity()
        if callable(analyze_market_levels_and_liquidity)
        else {"mt5_available": False, "briefing_period": "—", "liquidity_data_basis": "", "symbols": []}
    )
    ctx_symbols = market_context.get("symbols") or []
    briefing_period = str(market_context.get("briefing_period") or "DAILY")

    bal = status.get("account_balance")
    eq = status.get("account_equity")
    fpnl = status.get("floating_profit")
    equity_curve = _build_real_equity_curve(bal, eq, history)

    # Extract detailed 7-module Research Lab / Self-Learner diagnostics
    self_learner_modules: List[Dict[str, Any]] = []
    done_m: List[str] = []
    gap_m: List[str] = []
    if isinstance(research, dict):
        done_m = list(research.get("modules_with_completed_research") or [])
        gap_m = list(research.get("modules_with_data_gaps_or_errors") or [])
        raw_reps = research.get("reports") if isinstance(research.get("reports"), dict) else {}
        for mod_key in done_m:
            rdict = raw_reps.get(mod_key) if isinstance(raw_reps.get(mod_key), dict) else {}
            self_learner_modules.append(
                {
                    "module": mod_key,
                    "status": rdict.get("status") or "completed",
                    "summary": str(
                        rdict.get("summary")
                        or rdict.get("market_condition")
                        or rdict.get("recommendation")
                        or rdict.get("note")
                        or f"Completed ({len(rdict)} fields)"
                    )[:140],
                }
            )

    # Build clickable Voice Briefing & AI Report Notes from real data
    notes: List[Dict[str, Any]] = []
    active_engines = [b["engine"] for b in boxes if b.get("runner_active")]
    total_tr = sum(int(b.get("total_trades", 0)) for b in boxes)
    total_tp = sum(int(b.get("tp_hits", 0)) for b in boxes)
    total_sl = sum(int(b.get("sl_hits", 0)) for b in boxes)

    notes.append(
        {
            "id": "portfolio",
            "kicker": "LIVE DEMO TELEMETRY",
            "title": "4-Engine Portfolio Briefing",
            "badge": f"{len(active_engines)}/4 ACTIVE",
            "summary": (
                f"{status.get('account_server') or 'MT5 Demo'} · Bal {bal:,.2f} · Eq {eq:,.2f} · "
                f"Free Margin {extras['margin_free']:,.2f} · Open {status.get('open_positions') or 0} · "
                f"7d Trades {total_tr} (TP {total_tp} / SL {total_sl})."
                if isinstance(bal, (int, float)) and isinstance(eq, (int, float)) and isinstance(extras.get("margin_free"), (int, float))
                else f"Active engines: {', '.join(active_engines) or 'None'}. 7d Trades: {total_tr}."
            ),
            "speech": (
                f"Live Demo Portfolio Briefing. Connected to {status.get('account_server') or 'MetaTrader 5 Demo'} in verified demo-only mode. "
                f"Active engines are {', '.join(active_engines) if active_engines else 'none currently running'}. "
                + (
                    f"Account balance is {bal:.2f}, equity is {eq:.2f}, free margin is {extras['margin_free']:.2f}, "
                    f"floating profit is {float(fpnl or 0):.2f}, with {status.get('open_positions') or 0} open positions. "
                    if isinstance(bal, (int, float)) and isinstance(eq, (int, float)) and isinstance(extras.get("margin_free"), (int, float))
                    else ""
                )
                + f"Across the four boxes over the last seven days, {total_tr} total trades were recorded with {total_tp} take profit hits and {total_sl} stop loss hits."
            ),
        }
    )

    if bt_summary.get("available"):
        strat_parts = [
            f"{k}: {v['trades']} trades ({v['tp']} TP, {v['sl']} SL, {v['wr_pct']}% WR, {v['net_r']:+.2f}R)"
            for k, v in (bt_summary.get("by_strategy") or {}).items()
        ]
        bt_txt = " | ".join(strat_parts) or f"{bt_summary.get('total_rows', 0)} records in backtest_trades.csv"
    else:
        bt_txt = "Saved backtest_trades.csv not found."
    notes.append(
        {
            "id": "backtest",
            "kicker": "HISTORICAL BACKTEST",
            "title": "Saved Backtest & Strategy Edge",
            "badge": f"{bt_summary.get('total_rows', 0)} ROWS",
            "summary": bt_txt,
            "speech": (
                f"Saved Backtest Report. Your historical backtest file contains {bt_summary.get('total_rows', 0)} trades. "
                f"{bt_txt.replace('|', '. ')}. "
                "Pure-rule SR Shift Option A and EMA 12 200 Pullback were validated on 50,000 M5 bars with real spread and slippage before Demo deployment."
            ),
        }
    )

    last_dec = recent_decisions[-1] if recent_decisions else None
    dec_sum = (
        f"{last_dec.get('symbol')} · {last_dec.get('status')} · Engine {last_dec.get('engine')} (Magic {last_dec.get('magic') or '—'}) — {last_dec.get('message') or ''}"
        if last_dec
        else "No manager decisions loaded yet."
    )
    notes.append(
        {
            "id": "decisions",
            "kicker": "CEO & MANAGER LOG",
            "title": "Latest Manager Decisions",
            "badge": f"{len(recent_decisions)} RECENT",
            "summary": dec_sum[:190],
            "speech": f"Latest Manager Decision Briefing. Most recent entry: {dec_sum}. Every automated engine trade requires internal CEO approval inside Demo-only guardrails.",
        }
    )

    res_sum = (
        f"Status: {research.get('status')} ({research.get('symbol')}) · Completed {len(done_m)} modules · Data gaps: {', '.join(gap_m) or 'None'}."
        if isinstance(research, dict)
        else "Research Lab report not generated yet."
    )
    notes.append(
        {
            "id": "self_learner",
            "kicker": "3D NEURAL SELF-LEARNER",
            "title": "Research Lab Diagnostics",
            "badge": f"{len(done_m)} MODULES",
            "summary": res_sum,
            "speech": f"Self-Learner and Research Lab Diagnostics. {res_sum} The self-learner runs strictly on demand and never places live orders on its own.",
        }
    )

    # 1) Today's Major High/Low + PDH/PDL + Session Extremes
    if ctx_symbols:
        lvl_parts = []
        lvl_speech_parts = []
        for s in ctx_symbols:
            sess = s.get("sessions") or {}
            a_s = sess.get("asia") or {}
            l_s = sess.get("london") or {}
            n_s = sess.get("new_york") or {}
            sess_txt = (
                f"Asia {a_s.get('low') or '—'}–{a_s.get('high') or '—'}, "
                f"London {l_s.get('low') or '—'}–{l_s.get('high') or '—'}, "
                f"NY {n_s.get('low') or '—'}–{n_s.get('high') or '—'}"
            )
            lvl_parts.append(
                f"{s['symbol']} ({s['price']}): Today {s['day_low']}–{s['day_high']} | "
                f"PD {s['pdl']}–{s['pdh']} | {sess_txt}"
            )
            lvl_speech_parts.append(
                f"{s['symbol']} is trading near {s['price']}. Today's low is {s['day_low']} and high is {s['day_high']}. "
                f"Previous day low is {s['pdl']} and previous day high is {s['pdh']}."
            )
        mkt_sum = " || ".join(lvl_parts)
        mkt_speech = f"{briefing_period.title()} Major High, Low, and Session Extremes Briefing. " + " ".join(lvl_speech_parts)
    else:
        mkt_sum = (
            " | ".join(
                f"{m['symbol']}: Bid {m['bid']} / Ask {m['ask']} (Day {m['day_low']}–{m['day_high']}, PDH {m['pdh']}, PDL {m['pdl']})"
                for m in markets
            )
            if markets
            else "MT5 live market levels unavailable right now."
        )
        mkt_speech = f"Major Market Levels Briefing. {mkt_sum.replace('|', '. ')}."

    notes.append(
        {
            "id": "levels",
            "kicker": f"{briefing_period} BRIEFING · KEY EXTREMES",
            "title": "Today's Major High/Low, PDH/PDL & Sessions",
            "badge": f"{len(ctx_symbols) or len(markets)} SYMBOLS",
            "summary": mkt_sum,
            "speech": mkt_speech,
        }
    )

    # 2) Major H4/H1 Support & Resistance Fields
    if ctx_symbols:
        sr_parts = []
        sr_speech_parts = []
        for s in ctx_symbols:
            r_top = (s.get("resistance_zones") or [])[:2]
            s_top = (s.get("support_zones") or [])[:2]
            r_txt = ", ".join(f"{z['timeframe']} {z['zone_low']}–{z['zone_high']} ({z['distance_pct']:+.2f}%)" for z in r_top) or "—"
            sup_txt = ", ".join(f"{z['timeframe']} {z['zone_low']}–{z['zone_high']} ({z['distance_pct']:+.2f}%)" for z in s_top) or "—"
            sr_parts.append(f"{s['symbol']}: Res [{r_txt}] · Sup [{sup_txt}]")
            sr_speech_parts.append(
                f"For {s['symbol']}, nearest major resistance is "
                + (f"{r_top[0]['timeframe']} around {r_top[0]['mid']} ({abs(r_top[0]['distance_pct']):.2f} percent above price)" if r_top else "not mapped")
                + ", and nearest major support is "
                + (f"{s_top[0]['timeframe']} around {s_top[0]['mid']} ({abs(s_top[0]['distance_pct']):.2f} percent below price)." if s_top else "not mapped.")
            )
        sr_sum = " | ".join(sr_parts)
        sr_speech = "Major H4 and H1 Support and Resistance Fields Briefing. " + " ".join(sr_speech_parts)
    else:
        sr_sum = "Awaiting MT5 H4/H1 bars to map Support & Resistance fields."
        sr_speech = sr_sum
    notes.append(
        {
            "id": "sr_fields",
            "kicker": "H4 / H1 STRUCTURE ZONES",
            "title": "Major Support & Resistance Fields",
            "badge": "H4 + H1",
            "summary": sr_sum,
            "speech": sr_speech,
        }
    )

    # 3) Liquidity Heatmap Zones (BSL / SSL)
    if ctx_symbols:
        liq_parts = []
        liq_speech_parts = []
        for s in ctx_symbols:
            pools = s.get("liquidity_heatmap") or []
            bsl = [p for p in pools if p["side"] == "BUY_SIDE"][:2]
            ssl = [p for p in pools if p["side"] == "SELL_SIDE"][:2]
            b_txt = ", ".join(f"{p['price']} [{p['intensity']}: {'+'.join(p['sources'][:2])}]" for p in bsl) or "—"
            s_txt = ", ".join(f"{p['price']} [{p['intensity']}: {'+'.join(p['sources'][:2])}]" for p in ssl) or "—"
            liq_parts.append(f"{s['symbol']}: BSL [{b_txt}] · SSL [{s_txt}]")
            liq_speech_parts.append(
                f"For {s['symbol']}, top buy-side liquidity cluster sits near "
                + (f"{bsl[0]['price']} driven by {', '.join(bsl[0]['sources'][:2])}" if bsl else "none nearby")
                + ", while top sell-side liquidity sits near "
                + (f"{ssl[0]['price']} driven by {', '.join(ssl[0]['sources'][:2])}." if ssl else "none nearby.")
            )
        liq_sum = (
            " | ".join(liq_parts)
            + " — Basis: OHLC swing/session/volume structure (not Level-2 order-book depth)."
        )
        liq_speech = (
            "Liquidity Heatmap Briefing. Note that liquidity zones are derived from MT5 price, swing, session, "
            "psychological level, and tick-volume structure rather than full Level 2 order book depth. "
            + " ".join(liq_speech_parts)
        )
    else:
        liq_sum = "Awaiting MT5 bars to build Liquidity Heatmap zones."
        liq_speech = liq_sum
    notes.append(
        {
            "id": "liquidity_heatmap",
            "kicker": "LIQUIDITY HEATMAP · OHLC/SWING BASIS",
            "title": "Buy-Side & Sell-Side Liquidity Clusters",
            "badge": "BSL / SSL",
            "summary": liq_sum,
            "speech": liq_speech,
        }
    )

    tg_st = status.get("tg_signal_status") if isinstance(status.get("tg_signal_status"), dict) else {}
    tg_ev = (status.get("tg_signal_events") or [])[-1:]
    tg_last = tg_ev[0] if tg_ev else None
    tg_run = "RUNNING" if tg_st.get("listener_running") else "STOPPED"
    tg_mode = tg_st.get("run_mode") or "IDLE"
    tg_sum = (
        f"@XAUUSDGOLDMASTER64 ({tg_st.get('target_chat_id') or '—'}) · {tg_run} ({tg_mode}) · "
        + (
            f"Last: {tg_last.get('event_type')} — {str(tg_last.get('raw_preview') or '')[:80]}"
            if tg_last
            else "Awaiting next live channel message."
        )
    )
    notes.append(
        {
            "id": "telegram",
            "kicker": "TELEGRAM SIGNAL FEED",
            "title": "@XAUUSDGOLDMASTER64 Live Monitor",
            "badge": f"{tg_run} · {tg_mode}",
            "summary": tg_sum,
            "speech": (
                f"Telegram Signal Listener Briefing. Channel XAUUSD GOLD MASTER is {tg_run} in {tg_mode} mode with magic number 270004. "
                + (f"Latest event was {tg_last.get('event_type')}." if tg_last else "No new messages have arrived since startup.")
            ),
        }
    )

    wd_raw = _read_json_safe(TRADINGBOT_DIR / "manager" / "watchdog_status.json") if TRADINGBOT_DIR else {}
    wd_armed = False
    wd_fresh = False
    if isinstance(wd_raw, dict):
        ts_raw = str(wd_raw.get("updated_at_utc") or "")
        if ts_raw:
            try:
                dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                wd_fresh = (datetime.now(timezone.utc) - dt).total_seconds() <= 120
            except Exception:
                wd_fresh = False
        wd_armed = bool(wd_raw.get("armed")) and (wd_fresh or bool(wd_raw.get("autostart_registered")))
    watchdog_info = {
        "armed": wd_armed,
        "status": "ARMED" if wd_armed else "STANDBY",
        "task_name": (wd_raw.get("task_name") if isinstance(wd_raw, dict) else "NOUFAL_Trading_Watchdog"),
        "services_running": (wd_raw.get("services_running", 0) if isinstance(wd_raw, dict) else 0),
        "services_total": (wd_raw.get("services_total", 5) if isinstance(wd_raw, dict) else 5),
        "network_online": bool(wd_raw.get("network_online")) if isinstance(wd_raw, dict) else False,
        "updated_at_utc": (wd_raw.get("updated_at_utc") if isinstance(wd_raw, dict) else None),
    }

    acc_dict = {
        "demo_verified": bool(status.get("demo_only")),
        "mt5_connected": bool(status.get("mt5_connected")),
        "server": status.get("account_server"),
        "balance": bal,
        "equity": eq,
        "margin": extras["margin"],
        "margin_free": extras["margin_free"],
        "margin_level": extras["margin_level"],
        "currency": extras["currency"],
        "open_positions": status.get("open_positions"),
        "floating_profit": fpnl,
    }

    briefing_knowledge = (
        save_briefing_snapshot_to_research_lab(
            market_context=market_context,
            notes=notes,
            account=acc_dict,
            trigger="auto_generated",
        )
        if callable(save_briefing_snapshot_to_research_lab) and ctx_symbols
        else (load_briefing_knowledge_meta() if callable(load_briefing_knowledge_meta) else {"auto_feed_active": False})
    )

    th_raw = _read_json_safe(TRADINGBOT_DIR / "manager" / "thermal_status.json") if TRADINGBOT_DIR else {}
    if not th_raw and isinstance(wd_raw, dict) and isinstance(wd_raw.get("thermal"), dict):
        th_raw = wd_raw.get("thermal") or {}
    live_pwr = _read_live_windows_power()
    bat_live = live_pwr["battery_pct"] if live_pwr.get("live_power_ok") else th_raw.get("battery_pct")
    ac_live = live_pwr["ac_plugged"] if live_pwr.get("live_power_ok") else th_raw.get("ac_plugged")
    chg_live = live_pwr["charging_state"] if live_pwr.get("live_power_ok") else (th_raw.get("charging_state") or "AC_POWER")
    thermal_info = {
        "status": str(th_raw.get("status") or "NORMAL").upper(),
        "thermal_paused": bool(th_raw.get("thermal_paused")),
        "temp_c": th_raw.get("temp_c"),
        "sensor_source": th_raw.get("sensor_source") or "CPU_LOAD_FALLBACK",
        "simulated": bool(th_raw.get("simulated")),
        "cpu_load_pct": th_raw.get("cpu_load_pct"),
        "battery_pct": bat_live,
        "ac_plugged": ac_live,
        "charging_state": chg_live,
        "paused_services": th_raw.get("paused_services") or [],
        "thresholds": th_raw.get("thresholds") or {"warm_c": 78, "pause_c": 88, "resume_c": 75},
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds") if live_pwr.get("live_power_ok") else th_raw.get("updated_at_utc"),
    }

    dual_accounts = _build_dual_demo_accounts(acc_dict, positions)

    ustec_shadow = (
        _read_json_safe(
            TRADINGBOT_DIR
            / "manager"
            / "modules"
            / "research_lab"
            / "reports"
            / "ustec_shadow_backtest_latest.json"
        )
        if TRADINGBOT_DIR
        else {}
    )

    ustec_cand_doc = (
        _read_json_safe(TRADINGBOT_DIR / "manager" / "research_lab_candidates.json")
        if TRADINGBOT_DIR
        else {}
    )
    ustec_virtual_100 = (
        ustec_cand_doc.get("virtual_100_tracker")
        if isinstance(ustec_cand_doc.get("virtual_100_tracker"), dict)
        else {}
    )

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "watchdog": watchdog_info,
        "thermal": thermal_info,
        "account": acc_dict,
        "dual_accounts": dual_accounts,
        "positions": positions,
        "trade_history": history[:25],
        "equity_curve": equity_curve,
        "engines": boxes,
        "markets": markets,
        "market_context": market_context,
        "briefing_knowledge": briefing_knowledge,
        "self_learning_proposals": load_latest_proposals() if callable(load_latest_proposals) else {},
        "research_15_details": build_15_module_details() if callable(build_15_module_details) else {},
        "economic_news": load_economic_news_summary() if callable(load_economic_news_summary) else {"today_events": []},
        "news_predictions": compute_self_predicting_news_bias() if callable(compute_self_predicting_news_bias) else {},
        "research": {
            "status": research.get("status") if isinstance(research, dict) else "NOT_RUN",
            "symbol": research.get("symbol") if isinstance(research, dict) else "—",
            "saved_at_utc": research.get("saved_at_utc") if isinstance(research, dict) else None,
            "completed_modules": done_m,
            "gap_modules": gap_m,
            "module_cards": self_learner_modules,
        },
        "recent_decisions": list(reversed(recent_decisions)),
        "backtest": bt_summary,
        "ustec_shadow": ustec_shadow,
        "ustec_virtual_100": ustec_virtual_100,
        "shadow_engines_leaderboard": _build_shadow_engines_leaderboard(),
        "top4_shadow_comparison": (
            _read_json_safe(
                TRADINGBOT_DIR / "manager" / "modules" / "research_lab" / "reports" / "top4_shadow_comparison_latest.json"
            )
            if TRADINGBOT_DIR
            else {}
        ) or {},
        "promoted_270005_status": (
            _read_json_safe(TRADINGBOT_DIR / "manager" / "mtf_session_range_worker_status.json")
            if TRADINGBOT_DIR
            else {}
        ) or {},
        "notes": notes,
    }


def sync_spoken_briefing_to_research_lab(trigger: str = "spoken") -> Dict[str, Any]:
    """Immediately archive the current Morning/Evening briefing into Research Lab when spoken."""
    payload = build_command_deck_payload()
    if callable(save_briefing_snapshot_to_research_lab):
        return save_briefing_snapshot_to_research_lab(
            market_context=payload.get("market_context") or {},
            notes=payload.get("notes") or [],
            account=payload.get("account") or {},
            trigger=trigger,
        )
    return {"auto_feed_active": False}


def build_chart_tutor_payload(symbol: str = "XAUUSDm", timeframe: str = "M5") -> Dict[str, Any]:
    """Return real-time MT5 candlesticks (M1/M5/M15/H1) + Bid/Ask + Tutor steps + engine Demo trades."""
    status = get_status()
    positions = status.get("positions") if isinstance(status.get("positions"), list) else []
    history = status.get("trade_history") if isinstance(status.get("trade_history"), list) else []
    boxes = status.get("engine_boxes")
    if not isinstance(boxes, list) or not boxes:
        boxes = build_engine_boxes(
            positions,
            history,
            sr_events=status.get("sr_shift_events"),
            tg_events=status.get("tg_signal_events"),
        )
    flat_trades: List[Dict[str, Any]] = []
    for b in boxes:
        for t in (b.get("trades") or []):
            if isinstance(t, dict):
                item = dict(t)
                item["engine"] = b.get("engine") or b.get("source")
                item["magic"] = b.get("magic")
                flat_trades.append(item)
    if callable(get_live_chart_tutor_data):
        return get_live_chart_tutor_data(symbol=symbol, timeframe=timeframe, bars_count=100, trades=flat_trades)
    return {"symbol": symbol, "timeframe": timeframe, "candles": [], "tutor_steps": [], "trades": flat_trades}


def render_command_deck_page() -> str:
    """Render the zero-scroll (100vw x 100vh) Obsidian & Burnt-Orange 3D Command Deck."""
    initial = build_command_deck_payload()
    initial_json = json.dumps(initial, default=str).replace("</", "<\\/")
    tg_alert_widget = render_tg_live_alert_widget()

    return f"""<!doctype html>
<html lang="en" data-skin="obsidian">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
  <meta name="theme-color" content="#0D0A09">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <meta name="apple-mobile-web-app-title" content="NOUFAL">
  <link rel="manifest" href="/manifest.json">
  <link rel="icon" type="image/svg+xml" href="/static/icon-noufal.svg">
  <title>NOUFAL — Command Deck v4.0 // Quantum Cyan &amp; Electric Violet</title>
  <script>window.__NOUFAL_BUILD_TAG__ = "cd4-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}";</script>
  <style>
    :root, [data-skin="obsidian"] {{
      --bg: #060911;
      --bg-elev: #0c1322;
      --panel: rgba(12, 19, 34, 0.88);
      --panel-strong: rgba(15, 23, 42, 0.96);
      --line: rgba(34, 211, 238, 0.24);
      --line-soft: rgba(168, 85, 247, 0.16);
      --cyan: #22d3ee;
      --violet: #a855f7;
      --orange: #a855f7;
      --amber: #22d3ee;
      --amber-soft: #67e8f9;
      --green: #10b981;
      --red: #f43f5e;
      --text: #f1f5f9;
      --muted: #94a3b8;
    }}
    [data-skin="cyan"] {{
      --bg: #050B14;
      --bg-elev: #0B1526;
      --panel: rgba(11, 22, 39, 0.86);
      --panel-strong: rgba(15, 29, 51, 0.95);
      --line: rgba(0, 229, 255, 0.26);
      --line-soft: rgba(0, 229, 255, 0.14);
      --orange: #00E5FF;
      --amber: #38BDF8;
      --amber-soft: #7DD3FC;
      --green: #22C55E;
      --red: #FB7185;
      --text: #F0F9FF;
      --muted: #94A3B8;
    }}
    [data-skin="emerald"] {{
      --bg: #050E0A;
      --bg-elev: #0B1B13;
      --panel: rgba(11, 27, 19, 0.86);
      --panel-strong: rgba(15, 36, 26, 0.95);
      --line: rgba(16, 185, 129, 0.28);
      --line-soft: rgba(16, 185, 129, 0.14);
      --orange: #10B981;
      --amber: #34D399;
      --amber-soft: #6EE7B7;
      --green: #34D399;
      --red: #F87171;
      --text: #ECFDF5;
      --muted: #9CA3AF;
    }}
    .skin-dots {{ display: inline-flex; align-items: center; gap: 4px; padding: 3px 6px; border-radius: 999px; border: 1px solid var(--line); background: rgba(0,0,0,0.35); }}
    .skin-dot {{ width: 12px; height: 12px; border-radius: 50%; border: 1.5px solid rgba(255,255,255,0.35); cursor: pointer; padding: 0; transition: transform .15s, box-shadow .15s; }}
    .skin-dot:hover {{ transform: scale(1.18); }}
    .skin-dot.active {{ border-color: #fff; box-shadow: 0 0 8px #fff; transform: scale(1.15); }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; width: 100vw; height: 100vh; overflow: hidden;
      background:
        radial-gradient(circle at 50% 36%, rgba(34, 211, 238, 0.12), transparent 46%),
        radial-gradient(circle at 18% 18%, rgba(168, 85, 247, 0.11), transparent 38%),
        radial-gradient(circle at 86% 84%, rgba(16, 185, 129, 0.07), transparent 40%),
        var(--bg);
      color: var(--text);
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    }}

    /* Outer Zero-Scroll Frame: Left Icon Rail (60px) + Main Content */
    .app-frame {{
      display: grid;
      grid-template-columns: 60px minmax(0, 1fr);
      width: 100vw; height: 100vh; max-width: 100vw; max-height: 100vh; overflow: hidden;
    }}

    /* Left Vertical Icon Navigation Rail */
    .nav-rail {{
      display: flex; flex-direction: column; align-items: center; justify-content: space-between;
      padding: 10px 0; min-height: 0; overflow: hidden;
      background: linear-gradient(180deg, #0b1120 0%, #060911 100%);
      border-right: 1px solid var(--line);
      z-index: 20;
    }}
    .rail-brand {{
      width: 38px; height: 38px; border-radius: 11px;
      background: linear-gradient(135deg, var(--orange), var(--amber));
      color: #0D0A09; font-weight: 900; font-size: 15px; letter-spacing: 0.5px;
      display: flex; align-items: center; justify-content: center;
      box-shadow: 0 0 20px rgba(255, 107, 26, 0.45);
    }}
    .rail-icons {{
      display: flex; flex-direction: column; align-items: center; gap: 7px;
    }}
    .rail-btn {{
      position: relative; width: 44px; height: 42px; border-radius: 11px;
      border: 1px solid transparent; background: rgba(255, 255, 255, 0.03);
      color: var(--muted); cursor: pointer; text-decoration: none;
      display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px;
      transition: all .16s ease;
    }}
    .rail-btn svg {{ width: 18px; height: 18px; stroke: currentColor; fill: none; stroke-width: 1.9; stroke-linecap: round; stroke-linejoin: round; }}
    .rail-btn span {{ font-size: 8px; letter-spacing: 0.4px; font-weight: 600; }}
    .rail-btn:hover {{
      color: #fff; border-color: var(--line); background: rgba(255, 107, 26, 0.12);
    }}
    .rail-btn.active {{
      color: #fff;
      background: linear-gradient(135deg, rgba(255, 107, 26, 0.92), rgba(255, 140, 66, 0.88));
      border-color: rgba(255, 179, 122, 0.65);
      box-shadow: 0 0 20px rgba(255, 107, 26, 0.45);
    }}
    .rail-foot {{
      display: flex; flex-direction: column; align-items: center; gap: 6px;
    }}

    /* Main Right Side: Topbar (36px) + Ticker (26px) = 62px + View Stage */
    .deck-shell {{
      display: grid;
      grid-template-rows: 36px 26px minmax(0, 1fr);
      height: 100dvh; max-height: 100dvh; width: 100%; min-width: 0; overflow: hidden;
    }}
    .topbar {{
      display: flex; align-items: center; justify-content: space-between; gap: 6px;
      height: 36px; max-height: 36px; padding: 0 8px; min-width: 0; overflow: hidden;
      background: rgba(12, 19, 34, 0.94);
      border-bottom: 1px solid var(--line);
      backdrop-filter: blur(10px);
    }}
    .brand {{ display: flex; align-items: center; gap: 6px; font-weight: 700; letter-spacing: 0.4px; font-size: 11.5px; flex: 0 1 auto; white-space: nowrap; min-width: 0; overflow: hidden; }}
    .brand-dot {{ width: 7px; height: 7px; border-radius: 50%; background: var(--cyan); box-shadow: 0 0 10px var(--cyan); flex-shrink: 0; }}
    .pill {{
      font-size: 9.5px; padding: 2px 7px; border-radius: 999px;
      border: 1px solid var(--line); background: rgba(15, 23, 42, 0.88); color: var(--text);
      white-space: nowrap; flex-shrink: 0;
    }}
    .pill-orange {{ border-color: rgba(168, 85, 247, 0.6); color: #d8b4fe; background: rgba(168, 85, 247, 0.14); }}
    .pill-green {{ border-color: rgba(16, 185, 129, 0.55); color: var(--green); background: rgba(16, 185, 129, 0.12); }}
    .pill-red {{ border-color: rgba(244, 63, 94, 0.72); color: #fda4af; background: rgba(244, 63, 94, 0.18); animation: corePulse 1.8s ease-in-out infinite; }}
    .top-metrics {{ display: flex; align-items: center; gap: 5px; flex-wrap: nowrap; min-width: 0; overflow: hidden; flex: 0 1 auto; justify-content: center; }}
    @media (max-width: 1599px) {{
      #topMetrics {{ display: none !important; }}
    }}
    @media (max-width: 1380px) {{
      #viewTitlePill {{ display: none !important; }}
    }}
    .top-actions {{ display: flex; align-items: center; gap: 5px; flex-shrink: 0; white-space: nowrap; min-width: 0; }}
    .btn {{
      background: rgba(15, 23, 42, 0.92); color: var(--text);
      border: 1px solid var(--line); border-radius: 7px;
      padding: 3px 8px; font-size: 10px; font-weight: 600; cursor: pointer; text-decoration: none;
      white-space: nowrap; flex-shrink: 0; transition: all .15s ease;
    }}
    .btn:hover {{ border-color: var(--cyan); box-shadow: 0 0 14px rgba(34, 211, 238, 0.32); transform: translateY(-1px); }}
    .btn-orange {{
      background: linear-gradient(135deg, #22d3ee, #a855f7);
      color: #060911; border-color: transparent; font-weight: 800;
    }}
    .btn-orange:hover {{ box-shadow: 0 0 18px rgba(168, 85, 247, 0.55); color: #060911; }}

    .q-ticker-strip {{
      height: 26px !important; max-height: 26px !important; padding: 0 8px !important;
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      flex-wrap: nowrap; min-width: 0; overflow: hidden; white-space: nowrap; font-size: 10.5px;
    }}
    .q-ticker-seg {{
      display: flex; align-items: center; gap: 8px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    }}

    /* Tab Views (exact 100% zero-overflow container) */
    .view-pane {{ display: none; height: 100%; width: 100%; min-height: 0; min-width: 0; overflow: hidden; padding: 6px; }}
    .view-pane.active {{ display: flex; flex-direction: column; gap: 6px; }}

    /* Command Deck v4.0 — Quantum Cyan & Electric Violet Palette (UI ONLY) */
    :root {{
      --bg-obsidian: #060911;
      --panel-bg: #0c1322;
      --panel-border: rgba(34, 211, 238, 0.22);
      --glow-teal: #22d3ee;
      --glow-amber: #a855f7;
      --glow-crimson: #f43f5e;
    }}
    .deck-grid,
    .cd4-grid {{
      display: grid;
      grid-template-columns: calc(23.5% - 4px) calc(48.5% - 4px) calc(28% - 4px);
      gap: 6px;
      height: calc(100dvh - 74px);
      max-height: calc(100dvh - 74px);
      width: 100%;
      min-height: 0;
      min-width: 0;
      background: var(--bg-obsidian);
      overflow: hidden;
    }}
    .col {{ display: flex; flex-direction: column; gap: 6px; min-height: 0; min-width: 0; overflow: hidden; }}
    .cd4-col-left {{
      display: grid;
      grid-template-rows: calc(21% - 5px) repeat(4, minmax(0, 1fr));
      gap: 6px;
      height: 100%;
      min-height: 0;
      min-width: 0;
      overflow: hidden;
    }}
    .cd4-col-left > .engine-stack {{
      display: contents;
    }}
    .cd4-col-left .eng-card {{
      padding: 6px 8px;
      border-radius: 9px;
      min-height: 0;
      min-width: 0;
      overflow: hidden;
      background: linear-gradient(145deg, rgba(12, 19, 34, 0.95), rgba(6, 9, 17, 0.98));
      border: 1px solid rgba(34, 211, 238, 0.22);
    }}
    .cd4-col-left .eng-card:hover {{
      border-color: #22d3ee;
      box-shadow: 0 0 20px rgba(34, 211, 238, 0.22), inset 0 0 12px rgba(168, 85, 247, 0.12);
    }}
    .cd4-col-left .eng-top {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      align-items: center;
      gap: 4px;
      min-width: 0;
    }}
    .cd4-col-left .eng-top > div {{
      min-width: 0;
      overflow: hidden;
    }}
    .cd4-col-left .eng-title {{
      font-size: 10.5px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
    .cd4-col-left .eng-sub {{
      font-size: 9px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
    .cd4-col-left .eng-top .pill {{
      font-size: 8.5px;
      padding: 1.5px 6px;
      flex-shrink: 0;
      white-space: nowrap;
      overflow: visible;
    }}
    .eng-stat-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 4px;
      font-size: 9.5px;
      padding: 2.5px 5px;
      border-radius: 5px;
      min-width: 0;
      overflow: hidden;
      white-space: nowrap;
    }}
    .eng-stat-row > span:first-child {{
      min-width: 0;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
    .eng-stat-row > span:last-child,
    .eng-stat-row > strong:last-child {{
      white-space: nowrap;
      flex-shrink: 0;
    }}
    .eng-stat-today {{
      background: rgba(16, 185, 129, 0.10);
      border: 1px solid rgba(16, 185, 129, 0.28);
    }}
    .eng-stat-total {{
      background: rgba(168, 85, 247, 0.10);
      border: 1px solid rgba(168, 85, 247, 0.28);
    }}
    .col-center,
    .cd4-col-center {{
      display: grid;
      grid-template-rows: calc(48% - 4px) calc(26% - 4px) calc(26% - 4px);
      gap: 6px;
      height: 100%;
      min-height: 0;
      min-width: 0;
      align-items: stretch;
      overflow: hidden;
    }}
    .cd4-col-right {{
      display: grid;
      grid-template-rows: calc(26% - 4px) calc(54% - 4px) calc(20% - 4px);
      gap: 6px;
      height: 100%;
      min-height: 0;
      min-width: 0;
      align-items: stretch;
      overflow: hidden;
    }}
    .cd4-col-center > .holo-panel,
    .cd4-col-right > .holo-panel,
    .cd4-col-right > article.holo-panel {{
      align-self: stretch;
      height: 100%;
      min-height: 0;
      overflow: hidden;
    }}
    .cd4-reactor-shell,
    .r-reactor-box {{
      position: relative;
      display: grid;
      grid-template-columns: minmax(152px, 172px) minmax(0, 1fr) minmax(152px, 172px);
      gap: 6px;
      align-items: stretch;
      padding: 8px;
      width: 100%;
      height: 100%;
      min-height: 0;
      min-width: 0;
      border: 1px solid rgba(56, 189, 248, 0.25);
      border-radius: 10px;
      background: radial-gradient(circle at 50% 50%, rgba(168, 85, 247, 0.12), var(--panel-bg) 72%);
      overflow: hidden;
    }}
    .r-rail {{
      position: relative;
      z-index: 2;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 8px;
      min-width: 0;
      min-height: 0;
      overflow: hidden;
      padding: 6px 0;
    }}
    .r-globe-cell {{
      position: relative;
      z-index: 1;
      width: 100%;
      height: 100%;
      min-width: 0;
      min-height: 0;
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
    }}
    .r-globe-cell #reactor-canvas {{
      position: relative;
      z-index: 1;
      width: 100%;
      height: 100%;
      display: block;
    }}
    .r-core-badge {{
      position: absolute;
      left: 50%;
      top: 50%;
      transform: translate(-50%, -50%);
      padding: 0;
      background: transparent;
      border: none;
      backdrop-filter: none;
      text-align: center;
      pointer-events: none;
      z-index: 2;
      white-space: nowrap;
      text-shadow: 0 1px 10px rgba(6, 9, 17, 0.95), 0 0 18px rgba(34, 211, 238, 0.35);
    }}
    .r-core-badge .t {{ font-size: 10px; letter-spacing: 0.12em; color: rgba(34, 211, 238, 0.92); font-weight: 800; }}
    .r-core-badge .s {{ font-size: 9px; color: rgba(226, 232, 240, 0.78); margin-top: 2px; font-weight: 600; }}
    .r-node {{
      position: relative;
      z-index: 2;
      width: 100%;
      min-width: 0;
      padding: 5px 7px;
      border-radius: 6px;
      background: rgba(12, 19, 34, 0.84);
      border: 1px solid rgba(34, 211, 238, 0.30);
      font-size: 9.5px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      cursor: pointer;
      transition: border-color 0.15s ease, transform 0.15s ease;
    }}
    .r-node:hover {{ border-color: #22d3ee; transform: translateY(-1px); }}
    .r-node .top {{ display: flex; justify-content: space-between; align-items: center; font-size: 9px; letter-spacing: 0.02em; font-weight: 800; color: #f1f5f9; gap: 4px; min-width: 0; }}
    .r-node .top span:first-child {{ overflow: visible; text-overflow: clip; white-space: nowrap; }}
    .r-node .sub {{ font-size: 8.5px; color: #94a3b8; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .r-n-tl {{ border-left: 3px solid #22d3ee; }}
    .r-n-bl {{ border-left: 3px solid #10b981; }}
    .r-n-tr {{ border-right: 3px solid #a855f7; }}
    .r-n-br {{ border-right: 3px solid #f59e0b; }}
    .r-ok {{ color: #10b981; flex-shrink: 0; }}
    .r-dry {{ color: #f59e0b; flex-shrink: 0; }}
    .r-neg {{ color: #f43f5e; flex-shrink: 0; }}
    .cd4-heatmap-grid {{
      display: grid;
      grid-template-columns: repeat(7, minmax(0, 1fr));
      grid-auto-rows: minmax(0, 1fr);
      gap: 4px;
      flex: 1 1 auto;
      min-height: 0;
      height: 100%;
    }}
    .cd4-heatmap-grid .q-hm-tile {{
      padding: 2px 3px;
      font-size: 8.5px;
      justify-content: space-between;
      min-width: 0;
      overflow: hidden;
    }}
    .cd4-heatmap-grid .q-hm-tile span,
    .cd4-heatmap-grid .q-hm-tile strong {{
      display: block;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      max-width: 100%;
    }}
    .cd4-heatmap-grid .q-hm-tile strong {{
      font-size: 9.5px;
      line-height: 1.05;
    }}
    .holo-panel {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 12px;
      box-shadow: 0 14px 40px rgba(0,0,0,0.52), inset 0 1px 0 rgba(255, 179, 122, 0.08);
      backdrop-filter: blur(10px);
    }}
    .sec-head {{
      display: flex; justify-content: space-between; align-items: center;
      font-size: 11px; letter-spacing: 0.9px; text-transform: uppercase; color: var(--amber);
      margin-bottom: 8px; font-weight: 700;
    }}

    /* Left Column: 4 Engine Hologram Cards */
    .engine-stack {{ display: grid; grid-template-rows: repeat(4, minmax(0, 1fr)); gap: 9px; flex: 1; min-height: 0; }}
    .eng-card {{
      display: flex; flex-direction: column; justify-content: space-between;
      background: linear-gradient(145deg, rgba(30, 23, 20, 0.92), rgba(16, 12, 10, 0.96));
      border: 1px solid var(--line);
      border-radius: 12px; padding: 10px 12px; cursor: pointer;
      transition: border-color .18s, box-shadow .18s, transform .15s; min-height: 0;
    }}
    .eng-card:hover {{
      border-color: var(--orange);
      box-shadow: 0 0 24px rgba(255, 107, 26, 0.28);
      transform: translateX(3px);
    }}
    .eng-top {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; }}
    .eng-title {{ font-size: 13px; font-weight: 700; color: #fff; }}
    .eng-sub {{ font-size: 10px; color: var(--muted); }}
    .eng-kpis {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 5px; margin-top: 6px; }}
    .kpi {{ background: rgba(13, 10, 9, 0.78); border: 1px solid var(--line-soft); border-radius: 7px; padding: 4px 6px; text-align: center; }}
    .kpi span {{ display: block; font-size: 9px; color: var(--muted); }}
    .kpi strong {{ display: block; font-size: 12px; margin-top: 1px; }}

    /* Center Column: 3D Holographic Liquidity Reactor */
    .core-card {{
      flex: 1; min-height: 0; display: flex; flex-direction: column; align-items: center; justify-content: space-between;
      position: relative; cursor: pointer; overflow: hidden;
      background:
        radial-gradient(circle at 50% 48%, rgba(255, 138, 36, 0.14), rgba(13, 10, 9, 0.94) 68%),
        linear-gradient(160deg, rgba(24, 18, 14, 0.96), rgba(11, 9, 8, 0.98));
      transition: border-color .2s ease, box-shadow .2s ease;
    }}
    .core-card:hover {{
      border-color: var(--orange);
      box-shadow: 0 0 32px rgba(255, 107, 26, 0.30), inset 0 0 22px rgba(255, 140, 66, 0.12);
    }}
    .core-stage {{
      position: relative; width: 100%; flex: 1; min-height: 0;
      display: flex; align-items: center; justify-content: center; overflow: hidden;
    }}
    #reactor-canvas, #reactorCanvas {{
      position: absolute; inset: 0; width: 100%; height: 100%; display: block; pointer-events: none;
    }}
    .reactor-center-hud {{
      position: relative; z-index: 3; display: flex; flex-direction: column; align-items: center;
      justify-content: center; text-align: center; pointer-events: none;
      text-shadow: 0 2px 10px rgba(0,0,0,0.92);
    }}
    .reactor-center-hud strong {{
      font-size: 10.5px; letter-spacing: 1.4px; color: #FFF3D6; font-weight: 800;
    }}
    .reactor-center-hud span {{
      font-size: 10px; color: #FDE68A; margin-top: 2px; font-weight: 700;
    }}
    .reactor-regime-tag {{
      margin-top: 3px; padding: 2px 7px; border-radius: 999px; font-size: 9px; font-weight: 800;
      letter-spacing: 0.6px; background: rgba(13, 10, 9, 0.78);
      border: 1px solid rgba(255, 179, 71, 0.55); color: #FBBF24;
    }}
    .reactor-regime-tag.is-trend {{ border-color: rgba(34, 197, 94, 0.65); color: #86EFAC; }}
    .reactor-regime-tag.is-spike {{ border-color: rgba(239, 68, 68, 0.75); color: #FCA5A5; }}
    @keyframes corePulse {{ 0%,100% {{ transform: scale(1); }} 50% {{ transform: scale(1.045); }} }}

    .market-strip {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 6px; width: 100%; min-width: 0; overflow: hidden; }}
    .mkt-tile {{ background: rgba(13, 10, 9, 0.8); border: 1px solid var(--line-soft); border-radius: 7px; padding: 4px 7px; font-size: 10px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .mkt-tile strong {{ color: var(--amber); font-size: 10.5px; }}

    /* Right Column: Shadow Trading Engines Leaderboard Panel */
    .shadow-lb-card {{
      flex: 1;
      min-height: 0;
      display: flex;
      flex-direction: column;
      gap: 6px;
      padding: 10px 11px;
      border-color: rgba(255,107,26,0.45);
      background: linear-gradient(180deg, rgba(16,22,36,0.96), rgba(9,13,22,0.98));
      overflow: hidden;
    }}
    .shadow-lb-meta {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 10px;
      color: var(--muted);
      gap: 6px;
    }}
    .shadow-lb-wrap {{
      flex: 1;
      min-height: 0;
      overflow-y: auto;
      overflow-x: hidden;
      padding-right: 8px;
      border: 1px solid rgba(255,255,255,0.06);
      border-radius: 7px;
      background: rgba(6,10,18,0.65);
      scroll-snap-type: y proximity;
    }}
    .shadow-lb-tbl {{
      width: 100%;
      table-layout: fixed;
      border-collapse: collapse;
      font-size: 9.5px;
    }}
    .shadow-lb-tbl th {{
      position: sticky;
      top: 0;
      z-index: 2;
      background: rgba(15,21,34,0.98);
      color: var(--amber);
      font-size: 8.5px;
      text-transform: uppercase;
      letter-spacing: 0.3px;
      padding: 4px 3px;
      text-align: left;
      border-bottom: 1px solid rgba(255,107,26,0.28);
      overflow: hidden;
      text-overflow: ellipsis;
    }}
    .shadow-lb-tbl th:last-child,
    .shadow-lb-tbl td:last-child {{
      padding-right: 6px;
    }}
    .shadow-lb-tbl td {{
      height: 24px;
      line-height: 1.2;
      padding: 3px 3px;
      border-bottom: 1px solid rgba(255,255,255,0.045);
      color: var(--text);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
    .shadow-lb-tbl tr {{ cursor: pointer; scroll-snap-align: start; }}
    .shadow-lb-tbl tr:hover td {{
      background: rgba(255,107,26,0.10);
    }}
    .shadow-lb-name {{
      max-width: 100%;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      display: block;
      font-weight: 700;
      color: #F8FAFC;
    }}
    .shadow-tabs {{
      display: flex;
      gap: 4px;
      flex-wrap: nowrap;
    }}
    .shadow-tab {{
      flex: 1;
      background: rgba(255,255,255,0.04);
      border: 1px solid rgba(255,255,255,0.10);
      color: var(--muted);
      border-radius: 6px;
      padding: 3px 5px;
      font-size: 9.5px;
      font-weight: 700;
      cursor: pointer;
      text-align: center;
      white-space: nowrap;
    }}
    .shadow-tab.active {{
      background: rgba(255,107,26,0.18);
      border-color: rgba(255,107,26,0.55);
      color: #fff;
    }}
    .shadow-pane {{ display: none; flex: 1; min-height: 0; overflow-y: auto; }}
    .shadow-pane.active {{ display: flex; flex-direction: column; }}
    .badge-mtf-pass {{
      display: inline-block;
      padding: 1px 4px;
      border-radius: 999px;
      font-size: 8px;
      font-weight: 800;
      color: #38BDF8;
      background: rgba(56,189,248,0.16);
      border: 1px solid rgba(56,189,248,0.65);
    }}
    .badge-active-shadow {{
      display: inline-block;
      padding: 1px 4px;
      border-radius: 999px;
      font-size: 8px;
      font-weight: 800;
      color: #4ADE80;
      background: rgba(34,197,94,0.14);
      border: 1px solid rgba(34,197,94,0.45);
    }}
    .badge-quarantined {{
      display: inline-block;
      padding: 1px 4px;
      border-radius: 999px;
      font-size: 8px;
      font-weight: 800;
      color: #F87171;
      background: rgba(239,68,68,0.14);
      border: 1px solid rgba(239,68,68,0.45);
    }}
    /* Right Column: Compact Click-to-Expand Voice Briefing Card (legacy styles retained) */
    .voice-compact-card {{
      display: flex; flex-direction: column; justify-content: space-between; gap: 8px;
      flex: 1 1 0; min-height: 0; height: auto; padding: 10px 12px; cursor: pointer;
      background:
        radial-gradient(circle at 82% 18%, rgba(255, 107, 26, 0.20), transparent 52%),
        linear-gradient(155deg, rgba(30, 22, 18, 0.94), rgba(15, 11, 10, 0.97));
      border: 1px solid rgba(255, 140, 66, 0.32);
      transition: border-color .18s ease, box-shadow .18s ease, transform .16s ease;
    }}
    .voice-compact-card:hover {{
      border-color: var(--orange);
      box-shadow: 0 0 28px rgba(255, 107, 26, 0.30), inset 0 1px 0 rgba(255, 179, 122, 0.14);
      transform: translateY(-2px);
    }}
    .voice-orb-wrap {{
      display: flex; flex-direction: column; align-items: center; text-align: center;
      gap: 6px; padding: 4px 4px; min-height: 0;
    }}
    .voice-orb {{
      width: 54px; height: 54px; border-radius: 50%;
      background: radial-gradient(circle at 32% 28%, #FFD2A6, #FF6B1A 55%, #5A1E04 90%);
      box-shadow: 0 0 24px rgba(255, 107, 26, 0.45), inset 0 0 14px rgba(255, 255, 255, 0.28);
      display: flex; align-items: center; justify-content: center;
      font-size: 22px; color: #fff;
      animation: corePulse 3.6s ease-in-out infinite;
    }}
    .voice-compact-title {{ font-size: 14px; font-weight: 800; color: #fff; letter-spacing: 0.2px; }}
    .voice-compact-sub {{ font-size: 11px; color: var(--muted); line-height: 1.35; max-width: 300px; }}
    .voice-preview-chip {{
      width: 100%; background: rgba(13, 10, 9, 0.82); border: 1px solid var(--line-soft);
      border-left: 3px solid var(--orange); border-radius: 9px; padding: 7px 10px;
      font-size: 10.5px; color: #F5E9E2; line-height: 1.38; text-align: left;
    }}
    .voice-compact-actions {{ display: flex; gap: 6px; flex-wrap: wrap; justify-content: center; }}

    /* Compact Read-Only USTECm Shadow Backtest Corner Card */
    .ustec-shadow-card {{
      flex: 0 0 auto; padding: 9px 11px; display: flex; flex-direction: column; gap: 6px;
      background: linear-gradient(155deg, rgba(16, 13, 12, 0.96), rgba(10, 8, 7, 0.98));
      border: 1px solid rgba(255, 140, 66, 0.34);
    }}
    .ustec-head {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; }}
    .ustec-badge {{
      font-size: 9px; font-weight: 800; letter-spacing: 0.6px; padding: 2px 7px; border-radius: 999px;
      background: rgba(245, 158, 11, 0.16); border: 1px solid rgba(245, 158, 11, 0.55); color: #FDE68A;
      white-space: nowrap;
    }}
    .ustec-meta {{ font-size: 9.5px; color: var(--muted); display: flex; justify-content: space-between; gap: 6px; }}
    .ustec-tbl {{ width: 100%; border-collapse: collapse; font-size: 10.5px; }}
    .ustec-tbl th {{
      text-align: left; color: var(--muted); font-weight: 700; font-size: 9.5px;
      padding: 2px 3px 4px; border-bottom: 1px solid rgba(255, 140, 66, 0.22);
    }}
    .ustec-tbl td {{
      padding: 4px 3px; border-bottom: 1px solid rgba(255, 255, 255, 0.06);
      color: #F5F5F4; white-space: nowrap;
    }}
    .ustec-tbl tr:last-child td {{ border-bottom: none; }}
    .ustec-ny-strip {{
      font-size: 10px; color: #E7E5E4; background: rgba(255, 107, 26, 0.08);
      border: 1px solid rgba(255, 140, 66, 0.22); border-radius: 7px;
      padding: 5px 7px; line-height: 1.4;
    }}
    .ustec-v100-box {{
      margin-top: 5px; padding: 6px 8px; border-radius: 7px;
      background: rgba(34, 197, 94, 0.07); border: 1px solid rgba(34, 197, 94, 0.34);
      font-size: 10px; line-height: 1.42; color: #ECFDF5;
    }}
    .ustec-v100-head {{
      display: flex; justify-content: space-between; align-items: center; gap: 4px;
      font-weight: 800; color: #86EFAC; font-size: 9.5px; letter-spacing: 0.3px; margin-bottom: 3px;
    }}
    .ustec-v100-grid {{
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 2px 8px;
    }}

    /* Expanded Voice Briefing & AI Q&A Modal */
    .voice-modal-grid {{
      display: grid; grid-template-columns: minmax(0, 1.38fr) minmax(0, 1fr); gap: 14px;
      height: 100%; width: 100%; min-height: 0; min-width: 0; overflow: hidden;
    }}
    .voice-bar {{ display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }}
    .notes-list {{ flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 9px; padding-right: 4px; }}
    .note-card {{
      background: rgba(15, 11, 10, 0.90);
      border: 1px solid var(--line-soft);
      border-radius: 11px; padding: 11px 13px; cursor: pointer;
      transition: border-color .15s, box-shadow .15s, background .15s;
    }}
    .note-card:hover {{ border-color: var(--amber); }}
    .note-card.speaking {{
      border-color: var(--orange);
      background: rgba(255, 107, 26, 0.14);
      box-shadow: 0 0 20px rgba(255, 107, 26, 0.34);
    }}
    .note-top {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 4px; }}
    .note-kicker {{ font-size: 10px; letter-spacing: 0.9px; color: var(--amber); font-weight: 700; }}
    .note-title {{ font-size: 13px; font-weight: 700; color: #fff; }}
    .note-body {{ font-size: 12px; color: var(--muted); line-height: 1.45; margin-top: 3px; }}

    .qa-box {{ display: flex; flex-direction: column; gap: 10px; height: 100%; min-height: 0; }}
    .qa-chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .qa-chip {{
      background: rgba(255, 107, 26, 0.10); color: var(--amber-soft);
      border: 1px solid rgba(255, 140, 66, 0.28); border-radius: 999px;
      padding: 4px 10px; font-size: 11px; cursor: pointer; transition: all .15s;
    }}
    .qa-chip:hover {{ background: rgba(255, 107, 26, 0.24); color: #fff; border-color: var(--orange); }}
    .qa-row {{ display: flex; gap: 8px; }}
    .qa-input {{
      flex: 1; background: rgba(13, 10, 9, 0.92); color: var(--text);
      border: 1px solid var(--line); border-radius: 9px; padding: 9px 11px; font-size: 12px; outline: none;
    }}
    .qa-input:focus {{ border-color: var(--orange); }}
    .qa-answer {{
      flex: 1; min-height: 90px; font-size: 12px; line-height: 1.55; color: #FFF3EB;
      background: rgba(16, 12, 10, 0.90); border-left: 3px solid var(--orange);
      border-radius: 8px; padding: 11px 13px; overflow-y: auto;
      display: flex; flex-direction: column; gap: 8px;
    }}
    .qa-msg-user {{
      align-self: flex-end; max-width: 88%;
      background: rgba(255, 107, 26, 0.18); border: 1px solid rgba(255, 140, 66, 0.42);
      color: #fff; border-radius: 10px 10px 2px 10px; padding: 7px 10px; font-size: 11.5px;
    }}
    .qa-msg-ai {{
      align-self: flex-start; max-width: 94%;
      background: rgba(255, 255, 255, 0.04); border: 1px solid rgba(56, 189, 248, 0.28);
      color: #FFF3EB; border-radius: 10px 10px 10px 2px; padding: 8px 11px; font-size: 12px;
    }}
    .qa-msg-meta {{ font-size: 9.5px; color: var(--amber); margin-bottom: 3px; font-weight: 700; letter-spacing: 0.4px; }}
    .btn-mic-active {{
      background: rgba(239, 68, 68, 0.26) !important;
      border-color: #ef4444 !important;
      color: #fecaca !important;
      box-shadow: 0 0 14px rgba(239, 68, 68, 0.5);
    }}

    /* Balance & Equity Page Layout */
    .kpi-strip-5 {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; }}
    .hero-kpi {{ background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; }}
    .hero-kpi span {{ display: block; font-size: 10px; text-transform: uppercase; letter-spacing: 0.8px; color: var(--muted); }}
    .hero-kpi strong {{ display: block; font-size: 22px; margin-top: 4px; color: #fff; }}
    .bal-grid {{ display: grid; grid-template-columns: minmax(0, 1.08fr) minmax(0, 1fr); gap: 10px; flex: 1; min-height: 0; min-width: 0; overflow: hidden; }}
    .scroll-box {{ flex: 1; min-height: 0; min-width: 0; overflow: auto; }}

    /* 4-Box Engine Grid Page */
    .four-box-grid {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) minmax(0, 1fr); gap: 10px; flex: 1; min-height: 0; min-width: 0; overflow: hidden; }}
    .box-card {{ display: flex; flex-direction: column; min-height: 0; min-width: 0; overflow: hidden; }}

    /* Backtest & Self-Learner Page */
    .lab-grid {{ display: grid; grid-template-columns: minmax(0, 0.82fr) minmax(0, 1.18fr); gap: 10px; flex: 1; min-height: 0; min-width: 0; overflow: hidden; }}
    .mod-grid {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 8px; }}
    .mod-chip {{ background: rgba(13, 10, 9, 0.82); border: 1px solid var(--line-soft); border-radius: 9px; padding: 8px 10px; font-size: 11px; min-width: 0; }}

    /* Real-Time Live MT5 Chart & Optional Voice Tutor Page */
    .view-pane.chart-fullscreen {{
      position: fixed !important; inset: 0 !important; z-index: 9999 !important;
      width: 100vw !important; height: 100vh !important; max-width: 100vw !important; max-height: 100vh !important;
      padding: 6px !important; gap: 6px !important; background: #0D0A09 !important;
      display: flex !important; flex-direction: column !important;
    }}
    .view-pane.chart-fullscreen #tutorSidePanel {{
      display: none !important;
    }}
    .view-pane.chart-fullscreen .tutor-stage {{
      grid-template-columns: 1fr !important; flex: 1 1 auto !important; min-height: 0 !important; height: 100% !important;
    }}
    .view-pane.chart-fullscreen .tutor-canvas-wrap {{
      width: 100% !important; height: 100% !important; border-radius: 8px !important;
    }}
    .view-pane.chart-fullscreen #tutorTogglePanelBtn {{
      display: none !important;
    }}
    .tutor-bar {{
      display: flex; justify-content: space-between; align-items: center; gap: 6px; flex-wrap: nowrap;
      padding: 6px 10px; background: var(--panel); border: 1px solid var(--line); border-radius: 10px;
      min-width: 0; overflow: hidden; flex-shrink: 0;
    }}
    .tutor-controls {{ display: flex; align-items: center; gap: 5px; flex-wrap: nowrap; min-width: 0; overflow: hidden; }}
    .tutor-stage {{ display: grid; grid-template-columns: minmax(0, 2.5fr) minmax(0, 1fr); gap: 10px; flex: 1; min-height: 0; min-width: 0; overflow: hidden; }}
    .tutor-stage.full-chart {{ grid-template-columns: minmax(0, 1fr); }}
    .tutor-stage.full-chart #tutorSidePanel {{ display: none; }}
    .btn-toggle.active {{ border-color: var(--green); color: #DCFCE7; background: rgba(34, 197, 94, 0.14); }}
    .tutor-canvas-wrap {{
      position: relative; flex: 1; width: 100%; height: 100%; min-height: 0; min-width: 0; border-radius: 11px; overflow: hidden;
      background: radial-gradient(circle at 50% 45%, rgba(255, 107, 26, 0.08), transparent 62%), #0B0807;
      border: 1px solid var(--line);
    }}
    @media (max-width: 1380px) {{
      #topMetrics .pill:first-child {{ display: none; }}
      .top-actions a[href="/live-trade"] {{ display: none; }}
    }}
    @media (max-width: 1160px) {{
      #viewTitlePill {{ display: none; }}
      #liveStreamBadge {{ display: none; }}
    }}
    .mobile-redirect-bar {{
      display: none;
    }}
    @media (max-width: 768px) {{
      .mobile-redirect-bar {{
        display: flex; align-items: center; justify-content: space-between; gap: 10px;
        position: fixed; left: 10px; right: 10px; bottom: 12px; z-index: 9500;
        padding: 10px 14px; border-radius: 14px;
        background: linear-gradient(135deg, #FF6B1A, #FF8C42); color: #0D0A09;
        font-weight: 800; font-size: 13px; text-decoration: none;
        box-shadow: 0 12px 32px rgba(255, 107, 26, 0.55);
      }}
    }}
    #tutorCanvas {{ width: 100%; height: 100%; display: block; cursor: crosshair; }}
    .tutor-hud {{
      position: absolute; top: 10px; left: 12px; right: 12px; pointer-events: none;
      display: flex; justify-content: space-between; align-items: flex-start; gap: 8px;
    }}
    .tutor-step-card {{
      background: rgba(15, 11, 10, 0.90); border: 1px solid var(--line-soft);
      border-radius: 10px; padding: 9px 11px; cursor: pointer;
      transition: border-color .16s, box-shadow .16s, background .16s;
    }}
    .tutor-step-card:hover {{ border-color: var(--amber); }}
    .tutor-step-card.active {{
      border-color: var(--orange); background: rgba(255, 107, 26, 0.16);
      box-shadow: 0 0 20px rgba(255, 107, 26, 0.32);
    }}
    .tutor-caption {{
      background: rgba(13, 10, 9, 0.92); border-left: 3px solid var(--orange);
      border-radius: 8px; padding: 10px 12px; font-size: 12px; line-height: 1.5; color: #FFF3EB;
      max-height: 118px; overflow-y: auto;
    }}
    .tutor-progress-track {{
      width: 100%; height: 4px; border-radius: 999px; background: rgba(255, 140, 66, 0.18); overflow: hidden;
    }}
    .tutor-progress-fill {{
      height: 100%; width: 20%; background: linear-gradient(90deg, var(--orange), var(--green));
      transition: width .35s ease;
    }}

    /* Full-Screen Engine Modal */
    .fs-modal {{
      display: none; position: fixed; inset: 0; z-index: 9000;
      background: rgba(13, 10, 9, 0.96); backdrop-filter: blur(12px);
      padding: 18px; flex-direction: column; gap: 14px;
    }}
    .fs-modal.open {{ display: flex; }}
    .fs-head {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--line); padding-bottom: 10px; }}
    .fs-body {{ flex: 1; min-height: 0; overflow: auto; }}

    /* COMMAND DECK v4.0 // QUANTUM AI TERMINAL ADDITIONS */
    [data-skin="light"] {{
      --bg: #f3f6fb;
      --bg-elev: #ffffff;
      --panel: rgba(255, 255, 255, 0.94);
      --panel-strong: #ffffff;
      --line: rgba(15, 23, 42, 0.14);
      --line-soft: rgba(15, 23, 42, 0.08);
      --orange: #d97706;
      --amber: #b45309;
      --amber-soft: #92400e;
      --green: #059669;
      --red: #dc2626;
      --text: #0f172a;
      --muted: #475569;
    }}
    .q-ticker-strip {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
      padding: 5px 12px;
      margin: 0 10px 6px;
      border-radius: 9px;
      background: linear-gradient(90deg, rgba(16, 185, 129, 0.08), rgba(20, 16, 14, 0.92) 48%, rgba(255, 140, 66, 0.09));
      border: 1px solid var(--line);
      font-size: 11px;
    }}
    .q-ticker-seg {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .q-hero-kpi {{
      padding: 10px 13px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-shrink: 0;
    }}
    .q-hero-num {{
      font-size: 34px;
      font-weight: 900;
      line-height: 0.95;
      color: var(--green);
      letter-spacing: -1px;
      text-shadow: 0 0 18px rgba(16, 185, 129, 0.35);
    }}
    .q-hero-spark {{ width: 138px; height: 48px; display: block; }}
    .q-canvas-card {{
      padding: 8px 10px;
      display: flex;
      flex-direction: column;
      gap: 4px;
      min-height: 0;
    }}
    .q-viz-box {{
      position: relative;
      flex: 1 1 auto;
      min-height: 76px;
      width: 100%;
      border-radius: 7px;
      background: rgba(6, 10, 16, 0.85);
      border: 1px solid var(--line-soft);
      overflow: hidden;
    }}
    .q-viz-box canvas {{ width: 100%; height: 100%; display: block; }}
    .q-reactor-wrap {{
      position: relative;
      width: 100%;
      flex: 1 1 auto;
      min-height: 0;
      display: grid;
      grid-template-columns: auto minmax(0, 1fr) auto;
      align-items: stretch;
      gap: 6px;
    }}
    .q-reactor-canvas-frame {{
      position: relative;
      width: 100%;
      height: 100%;
      min-height: 0;
      min-width: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }}
    .q-reactor-side {{
      position: relative;
      display: flex;
      flex-direction: column;
      justify-content: space-around;
      padding: 12px 0;
      z-index: 4;
      pointer-events: auto;
      flex-shrink: 0;
    }}
    .q-reactor-side.left {{ align-items: flex-start; }}
    .q-reactor-side.right {{ align-items: flex-end; }}
    .q-flank-pill {{
      font-size: 9.5px;
      font-weight: 800;
      padding: 4px 8px;
      border-radius: 999px;
      background: rgba(10, 16, 28, 0.92);
      border: 1px solid rgba(56, 189, 248, 0.45);
      color: #7dd3fc;
      white-space: nowrap;
      box-shadow: 0 2px 10px rgba(0, 0, 0, 0.45);
    }}
    [data-theme="light"] .q-flank-pill {{
      background: rgba(241, 245, 249, 0.95);
      border-color: rgba(2, 132, 199, 0.45);
      color: #0369a1;
      box-shadow: 0 2px 8px rgba(15, 23, 42, 0.12);
    }}
    [data-theme="light"] .q-viz-box {{
      background: rgba(241, 245, 249, 0.9);
    }}
    .q-heatmap-grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 4px;
    }}
    .q-hm-tile {{
      border-radius: 6px;
      padding: 4px 5px;
      border: 1px solid var(--line-soft);
      font-size: 9px;
      display: flex;
      flex-direction: column;
      gap: 1px;
    }}
    .q-hm-tile.pos {{ background: rgba(16, 185, 129, 0.16); border-color: rgba(16, 185, 129, 0.42); }}
    .q-hm-tile.neg {{ background: rgba(239, 68, 68, 0.16); border-color: rgba(239, 68, 68, 0.42); }}
    .q-hm-tile.neu {{ background: rgba(255, 140, 66, 0.12); border-color: rgba(255, 140, 66, 0.35); }}
    .q-hm-tile strong {{ font-size: 10px; color: var(--text); }}
    .q-wave-canvas {{ width: 100%; height: 26px; display: block; border-radius: 5px; background: rgba(8, 12, 20, 0.65); }}
    .topbar {{ overflow: hidden; }}
    .top-actions {{ flex-wrap: nowrap; white-space: nowrap; overflow: hidden; gap: 5px; }}
    .top-actions .btn {{ padding: 4px 8px; font-size: 10px; flex-shrink: 0; white-space: nowrap; }}
    .top-actions .pill {{ padding: 3px 7px; font-size: 9.5px; flex-shrink: 0; white-space: nowrap; }}

    table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
    th, td {{ padding: 6px 8px; border-bottom: 1px solid rgba(255, 140, 66, 0.14); text-align: left; white-space: nowrap; }}
    th {{ color: var(--amber); font-weight: 600; font-size: 11px; }}
    ::-webkit-scrollbar {{ width: 6px; height: 6px; }}
    ::-webkit-scrollbar-thumb {{ background: rgba(34, 211, 238, 0.35); border-radius: 6px; }}
  </style>
  <!-- === NOUFAL_UI_LOCK_V4_FINAL_START === -->
  <style id="noufal-ui-lock-v4-final">
    /* 1. Global anti-clipping inside 100dvh Command Deck */
    .cd4-grid, .cd4-col, .cd4-card, .r-reactor-box, .r-rail, .r-node, .eng-card {{
      min-width: 0 !important;
      box-sizing: border-box !important;
    }}

    /* 2. Left 4 Engine Cards: prevent DEMO_AUTO & WR% clipping */
    .cd4-col-left .eng-card {{
      padding: 5px 7px !important;
    }}
    .eng-card-hdr, .cd4-col-left .eng-top {{
      display: grid !important;
      grid-template-columns: minmax(0, 1fr) max-content !important;
      align-items: center !important;
      gap: 4px !important;
      width: 100% !important;
      min-width: 0 !important;
    }}
    .eng-badge, .demo-auto-pill, .cd4-col-left .eng-card .eng-top .pill {{
      flex-shrink: 0 !important;
      min-width: 52px !important;
      width: auto !important;
      max-width: none !important;
      white-space: nowrap !important;
      text-align: center !important;
      justify-self: end !important;
      font-size: 8px !important;
      padding: 1px 4px !important;
      overflow: visible !important;
    }}
    .eng-stat-row {{
      display: flex !important;
      justify-content: space-between !important;
      align-items: center !important;
      gap: 4px !important;
      font-size: 9.2px !important;
      white-space: nowrap !important;
      overflow: hidden !important;
    }}
    .eng-stat-row > span:first-child {{
      min-width: 0 !important;
      overflow: hidden !important;
      text-overflow: ellipsis !important;
    }}
    .eng-stat-row > span:last-child,
    .eng-stat-row > strong:last-child {{
      flex-shrink: 0 !important;
      overflow: visible !important;
      white-space: nowrap !important;
    }}

    /* 3. Quantum Reactor rails & full engine names */
    .r-reactor-box {{
      display: grid !important;
      grid-template-columns: minmax(146px, 168px) minmax(0, 1fr) minmax(146px, 168px) !important;
      gap: 8px !important;
      align-items: center !important;
    }}
    .r-globe-cell {{
      position: relative !important;
      min-width: 0 !important;
      overflow: hidden !important;
    }}
    .r-node {{
      width: 100% !important;
      padding: 5px 7px !important;
      overflow: hidden !important;
    }}
    .r-node-title, .r-node .top {{
      font-size: 9.2px !important;
      letter-spacing: 0.02em !important;
      white-space: nowrap !important;
      text-overflow: clip !important;
      overflow: hidden !important;
    }}
    .r-node-sub, .r-node .sub {{
      font-size: 8.5px !important;
      white-space: nowrap !important;
      overflow: hidden !important;
      text-overflow: ellipsis !important;
    }}

    /* 4. Center Quantum Core legibility over filaments */
    .r-core-badge {{
      background: rgba(6, 9, 17, 0.74) !important;
      border: 1px solid rgba(34, 211, 238, 0.35) !important;
      border-radius: 999px !important;
      padding: 5px 12px !important;
      backdrop-filter: blur(4px) !important;
      z-index: 3 !important;
    }}

    /* 5. Trajectory Mesh banner & Account A/B bar spacing */
    .traj-empty-banner, .no-telemetry-badge {{
      position: relative !important;
      z-index: 2 !important;
      display: inline-flex !important;
      padding: 2px 8px !important;
      font-size: 9.5px !important;
      background: rgba(6, 9, 17, 0.78) !important;
      border-radius: 4px !important;
    }}
    .acct-bar {{
      display: grid !important;
      grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr) auto !important;
      align-items: center !important;
      gap: 8px !important;
    }}
    .acct-bar .pill, .acct-bar .badge {{
      flex-shrink: 0 !important;
      white-space: nowrap !important;
    }}

    /* 6. 7x3 Heatmap & Shadow Table right-edge breathing room */
    .hm-tile, .cd4-heatmap-grid .q-hm-tile {{
      min-width: 0 !important;
      overflow: hidden !important;
      text-overflow: ellipsis !important;
      white-space: nowrap !important;
      padding: 3px 4px !important;
    }}
    .shadow-table-wrap, .shadow-lb-wrap {{
      padding-right: 10px !important;
      overflow-x: hidden !important;
      overflow-y: auto !important;
    }}
  </style>
  <script id="noufal-ui-lock-v4-js">
  (() => {{
    const fixText = () => {{
      document.querySelectorAll(".eng-badge, .demo-auto-pill, .eng-top .pill").forEach((el) => {{
        if (el.textContent && el.textContent.trim() === "DEMO_AL") {{
          el.textContent = "DEMO_AUTO";
        }}
      }});
    }};
    if (document.readyState === "loading") {{
      document.addEventListener("DOMContentLoaded", fixText, {{ once: true }});
    }} else {{
      fixText();
    }}
  }})();
  </script>
  <!-- === NOUFAL_UI_LOCK_V4_FINAL_END === -->
</head>
<body>
  <div class="app-frame">
    <!-- SLEEK LEFT VERTICAL ICON NAVIGATION RAIL -->
    <aside class="nav-rail" aria-label="Command Deck Navigation">
      <div class="rail-brand" title="NOUFAL Trading System">N</div>

      <nav class="rail-icons">
        <button type="button" class="rail-btn active" data-view="deck" title="Command Deck (Main 4-Engine + 3D Core + Voice)">
          <svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
          <span>DECK</span>
        </button>

        <button type="button" class="rail-btn" data-view="balance" title="Balance & Equity (MT5 Demo Curve, Margin, Transactions)">
          <svg viewBox="0 0 24 24"><path d="M3 17l6-6 4 4 8-8"/><path d="M17 7h4v4"/></svg>
          <span>EQUITY</span>
        </button>

        <button type="button" class="rail-btn" data-view="fourbox" title="Live Trade & 4-Box Engine View">
          <svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h16"/><circle cx="8" cy="6" r="1.5"/><circle cx="16" cy="12" r="1.5"/><circle cx="11" cy="18" r="1.5"/></svg>
          <span>4-BOX</span>
        </button>

        <button type="button" class="rail-btn" data-view="lab" title="Backtest & 7 Self-Learner Diagnostics">
          <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M12 2v4M12 18v4M4.9 4.9l2.8 2.8M16.3 16.3l2.8 2.8M2 12h4M18 12h4M4.9 19.1l2.8-2.8M16.3 7.7l2.8-2.8"/></svg>
          <span>LAB</span>
        </button>

        <button type="button" class="rail-btn" data-view="tutor" title="Real-Time Live MT5 Chart (1M/5M/15M/1H) + Optional Voice Tutor">
          <svg viewBox="0 0 24 24"><path d="M3 17l5-5 4 4 9-9"/><path d="M16 7h5v5"/><rect x="2" y="3" width="20" height="18" rx="2" stroke-opacity="0.45"/></svg>
          <span>CHART</span>
        </button>

        <a class="rail-btn" href="/" title="Open Classic Dashboard (/)">
          <svg viewBox="0 0 24 24"><path d="M3 10.5L12 3l9 7.5"/><path d="M5 10v10h14V10"/></svg>
          <span>CLASSIC</span>
        </a>

        <a class="rail-btn" href="/research-lab-hq" title="Open Research Lab HQ — Interactive Office Floor &amp; Mecha Command">
          <svg viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="11" rx="3"/><circle cx="9" cy="10.5" r="1.4"/><circle cx="15" cy="10.5" r="1.4"/><path d="M12 2v3M8 20h8M12 16v4"/></svg>
          <span>LAB HQ</span>
        </a>
      </nav>

      <div class="rail-foot">
        <a class="rail-btn" href="/mobile" title="Open Streamlined Mobile App View (/mobile)">
          <svg viewBox="0 0 24 24"><rect x="6" y="2" width="12" height="20" rx="2.5"/><line x1="10" y1="18" x2="14" y2="18"/></svg>
          <span>MOBILE</span>
        </a>
        <a class="rail-btn" href="/engine-popup" target="_blank" rel="noopener" title="Open External 4-Box Pop-Up (/engine-popup)">
          <svg viewBox="0 0 24 24"><path d="M14 3h7v7"/><path d="M10 14L21 3"/><path d="M21 14v7H3V3h7"/></svg>
          <span>POPUP</span>
        </a>
      </div>
    </aside>

    <!-- MAIN SHELL -->
    <div class="deck-shell">
      <header class="topbar">
        <div class="brand">
          <span class="brand-dot"></span>
          <span>NOUFAL · COMMAND DECK v4.0 <span style="color:var(--amber);font-weight:700;">// QUANTUM AI TERMINAL</span></span>
          <span id="viewTitlePill" class="pill pill-orange">VERIFIED DEMO · Exness-MT5Trial16</span>
        </div>
        <div class="top-metrics" id="topMetrics"></div>
        <div class="top-actions">
          <div class="skin-dots" role="group" aria-label="Theme Switcher" title="Switch Theme (Obsidian / Cyber Cyan / Emerald / Light)">
            <button type="button" class="skin-dot active" data-skin="obsidian" style="background:#FF6B1A;" title="Obsidian Dark"></button>
            <button type="button" class="skin-dot" data-skin="cyan" style="background:#00E5FF;" title="Cyber Cyan"></button>
            <button type="button" class="skin-dot" data-skin="emerald" style="background:#10B981;" title="Emerald Quant"></button>
            <button type="button" class="skin-dot" data-skin="light" style="background:#f8fafc;border:1px solid #94a3b8;" title="Light Theme"></button>
          </div>
          <span id="thermalPill" class="pill pill-green" title="Laptop Thermal &amp; Power Monitor">🌡 NORMAL</span>
          <span id="watchdogPill" class="pill pill-green" title="Auto-Start &amp; Network-Recovery Watchdog">● WATCHDOG: ARMED</span>
          <span id="clockUtc" class="pill" style="font-size:10px;">UTC / GST</span>
          <a class="btn" href="/rooftop">Rooftop v2.0</a>
          <a class="btn btn-orange" href="/engine-popup" target="_blank" rel="noopener">4-Box ↗</a>
        </div>
      </header>

      <!-- SECOND SLIM QUANTUM TICKER STRIP (270005 DRY_RUN + ACCOUNT B) -->
      <div class="q-ticker-strip" id="quantumTickerStrip">
        <div class="q-ticker-seg" id="qTickerLeft">
          <span style="color:var(--amber);font-weight:800;">270005 · XAUUSDm [H1] (DRY_RUN)</span>
          <span>Daily Profit: <strong>$0.00</strong></span>
          <span>Daily SL: <strong>0</strong></span>
          <span>Weekly P&amp;L: <strong>$0.00</strong></span>
        </div>
        <div class="q-ticker-seg" id="qTickerRight">
          <span style="color:var(--green);font-weight:800;">ACCOUNT B (473214462)</span>
          <span>Loading live telemetry…</span>
        </div>
      </div>

      <!-- VIEW 1: MAIN COMMAND DECK -->
      <section class="view-pane active" id="view-deck">
        <div class="deck-grid cd4-grid">
          <div class="col cd4-col-left">
            <div class="holo-panel q-hero-kpi" id="heroKpiCard" title="Live Account B &amp; Shadow Telemetry Pulse">
              <div style="min-width:0;overflow:hidden;">
                <div style="font-size:9px;font-weight:800;letter-spacing:0.6px;color:var(--muted);text-transform:uppercase;white-space:nowrap;">QUANTUM AI SIGNAL PULSE</div>
                <div class="q-hero-num" id="heroKpiValue">--</div>
                <div style="font-size:9.5px;color:var(--muted);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" id="heroKpiSub">4 Live · DEMO_AUTO · 270005 DRY_RUN</div>
              </div>
              <canvas class="q-hero-spark" id="heroSparkCanvas"></canvas>
            </div>
            <div class="engine-stack" id="engineStack"></div>
          </div>

          <div class="col col-center cd4-col-center">
            <div class="holo-panel core-card" id="neuralCoreBtn" title="Click to open Self-Learner & Research Lab Diagnostics">
              <div class="sec-head" style="width:100%;margin-bottom:4px;flex-shrink:0;">
                <span>Holographic Quantum Liquidity Reactor</span>
                <span class="pill pill-green" id="reactorLivePill">4/4 LIVE</span>
              </div>
              <div class="core-stage cd4-reactor-shell r-reactor-box">
                <div class="r-rail left">
                  <div class="r-node r-n-tl" id="rNodeAmd" data-magic="270001" title="AMD_SMC (270001)">
                    <div class="top"><span>AMD_SMC</span></div>
                    <div class="sub" id="rNodeAmdSub"><span class="r-ok">270001 · LIVE</span></div>
                  </div>
                  <div class="r-node r-n-bl" id="rNodeSr" data-magic="270002" title="SR_SHIFT (270002)">
                    <div class="top"><span>SR_SHIFT</span></div>
                    <div class="sub" id="rNodeSrSub"><span class="r-ok">270002 · LIVE</span></div>
                  </div>
                </div>
                <div class="r-globe-cell">
                  <canvas id="reactor-canvas"></canvas>
                  <div class="r-core-badge">
                    <div class="t">QUANTUM CORE · <span id="coreSub">4/4 LIVE</span></div>
                    <div class="s" id="reactorRegimeTag">XAU CHOP · BTC CHOP</div>
                  </div>
                </div>
                <div class="r-rail right">
                  <div class="r-node r-n-tr" id="rNodeEma" data-magic="270003" title="EMA_PULL12 (270003)">
                    <div class="top"><span>EMA_PULL12</span></div>
                    <div class="sub" id="rNodeEmaSub"><span class="r-ok">270003 · LIVE</span></div>
                  </div>
                  <div class="r-node r-n-br" id="rNodeTg" data-magic="270004" title="TG_SIGNAL (270004)">
                    <div class="top"><span>TG_SIGNAL</span></div>
                    <div class="sub" id="rNodeTgSub"><span class="r-ok">270004 · LIVE</span></div>
                  </div>
                </div>
              </div>
              <div id="coreDiagLine" style="font-size:10px;color:var(--muted);text-align:center;line-height:1.25;margin-top:3px;flex-shrink:0;"></div>
            </div>

            <div class="holo-panel q-canvas-card">
              <div class="sec-head" style="margin-bottom:2px;flex-shrink:0;">
                <span>Multi-Frequency Liquidity Flow &amp; Depth</span>
                <span style="font-size:9.5px;color:var(--green);">BSL / SSL SPECTROGRAM</span>
              </div>
              <div class="q-viz-box"><canvas id="liqDepthCanvas"></canvas></div>
            </div>

            <div class="holo-panel q-canvas-card">
              <div class="sec-head" style="margin-bottom:2px;flex-shrink:0;">
                <span>Predictive Liquidity Trajectory &amp; Order Flow Mesh</span>
                <span style="font-size:9.5px;color:var(--amber);">READ-ONLY TELEMETRY</span>
              </div>
              <div class="q-viz-box"><canvas id="trajMeshCanvas"></canvas></div>
              <div class="market-strip" id="dualAccountsMini" style="margin-top:auto;padding-top:4px;flex-shrink:0;"></div>
              <div id="marketStrip" style="display:none;"></div>
            </div>
          </div>

          <div class="col cd4-col-right">
            <div class="holo-panel" style="padding:7px 9px;display:flex;flex-direction:column;min-height:0;">
              <div class="sec-head" style="margin-bottom:4px;flex-shrink:0;">
                <span>Quantitative Heatmap Matrix</span>
                <span style="font-size:9.5px;color:var(--muted);">7×3 MATRIX</span>
              </div>
              <div class="cd4-heatmap-grid" id="quantHeatmapGrid"></div>
            </div>

            <article class="holo-panel shadow-lb-card" id="shadowEnginesCard" aria-label="Shadow Trading Engines Leaderboard">
              <div class="sec-head" style="margin-bottom:0;display:flex;justify-content:space-between;align-items:center;gap:6px;">
                <span style="color:#fff;cursor:pointer;" onclick="openShadowModal()" title="Open Shadow Trading Engines $100/$200 D/W/M Modal">SHADOW TRADING ENGINES (ACTIVE) <span style="color:var(--amber);font-size:10px;">📊</span></span>
                <div style="display:flex;gap:5px;align-items:center;">
                  <button type="button" class="btn" id="btnOpenShadowModal" onclick="openShadowModal()" style="padding:2px 7px;font-size:9.5px;">$100/$200 Modal</button>
                  <span id="shadowLbCountPill" class="pill pill-orange" style="cursor:pointer;" onclick="window.location.href='/shadow-engines'" title="Open Full Page">LOADING…</span>
                </div>
              </div>
              <div class="shadow-tabs" role="tablist">
                <button type="button" class="shadow-tab active" data-stab="lb">Leaderboard</button>
                <button type="button" class="shadow-tab" data-stab="ustec">USTECm Shadow</button>
                <button type="button" class="shadow-tab" data-stab="v100">Virtual $100</button>
              </div>
              <div class="shadow-lb-meta">
                <span id="shadowLbMetaLeft">Click header or row for full details</span>
                <span id="shadowLbMetaRight">0 MTF · 0 Act · 0 Quar</span>
              </div>
              <div class="shadow-pane active" id="shadowPaneLb">
                <div class="shadow-lb-wrap" id="shadowLbBody">
                  <div style="padding:10px;font-size:10.5px;color:var(--muted);">Discovering backtest &amp; shadow engines…</div>
                </div>
              </div>
              <div class="shadow-pane" id="shadowPaneUstec">
                <div class="ustec-meta" style="margin-bottom:4px;">
                  <span id="ustecShadowWindow">Daily Read-Only Shadow Log</span>
                  <span id="ustecShadowUpdated">Updated: --</span>
                </div>
                <div id="ustecShadowBody" style="font-size:10.5px;color:var(--muted);">Loading USTECm shadow report…</div>
              </div>
              <div class="shadow-pane" id="shadowPaneV100">
                <div id="virtual100TabBody" style="font-size:10.5px;color:var(--muted);">Loading Virtual $100 tracker…</div>
              </div>
            </article>

            <article class="holo-panel voice-compact-card" id="voiceBriefingCompactCard" role="button" tabindex="0" title="Click to open full Voice Briefing, Report Notes & AI Q&A" style="flex:0.62;padding:8px 10px;gap:4px;">
              <div class="sec-head" style="margin-bottom:0;">
                <span>Voice Briefing &amp; AI Notes</span>
                <span id="ttsState" class="pill pill-orange">READY</span>
              </div>
              <canvas class="q-wave-canvas" id="voiceWaveCanvas"></canvas>
              <div class="voice-compact-sub" id="compactNoteCount" style="max-width:none;font-size:10px;">Real-data briefing notes &amp; spoken TTS readout ready.</div>
              <div class="voice-preview-chip" id="compactBriefPreview" style="display:none;"></div>
              <div class="voice-compact-actions" style="justify-content:flex-start;">
                <button type="button" class="btn btn-orange" id="btnOpenVoiceModal" style="padding:3px 8px;font-size:10px;">Open Briefing ↗</button>
                <button type="button" class="btn" id="btnQuickReadAll" style="padding:3px 8px;font-size:10px;">▶ Read All</button>
                <button type="button" class="btn" id="btnLaunchTutorFromCard" style="padding:3px 8px;font-size:10px;">🎬 Tutor</button>
              </div>
            </article>
          </div>
        </div>
      </section>

      <!-- VIEW 2: BALANCE & EQUITY PAGE -->
      <section class="view-pane" id="view-balance">
        <div class="kpi-strip-5" id="balanceKpis"></div>
        <div id="dualAccountsFull" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:10px;"></div>
        <div class="bal-grid">
          <div class="holo-panel" style="display:flex;flex-direction:column;min-height:0;">
            <div class="sec-head">
              <span>MT5 Demo Equity Curve (7-Day Real Fills)</span>
              <span class="pill pill-green">LIVE TELEMETRY</span>
            </div>
            <div id="equityChartWrap" style="flex:1;min-height:0;display:flex;align-items:center;justify-content:center;"></div>
          </div>
          <div class="col">
            <div class="holo-panel" style="flex:1;display:flex;flex-direction:column;min-height:0;">
              <div class="sec-head"><span>Open Demo Positions</span><span id="openPosCount" class="pill">0</span></div>
              <div class="scroll-box" id="balOpenPositions"></div>
            </div>
            <div class="holo-panel" style="flex:1;display:flex;flex-direction:column;min-height:0;">
              <div class="sec-head"><span>Recent Trade Transactions (7 Days)</span><span class="pill pill-orange">MT5 DEMO</span></div>
              <div class="scroll-box" id="balTransactions"></div>
            </div>
          </div>
        </div>
      </section>

      <!-- VIEW 3: LIVE TRADE & 4-BOX ENGINE VIEW -->
      <section class="view-pane" id="view-fourbox">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;">
          <div class="sec-head" style="margin:0;">4-Engine Trade &amp; Performance Boxes (Separated by Magic Number)</div>
          <div style="display:flex;gap:8px;">
            <a class="btn" href="/live-trade" target="_blank" rel="noopener">Open Full /live-trade ↗</a>
            <a class="btn btn-orange" href="/engine-popup" target="_blank" rel="noopener">Open External /engine-popup ↗</a>
          </div>
        </div>
        <div class="four-box-grid" id="fourBoxGrid"></div>
      </section>

      <!-- VIEW 4: BACKTEST & SELF-LEARNER LAB -->
      <section class="view-pane" id="view-lab">
        <div class="lab-grid">
          <div class="col">
            <div class="holo-panel" style="flex:1;display:flex;flex-direction:column;min-height:0;">
              <div class="sec-head"><span>7 Self-Learner Diagnostic Modules</span><span id="labStatusPill" class="pill pill-orange">READY</span></div>
              <div class="scroll-box" id="selfLearnerGrid"></div>
            </div>
            <div class="holo-panel" style="flex:0.85;display:flex;flex-direction:column;min-height:0;">
              <div class="sec-head"><span>Saved Backtest Metrics</span><span>manager/backtest_trades.csv</span></div>
              <div class="scroll-box" id="backtestTableWrap"></div>
            </div>
          </div>
          <div class="col">
            <div class="holo-panel" style="flex:1;display:flex;flex-direction:column;min-height:0;">
              <div class="sec-head">
                <span>Key Levels, H4/H1 S/R Fields &amp; Liquidity Heatmap</span>
                <div style="display:flex;gap:6px;align-items:center;">
                  <span id="briefFeedPill" class="pill pill-green">AUTO-FEED ARMED</span>
                  <button type="button" class="btn btn-orange" id="btnLaunchTutorFromLab" style="padding:3px 9px;font-size:10px;">🎬 Launch Chart Tutor</button>
                </div>
              </div>
              <div class="scroll-box" id="labLevelsHeatmapWrap"></div>
            </div>
            <div class="holo-panel" style="flex:0.85;display:flex;flex-direction:column;min-height:0;">
              <div class="sec-head"><span>Live Manager &amp; CEO Decision Stream</span><span>decision_history.jsonl</span></div>
              <div class="scroll-box" id="labDecisionsWrap"></div>
            </div>
          </div>
        </div>
      </section>

      <!-- VIEW 5: REAL-TIME LIVE MT5 CHART + OPTIONAL VOICE TUTOR -->
      <section class="view-pane" id="view-tutor">
        <div class="tutor-bar">
          <div class="tutor-controls">
            <span id="liveStreamBadge" class="pill pill-green">● LIVE MT5</span>
            <button type="button" class="btn btn-orange" id="tutorSymXau">XAUUSDm</button>
            <button type="button" class="btn" id="tutorSymBtc">BTCUSDm</button>
            <span style="width:1px;height:20px;background:var(--line);margin:0 2px;"></span>
            <button type="button" class="btn tf-btn" data-tf="M1">1M</button>
            <button type="button" class="btn tf-btn btn-orange" data-tf="M5">5M</button>
            <button type="button" class="btn tf-btn" data-tf="M15">15M</button>
            <button type="button" class="btn tf-btn" data-tf="H1">1H</button>
            <span style="width:1px;height:20px;background:var(--line);margin:0 2px;"></span>
            <button type="button" class="btn btn-toggle active" id="ovLevels" title="Toggle Today High/Low &amp; PDH/PDL">Levels</button>
            <button type="button" class="btn btn-toggle active" id="ovSR" title="Toggle Major H4/H1 Support &amp; Resistance">S/R</button>
            <button type="button" class="btn btn-toggle" id="ovLiq" title="Toggle Liquidity Heatmap Clusters">Liquidity</button>
            <button type="button" class="btn btn-toggle active" id="ovTrades" title="Toggle Engine Entry / SL / TP Lines">Trades</button>
          </div>
          <div class="tutor-controls">
            <span id="liveBidAskPill" class="pill">Bid — / Ask —</span>
            <button type="button" class="btn" id="tutorTogglePanelBtn" title="Toggle Collapsible Voice Tutor Panel">🎓 Voice Tutor</button>
            <button type="button" class="btn btn-orange" id="tutorFullscreenBtn" title="Expand Live Chart to Full Screen (Esc to exit)">⛶ Full Screen</button>
          </div>
        </div>

        <div class="tutor-stage full-chart" id="tutorStage">
          <div class="tutor-canvas-wrap">
            <canvas id="tutorCanvas"></canvas>
            <div class="tutor-hud">
              <div id="tutorHudLeft" class="pill pill-green">● LIVE MT5 · XAUUSDm · M5</div>
              <div id="tutorHudRight" class="pill">Scroll to zoom · Hover for live OHLC crosshair</div>
            </div>
          </div>

          <div class="holo-panel" id="tutorSidePanel" style="display:flex;flex-direction:column;gap:8px;min-height:0;">
            <div class="sec-head" style="margin-bottom:0;">
              <span>Voice Tutor Overlay (Live Chart Never Pauses)</span>
              <span id="tutorStepPill" class="pill pill-orange">READY</span>
            </div>
            <div class="tutor-controls">
              <button type="button" class="btn btn-orange" id="tutorPlayBtn">▶ Play Lesson</button>
              <button type="button" class="btn" id="tutorPauseBtn">⏯ Pause</button>
              <button type="button" class="btn" id="tutorPrevBtn">◀</button>
              <button type="button" class="btn" id="tutorNextBtn">▶</button>
              <button type="button" class="btn" id="tutorReplayBtn">↺</button>
              <button type="button" class="btn" id="tutorStopBtn">⏹</button>
              <button type="button" class="btn" id="tutorSaveBtn" title="Save snapshot to Research Lab">💾</button>
            </div>
            <div class="tutor-progress-track"><div class="tutor-progress-fill" id="tutorProgressFill"></div></div>
            <div class="scroll-box" id="tutorStepsList" style="display:flex;flex-direction:column;gap:7px;padding-right:3px;"></div>
            <div class="tutor-caption" id="tutorCaption">Live candles keep streaming while Voice Tutor narrates and draws pointers on demand.</div>
          </div>
        </div>
      </section>
    </div>
  </div>

  <!-- Dedicated Full-Screen Modal for Clicking Any of the 4 Engines -->
  <div class="fs-modal" id="fsModal" role="dialog" aria-modal="true">
    <div class="fs-head">
      <div>
        <div id="fsKicker" style="font-size:11px;letter-spacing:1px;color:var(--amber);font-weight:700;"></div>
        <h2 id="fsTitle" style="margin:4px 0 0;font-size:20px;color:#fff;"></h2>
      </div>
      <div style="display:flex;gap:8px;align-items:center;">
        <button type="button" class="btn btn-orange" id="fsSpeakBtn">🔊 Speak Engine Briefing</button>
        <button type="button" class="btn" id="fsCloseBtn">← Back to Command Deck (ESC)</button>
      </div>
    </div>
    <div class="fs-body" id="fsBody"></div>
  </div>

  <!-- Shadow Trading Engines Popup Modal ($100/$200 · Daily / Weekly / Monthly) -->
  <div class="fs-modal" id="shadowEnginesModal" role="dialog" aria-modal="true" style="z-index:9150;">
    <div class="fs-head">
      <div>
        <div style="font-size:11px;letter-spacing:1px;color:var(--amber);font-weight:700;">SHADOW TRADING ENGINES · ISOLATED VIRTUAL CAPITAL (NO LIVE EXEC)</div>
        <h2 style="margin:4px 0 0;font-size:20px;color:#fff;">Promoted Top 4 Shadow Engines — Daily / Weekly / Monthly Breakdown</h2>
      </div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        <button type="button" class="btn btn-orange sh-cap-btn active" data-cap="100">$100 Virtual</button>
        <button type="button" class="btn sh-cap-btn" data-cap="200">$200 Virtual</button>
        <a href="/shadow-engines" class="btn" style="text-decoration:none;">Full 81-Engine Page ↗</a>
        <button type="button" class="btn" id="shadowModalCloseBtn" onclick="closeShadowModal()">← Back to Command Deck (ESC)</button>
      </div>
    </div>
    <div class="fs-body" style="overflow:auto;display:flex;flex-direction:column;gap:14px;">
      <div id="shadowModalCards" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;"></div>
      <div class="holo-panel" style="padding:12px;">
        <div class="sec-head"><span>Per-Engine Virtual Capital, Trades (D/W/M), TP/SL &amp; P&amp;L Table</span><span id="shadowModalMeta" class="pill pill-green">SHADOW ONLY</span></div>
        <div id="shadowModalTableWrap" style="overflow-x:auto;"></div>
      </div>
    </div>
  </div>

  <!-- Expanded Voice Briefing, AI Report Notes & Q&A Modal -->
  <div class="fs-modal" id="voiceModal" role="dialog" aria-modal="true" style="z-index:9100;">
    <div class="fs-head">
      <div>
        <div style="font-size:11px;letter-spacing:1px;color:var(--amber);font-weight:700;">SPOKEN AI BRIEFING · REAL LIVE DATA</div>
        <h2 style="margin:4px 0 0;font-size:20px;color:#fff;">Voice Briefing, AI Report Notes &amp; Q&amp;A</h2>
      </div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        <span id="ttsStateModal" class="pill pill-orange">READY</span>
        <div class="voice-bar">
          <button type="button" class="btn btn-orange" id="btnReadAll">▶ Read All</button>
          <button type="button" class="btn" id="btnPlayPause">⏯ Play / Pause</button>
          <button type="button" class="btn" id="btnReplay">↺ Replay</button>
          <button type="button" class="btn" id="btnStop">⏹ Stop</button>
        </div>
        <button type="button" class="btn" id="voiceCloseBtn">← Back to Command Deck (ESC)</button>
      </div>
    </div>
    <div class="fs-body">
      <div class="voice-modal-grid">
        <div class="holo-panel" style="display:flex;flex-direction:column;min-height:0;">
          <div class="sec-head"><span>Clickable Report Note Cards (Click Any Card to Speak)</span><span class="pill">TTS ENABLED</span></div>
          <div class="notes-list" id="notesList"></div>
        </div>
        <div class="holo-panel" style="display:flex;flex-direction:column;min-height:0;">
          <div class="sec-head">
            <span>Live Conversational AI Assistant</span>
            <div style="display:flex;gap:5px;align-items:center;">
              <select id="qaVoiceSelect" style="background:#14100d;color:#fde68a;border:1px solid rgba(255,107,26,0.45);border-radius:6px;padding:2px 6px;font-size:10px;" title="Select language &amp; Neural TTS voice">
                <option value="auto|">Auto (EN / മലയാളം Neural)</option>
                <option value="ml|ml-IN-MidhunNeural">മലയാളം · MidhunNeural</option>
                <option value="ml|ml-IN-SobhanaNeural">മലയാളം · SobhanaNeural</option>
                <option value="en|en-US-AndrewMultilingualNeural">English · AndrewNeural</option>
                <option value="en|en-US-AvaMultilingualNeural">English · AvaNeural</option>
              </select>
              <span id="qaModeBadge" class="pill pill-green">NEURAL LIVE</span>
            </div>
          </div>
          <div class="qa-box">
            <div class="qa-chips">
              <button type="button" class="qa-chip" data-q="How is Account B doing today and what positions are open?">Account B &amp; Today</button>
              <button type="button" class="qa-chip" data-q="Which shadow engines passed the 5-year MTF walk-forward test?">MTF_PASS Winners</button>
              <button type="button" class="qa-chip" data-q="What is the current market regime on Gold and Bitcoin?">XAU &amp; BTC Regime</button>
              <button type="button" class="qa-chip" data-q="Compare SR_SHIFT, AMD_SMC, and EMA_PULL12 performance.">Live Engines</button>
              <button type="button" class="qa-chip" data-q="Any Telegram Gold Master signals or blocks?">TG Signals</button>
              <button type="button" class="qa-chip" data-q="ഇന്നത്തെ ട്രേഡിംഗ് സ്റ്റാറ്റസും ഷാഡോ ലീഡർബോർഡും എങ്ങനെയുണ്ട്?">മലയാളം സ്റ്റാറ്റസ്</button>
            </div>
            <form class="qa-row" id="qaForm" style="flex-wrap:wrap;">
              <button type="button" class="btn" id="btnQaMic" title="Speak question (Malayalam or English)">🎤 Mic</button>
              <input id="qaInput" class="qa-input" type="text" placeholder="Talk or type naturally (English, മലയാളം, or Manglish)..." autocomplete="off">
              <button type="submit" class="btn btn-orange" id="btnQaAsk">Ask &amp; Speak</button>
              <button type="button" class="btn" id="btnQaRelisten" title="Re-listen to latest AI reply">↺</button>
              <button type="button" class="btn" id="btnQaAutoListen" title="Hands-free continuous conversation: auto-open mic after AI finishes speaking">🔁 Auto-Mic: OFF</button>
            </form>
            <div class="qa-answer" id="qaAnswer">
              <div class="qa-msg-ai">
                <div class="qa-msg-meta">NOUFAL LIVE AI · NEURAL TTS READY</div>
                Ask anything naturally by voice or text — Account B live trades, our 81-engine Shadow &amp; MTF_PASS leaderboard, Gold/BTC chop regime, or macro drivers. Toggle <strong>🔁 Auto-Mic</strong> for hands-free back-and-forth conversation.
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <a class="mobile-redirect-bar" href="/mobile">
    <span>📱 Mobile Screen Detected — Switch to NOUFAL Mobile App</span>
    <span>Open →</span>
  </a>

  {tg_alert_widget}

  <script>
  (function () {{
    var STATE = {initial_json};
    var activeView = 'deck';
    var activeNoteId = null;
    var readQueue = [];
    var isReadingAll = false;
    var lastSpokenText = '';
    var lastSpokenUrl = '';
    var lastSpokenLang = 'en';
    var currentAudio = null;
    var currentAudioBlobUrl = null;
    var qaHistory = [];
    var qaAutoListen = false;
    var qaRecognition = null;
    var qaIsListening = false;
    var openModalSource = null;

    var VIEW_TITLES = {{
      deck: 'MAIN COMMAND DECK',
      balance: 'BALANCE & EQUITY',
      fourbox: 'LIVE TRADE & 4-BOX',
      lab: 'BACKTEST & SELF-LEARNER',
      tutor: 'LIVE MT5 CHART (1M / 5M / 15M / 1H)'
    }};

    function applyGlobalSkin(skin) {{
      var s = (skin === 'cyan' || skin === 'emerald') ? skin : 'obsidian';
      document.documentElement.setAttribute('data-skin', s);
      try {{ localStorage.setItem('noufal_hq_skin', s); }} catch (e) {{}}
      document.querySelectorAll('.skin-dot').forEach(function (b) {{
        b.classList.toggle('active', b.getAttribute('data-skin') === s);
      }});
    }}
    try {{
      var savedSk = localStorage.getItem('noufal_hq_skin');
      if (savedSk) applyGlobalSkin(savedSk);
    }} catch (e) {{}}
    document.querySelectorAll('.skin-dot').forEach(function (b) {{
      b.addEventListener('click', function () {{ applyGlobalSkin(this.getAttribute('data-skin')); }});
    }});

    function esc(s) {{
      return String(s == null ? '' : s).replace(/[&<>\"']/g, function (c) {{
        return {{'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}}[c];
      }});
    }}
    function fmt(v, d) {{
      if (v == null || v === '' || isNaN(Number(v))) return '—';
      return Number(v).toLocaleString(undefined, {{ minimumFractionDigits: d, maximumFractionDigits: d }});
    }}

    function switchView(name) {{
      if (!VIEW_TITLES[name]) return;
      activeView = name;
      document.getElementById('viewTitlePill').textContent = VIEW_TITLES[name];
      document.querySelectorAll('.view-pane').forEach(function (el) {{
        el.classList.toggle('active', el.id === 'view-' + name);
      }});
      document.querySelectorAll('.rail-btn[data-view]').forEach(function (btn) {{
        btn.classList.toggle('active', btn.getAttribute('data-view') === name);
      }});
      if (name === 'tutor') {{
        ensureTutorLoaded();
      }}
    }}

    document.querySelectorAll('.rail-btn[data-view]').forEach(function (btn) {{
      btn.addEventListener('click', function () {{
        switchView(this.getAttribute('data-view'));
      }});
    }});

    function setTtsBadge(txt) {{
      var el = document.getElementById('ttsState');
      if (el) el.textContent = txt;
      var el2 = document.getElementById('ttsStateModal');
      if (el2) el2.textContent = txt;
    }}

    function stopAllAudio() {{
      if (currentAudio) {{
        try {{ currentAudio.pause(); currentAudio.currentTime = 0; }} catch (e) {{}}
        currentAudio = null;
      }}
      if (currentAudioBlobUrl) {{
        try {{ URL.revokeObjectURL(currentAudioBlobUrl); }} catch (e) {{}}
        currentAudioBlobUrl = null;
      }}
      if ('speechSynthesis' in window) {{
        try {{ window.speechSynthesis.cancel(); }} catch (e) {{}}
      }}
    }}

    function getSelectedLangAndVoice() {{
      var sel = document.getElementById('qaVoiceSelect');
      var raw = (sel && sel.value) ? sel.value : 'auto|';
      var parts = raw.split('|');
      return {{ lang: parts[0] || 'auto', voice: parts[1] || '' }};
    }}

    function speakText(text, onDone, opts) {{
      var clean = String(text || '').trim();
      if (!clean) {{ if (onDone) onDone(); return; }}
      opts = opts || {{}};
      lastSpokenText = clean;
      var hasMl = /[\u0D00-\u0D7F]/.test(clean);
      var sel = getSelectedLangAndVoice();
      var lang = opts.lang || (sel.lang !== 'auto' ? sel.lang : (hasMl ? 'ml' : 'en'));
      var voice = opts.voice || sel.voice || '';
      lastSpokenLang = lang;
      var ttsUrl = opts.ttsUrl || ('/api/tts?lang=' + encodeURIComponent(lang) + (voice ? '&voice=' + encodeURIComponent(voice) : '') + '&text=' + encodeURIComponent(clean.slice(0, 900)));
      lastSpokenUrl = ttsUrl;

      stopAllAudio();
      setTtsBadge('SYNTHESIZING…');

      fetch(ttsUrl).then(function (r) {{
        if (!r.ok) throw new Error('tts_http_' + r.status);
        return r.blob();
      }}).then(function (blob) {{
        if (!blob || !blob.size) throw new Error('empty_audio');
        var url = URL.createObjectURL(blob);
        currentAudioBlobUrl = url;
        var audio = new Audio(url);
        currentAudio = audio;
        audio.onplay = function () {{ setTtsBadge('SPEAKING'); }};
        audio.onended = function () {{
          if (currentAudio === audio) currentAudio = null;
          if (currentAudioBlobUrl === url) {{ URL.revokeObjectURL(url); currentAudioBlobUrl = null; }}
          setTtsBadge('READY');
          if (onDone) onDone();
        }};
        audio.onerror = function () {{
          if (currentAudio === audio) currentAudio = null;
          setTtsBadge('READY');
          if (onDone) onDone();
        }};
        return audio.play();
      }}).catch(function () {{
        if (!('speechSynthesis' in window)) {{
          setTtsBadge('NO TTS');
          if (onDone) onDone();
          return;
        }}
        window.speechSynthesis.cancel();
        var u = new SpeechSynthesisUtterance(clean);
        u.lang = lang === 'ml' ? 'ml-IN' : 'en-US';
        u.rate = 1.02;
        u.onstart = function () {{ setTtsBadge('SPEAKING'); }};
        u.onend = function () {{ setTtsBadge('READY'); if (onDone) onDone(); }};
        u.onerror = function () {{ setTtsBadge('READY'); if (onDone) onDone(); }};
        window.speechSynthesis.speak(u);
      }});
    }}

    function highlightNote(id) {{
      activeNoteId = id;
      document.querySelectorAll('.note-card').forEach(function (c) {{
        c.classList.toggle('speaking', c.getAttribute('data-note-id') === id);
      }});
    }}

    function syncBriefingToResearchLab(triggerName) {{
      fetch('/api/briefing-sync', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{ trigger: triggerName || 'spoken' }})
      }}).then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (d) {{
          if (d && d.briefing_knowledge) {{
            STATE.briefing_knowledge = d.briefing_knowledge;
            var fp = document.getElementById('briefFeedPill');
            if (fp) fp.textContent = 'AUTO-FEED · ' + (d.briefing_knowledge.total_snapshots || 0) + ' SNAPSHOTS';
          }}
        }}).catch(function () {{}});
    }}

    function speakNoteById(id, onDone) {{
      var note = (STATE.notes || []).find(function (n) {{ return n.id === id; }});
      if (!note) return;
      highlightNote(id);
      if (!isReadingAll) syncBriefingToResearchLab('voice_note');
      speakText(note.speech || note.summary, function () {{
        if (!isReadingAll) highlightNote(null);
        if (onDone) onDone();
      }});
    }}

    function runReadAll() {{
      isReadingAll = true;
      syncBriefingToResearchLab('voice_read_all');
      readQueue = (STATE.notes || []).map(function (n) {{ return n.id; }});
      function next() {{
        if (!isReadingAll || !readQueue.length) {{ isReadingAll = false; highlightNote(null); return; }}
        speakNoteById(readQueue.shift(), next);
      }}
      next();
    }}

    document.getElementById('btnReadAll').addEventListener('click', runReadAll);
    document.getElementById('btnPlayPause').addEventListener('click', function () {{
      if (currentAudio) {{
        if (currentAudio.paused) {{ currentAudio.play(); setTtsBadge('SPEAKING'); }}
        else {{ currentAudio.pause(); setTtsBadge('PAUSED'); }}
        return;
      }}
      if ('speechSynthesis' in window && (window.speechSynthesis.speaking || window.speechSynthesis.paused)) {{
        if (window.speechSynthesis.paused) {{ window.speechSynthesis.resume(); setTtsBadge('SPEAKING'); }}
        else {{ window.speechSynthesis.pause(); setTtsBadge('PAUSED'); }}
        return;
      }}
      if (lastSpokenText) speakText(lastSpokenText, null, {{ ttsUrl: lastSpokenUrl, lang: lastSpokenLang }});
      else runReadAll();
    }});
    document.getElementById('btnReplay').addEventListener('click', function () {{
      if (lastSpokenText) speakText(lastSpokenText, null, {{ ttsUrl: lastSpokenUrl, lang: lastSpokenLang }}); else runReadAll();
    }});
    document.getElementById('btnStop').addEventListener('click', function () {{
      isReadingAll = false; readQueue = []; highlightNote(null);
      stopAllAudio();
      setTtsBadge('STOPPED');
    }});

    function renderEngineTradesTable(trades, selectedDate) {{
      var filtered = (trades || []).filter(function (t) {{
        return !selectedDate || selectedDate === 'ALL' || String(t.date || '').slice(0, 10) === selectedDate;
      }});
      if (!filtered.length) {{
        return '<p style="color:var(--muted);font-size:12px;">No Demo trades for ' + esc(selectedDate === 'ALL' ? 'this engine in the last 7 days' : selectedDate) + '.</p>';
      }}
      var rows = filtered.map(function (t) {{
        return '<tr><td>' + esc(t.date || String(t.time || '').slice(0, 10)) + '</td><td>' + esc(t.ticket) + '</td><td>' + esc(t.symbol) + '</td><td>' + esc(t.side)
          + '</td><td><strong>' + esc(t.status) + '</strong></td><td>' + fmt(t.entry, 3)
          + '</td><td>' + fmt(t.stop_loss, 3) + '</td><td>' + fmt(t.take_profit, 3)
          + '</td><td style="color:' + (Number(t.profit || 0) >= 0 ? 'var(--green)' : 'var(--red)') + '">' + fmt(t.profit, 2) + '</td><td>' + esc(t.time) + '</td></tr>';
      }}).join('');
      return '<table><thead><tr><th>Date</th><th>Ticket</th><th>Symbol</th><th>Side</th><th>Status</th><th>Entry</th><th>SL</th><th>TP</th><th>P/L</th><th>Time</th></tr></thead><tbody>' + rows + '</tbody></table>';
    }}

    function openEngineModal(source, presetDate) {{
      openModalSource = source;
      var box = (STATE.engines || []).find(function (e) {{ return e.source === source; }});
      if (!box) return;
      var selectedDate = presetDate || 'ALL';
      document.getElementById('fsKicker').textContent = box.source + ' · MAGIC ' + box.magic + ' · ' + (box.run_mode || 'IDLE');
      document.getElementById('fsTitle').textContent = box.engine + ' — ' + box.label;
      var wr = box.win_rate_pct != null ? (box.win_rate_pct.toFixed(1) + '%') : '—';
      var net = Number(box.floating_pnl || 0) + Number(box.realized_pnl || 0);
      var todayT = Number(box.today_trades || 0);
      var todayTp = Number(box.today_tp || 0);
      var todaySl = Number(box.today_sl || 0);
      var todayBe = Number(box.today_be || 0);
      var todayPnl = Number(box.today_pnl || 0);
      var todayDate = box.today_date || 'Today';
      var daily = Array.isArray(box.daily_history) ? box.daily_history : [];

      var dateOpts = '<option value="ALL"' + (selectedDate === 'ALL' ? ' selected' : '') + '>All Dates (' + daily.length + 'd)</option>'
        + daily.map(function (d) {{
            return '<option value="' + esc(d.date) + '"' + (selectedDate === d.date ? ' selected' : '') + '>'
              + esc(d.date) + ' (' + esc(d.trades) + 'T · ' + esc(d.tp) + ' TP · ' + esc(d.sl) + ' SL)</option>';
          }}).join('');

      var dailyRows = daily.map(function (d) {{
        var isToday = d.date === todayDate;
        var isSel = selectedDate === d.date;
        var pVal = Number(d.net_pnl || 0);
        return '<tr class="eng-day-row" data-day="' + esc(d.date) + '" style="cursor:pointer;' + (isSel ? 'background:rgba(255,107,26,0.18);' : '') + '">'
          + '<td><strong>' + esc(d.date) + '</strong>' + (isToday ? ' <span class="pill pill-green" style="font-size:9px;padding:1px 5px;">TODAY</span>' : '') + '</td>'
          + '<td><strong>' + esc(d.trades) + '</strong></td>'
          + '<td style="color:var(--green)"><strong>' + esc(d.tp) + '</strong></td>'
          + '<td style="color:var(--red)"><strong>' + esc(d.sl) + '</strong></td>'
          + '<td>' + esc(d.be || 0) + '</td>'
          + '<td>' + esc(d.open || 0) + '</td>'
          + '<td style="color:' + (pVal >= 0 ? 'var(--green)' : 'var(--red)') + '"><strong>' + (pVal >= 0 ? '+' : '') + fmt(pVal, 2) + '</strong></td>'
          + '</tr>';
      }}).join('');
      var dailyTable = dailyRows
        ? '<table><thead><tr><th>Date (GST)</th><th>Trades</th><th>TP</th><th>SL</th><th>BE</th><th>Open</th><th>Net P/L</th></tr></thead><tbody>' + dailyRows + '</tbody></table>'
        : '<p style="color:var(--muted);font-size:12px;">No dated trade history recorded yet.</p>';

      document.getElementById('fsBody').innerHTML =
        '<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:12px;">'
        + '<div class="holo-panel" style="border-color:rgba(34,197,94,0.45);">'
        + '<div class="sec-head"><span>TODAY (' + esc(todayDate) + ' GST)</span><span class="pill ' + (box.runner_active ? 'pill-green' : '') + '">' + (box.runner_active ? 'RUNNING' : 'IDLE') + '</span></div>'
        + '<div style="display:grid;grid-template-columns:repeat(5,1fr);gap:6px;margin-top:6px;">'
        + '<div><div class="eng-sub">Trades</div><strong>' + esc(todayT) + '</strong></div>'
        + '<div><div class="eng-sub">TP</div><strong style="color:var(--green)">' + esc(todayTp) + '</strong></div>'
        + '<div><div class="eng-sub">SL</div><strong style="color:var(--red)">' + esc(todaySl) + '</strong></div>'
        + '<div><div class="eng-sub">BE</div><strong>' + esc(todayBe) + '</strong></div>'
        + '<div><div class="eng-sub">Today P/L</div><strong style="color:' + (todayPnl >= 0 ? 'var(--green)' : 'var(--red)') + '">' + (todayPnl >= 0 ? '+' : '') + fmt(todayPnl, 2) + '</strong></div>'
        + '</div></div>'
        + '<div class="holo-panel">'
        + '<div class="sec-head"><span>TOTAL (CUMULATIVE 7D DEMO)</span><span>WR: ' + esc(wr) + '</span></div>'
        + '<div style="display:grid;grid-template-columns:repeat(5,1fr);gap:6px;margin-top:6px;">'
        + '<div><div class="eng-sub">Total Trades</div><strong>' + esc(box.total_trades) + '</strong></div>'
        + '<div><div class="eng-sub">Total TP</div><strong style="color:var(--green)">' + esc(box.tp_hits) + '</strong></div>'
        + '<div><div class="eng-sub">Total SL</div><strong style="color:var(--red)">' + esc(box.sl_hits) + '</strong></div>'
        + '<div><div class="eng-sub">Total BE</div><strong>' + esc(box.be_hits || 0) + '</strong></div>'
        + '<div><div class="eng-sub">Net P/L</div><strong style="color:' + (net >= 0 ? 'var(--green)' : 'var(--red)') + '">' + (net >= 0 ? '+' : '') + fmt(net, 2) + '</strong></div>'
        + '</div></div>'
        + '</div>'
        + '<div class="holo-panel" style="margin-bottom:12px;">'
        + '<div class="sec-head"><span>Date-Wise History (Click a row to filter)</span>'
        + '<select id="engDateFilter" style="background:#14100d;color:#fde68a;border:1px solid rgba(255,107,26,0.5);border-radius:6px;padding:3px 8px;font-size:11px;">' + dateOpts + '</select></div>'
        + dailyTable + '</div>'
        + '<div class="holo-panel" style="margin-bottom:12px;"><div class="sec-head"><span>Engine Telemetry</span><span>Comment: ' + esc(box.comment_prefix) + '</span></div>'
        + '<div style="font-size:12px;color:var(--muted);">Last Status: <strong>' + esc(box.last_status || '—') + '</strong> · Last Symbol/Target: <strong>' + esc(box.last_symbol || '—') + '</strong> · Updated: ' + esc(box.updated_at || '—') + '</div></div>'
        + '<div class="holo-panel"><div class="sec-head"><span>Trades Taken by ' + esc(box.engine) + '</span><span id="engTradesFilterTag">' + esc(selectedDate === 'ALL' ? 'All Dates' : selectedDate) + '</span></div>'
        + '<div id="engTradesTableWrap">' + renderEngineTradesTable(box.trades, selectedDate) + '</div></div>';

      var sel = document.getElementById('engDateFilter');
      if (sel) {{
        sel.addEventListener('change', function () {{
          var dVal = this.value || 'ALL';
          document.getElementById('engTradesTableWrap').innerHTML = renderEngineTradesTable(box.trades, dVal);
          document.getElementById('engTradesFilterTag').textContent = dVal === 'ALL' ? 'All Dates' : dVal;
        }});
      }}
      document.querySelectorAll('.eng-day-row').forEach(function (tr) {{
        tr.addEventListener('click', function () {{
          var dVal = this.getAttribute('data-day') || 'ALL';
          if (sel) sel.value = dVal;
          document.getElementById('engTradesTableWrap').innerHTML = renderEngineTradesTable(box.trades, dVal);
          document.getElementById('engTradesFilterTag').textContent = dVal;
        }});
      }});

      document.getElementById('fsSpeakBtn').onclick = function () {{
        speakText(box.engine + ' briefing. Today: ' + todayT + ' trades, ' + todayTp + ' take profit, ' + todaySl + ' stop loss. Cumulative total: ' + box.total_trades + ' trades, ' + box.tp_hits + ' take profit, ' + box.sl_hits + ' stop loss, win rate ' + wr + ', net demo profit ' + net.toFixed(2) + '.');
      }};
      document.getElementById('fsModal').classList.add('open');
    }}

    function openVoiceModal() {{
      document.getElementById('voiceModal').classList.add('open');
    }}
    function closeVoiceModal() {{
      document.getElementById('voiceModal').classList.remove('open');
    }}
    function closeModal() {{ openModalSource = null; document.getElementById('fsModal').classList.remove('open'); }}
    document.getElementById('fsCloseBtn').addEventListener('click', closeModal);
    document.getElementById('voiceCloseBtn').addEventListener('click', closeVoiceModal);
    document.querySelectorAll('.shadow-tab').forEach(function (tb) {{
      tb.addEventListener('click', function () {{
        var target = this.getAttribute('data-stab') || 'lb';
        document.querySelectorAll('.shadow-tab').forEach(function (b) {{ b.classList.toggle('active', b === tb); }});
        var pLb = document.getElementById('shadowPaneLb');
        var pUs = document.getElementById('shadowPaneUstec');
        var pV1 = document.getElementById('shadowPaneV100');
        if (pLb) pLb.classList.toggle('active', target === 'lb');
        if (pUs) pUs.classList.toggle('active', target === 'ustec');
        if (pV1) pV1.classList.toggle('active', target === 'v100');
      }});
    }});
    var _vc = document.getElementById('voiceBriefingCompactCard');
    if (_vc) {{
      _vc.addEventListener('click', openVoiceModal);
      _vc.addEventListener('keydown', function (e) {{
        if (e.key === 'Enter' || e.key === ' ') {{ e.preventDefault(); openVoiceModal(); }}
      }});
    }}
    var _bov = document.getElementById('btnOpenVoiceModal');
    if (_bov) _bov.addEventListener('click', function (e) {{ e.stopPropagation(); openVoiceModal(); }});
    var _bqr = document.getElementById('btnQuickReadAll');
    if (_bqr) _bqr.addEventListener('click', function (e) {{ e.stopPropagation(); runReadAll(); }});
    var _blt = document.getElementById('btnLaunchTutorFromCard');
    if (_blt) _blt.addEventListener('click', function (e) {{ e.stopPropagation(); switchView('tutor'); }});
    document.getElementById('btnLaunchTutorFromLab').addEventListener('click', function () {{
      switchView('tutor');
    }});
    function appendQaBubble(role, text, meta) {{
      var box = document.getElementById('qaAnswer');
      if (!box) return null;
      var div = document.createElement('div');
      div.className = role === 'user' ? 'qa-msg-user' : 'qa-msg-ai';
      if (meta) {{
        var m = document.createElement('div');
        m.className = 'qa-msg-meta';
        m.textContent = meta;
        div.appendChild(m);
      }}
      var body = document.createElement('div');
      body.textContent = text;
      div.appendChild(body);
      box.appendChild(div);
      box.scrollTop = box.scrollHeight;
      return body;
    }}

    function startQaMic() {{
      var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      var micBtn = document.getElementById('btnQaMic');
      if (!SR) {{
        appendQaBubble('ai', 'Browser speech recognition is unavailable here — please use Chrome/Edge or type your question.', 'MIC NOTICE');
        return;
      }}
      if (qaIsListening && qaRecognition) {{
        try {{ qaRecognition.stop(); }} catch (e) {{}}
        return;
      }}
      stopAllAudio();
      var sel = getSelectedLangAndVoice();
      var rec = new SR();
      qaRecognition = rec;
      rec.lang = sel.lang === 'ml' ? 'ml-IN' : (sel.lang === 'en' ? 'en-US' : (navigator.language || 'en-US'));
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      rec.onstart = function () {{
        qaIsListening = true;
        setTtsBadge('LISTENING…');
        if (micBtn) {{ micBtn.classList.add('btn-mic-active'); micBtn.textContent = '⏹ Listening…'; }}
      }};
      rec.onresult = function (ev) {{
        var transcript = (ev.results && ev.results[0] && ev.results[0][0]) ? ev.results[0][0].transcript : '';
        if (transcript && transcript.trim()) {{
          var inp = document.getElementById('qaInput');
          if (inp) inp.value = transcript.trim();
          askLiveAssistant(transcript.trim());
        }}
      }};
      rec.onerror = function () {{
        qaIsListening = false;
        setTtsBadge('READY');
        if (micBtn) {{ micBtn.classList.remove('btn-mic-active'); micBtn.textContent = '🎤 Mic'; }}
      }};
      rec.onend = function () {{
        qaIsListening = false;
        if (micBtn) {{ micBtn.classList.remove('btn-mic-active'); micBtn.textContent = '🎤 Mic'; }}
      }};
      try {{ rec.start(); }} catch (e) {{}}
    }}

    function askLiveAssistant(questionText) {{
      var q = String(questionText || '').trim();
      if (!q) return;
      isReadingAll = false;
      readQueue = [];
      appendQaBubble('user', q, 'YOU');
      var thinkingBody = appendQaBubble('ai', 'Checking live telemetry…', 'NOUFAL LIVE AI');
      var sel = getSelectedLangAndVoice();

      fetch('/api/hq-ask', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{
          question: q,
          lang: sel.lang || 'auto',
          voice: sel.voice || '',
          history: qaHistory.slice(-6)
        }})
      }}).then(function (r) {{
        if (!r.ok) throw new Error('hq_ask_' + r.status);
        return r.json();
      }}).then(function (d) {{
        var ans = (d && d.answer) ? String(d.answer) : answerQuestion(q);
        var modeLbl = (d && d.engine_mode === 'gemini_live') ? 'GEMINI LIVE · ' : 'LIVE TELEMETRY · ';
        var vLbl = (d && d.voice) ? d.voice : 'NEURAL TTS';
        if (thinkingBody && thinkingBody.parentNode) {{
          var metaEl = thinkingBody.parentNode.querySelector('.qa-msg-meta');
          if (metaEl) metaEl.textContent = modeLbl + vLbl;
          thinkingBody.textContent = ans;
        }}
        var mb = document.getElementById('qaModeBadge');
        if (mb) mb.textContent = (d && d.engine_mode === 'gemini_live') ? 'GEMINI LIVE' : 'NEURAL LIVE';
        qaHistory.push({{ role: 'user', text: q }});
        qaHistory.push({{ role: 'assistant', text: ans }});
        if (qaHistory.length > 12) qaHistory = qaHistory.slice(-12);
        var box = document.getElementById('qaAnswer');
        if (box) box.scrollTop = box.scrollHeight;

        speakText(ans, function () {{
          if (qaAutoListen && document.getElementById('voiceModal').classList.contains('open')) {{
            setTimeout(function () {{ if (qaAutoListen && !qaIsListening) startQaMic(); }}, 350);
          }}
        }}, {{
          lang: (d && d.lang) || sel.lang,
          voice: (d && d.voice) || sel.voice,
          ttsUrl: (d && d.tts_url) || ''
        }});
      }}).catch(function () {{
        var fallback = answerQuestion(q);
        if (thinkingBody) thinkingBody.textContent = fallback;
        speakText(fallback);
      }});
    }}

    document.querySelectorAll('.qa-chip').forEach(function (chip) {{
      chip.addEventListener('click', function () {{
        var q = this.getAttribute('data-q') || '';
        if (!q) return;
        askLiveAssistant(q);
      }});
    }});
    var _micBtn = document.getElementById('btnQaMic');
    if (_micBtn) _micBtn.addEventListener('click', startQaMic);
    var _relBtn = document.getElementById('btnQaRelisten');
    if (_relBtn) _relBtn.addEventListener('click', function () {{
      if (lastSpokenText) speakText(lastSpokenText, null, {{ ttsUrl: lastSpokenUrl, lang: lastSpokenLang }});
    }});
    var _autoBtn = document.getElementById('btnQaAutoListen');
    if (_autoBtn) _autoBtn.addEventListener('click', function () {{
      qaAutoListen = !qaAutoListen;
      this.textContent = qaAutoListen ? '🔁 Auto-Mic: ON' : '🔁 Auto-Mic: OFF';
      this.classList.toggle('btn-orange', qaAutoListen);
    }});
    function setChartFullscreen(on) {{
      var pane = document.getElementById('view-tutor');
      var btn = document.getElementById('tutorFullscreenBtn');
      if (!pane) return;
      pane.classList.toggle('chart-fullscreen', Boolean(on));
      if (btn) btn.textContent = on ? '✕ Exit Full Screen' : '⛶ Full Screen';
    }}
    document.getElementById('tutorFullscreenBtn').addEventListener('click', function () {{
      var pane = document.getElementById('view-tutor');
      setChartFullscreen(!(pane && pane.classList.contains('chart-fullscreen')));
    }});
    document.getElementById('neuralCoreBtn').addEventListener('click', function () {{ switchView('lab'); }});
    document.addEventListener('keydown', function (e) {{
      if (e.key === 'Escape') {{ closeModal(); closeVoiceModal(); setChartFullscreen(false); }}
    }});

    function buildEquitySvg(pts) {{
      if (!pts || pts.length < 2) return '<div style="color:var(--muted);font-size:12px;">Connect MT5 Demo to render real equity curve.</div>';
      var w = 620, h = 280, padL = 56, padR = 18, padT = 18, padB = 30;
      var vals = pts.map(function (p) {{ return Number(p.value); }});
      var minV = Math.min.apply(null, vals);
      var maxV = Math.max.apply(null, vals);
      if (maxV === minV) {{ maxV += 10; minV -= 10; }}
      var pad = (maxV - minV) * 0.12;
      minV -= pad; maxV += pad;
      var coords = pts.map(function (p, i) {{
        var x = padL + (i / (pts.length - 1)) * (w - padL - padR);
        var y = padT + (1 - (Number(p.value) - minV) / (maxV - minV)) * (h - padT - padB);
        return [x, y, p];
      }});
      var line = coords.map(function (c) {{ return c[0].toFixed(1) + ',' + c[1].toFixed(1); }}).join(' ');
      var area = padL + ',' + (h - padB) + ' ' + line + ' ' + coords[coords.length - 1][0].toFixed(1) + ',' + (h - padB);
      var last = coords[coords.length - 1];
      return '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:100%;max-height:360px;">'
        + '<defs><linearGradient id="eqGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#FF6B1A" stop-opacity="0.45"/><stop offset="100%" stop-color="#FF6B1A" stop-opacity="0.02"/></linearGradient></defs>'
        + '<line x1="' + padL + '" y1="' + padT + '" x2="' + (w - padR) + '" y2="' + padT + '" stroke="rgba(255,140,66,0.16)" stroke-dasharray="4 4"/>'
        + '<line x1="' + padL + '" y1="' + (h - padB) + '" x2="' + (w - padR) + '" y2="' + (h - padB) + '" stroke="rgba(255,140,66,0.28)"/>'
        + '<polygon points="' + area + '" fill="url(#eqGrad)"/>'
        + '<polyline points="' + line + '" fill="none" stroke="#FF8C42" stroke-width="2.6" stroke-linejoin="round"/>'
        + '<circle cx="' + last[0].toFixed(1) + '" cy="' + last[1].toFixed(1) + '" r="5" fill="#22C55E" stroke="#fff" stroke-width="1.5"/>'
        + '<text x="6" y="' + (padT + 8) + '" fill="#B8A89E" font-size="10">' + fmt(maxV, 0) + '</text>'
        + '<text x="6" y="' + (h - padB) + '" fill="#B8A89E" font-size="10">' + fmt(minV, 0) + '</text>'
        + '<text x="' + padL + '" y="' + (h - 8) + '" fill="#B8A89E" font-size="10">' + esc(pts[0].label) + '</text>'
        + '<text x="' + (w - padR - 64) + '" y="' + (h - 8) + '" fill="#22C55E" font-size="10" font-weight="700">' + fmt(last[2].value, 2) + '</text>'
        + '</svg>';
    }}

    function answerQuestion(q) {{
      var low = String(q || '').toLowerCase();
      var th = STATE.thermal || {{}};
      var thEl = document.getElementById('thermalPill');
      if (thEl) {{
        var tSt = String(th.status || 'NORMAL').toUpperCase();
        var tCls = tSt === 'THERMAL_PAUSED' ? 'pill-red' : (tSt === 'WARM' ? 'pill-orange' : 'pill-green');
        var tTxt = (typeof th.temp_c === 'number') ? (th.temp_c.toFixed(1) + '°C') : ('CPU ' + (th.cpu_load_pct != null ? th.cpu_load_pct + '%' : '—'));
        var pwrTxt = (th.ac_plugged ? 'AC' : 'BAT') + (th.battery_pct != null ? (' ' + th.battery_pct + '%') : '');
        thEl.className = 'pill ' + tCls;
        thEl.textContent = (tSt === 'THERMAL_PAUSED' ? '🔥 ' : '🌡 ') + tTxt + ' · ' + pwrTxt + ' · ' + tSt;
        thEl.title = 'Sensor: ' + (th.sensor_source || 'CPU_LOAD_FALLBACK')
          + ' · CPU: ' + (th.cpu_load_pct != null ? th.cpu_load_pct + '%' : '—')
          + ' · Power: ' + (th.charging_state || 'AC')
          + ' · Pause >= ' + ((th.thresholds || {{}}).pause_c || 88) + '°C / Resume <= ' + ((th.thresholds || {{}}).resume_c || 75) + '°C'
          + (th.paused_services && th.paused_services.length ? (' · Paused: ' + th.paused_services.join(', ')) : '');
      }}

      var wd = STATE.watchdog || {{}};
      var wdEl = document.getElementById('watchdogPill');
      if (wdEl) {{
        var isArmed = Boolean(wd.armed);
        wdEl.className = 'pill ' + (isArmed ? 'pill-green' : 'pill-orange');
        wdEl.textContent = (isArmed ? '● ' : '○ ') + 'Watchdog: ' + (isArmed ? 'ARMED' : 'STANDBY');
        wdEl.title = 'Auto-Start & Network Watchdog · Task: ' + (wd.task_name || 'NOUFAL_Trading_Watchdog') + ' · Services: ' + (wd.services_running || 0) + '/' + (wd.services_total || 5) + ' · Updated: ' + (wd.updated_at_utc || '—');
      }}

      var acc = STATE.account || {{}};
      var engs = STATE.engines || [];
      if (low.indexOf('temp') !== -1 || low.indexOf('thermal') !== -1 || low.indexOf('heat') !== -1 || low.indexOf('cpu') !== -1 || low.indexOf('battery') !== -1 || low.indexOf('power') !== -1 || low.indexOf('charg') !== -1) {{
        var th = STATE.thermal || {{}};
        var tStr = (typeof th.temp_c === 'number') ? (th.temp_c.toFixed(1) + ' degrees Celsius') : 'direct temperature sensor unavailable, using CPU load fallback';
        return 'Laptop Thermal and Power status is ' + (th.status || 'NORMAL') + '. Temperature: ' + tStr + '. CPU load: ' + (th.cpu_load_pct != null ? th.cpu_load_pct + '%' : 'unknown') + '. Power: ' + (th.charging_state || 'AC') + (th.battery_pct != null ? (' at ' + th.battery_pct + '% battery') : '') + '. Auto-pause triggers at 88 degrees Celsius and resumes at 75 degrees Celsius.';
      }}
      if (low.indexOf('balance') !== -1 || low.indexOf('equity') !== -1 || low.indexOf('margin') !== -1) {{
        return 'Demo account ' + (acc.server || 'MT5 Demo') + ': Balance ' + fmt(acc.balance, 2) + ', Equity ' + fmt(acc.equity, 2) + ', Free Margin ' + fmt(acc.margin_free, 2) + ', Floating P/L ' + fmt(acc.floating_profit, 2) + '.';
      }}
      if (low.indexOf('tg') !== -1 || low.indexOf('telegram') !== -1 || low.indexOf('master') !== -1 || low.indexOf('270004') !== -1) {{
        var n = (STATE.notes || []).find(function (x) {{ return x.id === 'telegram'; }});
        return n ? n.speech : 'Telegram listener data unavailable.';
      }}
      if (low.indexOf('sr') !== -1 || low.indexOf('270002') !== -1) {{
        var b = engs.find(function (x) {{ return x.magic === 270002; }});
        return b ? ('SR_SHIFT (270002) is ' + (b.runner_active ? 'RUNNING' : 'IDLE') + '. Trades: ' + b.total_trades + ', TP: ' + b.tp_hits + ', SL: ' + b.sl_hits + '.') : 'SR_SHIFT not found.';
      }}
      if (low.indexOf('ema') !== -1 || low.indexOf('270003') !== -1) {{
        var b2 = engs.find(function (x) {{ return x.magic === 270003; }});
        return b2 ? ('EMA_PULL12 (270003) is ' + (b2.runner_active ? 'RUNNING' : 'IDLE') + '. Trades: ' + b2.total_trades + ', TP: ' + b2.tp_hits + ', SL: ' + b2.sl_hits + '.') : 'EMA_PULL12 not found.';
      }}
      if (low.indexOf('amd') !== -1 || low.indexOf('smc') !== -1 || low.indexOf('270001') !== -1) {{
        var b3 = engs.find(function (x) {{ return x.magic === 270001; }});
        return b3 ? ('AMD/SMC (270001) is ' + (b3.runner_active ? 'RUNNING' : 'IDLE') + '. Trades: ' + b3.total_trades + ', TP: ' + b3.tp_hits + ', SL: ' + b3.sl_hits + '.') : 'AMD/SMC not found.';
      }}
      if (low.indexOf('liquid') !== -1 || low.indexOf('heat') !== -1 || low.indexOf('bsl') !== -1 || low.indexOf('ssl') !== -1 || low.indexOf('pool') !== -1 || low.indexOf('cluster') !== -1) {{
        var nlq = (STATE.notes || []).find(function (x) {{ return x.id === 'liquidity_heatmap'; }});
        return nlq ? nlq.speech : 'Liquidity heatmap unavailable.';
      }}
      if (low.indexOf('support') !== -1 || low.indexOf('resist') !== -1 || low.indexOf('zone') !== -1 || low.indexOf('supply') !== -1 || low.indexOf('demand') !== -1 || low.indexOf('h4') !== -1 || low.indexOf('h1') !== -1) {{
        var nsr = (STATE.notes || []).find(function (x) {{ return x.id === 'sr_fields'; }});
        return nsr ? nsr.speech : 'Support and resistance fields unavailable.';
      }}
      if (low.indexOf('gold') !== -1 || low.indexOf('xau') !== -1 || low.indexOf('btc') !== -1 || low.indexOf('level') !== -1 || low.indexOf('high') !== -1 || low.indexOf('low') !== -1 || low.indexOf('pdh') !== -1 || low.indexOf('pdl') !== -1 || low.indexOf('session') !== -1 || low.indexOf('asia') !== -1 || low.indexOf('london') !== -1 || low.indexOf('york') !== -1 || low.indexOf('morning') !== -1 || low.indexOf('evening') !== -1) {{
        var nm = (STATE.notes || []).find(function (x) {{ return x.id === 'levels'; }});
        return nm ? nm.speech : 'Market levels unavailable.';
      }}
      if (low.indexOf('learn') !== -1 || low.indexOf('research') !== -1) {{
        var nl = (STATE.notes || []).find(function (x) {{ return x.id === 'self_learner'; }});
        return nl ? nl.speech : 'Research Lab diagnostics unavailable.';
      }}
      if (low.indexOf('backtest') !== -1) {{
        var nb = (STATE.notes || []).find(function (x) {{ return x.id === 'backtest'; }});
        return nb ? nb.speech : 'Backtest summary unavailable.';
      }}
      var active = engs.filter(function (e) {{ return e.runner_active; }}).map(function (e) {{ return e.engine + ' (' + e.magic + ')'; }}).join(', ');
      return 'Live summary: ' + (active || 'No active engines') + ' running on ' + (acc.server || 'MT5 Demo') + '. Ask about balance, margin, SR_SHIFT, EMA_PULL12, TG_SIGNAL, AMD/SMC, Gold/BTC levels, backtest, or self-learner.';
    }}

    document.getElementById('qaForm').addEventListener('submit', function (e) {{
      e.preventDefault();
      var inp = document.getElementById('qaInput');
      var q = inp.value.trim();
      if (!q) return;
      inp.value = '';
      askLiveAssistant(q);
    }});

    function renderAll() {{
      var th = STATE.thermal || {{}};
      var thEl = document.getElementById('thermalPill');
      if (thEl) {{
        var tSt = String(th.status || 'NORMAL').toUpperCase();
        var tCls = tSt === 'THERMAL_PAUSED' ? 'pill-red' : (tSt === 'WARM' ? 'pill-orange' : 'pill-green');
        var tTxt = (typeof th.temp_c === 'number') ? (th.temp_c.toFixed(1) + '°C') : ('CPU ' + (th.cpu_load_pct != null ? th.cpu_load_pct + '%' : '—'));
        var pwrTxt = (th.ac_plugged ? 'AC' : 'BAT') + (th.battery_pct != null ? (' ' + th.battery_pct + '%') : '');
        thEl.className = 'pill ' + tCls;
        thEl.textContent = (tSt === 'THERMAL_PAUSED' ? '🔥 ' : '🌡 ') + tTxt + ' · ' + pwrTxt + ' · ' + tSt;
        thEl.title = 'Sensor: ' + (th.sensor_source || 'CPU_LOAD_FALLBACK')
          + ' · CPU: ' + (th.cpu_load_pct != null ? th.cpu_load_pct + '%' : '—')
          + ' · Power: ' + (th.charging_state || 'AC')
          + ' · Pause >= ' + ((th.thresholds || {{}}).pause_c || 88) + '°C / Resume <= ' + ((th.thresholds || {{}}).resume_c || 75) + '°C'
          + (th.paused_services && th.paused_services.length ? (' · Paused: ' + th.paused_services.join(', ')) : '');
      }}

      var wd = STATE.watchdog || {{}};
      var wdEl = document.getElementById('watchdogPill');
      if (wdEl) {{
        var isArmed = Boolean(wd.armed);
        wdEl.className = 'pill ' + (isArmed ? 'pill-green' : 'pill-orange');
        wdEl.textContent = (isArmed ? '● ' : '○ ') + 'Watchdog: ' + (isArmed ? 'ARMED' : 'STANDBY');
        wdEl.title = 'Auto-Start & Network Watchdog · Task: ' + (wd.task_name || 'NOUFAL_Trading_Watchdog') + ' · Services: ' + (wd.services_running || 0) + '/' + (wd.services_total || 5) + ' · Updated: ' + (wd.updated_at_utc || '—');
      }}

      var acc = STATE.account || {{}};
      var fp = (acc.floating_profit != null && isFinite(Number(acc.floating_profit))) ? Number(acc.floating_profit) : null;
      var engList = Array.isArray(STATE.engines) ? STATE.engines : [];
      var dailyPnlSum = engList.reduce(function (sum, b) {{
        var v = Number(b && b.today_pnl != null ? b.today_pnl : 0);
        return sum + (isFinite(v) ? v : 0);
      }}, 0);
      var hasDailyPnl = engList.length > 0;
      var safeNum = function (v, dec) {{
        var n = Number(v);
        return (v != null && v !== '' && isFinite(n)) ? fmt(n, dec) : '--';
      }};
      try {{
        document.getElementById('topMetrics').innerHTML =
          '<span class="pill ' + (acc.demo_verified ? 'pill-green' : '') + '">' + (acc.demo_verified ? 'VERIFIED DEMO' : 'DEMO UNVERIFIED') + ' · ' + esc(acc.server || '--') + '</span>';
      }} catch (e) {{}}

      // View 1: 4 Engine Hologram Cards (Clear Today vs Cumulative Total + Daily P&L + Click Drill-Down)
      try {{
        document.getElementById('engineStack').innerHTML = engList.map(function (b) {{
          var wr = (b.win_rate_pct != null && isFinite(Number(b.win_rate_pct))) ? (Number(b.win_rate_pct).toFixed(1) + '%') : '--';
          var net = Number(b.floating_pnl || 0) + Number(b.realized_pnl || 0);
          var tdT = Number(b.today_trades || 0);
          var tdTp = Number(b.today_tp || 0);
          var tdSl = Number(b.today_sl || 0);
          var tdPnl = (b.today_pnl != null && isFinite(Number(b.today_pnl))) ? Number(b.today_pnl) : null;
          var runModeLbl = (b.runner_active ? String(b.run_mode || 'DEMO_AUTO') : 'IDLE').replace(/^DEMO_AL$/i, 'DEMO_AUTO');
          return '<article class="eng-card" data-source="' + esc(b.source) + '" title="Click for date-wise history drill-down">'
            + '<div class="eng-top eng-card-hdr"><div><div class="eng-title">' + esc(b.engine) + ' · ' + esc(b.magic) + '</div><div class="eng-sub">Net: <strong style="color:' + (net >= 0 ? 'var(--green)' : 'var(--red)') + '">' + (isFinite(net) ? ((net >= 0 ? '+' : '') + fmt(net, 2)) : '--') + '</strong> · ' + esc(b.label) + '</div></div>'
            + '<span class="pill demo-auto-pill ' + (b.runner_active ? 'pill-green' : '') + '">' + esc(runModeLbl) + '</span></div>'
            + '<div class="eng-stat-row eng-stat-today">'
            + '<span><strong style="color:#6ee7b7;">Today:</strong> ' + esc(tdT) + 'T·<strong style="color:var(--green)">' + esc(tdTp) + 'TP</strong>·<strong style="color:var(--red)">' + esc(tdSl) + 'SL</strong></span>'
            + '<strong style="color:' + ((tdPnl || 0) >= 0 ? 'var(--green)' : 'var(--red)') + ';">' + (tdPnl != null ? ((tdPnl >= 0 ? '+' : '') + fmt(tdPnl, 2)) : '--') + '</strong></div>'
            + '<div class="eng-stat-row eng-stat-total">'
            + '<span><strong style="color:var(--cyan);">Tot:</strong> <strong style="color:var(--green)">' + esc(b.tp_hits != null ? b.tp_hits : '--') + 'TP</strong>·<strong style="color:var(--red)">' + esc(b.sl_hits != null ? b.sl_hits : '--') + 'SL</strong></span>'
            + '<strong style="color:#e2e8f0;" title="Win Rate">' + esc(wr) + '</strong></div>'
            + '</article>';
        }}).join('');
        document.querySelectorAll('.eng-card').forEach(function (c) {{
          c.addEventListener('click', function () {{ openEngineModal(this.getAttribute('data-source')); }});
        }});
      }} catch (e) {{}}

      var activeCount = engList.filter(function (e) {{ return e.runner_active; }}).length;
      try {{
        document.getElementById('coreSub').textContent = activeCount + '/4 LIVE';
        var livePill = document.getElementById('reactorLivePill');
        if (livePill) {{ livePill.textContent = activeCount + '/4 LIVE'; }}
        if (window.__updateReactorState) {{ window.__updateReactorState(activeCount, engList); }}
        var res = STATE.research || {{}};
        document.getElementById('coreDiagLine').innerHTML =
          'Self-Learner: <strong style="color:var(--amber)">' + esc(res.status || 'IDLE') + '</strong> (' + (res.completed_modules || []).length + ' modules) · Click Reactor for Lab view';
      }} catch (e) {{}}

      try {{
        var da = STATE.dual_accounts || {{}};
        var accA = da.account_a || {{}};
        var accB = da.account_b || {{}};
        var unmA = Array.isArray(accA.unmanaged_positions) ? accA.unmanaged_positions : [];
        var miniEl = document.getElementById('dualAccountsMini');
        if (miniEl) {{
          miniEl.innerHTML =
            '<div class="mkt-tile" style="border-color:rgba(168,85,247,0.35);">'
            + '<div style="display:flex;justify-content:space-between;align-items:center;gap:4px;"><strong style="color:var(--cyan);">A · ' + esc(accA.login || '472599021') + '</strong><span style="font-size:8.5px;color:#d8b4fe;">READ-ONLY</span></div>'
            + '<div style="color:var(--muted);margin-top:1px;overflow:hidden;text-overflow:ellipsis;">Bal <strong style="color:#fff;">' + safeNum(accA.balance, 2) + '</strong> · Eq <strong>' + safeNum(accA.equity, 2) + '</strong> · P:' + esc(unmA.length) + '</div></div>'
            + '<div class="mkt-tile" style="border-color:' + (accB.routing_ready ? 'rgba(16,185,129,0.5)' : 'rgba(168,85,247,0.5)') + ';">'
            + '<div style="display:flex;justify-content:space-between;align-items:center;gap:4px;"><strong style="color:#34d399;">B · ' + esc(accB.login || '473214462') + '</strong><span style="font-size:8.5px;color:' + (accB.routing_ready ? '#34d399' : '#fbbf24') + ';">' + esc(accB.status || 'PRIMARY') + '</span></div>'
            + '<div style="color:var(--muted);margin-top:1px;overflow:hidden;text-overflow:ellipsis;">Bal <strong style="color:#fff;">' + safeNum(accB.balance, 2) + '</strong> · Eq <strong style="color:var(--green);">' + safeNum(accB.equity, 2) + '</strong> · Algo <strong style="color:' + (accB.algo_trading_on ? 'var(--green)' : 'var(--red)') + ';">' + (accB.algo_trading_on === true ? 'ON' : (accB.algo_trading_on === false ? 'OFF' : '--')) + '</strong></div></div>';
        }}
        var fullEl = document.getElementById('dualAccountsFull');
        if (fullEl) {{
          var posATxt = unmA.length
            ? unmA.map(function (p) {{
                return '#' + esc(p.ticket) + ' ' + esc(p.symbol) + ' ' + esc(p.side) + ' ' + esc(p.volume) + 'L (P/L ' + safeNum(p.profit, 2) + ')';
              }}).join(' · ')
            : 'None';
          fullEl.innerHTML =
            '<div class="holo-panel" style="padding:10px 12px;border-color:rgba(245,158,11,0.38);">'
            + '<div class="sec-head"><span>Account A · Legacy Demo (' + esc(accA.login || '472599021') + ')</span><span class="pill">' + esc(accA.status || 'READ-ONLY') + '</span></div>'
            + '<div style="font-size:11.5px;color:var(--muted);line-height:1.55;">Server: <strong>' + esc(accA.server || 'Exness-MT5Trial16') + '</strong> · Mode: <strong>READ-ONLY (Execution Blocked)</strong><br>'
            + 'Balance: <strong style="color:#fff;">' + safeNum(accA.balance, 2) + '</strong> · Equity: <strong style="color:var(--green);">' + safeNum(accA.equity, 2) + '</strong> · Floating: <strong>' + safeNum(accA.floating_profit, 2) + '</strong><br>'
            + 'Unmanaged Position: <span style="color:#fde68a;">' + posATxt + '</span></div></div>'
            + '<div class="holo-panel" style="padding:10px 12px;border-color:' + (accB.routing_ready ? 'rgba(34,197,94,0.55)' : 'rgba(255,107,26,0.55)') + ';">'
            + '<div class="sec-head"><span>Account B · Primary Demo Target (' + esc(accB.login || '473214462') + ')</span><span class="pill ' + (accB.routing_ready ? 'pill-green' : '') + '">' + esc(accB.status || 'PRIMARY') + '</span></div>'
            + '<div style="font-size:11.5px;color:var(--muted);line-height:1.55;">Server: <strong>' + esc(accB.server || 'Exness-MT5Trial16') + '</strong> · Algo Trading: <strong style="color:' + (accB.algo_trading_on ? 'var(--green)' : 'var(--red)') + ';">' + (accB.algo_trading_on === true ? 'ON' : (accB.algo_trading_on === false ? 'OFF — Enable in MT5' : '--')) + '</strong><br>'
            + 'Balance: <strong style="color:#fff;">' + safeNum(accB.balance, 2) + '</strong> · Equity: <strong style="color:var(--green);">' + safeNum(accB.equity, 2) + '</strong> · Symbols: <strong>XAUUSDm=' + (accB.symbols_ready && accB.symbols_ready.XAUUSDm ? 'OK' : '--') + ', BTCUSDm=' + (accB.symbols_ready && accB.symbols_ready.BTCUSDm ? 'OK' : '--') + '</strong><br>'
            + 'Routed Engines (4): <span style="color:#86efac;">AMD_SMC · SR_SHIFT · EMA_PULL12 · TG_SIGNAL</span></div></div>';
        }}
      }} catch (e) {{}}

      try {{
        var p27 = STATE.promoted_270005_status || {{}};
        var e27 = (p27.engines && p27.engines['270005']) ? p27.engines['270005'] : {{}};
        var t4 = (STATE.top4_shadow_comparison && Array.isArray(STATE.top4_shadow_comparison.engines))
          ? STATE.top4_shadow_comparison.engines[0] : null;
        var t4c = (t4 && t4.capitals && t4.capitals['100']) ? t4.capitals['100'] : {{}};
        var d27 = t4c.daily || {{}};
        var w27 = t4c.weekly || {{}};
        var mode27 = String(p27.mode || 'DRY_RUN_LOG_ONLY').replace('_LOG_ONLY', '');
        var sig27 = (p27.signal_snapshot && p27.signal_snapshot.status) ? p27.signal_snapshot.status : (e27.signal_status || 'WAIT');

        function fmtPnl(v) {{
          var n = Number(v);
          if (!isFinite(n)) return '$0.00';
          return (n >= 0 ? '+$' : '-$') + Math.abs(n).toFixed(2);
        }}
        function clrPnl(v) {{
          var n = Number(v);
          if (!isFinite(n) || n === 0) return '#cbd5e1';
          return n > 0 ? 'var(--green)' : 'var(--red)';
        }}

        var d27Pnl = (d27.pnl_usd != null) ? Number(d27.pnl_usd) : 0.0;
        var d27Sl = (d27.sl != null) ? Number(d27.sl) : 0;
        var w27Pnl = (w27.pnl_usd != null) ? Number(w27.pnl_usd) : 0.0;
        var w27T = (w27.trades != null) ? Number(w27.trades) : 0;

        var accB = (STATE.dual_accounts && STATE.dual_accounts.account_b) ? STATE.dual_accounts.account_b : (STATE.account || {{}});
        var engArr = Array.isArray(STATE.engines) ? STATE.engines : [];
        var bDailyPnl = 0.0, bDailySl = 0, bWeeklyPnl = 0.0, bWeeklyT = 0;
        engArr.forEach(function (eng) {{
          bDailyPnl += Number(eng.today_net_pnl || 0);
          bDailySl += Number(eng.today_sl || 0);
          bWeeklyPnl += Number(eng.realized_pnl_7d != null ? eng.realized_pnl_7d : (eng.net_pnl || 0));
          bWeeklyT += Number(eng.closed_deals_7d != null ? eng.closed_deals_7d : (eng.total_trades || 0));
        }});
        var bBal = Number(accB.balance != null ? accB.balance : (STATE.account && STATE.account.balance));
        var bEq = Number(accB.equity != null ? accB.equity : (STATE.account && STATE.account.equity));
        var bBalTxt = isFinite(bBal) ? ('$' + bBal.toFixed(2)) : 'N/A';
        var bEqTxt = isFinite(bEq) ? ('$' + bEq.toFixed(2)) : bBalTxt;

        var qLeft = document.getElementById('qTickerLeft');
        var qRight = document.getElementById('qTickerRight');
        if (qLeft) {{
          qLeft.innerHTML =
            '<span style="color:var(--amber);font-weight:800;">270005 · XAUUSDm [H1] (' + esc(mode27) + ' · ' + esc(sig27) + ')</span>'
            + '<span>Daily Profit: <strong style="color:' + clrPnl(d27Pnl) + ';">' + esc(fmtPnl(d27Pnl)) + '</strong></span>'
            + '<span>Daily SL: <strong style="color:#fca5a5;">' + esc(d27Sl) + '</strong></span>'
            + '<span>Weekly P&amp;L: <strong style="color:' + clrPnl(w27Pnl) + ';">' + esc(fmtPnl(w27Pnl)) + '</strong> (' + esc(w27T) + 'T)</span>';
        }}
        if (qRight) {{
          qRight.innerHTML =
            '<span style="color:var(--green);font-weight:800;">ACCOUNT B (473214462)</span>'
            + '<span>Daily: <strong style="color:' + clrPnl(bDailyPnl) + ';">' + esc(fmtPnl(bDailyPnl)) + '</strong> (' + esc(bDailySl) + ' SL)</span>'
            + '<span>Weekly: <strong style="color:' + clrPnl(bWeeklyPnl) + ';">' + esc(fmtPnl(bWeeklyPnl)) + '</strong></span>'
            + '<span>Bal: <strong>' + esc(bBalTxt) + '</strong> · Eq: <strong>' + esc(bEqTxt) + '</strong></span>';
        }}

        // Hero KPI Tile (305-style large active AI signal/node readout; Account B $ stays in ticker/footer)
        var slbTot = (STATE.shadow_engines_leaderboard && STATE.shadow_engines_leaderboard.total) ? Number(STATE.shadow_engines_leaderboard.total) : 0;
        var totalClosed = engArr.reduce(function (acc, e) {{ return acc + Number(e.total_trades || e.closed_deals_7d || 0); }}, 0);
        var heroNodes = slbTot + totalClosed;
        var heroVal = document.getElementById('heroKpiValue');
        var heroSub = document.getElementById('heroKpiSub');
        if (heroVal) heroVal.textContent = String(heroNodes);
        if (heroSub) heroSub.textContent = slbTot + ' Shadow + ' + totalClosed + ' Live Trades · 6/6 LIVE';

        // Dense 21-tile (7x3) Quantitative Heatmap Matrix with distinct row sources & short ellipsis labels
        var hmEl = document.getElementById('quantHeatmapGrid');
        if (hmEl) {{
          var hmTiles = [];
          var shortEngName = function (nm) {{
            var u = String(nm || '').toUpperCase();
            if (u.indexOf('SR') !== -1) return 'SR';
            if (u.indexOf('EMA') !== -1) return 'EMA';
            if (u.indexOf('TG') !== -1) return 'TG';
            if (u.indexOf('AMD') !== -1) return 'AMD';
            return u.slice(0, 6);
          }};
          // Row 1 (7 tiles): Live Engines (SR, EMA, TG, AMD) + 270005 + Live Markets (XAU, BTC)
          var engOrder = ['SR_SHIFT', 'EMA_PULL12', 'TG_SIGNAL', 'AMD_SMC'];
          engOrder.forEach(function (key) {{
            var eng = engArr.find(function (e) {{ return String(e.engine || e.name || '').toUpperCase().indexOf(key.split('_')[0]) !== -1; }}) || {{ engine: key, net_pnl: 0 }};
            var np = Number(eng.net_pnl != null ? eng.net_pnl : eng.realized_pnl_7d || 0);
            var cls = np > 0 ? 'pos' : (np < 0 ? 'neg' : 'neu');
            hmTiles.push('<div class="q-hm-tile ' + cls + '" title="' + esc(eng.engine || key) + '"><span style="color:var(--muted);">' + esc(shortEngName(eng.engine || key)) + '</span><strong>' + esc(fmtPnl(np)) + '</strong></div>');
          }});
          hmTiles.push('<div class="q-hm-tile ' + (w27Pnl >= 0 ? 'pos' : 'neg') + '" title="270005 XAUUSDm H1 DRY_RUN"><span style="color:var(--muted);">270005</span><strong>' + esc(fmtPnl(w27Pnl)) + '</strong></div>');
          var mkts = Array.isArray(STATE.markets) ? STATE.markets : [];
          ['XAUUSDm', 'BTCUSDm'].forEach(function (sym) {{
            var m = mkts.find(function (x) {{ return String(x.symbol || '') === sym; }}) || {{ symbol: sym, d1_change_pct: 0, bid: null }};
            var chg = Number(m.d1_change_pct || 0);
            var cls = chg > 0 ? 'pos' : (chg < 0 ? 'neg' : 'neu');
            var lbl = sym.replace('USDm', '');
            hmTiles.push('<div class="q-hm-tile ' + cls + '" title="' + esc(sym) + '"><span style="color:var(--muted);">' + esc(lbl) + '</span><strong>' + esc(m.bid != null ? Number(m.bid).toFixed(0) : '--') + '</strong></div>');
          }});
          // Row 2 & Row 3 (14 tiles): Top 14 distinct Shadow / Backtest variants
          var shRows = (STATE.shadow_engines_leaderboard && Array.isArray(STATE.shadow_engines_leaderboard.rows)) ? STATE.shadow_engines_leaderboard.rows : [];
          shRows.slice(0, 14).forEach(function (r, idx) {{
            var sp = Number(r.net_pnl_usd || 0);
            var cls = sp > 0 ? 'pos' : (sp < 0 ? 'neg' : 'neu');
            var rawNm = String(r.name || ('SH#' + (idx + 1)));
            var shortNm = rawNm.replace('XAUUSDm_', 'X·').replace('USTECm_', 'N·').replace('BTCUSDm_', 'B·').replace('SESSION_RANGE_BO', 'SRBO').replace('SMC_SWEEP_REV', 'SMC').slice(0, 7);
            hmTiles.push('<div class="q-hm-tile ' + cls + '" title="' + esc(rawNm) + '"><span style="color:var(--muted);">' + esc(shortNm) + '</span><strong>' + esc(fmtPnl(sp)) + '</strong></div>');
          }});
          hmEl.innerHTML = hmTiles.slice(0, 21).join('');
        }}
        if (typeof window.drawQuantumPanels === 'function') window.drawQuantumPanels();

        document.getElementById('marketStrip').innerHTML = '';
      }} catch (e) {{}}

      try {{
        var us = STATE.ustec_shadow || {{}};
        var usEng = (us && typeof us.engines === 'object' && us.engines) ? us.engines : {{}};
        var usNy = (us && typeof us.ny_session_comparison === 'object' && us.ny_session_comparison) ? us.ny_session_comparison : {{}};
        var usUpdEl = document.getElementById('ustecShadowUpdated');
        var usWinEl = document.getElementById('ustecShadowWindow');
        var usBodyEl = document.getElementById('ustecShadowBody');
        if (usUpdEl) {{
          var ts = String(us.generated_at_utc || '').replace('T', ' ').slice(0, 16);
          usUpdEl.textContent = ts ? ('Updated: ' + ts + ' UTC') : 'Updated: --';
        }}
        if (usWinEl) {{
          var bw = us.backtest_window || {{}};
          usWinEl.textContent = bw.trading_days ? (bw.trading_days + 'd M5 · Isolated') : 'Daily Read-Only Shadow Log';
        }}
        if (usBodyEl) {{
          var order = ['SR_SHIFT', 'EMA_PULL12', 'AMD_SMC'];
          var hasAny = order.some(function (k) {{ return usEng[k] && typeof usEng[k] === 'object'; }});
          if (!hasAny) {{
            usBodyEl.innerHTML = '<div style="font-size:10.5px;color:var(--muted);">No USTECm shadow snapshot found yet.</div>';
          }} else {{
            var shortSess = function (s) {{
              var t = String(s || '--');
              if (t.indexOf('NY_OPEN') !== -1) return 'NY Open';
              if (t.indexOf('NY_AFTERNOON') !== -1) return 'NY Aft';
              if (t.indexOf('LONDON') !== -1) return 'London';
              if (t.indexOf('ASIA') !== -1) return 'Asia';
              return t.slice(0, 10);
            }};
            var rowsHtml = order.map(function (k) {{
              var e = usEng[k] || {{}};
              var nr = Number(e.net_r);
              var nrTxt = isFinite(nr) ? ((nr >= 0 ? '+' : '') + nr.toFixed(2) + 'R') : '--';
              var nrClr = isFinite(nr) ? (nr >= 0 ? 'var(--green)' : 'var(--red)') : 'var(--muted)';
              var wrTxt = (e.win_rate_pct != null && isFinite(Number(e.win_rate_pct))) ? (Number(e.win_rate_pct).toFixed(1) + '%') : '--';
              var ddTxt = (e.max_drawdown_r != null && isFinite(Number(e.max_drawdown_r))) ? (Number(e.max_drawdown_r).toFixed(2) + 'R') : '--';
              return '<tr>'
                + '<td><strong>' + esc(k) + '</strong></td>'
                + '<td>' + esc(e.total_trades != null ? e.total_trades : '--') + '</td>'
                + '<td>' + esc(wrTxt) + '</td>'
                + '<td style="color:' + nrClr + ';font-weight:700;">' + esc(nrTxt) + '</td>'
                + '<td>' + esc(ddTxt) + '</td>'
                + '<td style="color:var(--amber-soft);">' + esc(shortSess(e.best_session_gst)) + '</td>'
                + '</tr>';
            }}).join('');
            var nyLine = '';
            if (usNy.SR_SHIFT && usNy.SR_SHIFT.ny_only && usNy.EMA_PULL12 && usNy.EMA_PULL12.ny_only) {{
              var sNy = usNy.SR_SHIFT.ny_only;
              var eNy = usNy.EMA_PULL12.ny_only;
              var sR = Number(sNy.net_r);
              var eR = Number(eNy.net_r);
              nyLine = '<div class="ustec-ny-strip">'
                + '<strong style="color:var(--amber);">NY Only (17:30–23:30 GST):</strong> '
                + 'SR_SHIFT <strong>' + esc(sNy.trades) + 'T</strong> (<span style="color:' + (sR >= 0 ? 'var(--green)' : 'var(--red)') + ';font-weight:700;">' + (isFinite(sR) ? ((sR >= 0 ? '+' : '') + sR.toFixed(2) + 'R') : '--') + '</span>) · '
                + 'EMA_PULL12 <strong>' + esc(eNy.trades) + 'T</strong> (<span style="color:' + (eR >= 0 ? 'var(--green)' : 'var(--red)') + ';font-weight:700;">' + (isFinite(eR) ? ((eR >= 0 ? '+' : '') + eR.toFixed(2) + 'R') : '--') + '</span>)'
                + '</div>';
            }}
            var v100Html = '';
            var v100 = STATE.ustec_virtual_100 || {{}};
            if (v100 && v100.available) {{
              var vEq = Number(v100.virtual_equity_usd);
              var vDel = Number(v100.virtual_delta_usd);
              var vPct = Number(v100.virtual_delta_pct);
              var vClr = (isFinite(vDel) && vDel >= 0) ? 'var(--green)' : 'var(--red)';
              var vDelTxt = isFinite(vDel) ? ((vDel >= 0 ? '+$' : '-$') + Math.abs(vDel).toFixed(2) + (isFinite(vPct) ? (' (' + (vPct >= 0 ? '+' : '') + vPct.toFixed(1) + '%)') : '')) : '--';
              v100Html = '<div class="ustec-v100-box">'
                + '<div class="ustec-v100-head"><span>VIRTUAL $100 TRACKER · 0.05L</span><span>LOG ONLY · NO EXEC</span></div>'
                + '<div style="color:#D6D3D1;font-size:9.5px;margin-bottom:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="' + esc(v100.rules_summary || '') + '">' + esc(v100.candidate_id || 'USTECm_CAND_EMA12_NY_ONLY_RR20_STAG') + '</div>'
                + '<div class="ustec-v100-grid">'
                + '<span>Eq: <strong style="color:#fff;">$' + (isFinite(vEq) ? vEq.toFixed(2) : '--') + '</strong></span>'
                + '<span>Delta: <strong style="color:' + vClr + ';">' + esc(vDelTxt) + '</strong></span>'
                + '<span>WR: <strong>' + esc(v100.win_rate_pct != null ? Number(v100.win_rate_pct).toFixed(1) + '%' : '--') + '</strong> (' + esc(v100.oos_trades != null ? v100.oos_trades : '--') + 'T)</span>'
                + '<span>Max DD: <strong style="color:var(--amber);">$' + esc(v100.max_drawdown_usd != null ? Number(v100.max_drawdown_usd).toFixed(2) : '--') + '</strong> (' + esc(v100.max_drawdown_r != null ? Number(v100.max_drawdown_r).toFixed(2) + 'R' : '--') + ')</span>'
                + '</div></div>';
            }}
            usBodyEl.innerHTML =
              '<table class="ustec-tbl"><thead><tr><th>Engine</th><th>T</th><th>WR</th><th>Net R</th><th>DD</th><th>Best</th></tr></thead><tbody>'
              + rowsHtml + '</tbody></table>' + nyLine;
            var v100TabEl = document.getElementById('virtual100TabBody');
            if (v100TabEl) {{
              v100TabEl.innerHTML = v100Html || '<div style="font-size:10.5px;color:var(--muted);">No Virtual $100 tracker data available yet.</div>';
            }}
          }}
        }}
      }} catch (e) {{}}

      try {{
        var slb = STATE.shadow_engines_leaderboard || {{}};
        var slbRows = Array.isArray(slb.rows) ? slb.rows : [];
        var slbPill = document.getElementById('shadowLbCountPill');
        var slbRight = document.getElementById('shadowLbMetaRight');
        var slbBody = document.getElementById('shadowLbBody');
        if (slbPill) slbPill.textContent = (slb.total || slbRows.length) + ' ENGINES';
        if (slbRight) slbRight.textContent = (slb.mtf_pass || 0) + ' MTF · ' + (slb.active_shadow || 0) + ' Act · ' + (slb.quarantined || 0) + ' Quar';
        if (slbBody) {{
          if (!slbRows.length) {{
            slbBody.innerHTML = '<div style="padding:10px;font-size:10.5px;color:var(--muted);">No shadow/backtest reports discovered yet.</div>';
          }} else {{
            var trHtml = slbRows.map(function (r) {{
              var pnl = Number(r.net_pnl_usd);
              var pnlTxt = isFinite(pnl) ? ((pnl >= 0 ? '+$' : '-$') + Math.abs(pnl).toFixed(0)) : '--';
              var pnlClr = isFinite(pnl) ? (pnl >= 0 ? 'var(--green)' : 'var(--red)') : 'var(--muted)';
              var wrTxt = (r.win_rate_pct != null && isFinite(Number(r.win_rate_pct))) ? (Number(r.win_rate_pct).toFixed(0) + '%') : '--';
              var ddTxt = (r.max_dd_pct != null && isFinite(Number(r.max_dd_pct))) ? (Number(r.max_dd_pct).toFixed(1) + '%') : '--';
              var tpSl = (r.tp != null || r.sl != null) ? ((r.tp != null ? r.tp : '-') + '/' + (r.sl != null ? r.sl : '-')) : '--';
              var bCls = r.badge === 'MTF_PASS' ? 'badge-mtf-pass' : (r.badge === 'ACTIVE_SHADOW' ? 'badge-active-shadow' : 'badge-quarantined');
              var bTxt = r.badge === 'MTF_PASS' ? 'MTF_PASS' : (r.badge === 'ACTIVE_SHADOW' ? 'ACTIVE' : 'QUAR');
              return '<tr onclick="openShadowModal()" title="' + esc(r.name + ' · Source: ' + (r.source || '') + ' · RF: ' + (r.recovery_factor != null ? r.recovery_factor : '--') + ' · PosYr: ' + (r.positive_years_of_5 != null ? (r.positive_years_of_5 + '/5') : '--')) + '">'
                + '<td style="color:var(--amber);font-weight:800;">#' + esc(r.rank) + '</td>'
                + '<td><span class="shadow-lb-name">' + esc(r.name) + '</span></td>'
                + '<td>' + esc(tpSl) + '</td>'
                + '<td>' + esc(wrTxt) + '</td>'
                + '<td style="color:' + pnlClr + ';font-weight:700;">' + esc(pnlTxt) + '</td>'
                + '<td>' + esc(ddTxt) + '</td>'
                + '<td><span class="' + bCls + '" title="' + esc(r.badge) + '">' + esc(bTxt) + '</span></td>'
                + '</tr>';
            }}).join('');
            slbBody.innerHTML =
              '<table class="shadow-lb-tbl">'
              + '<colgroup><col style="width:9%"><col style="width:30%"><col style="width:13%"><col style="width:10%"><col style="width:13%"><col style="width:10%"><col style="width:15%"></colgroup>'
              + '<thead><tr><th>#</th><th>Engine</th><th>TP/SL</th><th>WR</th><th>P&amp;L</th><th>DD</th><th>Badge</th></tr></thead>'
              + '<tbody>' + trHtml + '</tbody></table>';
          }}
        }}
        if (typeof window.renderShadowModal === 'function') window.renderShadowModal();
      }} catch (e) {{}}

      var notesArr = STATE.notes || [];
      var countEl = document.getElementById('compactNoteCount');
      if (countEl) {{
        countEl.textContent = notesArr.length + ' real-data briefing notes, spoken TTS readout, and interactive Q&A ready.';
      }}
      var prevEl = document.getElementById('compactBriefPreview');
      if (prevEl && notesArr.length) {{
        prevEl.innerHTML = '<strong style="color:var(--amber);">' + esc(notesArr[0].title) + ':</strong> ' + esc(notesArr[0].summary);
      }}
      document.getElementById('notesList').innerHTML = notesArr.map(function (n) {{
        return '<article class="note-card' + (activeNoteId === n.id ? ' speaking' : '') + '" data-note-id="' + esc(n.id) + '">'
          + '<div class="note-top"><span class="note-kicker">' + esc(n.kicker) + '</span><span class="pill">' + esc(n.badge) + '</span></div>'
          + '<div class="note-title">🔊 ' + esc(n.title) + '</div>'
          + '<div class="note-body">' + esc(n.summary) + '</div></article>';
      }}).join('');
      document.querySelectorAll('.note-card').forEach(function (c) {{
        c.addEventListener('click', function () {{ isReadingAll = false; speakNoteById(this.getAttribute('data-note-id')); }});
      }});

      // View 2: Balance & Equity (with Daily P&L + safe '--' fallbacks)
      try {{
        document.getElementById('balanceKpis').innerHTML =
          '<div class="hero-kpi"><span>Demo Balance</span><strong>' + safeNum(acc.balance, 2) + ' ' + esc(acc.currency || '') + '</strong></div>'
          + '<div class="hero-kpi"><span>Live Equity</span><strong style="color:var(--green)">' + safeNum(acc.equity, 2) + '</strong></div>'
          + '<div class="hero-kpi"><span>Daily P&amp;L (Today)</span><strong style="color:' + (dailyPnlSum >= 0 ? 'var(--green)' : 'var(--red)') + '">' + (hasDailyPnl ? ((dailyPnlSum >= 0 ? '+' : '') + fmt(dailyPnlSum, 2)) : '--') + '</strong></div>'
          + '<div class="hero-kpi"><span>Free Margin</span><strong>' + safeNum(acc.margin_free, 2) + '</strong></div>'
          + '<div class="hero-kpi"><span>Floating P/L</span><strong style="color:' + ((fp || 0) >= 0 ? 'var(--green)' : 'var(--red)') + '">' + (fp != null ? ((fp >= 0 ? '+' : '') + fmt(fp, 2)) : '--') + '</strong></div>';
      }} catch (e) {{}}
      document.getElementById('equityChartWrap').innerHTML = buildEquitySvg(STATE.equity_curve || []);
      var posList = STATE.positions || [];
      document.getElementById('openPosCount').textContent = String(posList.length);
      document.getElementById('balOpenPositions').innerHTML = posList.length
        ? '<table><thead><tr><th>Ticket</th><th>Source</th><th>Symbol</th><th>Side</th><th>Entry</th><th>SL</th><th>TP</th><th>P/L</th></tr></thead><tbody>'
          + posList.map(function (p) {{
              return '<tr><td>' + esc(p.ticket) + '</td><td><code>' + esc(p.source) + '</code></td><td>' + esc(p.symbol) + '</td><td>' + esc(p.side)
                + '</td><td>' + fmt(p.price_open, 3) + '</td><td>' + fmt(p.stop_loss, 3) + '</td><td>' + fmt(p.take_profit, 3)
                + '</td><td style="color:' + (Number(p.profit || 0) >= 0 ? 'var(--green)' : 'var(--red)') + '">' + fmt(p.profit, 2) + '</td></tr>';
            }}).join('') + '</tbody></table>'
        : '<p style="color:var(--muted);font-size:12px;">No open Demo positions right now.</p>';
      var hist = STATE.trade_history || [];
      document.getElementById('balTransactions').innerHTML = hist.length
        ? '<table><thead><tr><th>Time</th><th>Source</th><th>Symbol</th><th>Side</th><th>Type</th><th>Price</th><th>Net P/L</th></tr></thead><tbody>'
          + hist.map(function (d) {{
              return '<tr><td>' + esc(String(d.time || '').slice(5, 16)) + '</td><td><code>' + esc(d.source) + '</code></td><td>' + esc(d.symbol) + '</td><td>' + esc(d.side)
                + '</td><td>' + esc(d.entry) + '</td><td>' + fmt(d.price, 3)
                + '</td><td style="color:' + (Number(d.profit || 0) >= 0 ? 'var(--green)' : 'var(--red)') + '">' + fmt(d.profit, 2) + '</td></tr>';
            }}).join('') + '</tbody></table>'
        : '<p style="color:var(--muted);font-size:12px;">No Demo transactions in the last 7 days.</p>';

      // View 3: 4-Box Grid (Today vs Total + Clickable for Date-Wise Drill-Down)
      try {{
        document.getElementById('fourBoxGrid').innerHTML = engList.map(function (b) {{
          var wr = (b.win_rate_pct != null && isFinite(Number(b.win_rate_pct))) ? (Number(b.win_rate_pct).toFixed(1) + '%') : '--';
          var net = Number(b.floating_pnl || 0) + Number(b.realized_pnl || 0);
          var tdT = Number(b.today_trades || 0);
          var tdTp = Number(b.today_tp || 0);
          var tdSl = Number(b.today_sl || 0);
          var trs = (b.trades || []).map(function (t) {{
            return '<tr><td>' + esc(t.date || String(t.time || '').slice(0, 10)) + '</td><td>' + esc(t.symbol) + '</td><td>' + esc(t.side) + '</td><td><strong>' + esc(t.status) + '</strong></td><td>' + fmt(t.entry, 3) + '</td><td>' + fmt(t.stop_loss, 3) + '</td><td>' + fmt(t.take_profit, 3) + '</td><td style="color:' + (Number(t.profit || 0) >= 0 ? 'var(--green)' : 'var(--red)') + '">' + fmt(t.profit, 2) + '</td></tr>';
          }}).join('');
          return '<article class="holo-panel box-card">'
            + '<div class="sec-head box-head-click" data-source="' + esc(b.source) + '" style="cursor:pointer;"><span>' + esc(b.engine) + ' · Magic ' + esc(b.magic) + ' <small style="color:var(--amber);">(History ↗)</small></span><span class="pill ' + (b.runner_active ? 'pill-green' : '') + '">' + (b.runner_active ? esc(b.run_mode) : 'IDLE') + '</span></div>'
            + '<div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:11px;margin:0 0 8px 0;">'
            + '<span class="pill pill-green">Today: ' + esc(tdT) + 'T • ' + esc(tdTp) + ' TP • ' + esc(tdSl) + ' SL</span>'
            + '<span class="pill">Total: ' + esc(b.tp_hits != null ? b.tp_hits : '--') + ' TP • ' + esc(b.sl_hits != null ? b.sl_hits : '--') + ' SL · WR ' + esc(wr) + ' · P/L ' + (isFinite(net) ? ((net >= 0 ? '+' : '') + fmt(net, 2)) : '--') + '</span></div>'
            + '<div class="scroll-box">' + (trs ? '<table><thead><tr><th>Date</th><th>Sym</th><th>Side</th><th>Status</th><th>Entry</th><th>SL</th><th>TP</th><th>P/L</th></tr></thead><tbody>' + trs + '</tbody></table>' : '<p style="color:var(--muted);font-size:11px;margin:6px 0;">No Demo trades taken by this engine yet (last 7d).</p>') + '</div></article>';
        }}).join('');
        document.querySelectorAll('.box-head-click').forEach(function (el) {{
          el.addEventListener('click', function () {{ openEngineModal(this.getAttribute('data-source')); }});
        }});
      }} catch (e) {{}}

      // View 4: Backtest & 7 Self-Learner Diagnostics
      document.getElementById('labStatusPill').textContent = String(res.status || 'IDLE').toUpperCase();
      var mods = res.module_cards || [];
      document.getElementById('selfLearnerGrid').innerHTML =
        '<div class="mod-grid">'
        + (mods.length ? mods.map(function (m) {{
            return '<div class="mod-chip"><strong style="color:var(--amber)">' + esc(m.module) + '</strong> <span class="pill pill-green" style="font-size:9px;padding:1px 6px;">' + esc(m.status) + '</span><div style="color:var(--muted);margin-top:4px;">' + esc(m.summary) + '</div></div>';
          }}).join('') : '<div class="mod-chip" style="grid-column:span 2;color:var(--muted);">No completed Research Lab modules yet.</div>')
        + '</div>'
        + ((res.gap_modules || []).length ? '<div style="margin-top:8px;font-size:11px;color:var(--amber-soft);">Data Gaps: <code>' + esc(res.gap_modules.join(', ')) + '</code></div>' : '');

      var bt = STATE.backtest || {{}};
      var bts = bt.by_strategy || {{}};
      var btRows = Object.keys(bts).map(function (k) {{
        var v = bts[k];
        return '<tr><td><strong>' + esc(k) + '</strong></td><td>' + esc(v.trades) + '</td><td style="color:var(--green)">' + esc(v.tp) + '</td><td style="color:var(--red)">' + esc(v.sl) + '</td><td>' + esc(v.wr_pct) + '%</td><td style="color:' + (Number(v.net_r) >= 0 ? 'var(--green)' : 'var(--red)') + '">' + fmt(v.net_r, 2) + 'R</td></tr>';
      }}).join('');
      document.getElementById('backtestTableWrap').innerHTML = btRows
        ? '<table><thead><tr><th>Strategy</th><th>Trades</th><th>TP</th><th>SL</th><th>WR%</th><th>Net R</th></tr></thead><tbody>' + btRows + '</tbody></table>'
        : '<p style="color:var(--muted);font-size:12px;">No saved backtest CSV metrics.</p>';

      var bk = STATE.briefing_knowledge || {{}};
      var fpEl = document.getElementById('briefFeedPill');
      if (fpEl) {{
        fpEl.textContent = 'AUTO-FEED · ' + (bk.total_snapshots || 0) + ' SNAPSHOTS (' + esc(bk.briefing_period || '—') + ')';
      }}
      var mc = STATE.market_context || {{}};
      var mcSyms = mc.symbols || [];
      var labLvlEl = document.getElementById('labLevelsHeatmapWrap');
      if (labLvlEl) {{
        labLvlEl.innerHTML = mcSyms.length
          ? '<div style="font-size:10px;color:var(--amber-soft);margin-bottom:8px;">' + esc(mc.liquidity_data_basis || '') + '</div>'
            + mcSyms.map(function (s) {{
                var sess = s.sessions || {{}};
                var rRows = (s.resistance_zones || []).map(function (z) {{
                  return '<span class="pill" style="border-color:rgba(239,68,68,0.45);color:#FCA5A5;">R ' + esc(z.timeframe) + ' ' + esc(z.zone_low) + '–' + esc(z.zone_high) + ' (' + esc(z.distance_pct) + '%)</span>';
                }}).join(' ');
                var sRows = (s.support_zones || []).map(function (z) {{
                  return '<span class="pill" style="border-color:rgba(34,197,94,0.45);color:#86EFAC;">S ' + esc(z.timeframe) + ' ' + esc(z.zone_low) + '–' + esc(z.zone_high) + ' (' + esc(z.distance_pct) + '%)</span>';
                }}).join(' ');
                var lRows = (s.liquidity_heatmap || []).map(function (p) {{
                  var col = p.side === 'BUY_SIDE' ? 'var(--amber)' : 'var(--green)';
                  return '<tr><td><strong style="color:' + col + '">' + esc(p.side) + '</strong></td><td><strong>' + esc(p.price) + '</strong></td><td>' + esc(p.intensity) + '</td><td>' + esc((p.sources || []).join(', ')) + '</td><td>' + esc(p.distance_pct) + '%</td></tr>';
                }}).join('');
                return '<div class="mod-chip" style="margin-bottom:8px;">'
                  + '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;"><strong style="color:#fff;font-size:12px;">' + esc(s.symbol) + ' · ' + esc(s.price) + '</strong><span style="color:var(--muted);font-size:10px;">Day: ' + esc(s.day_low) + '–' + esc(s.day_high) + ' · PD: ' + esc(s.pdl) + '–' + esc(s.pdh) + '</span></div>'
                  + '<div style="font-size:10px;color:var(--muted);margin-bottom:5px;">Sessions — Asia: ' + esc((sess.asia || {{}}).low || '—') + '–' + esc((sess.asia || {{}}).high || '—') + ' · London: ' + esc((sess.london || {{}}).low || '—') + '–' + esc((sess.london || {{}}).high || '—') + ' · NY: ' + esc((sess.new_york || {{}}).low || '—') + '–' + esc((sess.new_york || {{}}).high || '—') + '</div>'
                  + '<div style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px;">' + rRows + ' ' + sRows + '</div>'
                  + (lRows ? '<table><thead><tr><th>Pool</th><th>Price</th><th>Heat</th><th>Cluster Sources</th><th>Dist</th></tr></thead><tbody>' + lRows + '</tbody></table>' : '')
                  + '</div>';
              }}).join('')
          : '<p style="color:var(--muted);font-size:12px;">Awaiting MT5 bars for Key Levels &amp; Liquidity Heatmap.</p>';
      }}

      var decs = STATE.recent_decisions || [];
      document.getElementById('labDecisionsWrap').innerHTML = decs.length
        ? '<table><thead><tr><th>Time</th><th>Symbol</th><th>Engine</th><th>Magic</th><th>Status</th><th>Message</th></tr></thead><tbody>'
          + decs.map(function (d) {{
              return '<tr><td>' + esc(String(d.time || '').slice(5, 19)) + '</td><td>' + esc(d.symbol) + '</td><td>' + esc(d.engine) + '</td><td><code>' + esc(d.magic || '—') + '</code></td><td><strong>' + esc(d.status) + '</strong></td><td>' + esc(String(d.message || '').slice(0, 80)) + '</td></tr>';
            }}).join('') + '</tbody></table>'
        : '<p style="color:var(--muted);font-size:12px;">No manager decisions recorded yet.</p>';

      document.getElementById('clockUtc').textContent = 'UTC ' + String(STATE.generated_at_utc || '').slice(11, 19);
      if (openModalSource) openEngineModal(openModalSource);
    }}

    renderAll();

    window.setInterval(function () {{
      fetch('/api/command-deck', {{ cache: 'no-store' }})
        .then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (d) {{ if (d) {{ STATE = d; renderAll(); }} }})
        .catch(function () {{}});
    }}, 10000);

    // =========================================================================
    // REAL-TIME LIVE MT5 CHART (M1/M5/M15/H1) + OPTIONAL VOICE TUTOR OVERLAY
    // =========================================================================
    var TUTOR = {{
      symbol: 'XAUUSDm',
      timeframe: 'M5',
      data: null,
      stepIdx: 0,
      playingLesson: false,
      tutorOverlayActive: false,
      panelOpen: false,
      overlays: {{ levels: true, sr: true, liq: false, trades: true }},
      userBarCount: 68,
      animStart: performance.now(),
      cam: {{ minP: null, maxP: null, barCount: 68 }},
      targetCam: {{ minP: null, maxP: null, barCount: 68 }},
      mouse: null,
      rafStarted: false,
      streamTimer: null,
      inFlight: false
    }};

    function setTutorPill(txt) {{
      var el = document.getElementById('tutorStepPill');
      if (el) el.textContent = txt;
    }}

    function computeAutoPriceBounds(candles, barCount, extraPrices) {{
      if (!candles || !candles.length) return {{ minP: 0, maxP: 1 }};
      var slice = candles.slice(Math.max(0, candles.length - barCount));
      var lo = Infinity, hi = -Infinity;
      slice.forEach(function (c) {{
        if (c.low < lo) lo = c.low;
        if (c.high > hi) hi = c.high;
      }});
      (extraPrices || []).forEach(function (p) {{
        if (typeof p === 'number' && !isNaN(p)) {{
          if (p < lo) lo = p;
          if (p > hi) hi = p;
        }}
      }});
      var pad = Math.max((hi - lo) * 0.12, hi * 0.0008);
      return {{ minP: lo - pad, maxP: hi + pad }};
    }}

    function updateLiveCameraFromData() {{
      if (!TUTOR.data) return;
      var candles = TUTOR.data.candles || [];
      if (TUTOR.tutorOverlayActive) {{
        applyTutorStepCamera(TUTOR.stepIdx);
        return;
      }}
      var bw = Math.min(Math.max(TUTOR.userBarCount, 24), Math.max(candles.length, 24));
      var extras = [TUTOR.data.bid, TUTOR.data.ask];
      var bounds = computeAutoPriceBounds(candles, bw, extras);
      TUTOR.targetCam = {{ minP: bounds.minP, maxP: bounds.maxP, barCount: bw }};
      if (TUTOR.cam.minP === null) {{
        TUTOR.cam = {{ minP: bounds.minP, maxP: bounds.maxP, barCount: bw }};
      }}
    }}

    function applyTutorStepCamera(idx) {{
      if (!TUTOR.data) return;
      var steps = TUTOR.data.tutor_steps || [];
      var st = steps[idx];
      if (!st) return;
      var candles = TUTOR.data.candles || [];
      var bw = Math.min(Math.max(st.bar_window || 56, 24), Math.max(candles.length, 24));
      var autoB = computeAutoPriceBounds(candles, bw, [TUTOR.data.bid, TUTOR.data.ask]);
      var f = st.focus || {{}};
      var minP = (typeof f.min_price === 'number') ? Math.min(f.min_price, autoB.minP) : autoB.minP;
      var maxP = (typeof f.max_price === 'number') ? Math.max(f.max_price, autoB.maxP) : autoB.maxP;
      if (maxP <= minP) {{ maxP = minP + 10; }}
      TUTOR.targetCam = {{ minP: minP, maxP: maxP, barCount: bw }};
      if (TUTOR.cam.minP === null) {{
        TUTOR.cam = {{ minP: minP, maxP: maxP, barCount: bw }};
      }}
      TUTOR.animStart = performance.now();
    }}

    function renderTutorStepsPanel() {{
      if (!TUTOR.data) return;
      var bidTxt = TUTOR.data.bid != null ? Number(TUTOR.data.bid).toFixed(2) : '—';
      var askTxt = TUTOR.data.ask != null ? Number(TUTOR.data.ask).toFixed(2) : '—';
      var sprTxt = TUTOR.data.spread != null ? (' · Spr ' + Number(TUTOR.data.spread).toFixed(2)) : '';
      var baEl = document.getElementById('liveBidAskPill');
      if (baEl) baEl.textContent = 'Bid ' + bidTxt + ' / Ask ' + askTxt + sprTxt;
      var tickT = TUTOR.data.tick_time_utc || String(TUTOR.data.generated_at_utc || '').slice(11, 19);
      document.getElementById('tutorHudLeft').textContent = '● LIVE MT5 · ' + TUTOR.symbol + ' · ' + TUTOR.timeframe + ' · ' + tickT;

      var listEl = document.getElementById('tutorStepsList');
      if (!listEl) return;
      var steps = TUTOR.data.tutor_steps || [];
      listEl.innerHTML = steps.map(function (st, idx) {{
        return '<article class="tutor-step-card' + (TUTOR.tutorOverlayActive && idx === TUTOR.stepIdx ? ' active' : '') + '" data-tidx="' + idx + '">'
          + '<div class="note-top"><span class="note-kicker">STEP ' + st.step_num + ' · ' + esc(st.kicker) + '</span>'
          + '<span class="pill" style="font-size:9px;padding:1px 6px;">' + (TUTOR.tutorOverlayActive && idx === TUTOR.stepIdx ? 'SPEAKING' : 'CLICK') + '</span></div>'
          + '<div class="note-title">' + esc(st.title) + '</div></article>';
      }}).join('');
      listEl.querySelectorAll('.tutor-step-card').forEach(function (card) {{
        card.addEventListener('click', function () {{
          TUTOR.playingLesson = false;
          TUTOR.tutorOverlayActive = true;
          goToTutorStep(Number(this.getAttribute('data-tidx')), true);
        }});
      }});
      var activeSt = steps[TUTOR.stepIdx];
      if (activeSt && TUTOR.tutorOverlayActive) {{
        document.getElementById('tutorCaption').textContent = activeSt.narration || '';
        document.getElementById('tutorProgressFill').style.width = (((TUTOR.stepIdx + 1) / Math.max(steps.length, 1)) * 100) + '%';
      }}
    }}

    function goToTutorStep(idx, speakNow) {{
      if (!TUTOR.data) return;
      var steps = TUTOR.data.tutor_steps || [];
      if (!steps.length) return;
      TUTOR.tutorOverlayActive = true;
      TUTOR.stepIdx = Math.max(0, Math.min(idx, steps.length - 1));
      applyTutorStepCamera(TUTOR.stepIdx);
      renderTutorStepsPanel();
      if (speakNow) {{
        var st = steps[TUTOR.stepIdx];
        setTutorPill('STEP ' + (TUTOR.stepIdx + 1) + ' / ' + steps.length + ' · SPEAKING');
        speakText(st.narration || st.title, function () {{
          if (TUTOR.playingLesson) {{
            if (TUTOR.stepIdx + 1 < steps.length) {{
              goToTutorStep(TUTOR.stepIdx + 1, true);
            }} else {{
              TUTOR.playingLesson = false;
              TUTOR.tutorOverlayActive = false;
              updateLiveCameraFromData();
              setTutorPill('COMPLETE · LIVE');
              syncBriefingToResearchLab('chart_tutor_lesson');
            }}
          }} else {{
            setTutorPill('STEP ' + (TUTOR.stepIdx + 1) + ' / ' + steps.length + ' · LIVE');
          }}
        }});
      }}
    }}

    function fetchLiveChartData(resetCamera) {{
      if (TUTOR.inFlight && !resetCamera) return;
      TUTOR.inFlight = true;
      var url = '/api/chart-tutor?symbol=' + encodeURIComponent(TUTOR.symbol) + '&tf=' + encodeURIComponent(TUTOR.timeframe);
      fetch(url, {{ cache: 'no-store' }})
        .then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (d) {{
          TUTOR.inFlight = false;
          if (!d) return;
          TUTOR.data = d;
          if (resetCamera) {{
            TUTOR.cam.minP = null;
            TUTOR.animStart = performance.now();
          }}
          updateLiveCameraFromData();
          renderTutorStepsPanel();
          startTutorLoop();
        }})
        .catch(function () {{ TUTOR.inFlight = false; }});
    }}

    function loadTutorSymbol(sym, tf) {{
      TUTOR.symbol = sym || TUTOR.symbol;
      TUTOR.timeframe = tf || TUTOR.timeframe;
      document.getElementById('tutorSymXau').className = 'btn' + (TUTOR.symbol === 'XAUUSDm' ? ' btn-orange' : '');
      document.getElementById('tutorSymBtc').className = 'btn' + (TUTOR.symbol === 'BTCUSDm' ? ' btn-orange' : '');
      document.querySelectorAll('.tf-btn').forEach(function (b) {{
        b.className = 'btn tf-btn' + (b.getAttribute('data-tf') === TUTOR.timeframe ? ' btn-orange' : '');
      }});
      fetchLiveChartData(true);
    }}

    function ensureTutorLoaded() {{
      if (!TUTOR.data) loadTutorSymbol(TUTOR.symbol, TUTOR.timeframe);
      else {{ fetchLiveChartData(false); startTutorLoop(); }}
      if (!TUTOR.streamTimer) {{
        TUTOR.streamTimer = window.setInterval(function () {{
          if (activeView === 'tutor') fetchLiveChartData(false);
        }}, 1500);
      }}
    }}

    document.getElementById('tutorSymXau').addEventListener('click', function () {{ loadTutorSymbol('XAUUSDm', TUTOR.timeframe); }});
    document.getElementById('tutorSymBtc').addEventListener('click', function () {{ loadTutorSymbol('BTCUSDm', TUTOR.timeframe); }});
    document.querySelectorAll('.tf-btn').forEach(function (btn) {{
      btn.addEventListener('click', function () {{
        loadTutorSymbol(TUTOR.symbol, this.getAttribute('data-tf'));
      }});
    }});

    function bindOverlayToggle(btnId, key) {{
      var el = document.getElementById(btnId);
      if (!el) return;
      el.addEventListener('click', function () {{
        TUTOR.overlays[key] = !TUTOR.overlays[key];
        el.classList.toggle('active', TUTOR.overlays[key]);
      }});
    }}
    bindOverlayToggle('ovLevels', 'levels');
    bindOverlayToggle('ovSR', 'sr');
    bindOverlayToggle('ovLiq', 'liq');
    bindOverlayToggle('ovTrades', 'trades');

    document.getElementById('tutorTogglePanelBtn').addEventListener('click', function () {{
      TUTOR.panelOpen = !TUTOR.panelOpen;
      document.getElementById('tutorStage').classList.toggle('full-chart', !TUTOR.panelOpen);
      this.textContent = TUTOR.panelOpen ? '✕ Hide Tutor' : '🎓 Voice Tutor';
    }});

    document.getElementById('tutorPlayBtn').addEventListener('click', function () {{
      if (!TUTOR.data) {{ loadTutorSymbol(TUTOR.symbol, TUTOR.timeframe); return; }}
      TUTOR.playingLesson = true;
      TUTOR.tutorOverlayActive = true;
      syncBriefingToResearchLab('chart_tutor_lesson');
      goToTutorStep(0, true);
    }});
    document.getElementById('tutorPauseBtn').addEventListener('click', function () {{
      if (!('speechSynthesis' in window)) return;
      if (window.speechSynthesis.paused) {{ window.speechSynthesis.resume(); setTutorPill('SPEAKING'); }}
      else if (window.speechSynthesis.speaking) {{ window.speechSynthesis.pause(); setTutorPill('PAUSED'); }}
      else {{ TUTOR.playingLesson = true; goToTutorStep(TUTOR.stepIdx, true); }}
    }});
    document.getElementById('tutorPrevBtn').addEventListener('click', function () {{ TUTOR.playingLesson = false; goToTutorStep(TUTOR.stepIdx - 1, true); }});
    document.getElementById('tutorNextBtn').addEventListener('click', function () {{ TUTOR.playingLesson = false; goToTutorStep(TUTOR.stepIdx + 1, true); }});
    document.getElementById('tutorReplayBtn').addEventListener('click', function () {{ TUTOR.playingLesson = false; goToTutorStep(TUTOR.stepIdx, true); }});
    document.getElementById('tutorStopBtn').addEventListener('click', function () {{
      TUTOR.playingLesson = false;
      TUTOR.tutorOverlayActive = false;
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
      updateLiveCameraFromData();
      setTutorPill('LIVE CHART');
    }});
    document.getElementById('tutorSaveBtn').addEventListener('click', function () {{
      syncBriefingToResearchLab('chart_tutor_lesson');
      setTutorPill('SAVED TO LAB ✓');
    }});

    var tutorCanvas = document.getElementById('tutorCanvas');
    tutorCanvas.addEventListener('mousemove', function (e) {{
      var rect = tutorCanvas.getBoundingClientRect();
      TUTOR.mouse = {{ x: e.clientX - rect.left, y: e.clientY - rect.top }};
    }});
    tutorCanvas.addEventListener('mouseleave', function () {{ TUTOR.mouse = null; }});
    tutorCanvas.addEventListener('wheel', function (e) {{
      e.preventDefault();
      var delta = e.deltaY > 0 ? 8 : -8;
      TUTOR.userBarCount = Math.max(24, Math.min(100, TUTOR.userBarCount + delta));
      TUTOR.tutorOverlayActive = false;
      updateLiveCameraFromData();
    }}, {{ passive: false }});

    function drawTutorFrame(now) {{
      if (activeView !== 'tutor' || !TUTOR.data) {{
        requestAnimationFrame(drawTutorFrame);
        return;
      }}
      var dpr = window.devicePixelRatio || 1;
      var w = tutorCanvas.clientWidth || 800;
      var h = tutorCanvas.clientHeight || 420;
      if (tutorCanvas.width !== Math.round(w * dpr) || tutorCanvas.height !== Math.round(h * dpr)) {{
        tutorCanvas.width = Math.round(w * dpr);
        tutorCanvas.height = Math.round(h * dpr);
      }}
      var ctx = tutorCanvas.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      var lerp = 0.14;
      TUTOR.cam.minP += (TUTOR.targetCam.minP - TUTOR.cam.minP) * lerp;
      TUTOR.cam.maxP += (TUTOR.targetCam.maxP - TUTOR.cam.maxP) * lerp;
      TUTOR.cam.barCount += (TUTOR.targetCam.barCount - TUTOR.cam.barCount) * lerp;

      var padL = 14, padR = 82, padT = 44, padB = 26;
      var plotW = Math.max(w - padL - padR, 80);
      var plotH = Math.max(h - padT - padB, 80);
      var minP = TUTOR.cam.minP, maxP = TUTOR.cam.maxP;
      var pSpan = Math.max(maxP - minP, 0.0001);
      function yOf(p) {{ return padT + (1 - (p - minP) / pSpan) * plotH; }}

      // Grid & Right Price Axis
      ctx.strokeStyle = 'rgba(255, 140, 66, 0.09)';
      ctx.lineWidth = 1;
      ctx.fillStyle = '#9E8D83';
      ctx.font = '10px system-ui, sans-serif';
      for (var g = 0; g <= 5; g++) {{
        var gy = padT + (g / 5) * plotH;
        var gp = maxP - (g / 5) * pSpan;
        ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(w - padR, gy); ctx.stroke();
        ctx.fillText(gp.toFixed(2), w - padR + 6, gy + 3);
      }}

      var candles = TUTOR.data.candles || [];
      var visCount = Math.max(12, Math.round(TUTOR.cam.barCount));
      var slice = candles.slice(Math.max(0, candles.length - visCount));
      var stepX = plotW / Math.max(slice.length + 1, 2);
      var bodyW = Math.max(2, Math.min(stepX * 0.66, 13));

      // Draw Streaming Real-Time MT5 Candlesticks
      slice.forEach(function (c, i) {{
        var cx = padL + (i + 0.5) * stepX;
        var bull = c.close >= c.open;
        var col = bull ? '#22C55E' : '#EF4444';
        var isLiveBar = (i === slice.length - 1);
        ctx.save();
        if (isLiveBar) {{
          ctx.shadowColor = col;
          ctx.shadowBlur = 10;
        }}
        ctx.strokeStyle = col;
        ctx.lineWidth = isLiveBar ? 1.6 : 1.2;
        ctx.beginPath();
        ctx.moveTo(cx, yOf(c.high));
        ctx.lineTo(cx, yOf(c.low));
        ctx.stroke();
        var topY = yOf(Math.max(c.open, c.close));
        var botY = yOf(Math.min(c.open, c.close));
        ctx.fillStyle = col;
        ctx.fillRect(cx - bodyW / 2, topY, bodyW, Math.max(1.8, botY - topY));
        ctx.restore();
        if (i % Math.max(1, Math.floor(slice.length / 7)) === 0 || isLiveBar) {{
          ctx.fillStyle = isLiveBar ? '#FFB37A' : '#9E8D83';
          ctx.fillText(c.label || '', cx - 16, h - 8);
        }}
      }});

      var elapsed = (now - TUTOR.animStart) / 1000.0;
      var drawProg = TUTOR.tutorOverlayActive ? Math.min(1, elapsed / 0.65) : 1.0;
      var pulse = 0.5 + 0.5 * Math.sin(now / 260);
      var st = (TUTOR.data.tutor_steps || [])[TUTOR.stepIdx] || {{ layers: [] }};
      var stLayers = st.layers || [];
      var mc = TUTOR.data.market_context || {{}};

      function drawGlowingLine(price, label, color, dashed) {{
        if (typeof price !== 'number') return;
        var y = yOf(price);
        if (y < padT - 10 || y > h - padB + 10) return;
        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.4;
        ctx.shadowColor = color;
        ctx.shadowBlur = 7;
        if (dashed) ctx.setLineDash([6, 4]);
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(padL + plotW * drawProg, y);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = 'rgba(13, 10, 9, 0.88)';
        ctx.fillRect(padL + 6, y - 16, Math.min(220, label.length * 6.4 + 14), 15);
        ctx.fillStyle = color;
        ctx.font = 'bold 10px system-ui, sans-serif';
        ctx.fillText(label, padL + 11, y - 5);
        ctx.restore();
      }}

      function drawShadedZone(zLow, zHigh, label, fillRgba, borderCol) {{
        if (typeof zLow !== 'number' || typeof zHigh !== 'number') return;
        var y1 = yOf(Math.max(zLow, zHigh));
        var y2 = yOf(Math.min(zLow, zHigh));
        if (y2 < padT || y1 > h - padB) return;
        var zh = Math.max(8, y2 - y1);
        ctx.save();
        ctx.fillStyle = fillRgba;
        ctx.fillRect(padL, y1, plotW * drawProg, zh);
        ctx.strokeStyle = borderCol;
        ctx.lineWidth = 1.1;
        ctx.strokeRect(padL, y1, plotW * drawProg, zh);
        ctx.fillStyle = borderCol;
        ctx.font = 'bold 10px system-ui, sans-serif';
        ctx.fillText(label, padL + 10, y1 + 12);
        ctx.restore();
      }}

      var showExtremes = TUTOR.overlays.levels || (TUTOR.tutorOverlayActive && stLayers.indexOf('extremes') !== -1);
      var showRes = TUTOR.overlays.sr || (TUTOR.tutorOverlayActive && stLayers.indexOf('resistance') !== -1);
      var showSup = TUTOR.overlays.sr || (TUTOR.tutorOverlayActive && stLayers.indexOf('support') !== -1);
      var showLiq = TUTOR.overlays.liq || (TUTOR.tutorOverlayActive && stLayers.indexOf('liquidity') !== -1);
      var showTrades = TUTOR.overlays.trades || (TUTOR.tutorOverlayActive && stLayers.indexOf('trades') !== -1);

      if (showExtremes) {{
        drawGlowingLine(mc.day_high, 'TODAY HIGH ' + mc.day_high, '#FF8C42', false);
        drawGlowingLine(mc.day_low, 'TODAY LOW ' + mc.day_low, '#22C55E', false);
        drawGlowingLine(mc.pdh, 'PDH ' + mc.pdh, '#FFB37A', true);
        drawGlowingLine(mc.pdl, 'PDL ' + mc.pdl, '#86EFAC', true);
      }}
      if (showRes) {{
        (mc.resistance_zones || []).forEach(function (z) {{
          drawShadedZone(z.zone_low, z.zone_high, 'RES ' + z.timeframe + ' ' + z.zone_low + '–' + z.zone_high + ' (' + z.touches + 'x)', 'rgba(239, 68, 68, 0.14)', '#FCA5A5');
        }});
      }}
      if (showSup) {{
        (mc.support_zones || []).forEach(function (z) {{
          drawShadedZone(z.zone_low, z.zone_high, 'SUP ' + z.timeframe + ' ' + z.zone_low + '–' + z.zone_high + ' (' + z.touches + 'x)', 'rgba(34, 197, 94, 0.14)', '#86EFAC');
        }});
      }}
      if (showLiq) {{
        (mc.liquidity_heatmap || []).forEach(function (p) {{
          var isBsl = p.side === 'BUY_SIDE';
          var y = yOf(p.price);
          if (y < padT || y > h - padB) return;
          var bandH = p.intensity === 'HIGH' ? 13 : 9;
          var grad = ctx.createLinearGradient(padL, y, w - padR, y);
          var cStr = isBsl ? '255, 107, 26' : '34, 197, 94';
          grad.addColorStop(0, 'rgba(' + cStr + ', 0.04)');
          grad.addColorStop(0.65, 'rgba(' + cStr + ', ' + (0.22 + 0.12 * pulse).toFixed(2) + ')');
          grad.addColorStop(1, 'rgba(' + cStr + ', 0.45)');
          ctx.fillStyle = grad;
          ctx.fillRect(padL, y - bandH / 2, plotW * drawProg, bandH);
          ctx.fillStyle = isBsl ? '#FFD2A6' : '#BBF7D0';
          ctx.font = 'bold 10px system-ui, sans-serif';
          ctx.fillText(p.side + ' ' + p.price + ' [' + p.intensity + ']', padL + plotW * 0.42, y + 3);
        }});
      }}
      if (showTrades) {{
        (TUTOR.data.trades || []).slice(0, 3).forEach(function (t) {{
          if (typeof t.entry === 'number') drawGlowingLine(t.entry, (t.engine || 'ENGINE') + ' ' + (t.side || '') + ' ENTRY ' + t.entry, '#38BDF8', false);
          if (typeof t.stop_loss === 'number') drawGlowingLine(t.stop_loss, 'SL ' + t.stop_loss, '#EF4444', true);
          if (typeof t.take_profit === 'number') drawGlowingLine(t.take_profit, 'TP ' + t.take_profit, '#22C55E', true);
        }});
      }}

      // Live Real-Time Bid & Ask Lines + Right-Axis Price Tags
      var bidP = TUTOR.data.bid;
      var askP = TUTOR.data.ask;
      if (typeof askP === 'number') {{
        var ay = yOf(askP);
        if (ay >= padT && ay <= h - padB) {{
          ctx.save();
          ctx.strokeStyle = 'rgba(34, 197, 94, 0.72)';
          ctx.lineWidth = 1;
          ctx.setLineDash([3, 3]);
          ctx.beginPath(); ctx.moveTo(padL, ay); ctx.lineTo(w - padR, ay); ctx.stroke();
          ctx.restore();
        }}
      }}
      if (typeof bidP === 'number') {{
        var by = yOf(bidP);
        if (by >= padT && by <= h - padB) {{
          ctx.save();
          ctx.strokeStyle = '#FF6B1A';
          ctx.lineWidth = 1.5;
          ctx.setLineDash([5, 3]);
          ctx.beginPath(); ctx.moveTo(padL, by); ctx.lineTo(w - padR, by); ctx.stroke();
          ctx.setLineDash([]);
          ctx.fillStyle = '#FF6B1A';
          ctx.fillRect(w - padR + 2, by - 9, padR - 4, 18);
          ctx.fillStyle = '#0D0A09';
          ctx.font = 'bold 10px system-ui, sans-serif';
          ctx.fillText(bidP.toFixed(2), w - padR + 7, by + 4);
          ctx.restore();
        }}
      }}

      // Optional Voice Tutor Laser Pointer & Pulsing Target Rings (only when Tutor is actively speaking)
      var curPrice = bidP || TUTOR.data.price || (slice.length ? slice[slice.length - 1].close : null);
      if (TUTOR.tutorOverlayActive && typeof curPrice === 'number' && typeof st.pointer_price === 'number') {{
        var startX = padL + plotW * 0.90;
        var startY = yOf(curPrice);
        var tgtX = padL + plotW * 0.72;
        var tgtY = Math.max(padT + 14, Math.min(h - padB - 14, yOf(st.pointer_price)));
        var curX = startX + (tgtX - startX) * drawProg;
        var curY = startY + (tgtY - startY) * drawProg;

        ctx.save();
        ctx.strokeStyle = '#FF6B1A';
        ctx.lineWidth = 2.4;
        ctx.shadowColor = '#FF6B1A';
        ctx.shadowBlur = 14;
        ctx.beginPath(); ctx.moveTo(startX, startY); ctx.lineTo(curX, curY); ctx.stroke();

        var r1 = 8 + pulse * 10;
        var r2 = 4 + pulse * 5;
        ctx.beginPath(); ctx.arc(curX, curY, r1, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(255, 107, 26, ' + (0.85 - pulse * 0.5).toFixed(2) + ')';
        ctx.lineWidth = 2; ctx.stroke();
        ctx.beginPath(); ctx.arc(curX, curY, r2, 0, Math.PI * 2);
        ctx.fillStyle = '#FF8C42'; ctx.fill();

        var tag = st.pointer_label || 'Target';
        var tw = Math.min(220, tag.length * 6.8 + 18);
        var tx = Math.max(padL + 8, curX - tw - 14);
        var ty = Math.max(padT + 6, curY - 12);
        ctx.fillStyle = 'rgba(22, 18, 16, 0.95)';
        ctx.strokeStyle = '#FF6B1A';
        ctx.lineWidth = 1.2;
        ctx.fillRect(tx, ty, tw, 22);
        ctx.strokeRect(tx, ty, tw, 22);
        ctx.fillStyle = '#FAFAFA';
        ctx.font = 'bold 11px system-ui, sans-serif';
        ctx.fillText(tag, tx + 9, ty + 15);
        ctx.restore();
      }}

      // Interactive Mouse Crosshair
      if (TUTOR.mouse && TUTOR.mouse.x >= padL && TUTOR.mouse.x <= w - padR && TUTOR.mouse.y >= padT && TUTOR.mouse.y <= h - padB) {{
        var mx = TUTOR.mouse.x, my = TUTOR.mouse.y;
        ctx.save();
        ctx.strokeStyle = 'rgba(255, 179, 122, 0.45)';
        ctx.setLineDash([4, 4]);
        ctx.beginPath(); ctx.moveTo(mx, padT); ctx.lineTo(mx, h - padB); ctx.moveTo(padL, my); ctx.lineTo(w - padR, my); ctx.stroke();
        ctx.restore();
        var hoverPrice = maxP - ((my - padT) / plotH) * pSpan;
        var bIdx = Math.min(slice.length - 1, Math.max(0, Math.floor((mx - padL) / stepX)));
        var hb = slice[bIdx];
        if (hb) {{
          document.getElementById('tutorHudRight').textContent =
            hb.label + ' · O ' + hb.open + ' H ' + hb.high + ' L ' + hb.low + ' C ' + hb.close + ' · Cursor ' + hoverPrice.toFixed(2);
        }}
      }}

      requestAnimationFrame(drawTutorFrame);
    }}

    function startTutorLoop() {{
      if (!TUTOR.rafStarted) {{
        TUTOR.rafStarted = true;
        requestAnimationFrame(drawTutorFrame);
      }}
    }}

    // =========================================================================
    // Full-bleed 3D Reactor Canvas (Bezier filaments + wireframe sphere)
    // =========================================================================
    (function initLiquidityReactor() {{
      var canvas = document.getElementById('reactor-canvas') || document.getElementById('reactorCanvas');
      if (!canvas) return;
      var reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      var rState = {{
        activeCount: 4,
        regime: 'CHOP',
        regimeLabel: 'XAU CHOP · BTC CHOP',
        engines: {{ AMD_SMC: true, SR_SHIFT: true, EMA_PULL12: true, TG_SIGNAL: true }},
        time: 0
      }};

      window.__updateReactorState = function (activeCount, engList) {{
        rState.activeCount = Number(activeCount || 0);
        var setNode = function (prefix, e, magicFallback) {{
          var subEl = document.getElementById(prefix + 'Sub');
          var cardEl = document.getElementById(prefix);
          if (!e) return;
          var isLive = !!e.runner_active;
          if (subEl) {{
            subEl.innerHTML = '<span class="' + (isLive ? 'r-ok' : 'r-dry') + '">' + (e.magic || magicFallback) + ' · ' + (isLive ? 'LIVE' : 'IDLE') + '</span>';
          }}
          if (cardEl && e.source) {{
            cardEl.onclick = function (ev) {{
              ev.stopPropagation();
              if (typeof openEngineModal === 'function') openEngineModal(e.source);
            }};
          }}
        }};
        (engList || []).forEach(function (e) {{
          var k = String(e.engine || '').toUpperCase();
          if (k.indexOf('AMD') !== -1) {{ rState.engines.AMD_SMC = !!e.runner_active; setNode('rNodeAmd', e, '270001'); }}
          else if (k.indexOf('SR') !== -1) {{ rState.engines.SR_SHIFT = !!e.runner_active; setNode('rNodeSr', e, '270002'); }}
          else if (k.indexOf('EMA') !== -1) {{ rState.engines.EMA_PULL12 = !!e.runner_active; setNode('rNodeEma', e, '270003'); }}
          else if (k.indexOf('TG') !== -1) {{ rState.engines.TG_SIGNAL = !!e.runner_active; setNode('rNodeTg', e, '270004'); }}
        }});
      }};

      function pollReactorRegime() {{
        fetch('/static/hq/regime_router_latest.json?t=' + Date.now(), {{ cache: 'no-store' }})
          .then(function (r) {{ return r.ok ? r.json() : null; }})
          .then(function (d) {{
            if (!d || !d.symbols) return;
            var xau = (d.symbols.XAUUSDm || {{}}).regime || 'CHOP';
            var btc = (d.symbols.BTCUSDm || {{}}).regime || 'CHOP';
            var primary = (xau === 'NEWS/SPIKE' || btc === 'NEWS/SPIKE') ? 'NEWS/SPIKE'
              : ((xau === 'TREND' || btc === 'TREND') ? 'TREND' : 'CHOP');
            rState.regime = primary;
            rState.regimeLabel = 'XAU ' + xau + ' · BTC ' + btc;
            var tagEl = document.getElementById('reactorRegimeTag');
            if (tagEl) {{
              tagEl.textContent = rState.regimeLabel;
            }}
          }})
          .catch(function () {{}});
      }}
      pollReactorRegime();
      setInterval(pollReactorRegime, 30000);

      // 160 true 3D spherical particles
      var pts = [];
      for (var pi = 0; pi < 160; pi++) {{
        pts.push({{
          theta: Math.random() * Math.PI * 2,
          phi: Math.acos(2 * Math.random() - 1),
          r: 0.72 + Math.random() * 0.28,
          speed: (Math.random() - 0.5) * 0.008
        }});
      }}

      function renderQuantumCore(targetCanvas, state) {{
        state = state || {{}};
        var ctx = targetCanvas.getContext('2d');
        var dpr = Math.min(window.devicePixelRatio || 1, 2);
        var w = targetCanvas.clientWidth;
        var h = targetCanvas.clientHeight;
        if (!w || !h || w < 10 || h < 10) return;
        if (targetCanvas.width !== Math.floor(w * dpr) || targetCanvas.height !== Math.floor(h * dpr)) {{
          targetCanvas.width = Math.floor(w * dpr);
          targetCanvas.height = Math.floor(h * dpr);
        }}
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, w, h);

        var cx = w / 2;
        var cy = h / 2;
        var rad = Math.min(w, h) * 0.44; // Full container scale inside center globe track
        var tMs = state.time || 0;
        var rot = tMs * 0.00075;

        // 1. Tighter Bright Inner Core Glow (White -> Cyan -> Violet Additive Radial Gradient)
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        var aura = ctx.createRadialGradient(cx, cy, rad * 0.04, cx, cy, rad * 1.18);
        aura.addColorStop(0, 'rgba(240, 249, 255, 0.36)');
        aura.addColorStop(0.24, 'rgba(34, 211, 238, 0.38)');
        aura.addColorStop(0.56, 'rgba(168, 85, 247, 0.22)');
        aura.addColorStop(1, 'rgba(6, 9, 17, 0)');
        ctx.fillStyle = aura;
        ctx.beginPath();
        ctx.arc(cx, cy, rad * 1.18, 0, Math.PI * 2);
        ctx.fill();
        var innerCore = ctx.createRadialGradient(cx, cy, 1, cx, cy, rad * 0.42);
        innerCore.addColorStop(0, 'rgba(255, 255, 255, 0.48)');
        innerCore.addColorStop(0.45, 'rgba(34, 211, 238, 0.32)');
        innerCore.addColorStop(0.82, 'rgba(168, 85, 247, 0.14)');
        innerCore.addColorStop(1, 'rgba(6, 9, 17, 0)');
        ctx.fillStyle = innerCore;
        ctx.beginPath();
        ctx.arc(cx, cy, rad * 0.42, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();

        // 2. Stronger Glowing Cyan + Violet Bezier Filaments directly into Sphere Rim
        var corners = [
          [0, h * 0.22, -0.92, -0.38],
          [0, h * 0.78, -0.92, 0.38],
          [w, h * 0.22, 0.92, -0.38],
          [w, h * 0.78, 0.92, 0.38]
        ];
        corners.forEach(function (c, i) {{
          var sx = c[0], sy = c[1], nx = c[2], ny = c[3];
          var ex = cx + nx * rad, ey = cy + ny * rad;
          var cp1x = sx + (ex - sx) * 0.46, cp2x = sx + (ex - sx) * 0.64;
          var trailCol = i < 2 ? '#22d3ee' : '#c084fc';
          ctx.save();
          ctx.beginPath();
          ctx.moveTo(sx, sy);
          ctx.bezierCurveTo(cp1x, sy, cp2x, ey, ex, ey);
          ctx.strokeStyle = i < 2 ? 'rgba(34,211,238,0.68)' : 'rgba(168,85,247,0.68)';
          ctx.shadowColor = trailCol;
          ctx.shadowBlur = 7;
          ctx.lineWidth = 1.6;
          ctx.stroke();

          // Rim anchor glow dot
          ctx.beginPath();
          ctx.arc(ex, ey, 2.5, 0, Math.PI * 2);
          ctx.fillStyle = trailCol;
          ctx.fill();

          if (!reducedMotion) {{
            var u = ((tMs * 0.00052 + i * 0.25) % 1);
            var inv = 1 - u;
            var bx = inv*inv*inv*sx + 3*inv*inv*u*cp1x + 3*inv*u*u*cp2x + u*u*u*ex;
            var by = inv*inv*inv*sy + 3*inv*inv*u*sy + 3*inv*u*u*ey + u*u*u*ey;
            ctx.beginPath();
            ctx.arc(bx, by, 2.8, 0, Math.PI * 2);
            ctx.fillStyle = '#ffffff';
            ctx.shadowColor = trailCol;
            ctx.shadowBlur = 12;
            ctx.fill();
          }}
          ctx.restore();
        }});

        // 3. Crisp Outer Dashed/Solid Orbital Ring + Subtle Perimeter Tick Marks
        ctx.save();
        ctx.setLineDash([4, 5]);
        ctx.beginPath();
        ctx.ellipse(cx, cy, rad * 1.10, rad * 0.36, -0.26 + Math.sin(rot * 0.6) * 0.08, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(34, 211, 238, 0.52)';
        ctx.lineWidth = 1.3;
        ctx.stroke();
        ctx.restore();

        // Crisp solid outer ring + 24 subtle radial tick marks
        ctx.beginPath();
        ctx.arc(cx, cy, rad, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(34, 211, 238, 0.50)';
        ctx.lineWidth = 1.25;
        ctx.stroke();
        ctx.save();
        ctx.strokeStyle = 'rgba(168, 85, 247, 0.45)';
        ctx.lineWidth = 1;
        for (var tk = 0; tk < 24; tk++) {{
          var ta = (tk / 24) * Math.PI * 2 + rot * 0.25;
          var tLen = (tk % 6 === 0) ? 6 : 3;
          ctx.beginPath();
          ctx.moveTo(cx + Math.cos(ta) * (rad + 1), cy + Math.sin(ta) * (rad + 1));
          ctx.lineTo(cx + Math.cos(ta) * (rad + 1 + tLen), cy + Math.sin(ta) * (rad + 1 + tLen));
          ctx.stroke();
        }}
        ctx.restore();

        // Latitude arcs
        ctx.lineWidth = 0.9;
        for (var li = -2; li <= 2; li++) {{
          var lat = (li / 3) * (Math.PI / 2);
          var rLat = Math.cos(lat) * rad;
          var yOff = Math.sin(lat) * rad * 0.86;
          ctx.beginPath();
          ctx.ellipse(cx, cy + yOff, rLat, rLat * 0.28, 0.14, 0, Math.PI * 2);
          ctx.strokeStyle = li === 0 ? 'rgba(34, 211, 238, 0.42)' : 'rgba(168, 85, 247, 0.26)';
          ctx.stroke();
        }}

        // Longitude meridians
        for (var m = 0; m < 6; m++) {{
          var a = rot + (m * Math.PI) / 6;
          ctx.beginPath();
          ctx.ellipse(cx, cy, Math.max(4, Math.abs(Math.cos(a)) * rad), rad, 0.22, 0, Math.PI * 2);
          ctx.strokeStyle = m % 2 === 0 ? 'rgba(34, 211, 238, 0.34)' : 'rgba(168, 85, 247, 0.28)';
          ctx.stroke();
        }}

        // 4. 160 3D spherical particles (z-depth Cyan front / Violet back)
        for (var k = 0; k < pts.length; k++) {{
          var p = pts[k];
          if (!reducedMotion) p.theta += p.speed;
          var x = Math.sin(p.phi) * Math.cos(p.theta);
          var y = Math.cos(p.phi);
          var z = Math.sin(p.phi) * Math.sin(p.theta);
          var alpha = 0.2 + ((z + 1) / 2) * 0.78;
          ctx.fillStyle = z > 0
            ? ('rgba(34,211,238,' + alpha.toFixed(2) + ')')
            : ('rgba(168,85,247,' + (alpha * 0.72).toFixed(2) + ')');
          ctx.beginPath();
          ctx.arc(cx + x * rad * p.r, cy + y * rad * p.r, 1.55, 0, Math.PI * 2);
          ctx.fill();
        }}
      }}
      window.renderQuantumCore = renderQuantumCore;

      function loopReactor(now) {{
        rState.time = now || 0;
        renderQuantumCore(canvas, rState);
        if (!reducedMotion) {{
          requestAnimationFrame(loopReactor);
        }}
      }}
      requestAnimationFrame(loopReactor);
      if (reducedMotion) {{
        window.addEventListener('resize', function () {{ renderQuantumCore(canvas, rState); }});
      }}
    }})();

    // Shadow Trading Engines Popup Modal ($100/$200 · Daily / Weekly / Monthly)
    var shadowModalCap = '100';
    function shFmtUsd(v) {{
      var n = Number(v || 0);
      return (n >= 0 ? '+$' : '-$') + Math.abs(n).toFixed(2);
    }}
    function shClrUsd(v) {{ return Number(v || 0) >= 0 ? 'var(--green)' : 'var(--red)'; }}
    window.renderShadowModal = function () {{
      var doc = (STATE && STATE.top4_shadow_comparison) || {{}};
      var engs = Array.isArray(doc.engines) ? doc.engines : [];
      var cardsEl = document.getElementById('shadowModalCards');
      var tblEl = document.getElementById('shadowModalTableWrap');
      var metaEl = document.getElementById('shadowModalMeta');
      if (metaEl && doc.window_gst && doc.window_gst.as_of) {{
        metaEl.textContent = 'AS OF ' + doc.window_gst.as_of + ' · NO EXEC';
      }}
      if (!engs.length) {{
        if (cardsEl) cardsEl.innerHTML = '<div style="color:var(--muted);font-size:12px;">Top 4 virtual comparison data unavailable.</div>';
        if (tblEl) tblEl.innerHTML = '';
        return;
      }}
      if (cardsEl) {{
        cardsEl.innerHTML = engs.map(function (e) {{
          var c = (e.capitals && e.capitals[shadowModalCap]) || {{}};
          var d = c.daily || {{}}, w = c.weekly || {{}}, m = c.monthly || {{}};
          var bCls = e.badge === 'MTF_PASS' ? 'badge-mtf-pass' : 'badge-active-shadow';
          return '<article class="holo-panel" style="padding:12px;display:flex;flex-direction:column;gap:8px;">'
            + '<div style="display:flex;justify-content:space-between;align-items:center;"><span class="' + bCls + '">' + esc(e.badge) + '</span><span class="pill pill-orange">Virtual $' + esc(shadowModalCap) + '</span></div>'
            + '<div style="font-weight:800;color:#fff;font-size:12.5px;">#' + esc(e.rank) + ' ' + esc(e.name) + '</div>'
            + '<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px;font-size:11px;color:var(--muted);">'
            + '<div><strong style="color:#fff;">Daily</strong><br>' + (d.trades || 0) + 'T · ' + (d.tp || 0) + 'TP/' + (d.sl || 0) + 'SL<br><span style="color:' + shClrUsd(d.pnl_usd) + ';font-weight:800;">' + shFmtUsd(d.pnl_usd) + '</span></div>'
            + '<div><strong style="color:#fff;">Weekly (7d)</strong><br>' + (w.trades || 0) + 'T · ' + (w.tp || 0) + 'TP/' + (w.sl || 0) + 'SL<br><span style="color:' + shClrUsd(w.pnl_usd) + ';font-weight:800;">' + shFmtUsd(w.pnl_usd) + '</span></div>'
            + '<div><strong style="color:#fff;">Monthly (30d)</strong><br>' + (m.trades || 0) + 'T · ' + (m.tp || 0) + 'TP/' + (m.sl || 0) + 'SL<br><span style="color:' + shClrUsd(m.pnl_usd) + ';font-weight:800;">' + shFmtUsd(m.pnl_usd) + '</span></div>'
            + '</div></article>';
        }}).join('');
      }}
      if (tblEl) {{
        var rows = engs.map(function (e) {{
          var c = (e.capitals && e.capitals[shadowModalCap]) || {{}};
          var d = c.daily || {{}}, w = c.weekly || {{}}, m = c.monthly || {{}};
          return '<tr>'
            + '<td style="color:var(--amber);font-weight:800;">#' + esc(e.rank) + '</td>'
            + '<td style="font-weight:700;color:#fff;">' + esc(e.name) + '</td>'
            + '<td style="font-weight:700;">$' + esc(shadowModalCap) + '</td>'
            + '<td>' + (d.trades || 0) + ' / ' + (w.trades || 0) + ' / ' + (m.trades || 0) + '</td>'
            + '<td style="color:var(--green);">' + (d.tp || 0) + ' / ' + (w.tp || 0) + ' / ' + (m.tp || 0) + '</td>'
            + '<td style="color:var(--red);">' + (d.sl || 0) + ' / ' + (w.sl || 0) + ' / ' + (m.sl || 0) + '</td>'
            + '<td style="color:' + shClrUsd(d.pnl_usd) + ';font-weight:700;">' + shFmtUsd(d.pnl_usd) + '</td>'
            + '<td style="color:' + shClrUsd(w.pnl_usd) + ';font-weight:700;">' + shFmtUsd(w.pnl_usd) + '</td>'
            + '<td style="color:' + shClrUsd(m.pnl_usd) + ';font-weight:700;">' + shFmtUsd(m.pnl_usd) + '</td>'
            + '</tr>';
        }}).join('');
        tblEl.innerHTML = '<table class="shadow-lb-tbl" style="font-size:12px;"><thead><tr><th>#</th><th>Engine</th><th>Capital</th><th>Trades (D/W/M)</th><th>TP (D/W/M)</th><th>SL (D/W/M)</th><th>Daily P&amp;L</th><th>Weekly P&amp;L</th><th>Monthly P&amp;L</th></tr></thead><tbody>' + rows + '</tbody></table>';
      }}
    }};
    window.openShadowModal = function () {{
      var m = document.getElementById('shadowEnginesModal');
      if (m) {{ m.classList.add('open'); window.renderShadowModal(); }}
    }};
    window.closeShadowModal = function () {{
      var m = document.getElementById('shadowEnginesModal');
      if (m) m.classList.remove('open');
    }};
    document.querySelectorAll('.sh-cap-btn').forEach(function (btn) {{
      btn.addEventListener('click', function () {{
        shadowModalCap = btn.getAttribute('data-cap') || '100';
        document.querySelectorAll('.sh-cap-btn').forEach(function (b) {{
          var on = b.getAttribute('data-cap') === shadowModalCap;
          b.classList.toggle('btn-orange', on);
          b.classList.toggle('active', on);
        }});
        window.renderShadowModal();
      }});
    }});
    document.addEventListener('keydown', function (ev) {{
      if (ev.key === 'Escape') window.closeShadowModal();
    }});

    // COMMAND DECK v4.0 Quantum Canvases (Real Telemetry Only — Zero Synthetic Sin/Cos Fallbacks)
    window.drawQuantumPanels = function () {{
      var drawNoData = function (ctx, w, h, label) {{
        ctx.fillStyle = 'rgba(148, 163, 184, 0.72)';
        ctx.font = '600 10px system-ui, sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(label || 'AWAITING TELEMETRY', w / 2, h / 2);
      }};
      // 1) Hero Sparkline (strictly from live STATE.equity_curve)
      var spC = document.getElementById('heroSparkCanvas');
      if (spC) {{
        var r = spC.getBoundingClientRect();
        if (r.width && r.height) {{
          spC.width = Math.round(r.width * (window.devicePixelRatio || 1));
          spC.height = Math.round(r.height * (window.devicePixelRatio || 1));
          var ctx = spC.getContext('2d');
          ctx.setTransform(window.devicePixelRatio || 1, 0, 0, window.devicePixelRatio || 1, 0, 0);
          ctx.clearRect(0, 0, r.width, r.height);
          var pts = (STATE && Array.isArray(STATE.equity_curve) && STATE.equity_curve.length >= 2)
            ? STATE.equity_curve.map(function (p) {{ return Number(p.equity || p.balance || 0); }}).filter(function (v) {{ return isFinite(v) && v > 0; }})
            : [];
          if (pts.length >= 2) {{
            var mn = Math.min.apply(null, pts), mx = Math.max.apply(null, pts);
            ctx.strokeStyle = '#10b981'; ctx.lineWidth = 2; ctx.beginPath();
            pts.forEach(function (v, i) {{
              var x = 4 + (i / Math.max(1, pts.length - 1)) * (r.width - 8);
              var y = r.height - 5 - ((v - mn) / Math.max(1e-6, mx - mn)) * (r.height - 10);
              if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
            }});
            ctx.stroke();
          }} else {{
            drawNoData(ctx, r.width, r.height, 'NO TELEMETRY');
          }}
        }}
      }}
      // 2) Multi-Frequency Liquidity Flow & Depth (Real Shadow + Live Engine P&L Distribution)
      var ldC = document.getElementById('liqDepthCanvas');
      if (ldC) {{
        var r2 = ldC.getBoundingClientRect();
        if (r2.width && r2.height) {{
          ldC.width = Math.round(r2.width * (window.devicePixelRatio || 1));
          ldC.height = Math.round(r2.height * (window.devicePixelRatio || 1));
          var c2 = ldC.getContext('2d');
          c2.setTransform(window.devicePixelRatio || 1, 0, 0, window.devicePixelRatio || 1, 0, 0);
          c2.clearRect(0, 0, r2.width, r2.height);
          var shRows = (STATE && STATE.shadow_engines_leaderboard && Array.isArray(STATE.shadow_engines_leaderboard.rows))
            ? STATE.shadow_engines_leaderboard.rows.slice(0, 32) : [];
          if (shRows.length >= 2) {{
            var midY = r2.height * 0.52;
            var maxAbs = Math.max(1, Math.max.apply(null, shRows.map(function (x) {{ return Math.abs(Number(x.net_pnl_usd || 0)); }})));
            var bw = r2.width / shRows.length;
            shRows.forEach(function (row, idx) {{
              var v = Number(row.net_pnl_usd || 0);
              var norm = Math.min(1, Math.abs(v) / maxAbs);
              if (v >= 0) {{
                var upH = Math.max(3, norm * (midY - 6));
                c2.fillStyle = 'rgba(16, 185, 129, 0.62)';
                c2.fillRect(idx * bw + 1, midY - upH, Math.max(2, bw - 2), upH);
              }} else {{
                var dnH = Math.max(3, norm * (r2.height - midY - 6));
                c2.fillStyle = 'rgba(244, 63, 94, 0.56)';
                c2.fillRect(idx * bw + 1, midY + 1, Math.max(2, bw - 2), dnH);
              }}
            }});
            c2.strokeStyle = 'rgba(34, 211, 238, 0.55)';
            c2.beginPath(); c2.moveTo(0, midY); c2.lineTo(r2.width, midY); c2.stroke();
          }} else {{
            drawNoData(c2, r2.width, r2.height, 'AWAITING SHADOW TELEMETRY');
          }}
        }}
      }}
      // 3) Predictive Liquidity Trajectory & Order Flow Mesh (Real Account B Equity Curve + Live Engine Trade Volume)
      var tmC = document.getElementById('trajMeshCanvas');
      if (tmC) {{
        var r3 = tmC.getBoundingClientRect();
        if (r3.width && r3.height) {{
          tmC.width = Math.round(r3.width * (window.devicePixelRatio || 1));
          tmC.height = Math.round(r3.height * (window.devicePixelRatio || 1));
          var c3 = tmC.getContext('2d');
          c3.setTransform(window.devicePixelRatio || 1, 0, 0, window.devicePixelRatio || 1, 0, 0);
          c3.clearRect(0, 0, r3.width, r3.height);
          var eqPts = (STATE && Array.isArray(STATE.equity_curve) && STATE.equity_curve.length >= 2)
            ? STATE.equity_curve.map(function (p) {{ return Number(p.equity || p.balance || 0); }}).filter(function (v) {{ return isFinite(v) && v > 0; }})
            : [];
          var balPts = (STATE && Array.isArray(STATE.equity_curve) && STATE.equity_curve.length >= 2)
            ? STATE.equity_curve.map(function (p) {{ return Number(p.balance || p.equity || 0); }}).filter(function (v) {{ return isFinite(v) && v > 0; }})
            : [];
          if (eqPts.length >= 2) {{
            var allVals = eqPts.concat(balPts);
            var lo = Math.min.apply(null, allVals), hi = Math.max.apply(null, allVals);
            var span = Math.max(1e-6, hi - lo);
            // Draw balance curve (violet) and equity curve (cyan)
            [[balPts, '#a855f7', 1.3], [eqPts, '#22d3ee', 1.8]].forEach(function (cfg) {{
              var arr = cfg[0];
              if (arr.length < 2) return;
              c3.strokeStyle = cfg[1]; c3.lineWidth = cfg[2]; c3.beginPath();
              arr.forEach(function (v, idx) {{
                var x = 6 + (idx / Math.max(1, arr.length - 1)) * (r3.width - 12);
                var y = r3.height - 8 - ((v - lo) / span) * (r3.height - 16);
                if (idx === 0) c3.moveTo(x, y); else c3.lineTo(x, y);
              }});
              c3.stroke();
            }});
          }} else {{
            drawNoData(c3, r3.width, r3.height, 'AWAITING EQUITY TELEMETRY');
          }}
        }}
      }}
      // 4) Voice Audio-Waveform Bars (flat standby bar when idle)
      var vwC = document.getElementById('voiceWaveCanvas');
      if (vwC) {{
        var r4 = vwC.getBoundingClientRect();
        if (r4.width && r4.height) {{
          vwC.width = Math.round(r4.width * (window.devicePixelRatio || 1));
          vwC.height = Math.round(r4.height * (window.devicePixelRatio || 1));
          var c4 = vwC.getContext('2d');
          c4.setTransform(window.devicePixelRatio || 1, 0, 0, window.devicePixelRatio || 1, 0, 0);
          c4.clearRect(0, 0, r4.width, r4.height);
          var bars = 40, bw4 = r4.width / bars;
          for (var w = 0; w < bars; w++) {{
            var amp = (w % 4 === 0) ? (r4.height * 0.42) : (r4.height * 0.22);
            c4.fillStyle = (w % 4 === 0) ? '#a855f7' : '#22d3ee';
            c4.fillRect(w * bw4 + 1, (r4.height - amp) / 2, Math.max(1.5, bw4 - 2), amp);
          }}
        }}
      }}
    }};
    setTimeout(window.drawQuantumPanels, 150);
    window.addEventListener('resize', window.drawQuantumPanels);
  }})();
  </script>
</body>
</html>"""
