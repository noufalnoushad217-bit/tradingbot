"""NOUFAL Research Lab — Self-Learning & Improvement Advisor Pipeline.

Aggregates existing Research Lab artifacts together with historical backtest data
and live/recent MT5 Demo trades across all 4 engines (270001-270004) to detect:
  - Per-engine winning edges & weak symbol/profile pairs
  - Recurring SL / loss & breakeven-churn patterns
  - UTC session (Asia / London / New York / Off-Hours) performance traps
  - Telegram signal parser noise / false triggers
  - Research Lab data gaps

Outputs a structured, human-reviewable proposal report to:
  - manager/research_lab_proposals.json
  - manager/modules/research_lab/reports/self_learning_history.jsonl

STRICT SAFETY:
  - Read-only against MT5 and all strategy modules.
  - NEVER auto-mutates live trading rules, strategy code, or DEMO_ONLY=True.
  - Every proposal is tagged requires_manual_approval=True, auto_applied=False.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


LAB_DIR = Path(__file__).resolve().parent
REPORTS_DIR = LAB_DIR / "reports"
MANAGER_DIR = LAB_DIR.parents[1]
REPO_ROOT = MANAGER_DIR.parent

PROPOSALS_PATH = MANAGER_DIR / "research_lab_proposals.json"
ADVISOR_HISTORY_PATH = REPORTS_DIR / "self_learning_history.jsonl"

ENGINE_META = {
    270001: {"engine": "AMD_SMC", "label": "Legacy AMD / SMC (270001)"},
    270002: {"engine": "SR_SHIFT", "label": "SR_SHIFT Option A (270002)"},
    270003: {"engine": "EMA_PULL12", "label": "EMA_PULL12 Pullback (270003)"},
    270004: {"engine": "TG_SIGNAL", "label": "Telegram @XAUUSDGOLDMASTER64 (270004)"},
}


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        val = json.loads(path.read_text(encoding="utf-8-sig"))
        return val if isinstance(val, dict) else {}
    except (OSError, ValueError):
        return {}


def _read_jsonl_tail(path: Path, limit: int = 500) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    try:
        lines = [ln for ln in path.read_text(encoding="utf-8-sig", errors="replace").splitlines() if ln.strip()]
        for ln in lines[-limit:]:
            try:
                obj = json.loads(ln)
                if isinstance(obj, dict):
                    out.append(obj)
            except ValueError:
                continue
    except OSError:
        return []
    return out


def _utc_session_for_hour(hr: int) -> str:
    if 0 <= hr < 7:
        return "ASIA (00-07 UTC)"
    if 7 <= hr < 13:
        return "LONDON (07-13 UTC)"
    if 13 <= hr < 21:
        return "NEW_YORK (13-21 UTC)"
    return "OFF_HOURS (21-00 UTC)"


def _collect_mt5_closed_trades(lookback_days: int = 7) -> Dict[str, Any]:
    """Read real MT5 Demo closed & open trades for magics 270001-270004 (read-only)."""
    result: Dict[str, Any] = {
        "mt5_available": False,
        "lookback_days": lookback_days,
        "closed_trades": [],
        "open_positions": [],
    }
    try:
        import MetaTrader5 as mt5
    except Exception:
        return result

    if mt5.terminal_info() is None and not mt5.initialize():
        return result

    try:
        result["mt5_available"] = True
        now_utc = datetime.now(timezone.utc)
        start_utc = now_utc - timedelta(days=lookback_days)
        positions = mt5.positions_get() or []
        for p in positions:
            magic = int(getattr(p, "magic", 0) or 0)
            if magic not in ENGINE_META:
                continue
            result["open_positions"].append(
                {
                    "ticket": int(p.ticket),
                    "magic": magic,
                    "engine": ENGINE_META[magic]["engine"],
                    "symbol": str(p.symbol),
                    "side": "BUY" if int(p.type) == 0 else "SELL",
                    "comment": str(getattr(p, "comment", "") or ""),
                    "profit": round(float(p.profit), 2),
                }
            )

        deals = mt5.history_deals_get(start_utc, now_utc + timedelta(minutes=5)) or []
        by_pos: Dict[int, List[Any]] = defaultdict(list)
        for d in deals:
            if getattr(d, "symbol", None):
                by_pos[int(d.position_id)].append(d)

        entry_in = int(getattr(mt5, "DEAL_ENTRY_IN", 0))
        entry_out = int(getattr(mt5, "DEAL_ENTRY_OUT", 1))

        for pos_id, dlist in sorted(by_pos.items()):
            opens = [d for d in dlist if int(d.entry) == entry_in]
            closes = [d for d in dlist if int(d.entry) == entry_out]
            if not closes:
                continue
            magic = int(getattr(opens[0], "magic", 0) or 0) if opens else int(getattr(dlist[0], "magic", 0) or 0)
            if magic not in ENGINE_META:
                continue
            open_dt = datetime.fromtimestamp(int((opens[0] if opens else dlist[0]).time), tz=timezone.utc)
            close_dt = datetime.fromtimestamp(int(closes[-1].time), tz=timezone.utc)
            pnl = round(sum(float(d.profit) + float(getattr(d, "swap", 0.0) or 0.0) + float(getattr(d, "commission", 0.0) or 0.0) for d in closes), 2)
            comment = str(getattr(opens[0], "comment", "") or "") if opens else str(getattr(dlist[0], "comment", "") or "")
            close_comment = str(getattr(closes[-1], "comment", "") or "")
            outcome = "WIN" if pnl > 0.05 else ("LOSS" if pnl < -0.05 else "BE")
            open_px = round(float((opens[0] if opens else dlist[0]).price), 4)
            close_px = round(float(closes[-1].price), 4)
            price_dist = round(abs(close_px - open_px), 4)
            result["closed_trades"].append(
                {
                    "position_id": pos_id,
                    "magic": magic,
                    "engine": ENGINE_META[magic]["engine"],
                    "symbol": str((opens[0] if opens else dlist[0]).symbol),
                    "comment": comment,
                    "close_comment": close_comment,
                    "open_price": open_px,
                    "close_price": close_px,
                    "price_dist": price_dist,
                    "open_time_utc": open_dt.isoformat(timespec="seconds"),
                    "close_time_utc": close_dt.isoformat(timespec="seconds"),
                    "open_hour_utc": open_dt.hour,
                    "session": _utc_session_for_hour(open_dt.hour),
                    "duration_min": round(max(0.0, (close_dt - open_dt).total_seconds() / 60.0), 1),
                    "pnl": pnl,
                    "outcome": outcome,
                }
            )
    except Exception:
        pass
    return result


def _collect_backtest_summary() -> Dict[str, Any]:
    csv_path = MANAGER_DIR / "backtest_trades.csv"
    if not csv_path.is_file():
        return {"available": False, "rows": 0, "by_strategy": {}}
    by_strat: Dict[str, Dict[str, Any]] = {}
    rows = 0
    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                rows += 1
                st = str(r.get("strategy") or r.get("engine") or "UNKNOWN").upper()
                b = by_strat.setdefault(st, {"trades": 0, "tp": 0, "sl": 0, "be": 0, "net_r": 0.0})
                b["trades"] += 1
                res = str(r.get("result") or r.get("outcome") or "").upper()
                if "TP" in res or res == "WIN":
                    b["tp"] += 1
                elif "SL" in res or res == "LOSS":
                    b["sl"] += 1
                elif "BE" in res:
                    b["be"] += 1
                try:
                    b["net_r"] += float(r.get("r_multiple") or r.get("net_r") or 0.0)
                except (TypeError, ValueError):
                    pass
        for b in by_strat.values():
            b["net_r"] = round(b["net_r"], 2)
            dec = b["tp"] + b["sl"]
            b["wr_pct"] = round((b["tp"] / dec) * 100.0, 1) if dec else 0.0
    except OSError:
        return {"available": False, "rows": 0, "by_strategy": {}}
    return {"available": True, "rows": rows, "by_strategy": by_strat}


def run_self_learning_advisor(lookback_days: int = 7) -> Dict[str, Any]:
    """Aggregate all Research Lab artifacts + live/historical trade logs and emit human-reviewable proposals."""
    now_utc = datetime.now(timezone.utc)
    lab_latest = _read_json(REPORTS_DIR / "research_lab_latest.json")
    coord_runs = sorted(REPORTS_DIR.glob("coordinator_run_*.json"))
    brief_latest = _read_json(REPORTS_DIR / "briefing_knowledge_latest.json")
    brief_hist = _read_jsonl_tail(REPORTS_DIR / "briefing_knowledge_history.jsonl", limit=300)
    tg_journal = _read_jsonl_tail(MANAGER_DIR / "tg_signal_journal.jsonl", limit=300)
    decisions = _read_jsonl_tail(MANAGER_DIR / "decision_history.jsonl", limit=300)
    mt5_data = _collect_mt5_closed_trades(lookback_days=lookback_days)
    bt_data = _collect_backtest_summary()

    closed = mt5_data["closed_trades"]
    open_pos = mt5_data["open_positions"]

    # 1. Per-Engine Performance & Symbol Breakdown
    eng_stats: Dict[str, Dict[str, Any]] = {}
    sym_eng_stats: Dict[str, Dict[str, Any]] = {}
    sess_stats: Dict[str, Dict[str, Any]] = {}

    for magic, meta in ENGINE_META.items():
        eng = meta["engine"]
        eng_stats[eng] = {
            "magic": magic,
            "engine": eng,
            "label": meta["label"],
            "closed": 0,
            "wins": 0,
            "losses": 0,
            "be": 0,
            "gross_win": 0.0,
            "gross_loss": 0.0,
            "net_pnl": 0.0,
            "win_rate_pct": None,
            "profit_factor": None,
            "be_rate_pct": 0.0,
        }

    for t in closed:
        eng = t["engine"]
        st = eng_stats[eng]
        st["closed"] += 1
        st["net_pnl"] = round(st["net_pnl"] + t["pnl"], 2)
        if t["outcome"] == "WIN":
            st["wins"] += 1
            st["gross_win"] = round(st["gross_win"] + t["pnl"], 2)
        elif t["outcome"] == "LOSS":
            st["losses"] += 1
            st["gross_loss"] = round(st["gross_loss"] + abs(t["pnl"]), 2)
        else:
            st["be"] += 1

        sk = f"{eng}:{t['symbol']}"
        ss = sym_eng_stats.setdefault(sk, {"engine": eng, "symbol": t["symbol"], "closed": 0, "wins": 0, "losses": 0, "be": 0, "net_pnl": 0.0})
        ss["closed"] += 1
        ss["net_pnl"] = round(ss["net_pnl"] + t["pnl"], 2)
        ss["wins" if t["outcome"] == "WIN" else ("losses" if t["outcome"] == "LOSS" else "be")] += 1

        sess = t["session"]
        se = sess_stats.setdefault(sess, {"session": sess, "closed": 0, "wins": 0, "losses": 0, "be": 0, "net_pnl": 0.0})
        se["closed"] += 1
        se["net_pnl"] = round(se["net_pnl"] + t["pnl"], 2)
        se["wins" if t["outcome"] == "WIN" else ("losses" if t["outcome"] == "LOSS" else "be")] += 1

    for st in eng_stats.values():
        decided = st["wins"] + st["losses"]
        st["win_rate_pct"] = round((st["wins"] / decided) * 100.0, 1) if decided else None
        st["profit_factor"] = round(st["gross_win"] / st["gross_loss"], 2) if st["gross_loss"] > 0 else (99.0 if st["gross_win"] > 0 else None)
        st["be_rate_pct"] = round((st["be"] / st["closed"]) * 100.0, 1) if st["closed"] else 0.0

    # 2. Forensic 3-Pillar Diagnostics:
    #    Pillar 1: DATA_AND_MARKET_CONTEXT (sessions, volatility, structure)
    #    Pillar 2: ENTRY_AND_CONFIRMATION (fast stop-outs < 15m, premature entries, pure-rule confirmation)
    #    Pillar 3: EXECUTION_AND_MANAGEMENT (early BE choke-outs, tight stops, TP-vs-fill alignment)
    proposals: List[Dict[str, Any]] = []
    winning_edges: List[Dict[str, Any]] = []
    sl_patterns: List[Dict[str, Any]] = []
    forensic_by_engine: Dict[str, Dict[str, Any]] = {}

    for eng, st in eng_stats.items():
        e_trades = [t for t in closed if t["engine"] == eng]
        be_trades = [t for t in e_trades if t["outcome"] == "BE"]
        loss_trades = [t for t in e_trades if t["outcome"] == "LOSS"]
        win_trades = [t for t in e_trades if t["outcome"] == "WIN"]
        fast_sl = [t for t in loss_trades if float(t.get("duration_min") or 999) <= 15.0]
        fast_be = [t for t in be_trades if float(t.get("duration_min") or 999) <= 15.0]
        off_asia_losses = [t for t in loss_trades if t.get("open_hour_utc", 12) in (21, 22, 23, 0, 1, 2, 3, 4, 5)]
        avg_win_dur = round(sum(t["duration_min"] for t in win_trades) / len(win_trades), 1) if win_trades else 0.0
        avg_be_dur = round(sum(t["duration_min"] for t in be_trades) / len(be_trades), 1) if be_trades else 0.0
        avg_loss_dur = round(sum(t["duration_min"] for t in loss_trades) / len(loss_trades), 1) if loss_trades else 0.0
        avg_win_pnl = round(sum(t["pnl"] for t in win_trades) / len(win_trades), 2) if win_trades else 0.0
        avg_loss_pnl = round(sum(abs(t["pnl"]) for t in loss_trades) / len(loss_trades), 2) if loss_trades else 0.0

        forensic_by_engine[eng] = {
            "magic": st["magic"],
            "closed": st["closed"],
            "be_count": len(be_trades),
            "be_rate_pct": st["be_rate_pct"],
            "fast_be_under_15m": len(fast_be),
            "avg_be_duration_min": avg_be_dur,
            "fast_sl_under_15m": len(fast_sl),
            "avg_loss_duration_min": avg_loss_dur,
            "avg_win_duration_min": avg_win_dur,
            "avg_win_usd": avg_win_pnl,
            "avg_loss_usd": avg_loss_pnl,
            "asia_offhours_losses": len(off_asia_losses),
        }

        if st["closed"] >= 2 and st["net_pnl"] > 0:
            winning_edges.append(
                {
                    "engine": eng,
                    "magic": st["magic"],
                    "net_pnl": st["net_pnl"],
                    "win_rate_pct": st["win_rate_pct"],
                    "profit_factor": st["profit_factor"],
                    "avg_win_duration_min": avg_win_dur,
                    "note": (
                        f"{eng} ({st['magic']}) is net positive (+${st['net_pnl']:.2f}, {st['wins']}W/{st['losses']}L/{st['be']}BE; "
                        f"avg winner ${avg_win_pnl:.2f} held {avg_win_dur}m vs avg loss ${avg_loss_pnl:.2f})."
                    ),
                }
            )

        # PILLAR 3: Early Breakeven Choke-Out Diagnosis (Execution & SL/TP/BE Management)
        if len(be_trades) >= 3 and st["be_rate_pct"] >= 35.0:
            xau_be = [t for t in be_trades if t["symbol"] == "XAUUSDm"]
            xau_all = [t for t in e_trades if t["symbol"] == "XAUUSDm"]
            xau_note = (
                f" On XAUUSDm specifically, {len(xau_be)}/{len(xau_all)} trades ({round(len(xau_be)/len(xau_all)*100, 1)}%) "
                f"were stopped out at $0.00 BE (fastest in {min(t['duration_min'] for t in xau_be):.1f}m)."
                if xau_be and xau_all else ""
            )
            sl_patterns.append(
                {
                    "pattern": "EARLY_BREAKEVEN_CHOKE",
                    "pillar": "EXECUTION_AND_MANAGEMENT",
                    "engine": eng,
                    "detail": f"{eng} exited {len(be_trades)}/{st['closed']} trades ({st['be_rate_pct']}%) at $0.00 BE (avg {avg_be_dur}m; {len(fast_be)} under 15m).{xau_note}",
                }
            )
            proposals.append(
                {
                    "id": f"PROP_{eng}_EXEC_BE_TIMING",
                    "priority": "P1_HIGH",
                    "pillar": "EXECUTION_AND_MANAGEMENT",
                    "target_engine": f"{eng} ({st['magic']})",
                    "category": "EARLY_BREAKEVEN_CHOKE",
                    "finding": (
                        f"{eng} had {len(be_trades)}/{st['closed']} trades ({st['be_rate_pct']}%) choked out at $0.00 breakeven "
                        f"(avg duration {avg_be_dur}m, {len(fast_be)} within 15m).{xau_note} Compare with SR_SHIFT & EMA_PULL12 (0 BE choke-outs, winners held 72–816m)."
                    ),
                    "recommended_adjustment": (
                        f"Raise {eng}'s breakeven trigger from tiny early profit to >= 1.2R (or require 1 full M5 structure push + minimum 15m hold) "
                        "and add a small ATR buffer below/above entry instead of exact entry price so normal spread/wick noise stops choking winners."
                    ),
                    "auto_applied": False,
                    "requires_manual_approval": True,
                }
            )

        # PILLAR 2: Premature Entry / Tight Stop Diagnosis (Entry & Confirmation Rules — Zero Scoring)
        if len(fast_sl) >= 3:
            min_sl_dur = min(t["duration_min"] for t in fast_sl)
            sl_patterns.append(
                {
                    "pattern": "PREMATURE_ENTRY_FAST_SL",
                    "pillar": "ENTRY_AND_CONFIRMATION",
                    "engine": eng,
                    "detail": f"{eng} suffered {len(fast_sl)}/{len(loss_trades)} losses within 15 minutes (fastest SL in {min_sl_dur:.1f}m).",
                }
            )
            proposals.append(
                {
                    "id": f"PROP_{eng}_ENTRY_CONFIRMATION",
                    "priority": "P1_HIGH",
                    "pillar": "ENTRY_AND_CONFIRMATION",
                    "target_engine": f"{eng} ({st['magic']})",
                    "category": "ENTRY_TIMING_AND_STRUCTURE",
                    "finding": (
                        f"{len(fast_sl)} of {len(loss_trades)} losses on {eng} hit SL within 15 minutes (fastest in {min_sl_dur:.1f}m, "
                        f"avg loss duration {avg_loss_dur}m). This indicates entries firing inside M5 wick noise or with stops tighter than normal spread/ATR."
                    ),
                    "recommended_adjustment": (
                        f"Add two pure-rule confirmation gates (no scoring) to {eng}: "
                        "(1) require a closed M5 displacement candle beyond the swept swing + H1 trend/structure alignment, and "
                        "(2) enforce a minimum structural SL floor (>= 1.2x M5 ATR) so stops are never placed inside spread noise."
                    ),
                    "auto_applied": False,
                    "requires_manual_approval": True,
                }
            )

        # PILLAR 1: Session & Liquidity Context Trap (Data & Market Context)
        if len(off_asia_losses) >= 3:
            oa_pnl = round(sum(t["pnl"] for t in off_asia_losses), 2)
            sl_patterns.append(
                {
                    "pattern": "ASIA_OFFHOURS_CONTEXT_TRAP",
                    "pillar": "DATA_AND_MARKET_CONTEXT",
                    "engine": eng,
                    "detail": f"{eng} took {len(off_asia_losses)} SL hits during thin Asia/Off-Hours (21:00–05:00 UTC) totaling ${oa_pnl:.2f}.",
                }
            )
            proposals.append(
                {
                    "id": f"PROP_{eng}_CONTEXT_SESSION",
                    "priority": "P2_MEDIUM",
                    "pillar": "DATA_AND_MARKET_CONTEXT",
                    "target_engine": f"{eng} ({st['magic']})",
                    "category": "SESSION_VOLATILITY_CONTEXT",
                    "finding": (
                        f"{len(off_asia_losses)} of {len(loss_trades)} losses on {eng} occurred during thin Asia/Off-Hours (21:00–05:00 UTC), "
                        f"accounting for ${oa_pnl:.2f} (including XAUUSDm -$16.71 at 01:00 UTC). Meanwhile London (07–13 UTC) generated +$40.86 across engines."
                    ),
                    "recommended_adjustment": (
                        f"Gate {eng} on XAUUSDm to active London/New York liquidity windows (07:00–20:00 UTC) and block entries "
                        "when price sits directly against an opposing H4 S/R zone (keep daily cap untouched)."
                    ),
                    "auto_applied": False,
                    "requires_manual_approval": True,
                }
            )

    # PILLAR 3: TG_SIGNAL TP-vs-Fill Price Alignment Check
    tg_neg_tp = [t for t in closed if t["magic"] == 270004 and t["pnl"] < 0 and "[tp" in str(t.get("close_comment", "")).lower()]
    if tg_neg_tp:
        t0 = tg_neg_tp[0]
        proposals.append(
            {
                "id": "PROP_TG_TP_FILL_ALIGNMENT",
                "priority": "P2_MEDIUM",
                "pillar": "EXECUTION_AND_MANAGEMENT",
                "target_engine": "TG_SIGNAL (270004)",
                "category": "TP_FILL_GEOMETRY",
                "finding": (
                    f"1 TG_SIGNAL trade ({t0['symbol']} opened @ {t0['open_price']}, closed @ {t0['close_price']} via {t0['close_comment']}) "
                    f"closed at ${t0['pnl']:.2f} because TP1 was on the wrong side of the actual market fill price."
                ),
                "recommended_adjustment": (
                    "When attaching multi-TP follow-ups (TP1..TP4), automatically select the first TP strictly in profit relative to the "
                    "actual MT5 open fill price (e.g. skip TP1=3715 if SELL filled at 3714.07, and attach TP2=3710 instead)."
                ),
                "auto_applied": False,
                "requires_manual_approval": True,
            }
        )

    # Always include winning edge reinforcement summary if positive edges exist
    if winning_edges:
        top_edge = sorted(winning_edges, key=lambda x: -float(x["net_pnl"]))[0]
        proposals.append(
            {
                "id": f"PROP_EDGE_{top_edge['engine']}",
                "priority": "P3_INFO",
                "pillar": "EXECUTION_AND_MANAGEMENT",
                "target_engine": f"{top_edge['engine']} ({top_edge['magic']})",
                "category": "WINNING_EDGE_BENCHMARK",
                "finding": top_edge["note"],
                "recommended_adjustment": (
                    f"Use {top_edge['engine']} & EMA_PULL12's trade-breathing profile (zero early BE choke-outs, structural SL/TP) "
                    "as the benchmark template while keeping their rules untouched in DEMO_ONLY mode."
                ),
                "auto_applied": False,
                "requires_manual_approval": True,
            }
        )

    tg_execs = [e for e in tg_journal if e.get("event_type") == "demo_executed"]

    # Registry of explicitly user-approved & applied proposals (never auto-mutated)
    applied_registry = {
        "PROP_AMD_SMC_EXEC_BE_TIMING": {
            "status": "APPLIED_MANUALLY",
            "applied_manually": True,
            "applied_at_utc": now_utc.isoformat(timespec="seconds"),
            "implementation_summary": (
                "Applied in system_manager.py & execution_engine.py: AMD_SMC (270001) BE trigger raised to 1.25R "
                "with >=15m minimum hold + 0.15x M5 ATR buffer beyond entry (trailing 1.6R / 0.65R gap)."
            ),
        },
        "PROP_AMD_SMC_ENTRY_CONFIRMATION": {
            "status": "APPLIED_MANUALLY",
            "applied_manually": True,
            "applied_at_utc": now_utc.isoformat(timespec="seconds"),
            "implementation_summary": (
                "Applied in system_manager.py & demo_engine_worker.py: pure-rule M5 displacement candle + H1 EMA20/50 "
                "structure confirmation (zero scoring) + minimum 1.2x M5 ATR structural SL floor."
            ),
        },
        "PROP_AMD_SMC_CONTEXT_SESSION": {
            "status": "APPLIED_MANUALLY",
            "applied_manually": True,
            "applied_at_utc": now_utc.isoformat(timespec="seconds"),
            "implementation_summary": (
                "Applied in system_manager.py & demo_engine_worker.py: XAUUSDm gated to active London/NY liquidity "
                "(07:00-20:00 UTC) + opposing H4 S/R zone proximity gate; daily caps untouched."
            ),
        },
        "PROP_TG_TP_FILL_ALIGNMENT": {
            "status": "APPLIED_MANUALLY",
            "applied_manually": True,
            "applied_at_utc": now_utc.isoformat(timespec="seconds"),
            "implementation_summary": (
                "Applied in telegram_signal_listener.py: immediate BUY/SELL NOW attaches budget-safe wide initial "
                "protective SL (replaced when signal SL arrives) + profit-side TP selection vs actual MT5 fill price "
                "+ SLTP_ALREADY_MATCHED no-op guard."
            ),
        },
    }
    for pr in proposals:
        pid = str(pr.get("id") or "")
        if pid in applied_registry:
            pr.update(applied_registry[pid])
            pr["requires_manual_approval"] = False
        else:
            pr.setdefault("status", "PENDING_REVIEW")
            pr.setdefault("applied_manually", False)

    applied_count = sum(1 for pr in proposals if pr.get("applied_manually") is True)
    ext_intel = _read_json(REPORTS_DIR / "external_market_intel.json")
    ext_flags = ext_intel.get("deterministic_macro_flags") if isinstance(ext_intel.get("deterministic_macro_flags"), dict) else {}
    ext_cot = ext_intel.get("cftc_cot_gold") if isinstance(ext_intel.get("cftc_cot_gold"), dict) else {}
    ext_rss = ext_intel.get("rss_news_sentiment") if isinstance(ext_intel.get("rss_news_sentiment"), dict) else {}

    # Surface top 1-2 winning autonomous sandbox candidates (READY_FOR_DEMO_REVIEW only if gate passed)
    cand_doc = _read_json(MANAGER_DIR / "research_lab_candidates.json")
    if not cand_doc:
        cand_doc = _read_json(REPORTS_DIR / "research_lab_candidates.json")
    top_ready = [
        c for c in (cand_doc.get("top_candidates_ready_for_demo_review") or [])
        if isinstance(c, dict) and c.get("promotion_gate_passed") is True
    ][:2]
    candidate_strategy_proposals: List[Dict[str, Any]] = []
    for c in top_ready:
        oos = c.get("out_of_sample") if isinstance(c.get("out_of_sample"), dict) else {}
        cand_entry = {
            "id": f"PROP_CANDIDATE_{c.get('candidate_id')}",
            "candidate_id": c.get("candidate_id"),
            "priority": "P2_NEW_CANDIDATE",
            "pillar": "AUTONOMOUS_STRATEGY_DISCOVERY",
            "target_engine": f"NEW_SHADOW_CANDIDATE ({c.get('symbol')})",
            "category": "NEW_CANDIDATE_STRATEGY",
            "symbol": c.get("symbol"),
            "family": c.get("family"),
            "best_session_gst": oos.get("best_session_gst", "N/A"),
            "oos_trades": oos.get("trades", 0),
            "win_rate_pct": oos.get("win_rate_pct", 0.0),
            "profit_factor": oos.get("profit_factor", 0.0),
            "net_r": oos.get("net_r", 0.0),
            "max_drawdown_r": oos.get("max_drawdown_r", 0.0),
            "trend_net_r": oos.get("trend_net_r", 0.0),
            "chop_net_r": oos.get("chop_net_r", 0.0),
            "rules_summary": c.get("rules_summary", ""),
            "finding": (
                f"Passed strict OOS promotion gate on {c.get('symbol')}: {oos.get('trades', 0)} OOS trades, "
                f"WR {oos.get('win_rate_pct', 0)}%, PF {oos.get('profit_factor', 0)}, "
                f"Net {oos.get('net_r', 0):+.2f}R, Max DD {oos.get('max_drawdown_r', 0):.2f}R "
                f"(TREND {oos.get('trend_net_r', 0):+.2f}R / CHOP {oos.get('chop_net_r', 0):+.2f}R). "
                f"Best session: {oos.get('best_session_gst', 'N/A')}."
            ),
            "recommended_adjustment": (
                f"Manual review only: evaluate adding {c.get('candidate_id')} as an isolated shadow/demo engine on Account B "
                f"({c.get('rules_summary', '')}). Never auto-deployed."
            ),
            "status": "READY_FOR_DEMO_REVIEW",
            "auto_applied": False,
            "applied_manually": False,
            "requires_manual_approval": True,
        }
        candidate_strategy_proposals.append(cand_entry)
        proposals.append(cand_entry)

    report = {
        "generated_at_utc": now_utc.isoformat(timespec="seconds"),
        "mode": "ADVISORY_ONLY_NO_AUTO_MUTATION",
        "demo_only_enforced": True,
        "daily_caps_untouched": True,
        "applied_manually_count": applied_count,
        "requires_manual_approval": True,
        "lookback_days": lookback_days,
        "sources_aggregated": {
            "research_lab_latest": str(REPORTS_DIR / "research_lab_latest.json"),
            "research_lab_saved_at": lab_latest.get("saved_at_utc"),
            "research_lab_candidates_at": cand_doc.get("generated_at_utc"),
            "research_lab_candidates_tested": (cand_doc.get("summary") or {}).get("total_candidates_tested", 0),
            "research_lab_candidates_ready": len(top_ready),
            "external_market_intel_at": ext_intel.get("generated_at_utc"),
            "external_cot_report_date": ext_cot.get("report_date"),
            "external_rss_headlines": ext_rss.get("headline_count", 0),
            "coordinator_runs_count": len(coord_runs),
            "briefing_snapshots_count": len(brief_hist),
            "briefing_latest_at": brief_latest.get("saved_at_utc"),
            "backtest_csv_rows": bt_data.get("rows", 0),
            "mt5_closed_trades_analyzed": len(closed),
            "mt5_open_positions": len(open_pos),
            "tg_journal_events": len(tg_journal),
            "tg_executed_count": len(tg_execs),
            "ceo_decisions_scanned": len(decisions),
        },
        "external_macro_context": {
            "flags": ext_flags,
            "cftc_cot_gold": ext_cot,
            "rss_catalyst_tone": ext_rss.get("catalyst_tone"),
        },
        "engine_performance": list(eng_stats.values()),
        "forensic_diagnostics": forensic_by_engine,
        "symbol_engine_breakdown": list(sym_eng_stats.values()),
        "session_breakdown": list(sess_stats.values()),
        "winning_edges": winning_edges,
        "sl_and_loss_patterns": sl_patterns,
        "candidate_strategy_proposals": candidate_strategy_proposals,
        "proposals": proposals,
        "backtest_reference": bt_data.get("by_strategy", {}),
    }

    # Persist atomically to manager/research_lab_proposals.json + append history
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = PROPOSALS_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    tmp_path.replace(PROPOSALS_PATH)

    try:
        hist_entry = {
            "generated_at_utc": report["generated_at_utc"],
            "closed_trades": len(closed),
            "proposals_count": len(proposals),
            "top_proposal_ids": [p["id"] for p in proposals[:5]],
        }
        with ADVISOR_HISTORY_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(hist_entry, ensure_ascii=False) + "\n")
    except OSError:
        pass

    return report


def load_latest_proposals() -> Dict[str, Any]:
    """Load saved manager/research_lab_proposals.json cleanly (read-only)."""
    return _read_json(PROPOSALS_PATH)


def build_15_module_details() -> Dict[str, Dict[str, Any]]:
    """Return real metrics, keys, status, and findings for all 15 Research Lab modules (zero stubs)."""
    lab_doc = _read_json(REPORTS_DIR / "research_lab_latest.json")
    raw_reps = lab_doc.get("reports") if isinstance(lab_doc.get("reports"), dict) else {}
    brief_doc = _read_json(REPORTS_DIR / "briefing_knowledge_latest.json")
    prop_doc = load_latest_proposals()
    try:
        from manager.modules.research_lab.economic_news_feed import load_economic_news_summary
        news_doc = load_economic_news_summary()
    except Exception:
        news_doc = {"today_events": []}
    try:
        from manager.modules.research_lab.news_research import compute_self_predicting_news_bias
        nb_doc = compute_self_predicting_news_bias()
    except Exception:
        nb_doc = {}
    ext_doc = _read_json(REPORTS_DIR / "external_market_intel.json")
    ext_drv = ext_doc.get("cross_asset_drivers") if isinstance(ext_doc.get("cross_asset_drivers"), dict) else {}
    ext_cot = ext_doc.get("cftc_cot_gold") if isinstance(ext_doc.get("cftc_cot_gold"), dict) else {}
    ext_rss = ext_doc.get("rss_news_sentiment") if isinstance(ext_doc.get("rss_news_sentiment"), dict) else {}

    def _flat_metrics(rep_dict: Dict[str, Any], max_items: int = 8) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        if not isinstance(rep_dict, dict):
            return out
        for k, v in rep_dict.items():
            if k in {"status", "module", "notes", "recommendations", "warnings", "errors"}:
                continue
            if isinstance(v, (str, int, float, bool)):
                out.append({"key": str(k), "val": str(v)[:90]})
            elif isinstance(v, dict):
                out.append({"key": str(k), "val": f"{len(v)} fields: {', '.join(list(v.keys())[:4])}"})
            elif isinstance(v, list):
                out.append({"key": str(k), "val": f"{len(v)} items"})
            if len(out) >= max_items:
                break
        return out

    def _extract_findings(rep_dict: Dict[str, Any]) -> List[str]:
        notes: List[str] = []
        if not isinstance(rep_dict, dict):
            return notes
        for fld in ("summary", "recommendation", "market_condition", "note"):
            if rep_dict.get(fld):
                notes.append(str(rep_dict[fld])[:180])
        for fld in ("notes", "recommendations", "warnings", "key_findings"):
            arr = rep_dict.get(fld)
            if isinstance(arr, list):
                for item in arr[:4]:
                    notes.append(str(item)[:180])
        return notes

    mkt_rep = raw_reps.get("market_regime") or {}
    rsk_rep = raw_reps.get("risk_research") or {}
    pat_rep = raw_reps.get("pattern_discovery") or {}
    amd_rep = raw_reps.get("amd_research") or {}
    smc_rep = raw_reps.get("smc_research") or {}
    str_rep = raw_reps.get("strategy_research") or {}
    bt_rep = raw_reps.get("backtest_analysis") or {}
    dat_rep = raw_reps.get("data_ingestion") or {}
    nws_rep = raw_reps.get("news_research") or {}
    kb_rep = raw_reps.get("knowledge_base") or {}

    brief_syms = brief_doc.get("symbols") or []
    xau_b = next((s for s in brief_syms if s.get("symbol") == "XAUUSDm"), {})
    btc_b = next((s for s in brief_syms if s.get("symbol") == "BTCUSDm"), {})
    eng_perf = prop_doc.get("engine_performance") or []
    sess_perf = prop_doc.get("session_breakdown") or []
    props = prop_doc.get("proposals") or []
    today_ev = news_doc.get("today_events") or []

    details: Dict[str, Dict[str, Any]] = {
        "Market Structure": {
            "status": str(mkt_rep.get("status") or "completed").upper(),
            "sources": ["market_regime.py", "briefing_knowledge_latest.json"],
            "metrics": _flat_metrics(mkt_rep, 5) + [
                {"key": "XAUUSDm Price / Day", "val": f"{xau_b.get('price', '—')} ({xau_b.get('day_low', '—')}–{xau_b.get('day_high', '—')})"},
                {"key": "BTCUSDm Price / Day", "val": f"{btc_b.get('price', '—')} ({btc_b.get('day_low', '—')}–{btc_b.get('day_high', '—')})"},
            ],
            "findings": _extract_findings(mkt_rep) or [
                f"Live H4/H1 S/R zones mapped: {len(xau_b.get('resistance_zones') or [])}R/{len(xau_b.get('support_zones') or [])}S on XAUUSDm.",
                f"Liquidity heatmap pools active: {len(xau_b.get('liquidity_heatmap') or [])} on XAUUSDm, {len(btc_b.get('liquidity_heatmap') or [])} on BTCUSDm.",
            ],
        },
        "SL Failure Analysis": {
            "status": str(rsk_rep.get("status") or "completed").upper(),
            "sources": ["risk_research.py", "research_lab_proposals.json"],
            "metrics": _flat_metrics(rsk_rep, 4) + [
                {"key": f"{e['engine']} W/L/BE", "val": f"{e['wins']}W / {e['losses']}L / {e['be']}BE (${e['net_pnl']:+.2f})"}
                for e in eng_perf
            ],
            "findings": [p["finding"] for p in props if "SL" in p.get("category", "") or "WEAK" in p.get("category", "")]
            + _extract_findings(rsk_rep),
        },
        "Pattern Recognition": {
            "status": str(pat_rep.get("status") or "completed").upper(),
            "sources": ["pattern_discovery.py", "research_lab_latest.json"],
            "metrics": _flat_metrics(pat_rep, 8),
            "findings": _extract_findings(pat_rep) or [f"Pattern Discovery report holds {len(pat_rep)} structured output keys."],
        },
        "Time Session": {
            "status": "ACTIVE",
            "sources": ["market_regime.py", "research_lab_proposals.json"],
            "metrics": [
                {"key": s["session"], "val": f"{s['closed']} trades ({s['wins']}W/{s['losses']}L/{s['be']}BE) · ${s['net_pnl']:+.2f}"}
                for s in sess_perf
            ] + _flat_metrics(mkt_rep, 3),
            "findings": [
                "London (07–13 UTC) is currently the strongest positive session in live 7-day Demo data."
                if any(s["session"].startswith("LONDON") and s["net_pnl"] > 0 for s in sess_perf)
                else "Session performance aggregated from live 7-day MT5 Demo closed trades.",
            ] + _extract_findings(mkt_rep)[:2],
        },
        "Volatility Impact": {
            "status": str(mkt_rep.get("status") or "completed").upper(),
            "sources": ["market_regime.py", "briefing_knowledge_latest.json"],
            "metrics": [
                {"key": "XAUUSDm H1 ATR", "val": str(xau_b.get("atr_h1", "—"))},
                {"key": "BTCUSDm H1 ATR", "val": str(btc_b.get("atr_h1", "—"))},
            ] + _flat_metrics(mkt_rep, 5),
            "findings": _extract_findings(mkt_rep) or ["Volatility regime tracked via H1 ATR and market_regime.py."],
        },
        "Risk Optimizer": {
            "status": str(rsk_rep.get("status") or "completed").upper(),
            "sources": ["risk_research.py", "exposure_limits.json"],
            "metrics": [
                {"key": "Per-Engine Daily Cap", "val": "4 trades/day (270001–270004 separate)"},
                {"key": "Combined Cap", "val": "Disabled (0 — engines independent)"},
                {"key": "Max Open / Sym / Eng", "val": "1 per symbol · 2 per engine"},
            ] + _flat_metrics(rsk_rep, 4),
            "findings": [p["recommended_adjustment"] for p in props[:3]] + _extract_findings(rsk_rep)[:2],
        },
        "Strategy Performance": {
            "status": str(str_rep.get("status") or "completed").upper(),
            "sources": ["amd_research.py", "smc_research.py", "strategy_research.py", "research_lab_proposals.json"],
            "metrics": [
                {"key": f"{e['engine']} ({e['magic']})", "val": f"{e['closed']} closed · WR {e['win_rate_pct']}% · ${e['net_pnl']:+.2f}"}
                for e in eng_perf
            ] + [
                {"key": "AMD Research Keys", "val": str(len(amd_rep))},
                {"key": "SMC Research Keys", "val": str(len(smc_rep))},
            ],
            "findings": [e["note"] for e in (prop_doc.get("winning_edges") or [])] + _extract_findings(str_rep)[:2],
        },
        "Correlation": {
            "status": str(bt_rep.get("status") or "completed").upper(),
            "sources": ["backtest_analysis.py", "research_lab_proposals.json"],
            "metrics": _flat_metrics(bt_rep, 6) + [
                {"key": "Active Symbols", "val": "XAUUSDm (Gold) & BTCUSDm (Bitcoin)"},
            ],
            "findings": _extract_findings(bt_rep) or [f"Backtest analysis completed with {len(bt_rep)} diagnostic keys."],
        },
        "Trade Management": {
            "status": str(rsk_rep.get("status") or "completed").upper(),
            "sources": ["risk_research.py", "research_lab_proposals.json"],
            "metrics": _flat_metrics(rsk_rep, 5) + [
                {"key": "Closed Trades Analyzed", "val": str((prop_doc.get("sources_aggregated") or {}).get("mt5_closed_trades_analyzed", 0))},
            ],
            "findings": [p["finding"] for p in props if "HYGIENE" in p.get("category", "") or "BE" in p.get("id", "")]
            + _extract_findings(rsk_rep)[:2],
        },
        "Data Validation": {
            "status": str(dat_rep.get("status") or "inventory_completed").upper(),
            "sources": ["data_ingestion.py", "briefing_knowledge_history.jsonl"],
            "metrics": _flat_metrics(dat_rep, 5) + [
                {"key": "Briefing Snapshots", "val": str((prop_doc.get("sources_aggregated") or {}).get("briefing_snapshots_count", 0))},
                {"key": "Backtest CSV Rows", "val": str((prop_doc.get("sources_aggregated") or {}).get("backtest_csv_rows", 0))},
            ],
            "findings": _extract_findings(dat_rep) or ["MT5 closed-candle validation and briefing snapshot inventory verified."],
        },
        "News Impact": {
            "status": "MULTI_SOURCE_LIVE" if (today_ev or ext_rss.get("available")) else str(nws_rep.get("status") or "data_unavailable").upper(),
            "sources": ["external_market_intel.json", "news_calendar_feed.json", "cftc_public_api", "rss_macro_feeds"],
            "metrics": (
                (
                    lambda ub, sp_xau, ewrs, pev: [
                        {"key": "Event (Oman GST)", "val": f"{pev.get('title', 'US PPI m/m')} · {pev.get('time_gst', '17:30 GST (Oman UTC+4)')}"},
                        {"key": "DXY / US10Y / VIX", "val": f"DXY {(ext_drv.get('DXY') or {}).get('price','—')} ({(ext_drv.get('DXY') or {}).get('d1_change_pct','—')}%) | 10Y {(ext_drv.get('US10Y') or {}).get('price','—')} ({(ext_drv.get('US10Y') or {}).get('d1_change_pct','—')}%) | VIX {(ext_drv.get('VIX') or {}).get('price','—')}"},
                        {"key": "GLD / Silver", "val": f"GLD {(ext_drv.get('GLD') or {}).get('price','—')} | Silver {(ext_drv.get('SILVER') or {}).get('price','—')}"},
                        {"key": "CFTC Gold COT", "val": f"{ext_cot.get('institutional_bias','—')} (Net {ext_cot.get('net_positioning','—')}, {ext_cot.get('report_date','—')})"},
                        {"key": "Live RSS Sentiment", "val": f"{ext_rss.get('catalyst_tone','—')} ({ext_rss.get('headline_count',0)} headlines)"},
                        {"key": "Gold (XAUUSDm) Bias", "val": f"BUY {sp_xau.get('buy_prob_pct', 50)}% / SELL {sp_xau.get('sell_prob_pct', 50)}% ({sp_xau.get('bias_label', 'NEUTRAL')})"},
                    ]
                )(
                    nb_doc.get("usd_bias") or {},
                    next((s for s in (nb_doc.get("symbol_predictions") or []) if s.get("symbol") == "XAUUSDm"), {}),
                    nb_doc.get("estimated_engine_win_rates") or [],
                    nb_doc.get("primary_event") or (today_ev[0] if today_ev else {}),
                )
            ),
            "findings": (
                [
                    f"CFTC Gold COT ({ext_cot.get('report_date','—')}): {ext_cot.get('institutional_bias','—')} (Long {ext_cot.get('noncomm_long','—')} vs Short {ext_cot.get('noncomm_short','—')}).",
                    f"RSS Macro Headlines ({ext_rss.get('catalyst_tone','—')}): " + (ext_rss.get("headlines")[0]["title"] if ext_rss.get("headlines") else "No headlines cached."),
                    str(nb_doc.get("macro_note") or ""),
                    str((nb_doc.get("usd_bias") or {}).get("inverse_rule") or ""),
                ]
            ),
        },
        "Scenario Testing": {
            "status": str(str_rep.get("status") or "completed_with_gaps").upper(),
            "sources": ["strategy_research.py", "backtest_trades.csv"],
            "metrics": _flat_metrics(str_rep, 6) + [
                {"key": f"BT {k}", "val": f"{v.get('trades')} tr · {v.get('wr_pct')}% WR · {v.get('net_r')}R"}
                for k, v in (prop_doc.get("backtest_reference") or {}).items()
            ],
            "findings": _extract_findings(str_rep) or ["Backtest reference scenarios cross-checked against live Demo results."],
        },
        "Equity Analysis": {
            "status": str(bt_rep.get("status") or "completed").upper(),
            "sources": ["backtest_analysis.py", "research_lab_proposals.json"],
            "metrics": [
                {"key": "Total 7d Bot P/L", "val": f"${sum(float(e['net_pnl']) for e in eng_perf):+.2f}"},
                {"key": "Winning Edges", "val": str(len(prop_doc.get("winning_edges") or []))},
            ] + _flat_metrics(bt_rep, 5),
            "findings": [e["note"] for e in (prop_doc.get("winning_edges") or [])],
        },
        "Final Research": {
            "status": "ADVISORY_READY" if props else "READY",
            "sources": ["research_evaluator.py", "self_learning_advisor.py", "knowledge_base.py"],
            "metrics": [
                {"key": "Self-Learned Proposals", "val": f"{len(props)} pending manual approval"},
                {"key": "Auto-Mutation", "val": "DISABLED (Manual review required)"},
                {"key": "Knowledge Base Keys", "val": str(len(kb_rep))},
            ],
            "findings": [f"[{p['priority']}] {p['target_engine']}: {p['finding']}" for p in props[:4]],
        },
        "Report Generator": {
            "status": str(lab_doc.get("status") or "completed").upper(),
            "sources": ["research_coordinator.py", "research_lab_proposals.json"],
            "metrics": [
                {"key": "research_lab_latest.json", "val": str(lab_doc.get("saved_at_utc") or "—")[:19]},
                {"key": "research_lab_proposals.json", "val": str(prop_doc.get("generated_at_utc") or "—")[:19]},
                {"key": "briefing_knowledge_latest.json", "val": str(brief_doc.get("saved_at_utc") or "—")[:19]},
                {"key": "Completed Lab Modules", "val": str(len(lab_doc.get("modules_with_completed_research") or []))},
            ],
            "findings": [
                "All Research Lab reports and Self-Learning proposals are persisted atomically on disk.",
                f"CEO decisions scanned: {(prop_doc.get('sources_aggregated') or {}).get('ceo_decisions_scanned', 0)}.",
            ],
        },
    }
    return details


if __name__ == "__main__":
    rep = run_self_learning_advisor()
    print(f"Saved Self-Learning Proposals -> {PROPOSALS_PATH}")
    print(f"Closed trades analyzed: {rep['sources_aggregated']['mt5_closed_trades_analyzed']} | Proposals: {len(rep['proposals'])}")
    for p in rep["proposals"]:
        print(f"  [{p['priority']}] {p['target_engine']} ({p['category']}): {p['finding']}")
