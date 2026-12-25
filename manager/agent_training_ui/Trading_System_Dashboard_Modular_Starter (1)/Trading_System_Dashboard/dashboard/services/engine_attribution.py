"""Unified engine source attribution registry for the NOUFAL Trading Dashboard.

Single source of truth mapping MT5 magic numbers, order comments, and strategy
names to consistent dashboard labels across Live Trade, Reports, and Lessons:
    - 270001 / Noufal_AI_Manager    -> NOUFAL             (Legacy AMD / SMC)
    - 270002 / NOUFAL_SR_SHIFT*     -> NOUFAL_SR_SHIFT    (SR_SHIFT Option A / Setup 4 XAU)
    - 270003 / NOUFAL_EMA_12_200*   -> NOUFAL_EMA_12_200  (EMA_PULL12 Setup 4 BTC)
    - 270004 / NOUFAL_TG_SIGNAL*    -> NOUFAL_TG_SIGNAL   (Telegram @XAUUSDGOLDMASTER64)
    - Anything else                 -> OTHER
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

GST_TZ = timezone(timedelta(hours=4))


def _extract_trade_date_gst(raw_time: Any, fallback_date: str) -> str:
    """Resolve an explicit YYYY-MM-DD date key (Oman GST / UTC+4) from a trade timestamp."""
    s = str(raw_time or "").strip()
    if not s or s.upper() in {"OPEN", "—", "-"}:
        return fallback_date
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone(GST_TZ).strftime("%Y-%m-%d")
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        pass
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    if len(s) >= 10 and s[4] == "." and s[7] == ".":
        return s[:10].replace(".", "-")
    return fallback_date


ENGINE_REGISTRY: Sequence[Dict[str, Any]] = (
    {
        "source": "NOUFAL_SR_SHIFT",
        "engine": "SR_SHIFT",
        "magic": 270002,
        "comment_prefix": "NOUFAL_SR_SHIFT",
        "label": "SR+Shift (Option A / Setup 4 XAU)",
    },
    {
        "source": "NOUFAL_EMA_12_200",
        "engine": "EMA_PULL12",
        "magic": 270003,
        "comment_prefix": "NOUFAL_EMA_12_200",
        "label": "EMA 12/200 (Setup 4 BTC)",
    },
    {
        "source": "NOUFAL_TG_SIGNAL",
        "engine": "TG_SIGNAL",
        "magic": 270004,
        "comment_prefix": "NOUFAL_TG_SIGNAL",
        "label": "Telegram @XAUUSDGOLDMASTER64",
    },
    {
        "source": "NOUFAL",
        "engine": "AMD_SMC",
        "magic": 270001,
        "comment_prefix": "Noufal_AI_Manager",
        "label": "Legacy AMD / SMC",
    },
)

KNOWN_NOUFAL_SOURCES = frozenset(entry["source"] for entry in ENGINE_REGISTRY)


def classify_trade_source(
    magic: Any = 0,
    comment: Any = "",
    strategy: Any = "",
) -> str:
    """Return canonical dashboard source label from MT5 magic, comment, or strategy."""
    try:
        magic_int = int(magic or 0)
    except (TypeError, ValueError):
        magic_int = 0
    text = str(comment or "").strip().upper()
    strat = str(strategy or "").strip().upper()

    if magic_int == 270004 or text.startswith("NOUFAL_TG_SIGNAL") or strat in {"TG_SIGNAL", "NOUFAL_TG_SIGNAL"}:
        return "NOUFAL_TG_SIGNAL"
    if magic_int == 270003 or text.startswith("NOUFAL_EMA_12_200") or strat in {"EMA_PULL12", "NOUFAL_EMA_12_200"}:
        return "NOUFAL_EMA_12_200"
    if magic_int == 270002 or text.startswith("NOUFAL_SR_SHIFT") or strat in {"SR_SHIFT", "NOUFAL_SR_SHIFT"}:
        return "NOUFAL_SR_SHIFT"
    if magic_int == 270001 or text.startswith("NOUFAL_AI_MANAGER") or strat in {"AMD", "SMC", "AMD_SMC"}:
        return "NOUFAL"
    return "OTHER"


def summarize_by_engine(
    positions: Optional[Sequence[Dict[str, Any]]],
    trade_history: Optional[Sequence[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """Aggregate open positions and 7-day Demo deal history per source engine."""
    buckets: Dict[str, Dict[str, Any]] = {}
    for entry in ENGINE_REGISTRY:
        buckets[entry["source"]] = {
            "source": entry["source"],
            "engine": entry["engine"],
            "magic": entry["magic"],
            "comment_prefix": entry["comment_prefix"],
            "label": entry["label"],
            "open_positions": 0,
            "floating_pnl": 0.0,
            "deals_7d": 0,
            "closed_deals_7d": 0,
            "realized_pnl_7d": 0.0,
        }
    buckets["OTHER"] = {
        "source": "OTHER",
        "engine": "OTHER",
        "magic": None,
        "comment_prefix": "—",
        "label": "Manual / Other EA",
        "open_positions": 0,
        "floating_pnl": 0.0,
        "deals_7d": 0,
        "closed_deals_7d": 0,
        "realized_pnl_7d": 0.0,
    }

    for pos in positions or ():
        if not isinstance(pos, dict):
            continue
        src = pos.get("source") or classify_trade_source(pos.get("magic"), pos.get("comment"))
        if src not in buckets:
            src = "OTHER"
        buckets[src]["open_positions"] += 1
        try:
            buckets[src]["floating_pnl"] += float(pos.get("profit", 0.0) or 0.0)
        except (TypeError, ValueError):
            pass

    for deal in trade_history or ():
        if not isinstance(deal, dict):
            continue
        src = deal.get("source") or classify_trade_source(deal.get("magic"), deal.get("comment"))
        if src not in buckets:
            src = "OTHER"
        buckets[src]["deals_7d"] += 1
        if str(deal.get("entry", "")).upper() == "CLOSE":
            buckets[src]["closed_deals_7d"] += 1
        try:
            buckets[src]["realized_pnl_7d"] += float(deal.get("profit", 0.0) or 0.0)
        except (TypeError, ValueError):
            pass

    rows: List[Dict[str, Any]] = []
    for key in [e["source"] for e in ENGINE_REGISTRY] + ["OTHER"]:
        row = buckets[key]
        row["floating_pnl"] = round(row["floating_pnl"], 2)
        row["realized_pnl_7d"] = round(row["realized_pnl_7d"], 2)
        rows.append(row)
    return rows


def build_engine_boxes(
    positions: Optional[Sequence[Dict[str, Any]]],
    trade_history: Optional[Sequence[Dict[str, Any]]],
    sr_events: Optional[Sequence[Dict[str, Any]]] = None,
    tg_events: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Build 4 dedicated engine boxes (270002, 270003, 270004, 270001) with trades, TP/SL counts, WR, SL & TP."""
    # Optional SL/TP lookup from isolated journals by ticket/symbol+direction
    journal_sltp: Dict[int, Dict[str, Any]] = {}
    for ev in list(sr_events or ()) + list(tg_events or ()):
        if not isinstance(ev, dict):
            continue
        ex = ev.get("execution") if isinstance(ev.get("execution"), dict) else {}
        tk = ex.get("ticket") or ev.get("ticket")
        try:
            tk_int = int(tk or 0)
        except (TypeError, ValueError):
            tk_int = 0
        if tk_int > 0:
            journal_sltp[tk_int] = {
                "stop_loss": ex.get("stop_loss") or ev.get("stop_loss"),
                "take_profit": ex.get("take_profit") or ev.get("take_profit"),
                "entry": ex.get("entry_price") or ev.get("entry"),
                "comment": ex.get("order_comment") or ev.get("order_comment") or "",
            }

    boxes: Dict[str, Dict[str, Any]] = {}
    for entry in ENGINE_REGISTRY:
        boxes[entry["source"]] = {
            "source": entry["source"],
            "engine": entry["engine"],
            "magic": entry["magic"],
            "comment_prefix": entry["comment_prefix"],
            "label": entry["label"],
            "total_trades": 0,
            "open_count": 0,
            "closed_count": 0,
            "tp_hits": 0,
            "sl_hits": 0,
            "be_hits": 0,
            "win_rate_pct": None,
            "floating_pnl": 0.0,
            "realized_pnl": 0.0,
            "trades": [],
        }

    seen_pos_ids: Dict[str, set] = {k: set() for k in boxes}

    # 1. Active open MT5 positions
    for pos in positions or ():
        if not isinstance(pos, dict):
            continue
        src = pos.get("source") or classify_trade_source(pos.get("magic"), pos.get("comment"))
        if src not in boxes:
            continue
        b = boxes[src]
        ticket = int(pos.get("ticket", 0) or 0)
        if ticket > 0:
            seen_pos_ids[src].add(ticket)
        pnl = float(pos.get("profit", 0.0) or 0.0)
        b["open_count"] += 1
        b["total_trades"] += 1
        b["floating_pnl"] += pnl
        b["trades"].append(
            {
                "ticket": ticket,
                "symbol": str(pos.get("symbol", "—")),
                "side": str(pos.get("side", "—")),
                "status": "OPEN",
                "entry": pos.get("price_open"),
                "stop_loss": pos.get("stop_loss"),
                "take_profit": pos.get("take_profit"),
                "profit": round(pnl, 2),
                "time": str(pos.get("time") or "OPEN"),
                "comment": str(pos.get("comment") or b["comment_prefix"]),
            }
        )

    # 2. Group 7-day MT5 deals by position_id so OPEN + CLOSE pair cleanly into one trade
    grouped: Dict[Tuple[str, int], Dict[str, Any]] = {}
    for deal in trade_history or ():
        if not isinstance(deal, dict):
            continue
        src = deal.get("source") or classify_trade_source(deal.get("magic"), deal.get("comment"))
        if src not in boxes:
            continue
        pid = int(deal.get("position_id", 0) or deal.get("order", 0) or deal.get("ticket", 0) or 0)
        if pid in seen_pos_ids[src]:
            # Already shown as OPEN position above
            continue
        key = (src, pid)
        rec = grouped.setdefault(
            key,
            {
                "ticket": pid,
                "symbol": str(deal.get("symbol", "—")),
                "side": None,
                "entry": None,
                "exit": None,
                "stop_loss": None,
                "take_profit": None,
                "profit": 0.0,
                "closed": False,
                "reason": "",
                "time": str(deal.get("time") or ""),
                "comment": str(deal.get("comment") or ""),
            },
        )
        entry_kind = str(deal.get("entry", "")).upper()
        if entry_kind == "OPEN":
            rec["side"] = str(deal.get("side", "—"))
            rec["entry"] = deal.get("price")
            if deal.get("comment"):
                rec["comment"] = str(deal.get("comment"))
        elif entry_kind == "CLOSE":
            rec["closed"] = True
            rec["exit"] = deal.get("price")
            rec["profit"] += float(deal.get("profit", 0.0) or 0.0)
            rec["reason"] = str(deal.get("reason") or rec["reason"] or "").upper()
            if deal.get("time"):
                rec["time"] = str(deal.get("time"))
        if deal.get("stop_loss") is not None and float(deal.get("stop_loss") or 0) > 0:
            rec["stop_loss"] = deal.get("stop_loss")
        if deal.get("take_profit") is not None and float(deal.get("take_profit") or 0) > 0:
            rec["take_profit"] = deal.get("take_profit")

    for (src, pid), rec in grouped.items():
        b = boxes[src]
        jmeta = journal_sltp.get(pid) or {}
        if rec["stop_loss"] is None:
            rec["stop_loss"] = jmeta.get("stop_loss")
        if rec["take_profit"] is None:
            rec["take_profit"] = jmeta.get("take_profit")
        if rec["entry"] is None:
            rec["entry"] = jmeta.get("entry")
        if not rec["comment"]:
            rec["comment"] = str(jmeta.get("comment") or b["comment_prefix"])

        b["total_trades"] += 1
        pnl = round(float(rec["profit"]), 2)
        if rec["closed"]:
            b["closed_count"] += 1
            b["realized_pnl"] += pnl
            reason = rec["reason"]
            if reason == "TP" or (not reason and pnl > 0):
                b["tp_hits"] += 1
                status = "TP HIT"
            elif reason == "SL" or (not reason and pnl < 0):
                b["sl_hits"] += 1
                status = "SL HIT"
            else:
                b["be_hits"] += 1
                status = "BE / CLOSED"
        else:
            status = "OPEN"

        b["trades"].append(
            {
                "ticket": pid,
                "symbol": rec["symbol"],
                "side": rec["side"] or "—",
                "status": status,
                "entry": rec["entry"],
                "stop_loss": rec["stop_loss"],
                "take_profit": rec["take_profit"],
                "profit": pnl,
                "time": rec["time"] or "—",
                "comment": rec["comment"],
            }
        )

    today_gst = datetime.now(GST_TZ).strftime("%Y-%m-%d")

    out: List[Dict[str, Any]] = []
    for entry in ENGINE_REGISTRY:
        b = boxes[entry["source"]]
        b["floating_pnl"] = round(b["floating_pnl"], 2)
        b["realized_pnl"] = round(b["realized_pnl"], 2)
        decided = b["tp_hits"] + b["sl_hits"]
        b["win_rate_pct"] = round((b["tp_hits"] / decided) * 100.0, 1) if decided > 0 else None

        # Compute explicit date-bucketed history (Oman GST / UTC+4) BEFORE slicing display trades
        daily_map: Dict[str, Dict[str, Any]] = {}
        for tr in b["trades"]:
            dkey = _extract_trade_date_gst(tr.get("time"), today_gst)
            tr["date"] = dkey
            row = daily_map.setdefault(
                dkey,
                {
                    "date": dkey,
                    "trades": 0,
                    "tp": 0,
                    "sl": 0,
                    "be": 0,
                    "open": 0,
                    "net_pnl": 0.0,
                },
            )
            row["trades"] += 1
            st_up = str(tr.get("status") or "").upper()
            if st_up == "TP HIT":
                row["tp"] += 1
            elif st_up == "SL HIT":
                row["sl"] += 1
            elif st_up == "OPEN":
                row["open"] += 1
            else:
                row["be"] += 1
            row["net_pnl"] = round(row["net_pnl"] + float(tr.get("profit", 0.0) or 0.0), 2)

        today_row = daily_map.get(today_gst) or {
            "date": today_gst,
            "trades": 0,
            "tp": 0,
            "sl": 0,
            "be": 0,
            "open": 0,
            "net_pnl": 0.0,
        }
        b["today_date"] = today_gst
        b["today_trades"] = int(today_row["trades"])
        b["today_tp"] = int(today_row["tp"])
        b["today_sl"] = int(today_row["sl"])
        b["today_be"] = int(today_row["be"])
        b["today_open"] = int(today_row["open"])
        b["today_pnl"] = round(float(today_row["net_pnl"]), 2)
        b["daily_history"] = [
            daily_map[k] for k in sorted(daily_map.keys(), reverse=True)
        ]

        # Sort trades newest-first for drill-down display (keep up to 40 for date filtering)
        b["trades"] = sorted(
            b["trades"],
            key=lambda x: str(x.get("time") or ""),
            reverse=True,
        )[:40]
        out.append(b)
    return out

