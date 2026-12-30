"""Briefing Key Levels, Liquidity Heatmap & Research Lab Auto-Feed Bridge.

Read-only market structure analyzer + append-only Research Lab knowledge store
bridge for NOUFAL Morning/Evening Briefings and Voice Notes.

- Zero order execution, zero strategy mutations, zero changes to existing
  backtest/shadow/research files.
- Computes from live MT5 closed/current bars (never fabricated):
    1. Today's Major High & Low, PDH/PDL, and Asia/London/NY session extremes.
    2. Major Support & Resistance fields (H4/H1 swing reaction & supply/demand zones
       with price distance/context).
    3. Liquidity Heatmap zones (buy-side & sell-side pools around equal highs/lows,
       session highs/lows, range boundaries, tick-volume swings, and psychological
       levels — explicitly noting derivation from OHLC/swing/volume structure rather
       than Level-2 order-book depth).
- Auto-feeds structured daily Morning/Evening snapshots into:
    manager/modules/research_lab/reports/briefing_knowledge_latest.json
    manager/modules/research_lab/reports/briefing_knowledge_history.jsonl
"""

from __future__ import annotations

import json
import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


LAB_DIR = Path(__file__).resolve().parent
REPORTS_DIR = LAB_DIR / "reports"
LATEST_SNAPSHOT_PATH = REPORTS_DIR / "briefing_knowledge_latest.json"
HISTORY_SNAPSHOT_PATH = REPORTS_DIR / "briefing_knowledge_history.jsonl"

LIQUIDITY_DATA_BASIS = (
    "Derived from MT5 OHLC swing, session extreme, range boundary, psychological "
    "level, and tick-volume structure (not full Level-2 order-book depth)."
)

_CACHE_LOCK = threading.RLock()
_LEVELS_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_LAST_AUTO_SAVE_TS: float = 0.0


def _round_px(symbol: str, val: Optional[float]) -> Optional[float]:
    if val is None or not isinstance(val, (int, float)) or math.isnan(val) or math.isinf(val):
        return None
    decimals = 2 if any(k in symbol.upper() for k in ("BTC", "XAU", "USTEC", "NAS", "US100")) else 5
    return round(float(val), decimals)


def _find_swings(bars: List[Dict[str, float]], wing: int = 2) -> Tuple[List[Dict[str, float]], List[Dict[str, float]]]:
    """Identify fractal swing highs and swing lows from closed OHLC bars."""
    highs: List[Dict[str, float]] = []
    lows: List[Dict[str, float]] = []
    n = len(bars)
    if n < (wing * 2 + 1):
        return highs, lows
    for i in range(wing, n - wing):
        h = bars[i]["high"]
        l = bars[i]["low"]
        if all(h >= bars[j]["high"] for j in range(i - wing, i + wing + 1) if j != i):
            highs.append({"price": h, "vol": bars[i]["vol"], "time": bars[i]["time"]})
        if all(l <= bars[j]["low"] for j in range(i - wing, i + wing + 1) if j != i):
            lows.append({"price": l, "vol": bars[i]["vol"], "time": bars[i]["time"]})
    return highs, lows


def _cluster_levels(
    points: List[Dict[str, Any]],
    tolerance: float,
    current_price: float,
    symbol: str,
) -> List[Dict[str, Any]]:
    """Cluster nearby swing points into Support/Resistance price zones."""
    if not points or tolerance <= 0:
        return []
    ordered = sorted(points, key=lambda p: p["price"])
    clusters: List[List[Dict[str, Any]]] = []
    for pt in ordered:
        if not clusters:
            clusters.append([pt])
            continue
        last_mid = sum(x["price"] for x in clusters[-1]) / len(clusters[-1])
        if abs(pt["price"] - last_mid) <= tolerance:
            clusters[-1].append(pt)
        else:
            clusters.append([pt])

    zones: List[Dict[str, Any]] = []
    for grp in clusters:
        prices = [x["price"] for x in grp]
        tfs = sorted({str(x.get("tf", "H1")) for x in grp})
        weight = sum(float(x.get("weight", 1.0)) for x in grp)
        z_low = min(prices)
        z_high = max(prices)
        mid = sum(prices) / len(prices)
        dist = mid - current_price
        dist_pct = (dist / current_price * 100.0) if current_price > 0 else 0.0
        side = "RESISTANCE" if mid >= current_price else "SUPPORT"
        tf_label = "+".join(tfs)
        role = (
            f"{tf_label} Major Supply / Resistance"
            if side == "RESISTANCE"
            else f"{tf_label} Major Demand / Support"
        )
        zones.append(
            {
                "type": side,
                "timeframe": tf_label,
                "label": role,
                "zone_low": _round_px(symbol, z_low),
                "zone_high": _round_px(symbol, z_high),
                "mid": _round_px(symbol, mid),
                "touches": len(grp),
                "strength_score": round(weight, 1),
                "distance_pts": _round_px(symbol, dist),
                "distance_pct": round(dist_pct, 3),
            }
        )
    return zones


def _compute_psych_levels(symbol: str, current_price: float) -> List[float]:
    if current_price <= 0:
        return []
    step = 50.0 if "XAU" in symbol.upper() else (1000.0 if "BTC" in symbol.upper() else 0.01)
    base = math.floor(current_price / step) * step
    return [base - step, base, base + step, base + 2 * step]


def _extract_session_extremes(h1_bars: List[Dict[str, float]], symbol: str) -> Dict[str, Dict[str, Optional[float]]]:
    """Extract Asia (00-07 UTC), London (07-13 UTC), and New York (13-21 UTC) highs & lows for latest trading day."""
    out: Dict[str, Dict[str, Optional[float]]] = {
        "asia": {"high": None, "low": None, "bars": 0},
        "london": {"high": None, "low": None, "bars": 0},
        "new_york": {"high": None, "low": None, "bars": 0},
    }
    if not h1_bars:
        return out
    latest_day = datetime.fromtimestamp(h1_bars[-1]["time"], tz=timezone.utc).date()
    day_bars = [
        b for b in h1_bars
        if datetime.fromtimestamp(b["time"], tz=timezone.utc).date() == latest_day
    ]
    for b in day_bars:
        hr = datetime.fromtimestamp(b["time"], tz=timezone.utc).hour
        if 0 <= hr < 7:
            sess = "asia"
        elif 7 <= hr < 13:
            sess = "london"
        elif 13 <= hr < 21:
            sess = "new_york"
        else:
            continue
        cur = out[sess]
        cur["high"] = b["high"] if cur["high"] is None else max(cur["high"], b["high"])
        cur["low"] = b["low"] if cur["low"] is None else min(cur["low"], b["low"])
        cur["bars"] = int(cur["bars"] or 0) + 1
    for sess in out:
        out[sess]["high"] = _round_px(symbol, out[sess]["high"])
        out[sess]["low"] = _round_px(symbol, out[sess]["low"])
    return out


def _build_liquidity_heatmap(
    symbol: str,
    current_price: float,
    tolerance: float,
    day_high: Optional[float],
    day_low: Optional[float],
    pdh: Optional[float],
    pdl: Optional[float],
    sessions: Dict[str, Dict[str, Optional[float]]],
    h1_highs: List[Dict[str, float]],
    h1_lows: List[Dict[str, float]],
    h4_highs: List[Dict[str, float]],
    h4_lows: List[Dict[str, float]],
) -> List[Dict[str, Any]]:
    """Build Buy-Side & Sell-Side Liquidity Heatmap pools from OHLC swing/session/volume structure."""
    candidates: List[Dict[str, Any]] = []

    def add_cand(px: Optional[float], src: str, weight: float, bias: Optional[str] = None) -> None:
        if px is None or not isinstance(px, (int, float)):
            return
        val = float(px)
        if bias == "SELL_SIDE":
            # Strictly drop swept/broken SSL levels that now lie above current price
            if current_price > 0 and val > current_price:
                return
            side = "SELL_SIDE"
        elif bias == "BUY_SIDE":
            # Strictly drop swept/broken BSL levels that now lie below current price
            if current_price > 0 and val < current_price:
                return
            side = "BUY_SIDE"
        else:
            side = "BUY_SIDE" if val >= current_price else "SELL_SIDE"
        candidates.append({"price": val, "source": src, "weight": weight, "side": side})

    add_cand(pdh, "PDH (Prev Day High)", 3.0, "BUY_SIDE")
    add_cand(pdl, "PDL (Prev Day Low)", 3.0, "SELL_SIDE")
    add_cand(day_high, "Today High", 2.8, "BUY_SIDE")
    add_cand(day_low, "Today Low", 2.8, "SELL_SIDE")

    for s_name, s_vals in sessions.items():
        lbl = s_name.replace("_", " ").title()
        add_cand(s_vals.get("high"), f"{lbl} Session High", 2.0, "BUY_SIDE")
        add_cand(s_vals.get("low"), f"{lbl} Session Low", 2.0, "SELL_SIDE")

    # Equal Highs / Equal Lows clusters from H1 swings (deduplicated: each cluster added once)
    for arr, tag, side in ((h1_highs, "Equal Highs (EQH)", "BUY_SIDE"), (h1_lows, "Equal Lows (EQL)", "SELL_SIDE")):
        recent = sorted(
            [float(x["price"]) for x in arr[-18:] if isinstance(x.get("price"), (int, float))]
        )
        i = 0
        while i < len(recent):
            cluster = [recent[i]]
            j = i + 1
            while j < len(recent) and abs(recent[j] - cluster[0]) <= tolerance * 0.75:
                cluster.append(recent[j])
                j += 1
            if len(cluster) >= 2:
                anchor_px = max(cluster) if side == "BUY_SIDE" else min(cluster)
                add_cand(anchor_px, f"{tag} ({len(cluster)}x)", 2.5 + 0.4 * len(cluster), side)
            i = j

    # High tick-volume H4/H1 range boundaries
    for arr, tag, side in ((h4_highs[-8:], "H4 Range High", "BUY_SIDE"), (h4_lows[-8:], "H4 Range Low", "SELL_SIDE")):
        if arr:
            vols = [x["vol"] for x in arr if x["vol"] > 0]
            avg_v = (sum(vols) / len(vols)) if vols else 0.0
            for pt in arr:
                w = 2.4 if (avg_v > 0 and pt["vol"] >= avg_v * 1.2) else 1.5
                lbl = f"{tag} (High Vol)" if w > 2.0 else tag
                add_cand(pt["price"], lbl, w, side)

    for psych in _compute_psych_levels(symbol, current_price):
        if current_price > 0 and abs(psych - current_price) / current_price <= 0.035:
            add_cand(psych, f"Psychological {_round_px(symbol, psych)}", 1.8)

    if not candidates:
        return []

    # Merge nearby liquidity pools within tolerance, strictly separated by side (never mix BSL & SSL)
    pools: List[Dict[str, Any]] = []
    for side in ("BUY_SIDE", "SELL_SIDE"):
        side_cands = sorted([c for c in candidates if c["side"] == side], key=lambda c: c["price"])
        merged: List[List[Dict[str, Any]]] = []
        for c in side_cands:
            if not merged:
                merged.append([c])
                continue
            anchor = max(x["price"] for x in merged[-1]) if side == "BUY_SIDE" else min(x["price"] for x in merged[-1])
            if abs(c["price"] - anchor) <= tolerance:
                merged[-1].append(c)
            else:
                merged.append([c])

        for grp in merged:
            z_low = min(x["price"] for x in grp)
            z_high = max(x["price"] for x in grp)
            # Anchor BUY_SIDE to cluster high (max) and SELL_SIDE to true cluster/swing low (min)
            anchor_px = z_high if side == "BUY_SIDE" else z_low
            total_w = sum(x["weight"] for x in grp)
            srcs = []
            for x in grp:
                if x["source"] not in srcs:
                    srcs.append(x["source"])
            dist = anchor_px - current_price
            dist_pct = (dist / current_price * 100.0) if current_price > 0 else 0.0
            intensity = "HIGH" if total_w >= 4.5 else ("MEDIUM" if total_w >= 2.5 else "WATCH")
            pools.append(
                {
                    "side": side,
                    "price": _round_px(symbol, anchor_px),
                    "zone_low": _round_px(symbol, z_low),
                    "zone_high": _round_px(symbol, z_high),
                    "intensity": intensity,
                    "heat_score": round(total_w, 1),
                    "sources": srcs[:4],
                    "distance_pts": _round_px(symbol, dist),
                    "distance_pct": round(dist_pct, 3),
                }
            )

    # Keep top 3 Buy-Side (above price) and top 3 Sell-Side (below price) closest/strongest
    bsl = sorted(
        [p for p in pools if p["side"] == "BUY_SIDE" and p["distance_pts"] is not None and abs(p["distance_pct"]) <= 4.0],
        key=lambda p: (-p["heat_score"], abs(p["distance_pct"])),
    )[:3]
    ssl = sorted(
        [p for p in pools if p["side"] == "SELL_SIDE" and p["distance_pts"] is not None and abs(p["distance_pct"]) <= 4.0],
        key=lambda p: (-p["heat_score"], abs(p["distance_pct"])),
    )[:3]
    return sorted(bsl + ssl, key=lambda p: -(p["price"] or 0.0))


def _bars_from_rates(rates: Any) -> List[Dict[str, float]]:
    out: List[Dict[str, float]] = []
    if rates is None:
        return out
    for r in rates:
        out.append(
            {
                "time": float(r["time"]),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "vol": float(r["tick_volume"]) if "tick_volume" in r.dtype.names else 0.0,
            }
        )
    return out


def analyze_market_levels_and_liquidity(
    symbols: Tuple[str, ...] = ("XAUUSDm", "BTCUSDm"),
    cache_ttl_seconds: float = 30.0,
) -> Dict[str, Any]:
    """Compute real MT5 Key Levels, H4/H1 S/R Fields, and Liquidity Heatmap Zones."""
    now_ts = time.time()
    with _CACHE_LOCK:
        if _LEVELS_CACHE["data"] is not None and (now_ts - _LEVELS_CACHE["ts"]) < cache_ttl_seconds:
            return _LEVELS_CACHE["data"]

    utc_now = datetime.now(timezone.utc)
    period = "MORNING" if utc_now.hour < 12 else "EVENING"
    result: Dict[str, Any] = {
        "generated_at_utc": utc_now.isoformat(timespec="seconds"),
        "briefing_period": period,
        "mt5_available": False,
        "liquidity_data_basis": LIQUIDITY_DATA_BASIS,
        "symbols": [],
    }

    try:
        import MetaTrader5 as mt5
    except Exception:
        with _CACHE_LOCK:
            _LEVELS_CACHE["ts"] = now_ts
            _LEVELS_CACHE["data"] = result
        return result

    if not mt5.initialize():
        with _CACHE_LOCK:
            _LEVELS_CACHE["ts"] = now_ts
            _LEVELS_CACHE["data"] = result
        return result

    try:
        result["mt5_available"] = True
        for sym in symbols:
            mt5.symbol_select(sym, True)
            tick = mt5.symbol_info_tick(sym)
            if tick is None:
                continue
            bid = float(tick.bid)
            ask = float(tick.ask)
            cur_px = (bid + ask) / 2.0 if (bid > 0 and ask > 0) else (bid or ask)

            d1_bars = _bars_from_rates(mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_D1, 0, 5))
            h4_bars = _bars_from_rates(mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_H4, 1, 120))
            h1_bars = _bars_from_rates(mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_H1, 1, 160))

            day_hi = _round_px(sym, d1_bars[-1]["high"]) if len(d1_bars) >= 1 else None
            day_lo = _round_px(sym, d1_bars[-1]["low"]) if len(d1_bars) >= 1 else None
            pdh = _round_px(sym, d1_bars[-2]["high"]) if len(d1_bars) >= 2 else None
            pdl = _round_px(sym, d1_bars[-2]["low"]) if len(d1_bars) >= 2 else None

            # Adaptive clustering tolerance from recent H1 ATR (fallback 0.14% of price)
            h1_ranges = [(b["high"] - b["low"]) for b in h1_bars[-24:] if b["high"] > b["low"]]
            atr_h1 = (sum(h1_ranges) / len(h1_ranges)) if h1_ranges else (cur_px * 0.002)
            tolerance = max(atr_h1 * 0.45, cur_px * 0.0012)

            h4_highs, h4_lows = _find_swings(h4_bars, wing=2)
            h1_highs, h1_lows = _find_swings(h1_bars, wing=2)

            sr_points: List[Dict[str, Any]] = []
            for pt in h4_highs[-24:] + h4_lows[-24:]:
                sr_points.append({"price": pt["price"], "tf": "H4", "weight": 2.2})
            for pt in h1_highs[-30:] + h1_lows[-30:]:
                sr_points.append({"price": pt["price"], "tf": "H1", "weight": 1.1})

            all_zones = _cluster_levels(sr_points, tolerance=tolerance, current_price=cur_px, symbol=sym)
            res_zones = sorted(
                [z for z in all_zones if z["type"] == "RESISTANCE"],
                key=lambda z: (abs(z["distance_pct"]), -z["strength_score"]),
            )[:3]
            sup_zones = sorted(
                [z for z in all_zones if z["type"] == "SUPPORT"],
                key=lambda z: (abs(z["distance_pct"]), -z["strength_score"]),
            )[:3]

            sessions = _extract_session_extremes(h1_bars, sym)
            liq_pools = _build_liquidity_heatmap(
                symbol=sym,
                current_price=cur_px,
                tolerance=tolerance,
                day_high=day_hi,
                day_low=day_lo,
                pdh=pdh,
                pdl=pdl,
                sessions=sessions,
                h1_highs=h1_highs,
                h1_lows=h1_lows,
                h4_highs=h4_highs,
                h4_lows=h4_lows,
            )

            result["symbols"].append(
                {
                    "symbol": sym,
                    "bid": _round_px(sym, bid),
                    "ask": _round_px(sym, ask),
                    "price": _round_px(sym, cur_px),
                    "day_high": day_hi,
                    "day_low": day_lo,
                    "pdh": pdh,
                    "pdl": pdl,
                    "atr_h1": _round_px(sym, atr_h1),
                    "sessions": sessions,
                    "resistance_zones": res_zones,
                    "support_zones": sup_zones,
                    "liquidity_heatmap": liq_pools,
                }
            )
    except Exception:
        pass
    finally:
        mt5.shutdown()

    with _CACHE_LOCK:
        _LEVELS_CACHE["ts"] = now_ts
        _LEVELS_CACHE["data"] = result
    return result


def save_briefing_snapshot_to_research_lab(
    market_context: Dict[str, Any],
    notes: Optional[List[Dict[str, Any]]] = None,
    account: Optional[Dict[str, Any]] = None,
    trigger: str = "auto_generated",
    min_interval_seconds: float = 900.0,
) -> Dict[str, Any]:
    """Auto-feed structured Morning/Evening briefing snapshot into Research Lab knowledge store."""
    global _LAST_AUTO_SAVE_TS
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    now_ts = time.time()
    utc_now = datetime.now(timezone.utc)
    day_key = utc_now.strftime("%Y-%m-%d")
    period = str(market_context.get("briefing_period") or ("MORNING" if utc_now.hour < 12 else "EVENING"))

    force_write = trigger in ("spoken", "manual", "voice_read_all", "voice_note")
    with _CACHE_LOCK:
        if (not force_write) and LATEST_SNAPSHOT_PATH.is_file() and (now_ts - _LAST_AUTO_SAVE_TS) < min_interval_seconds:
            return load_briefing_knowledge_meta(saved_now=False, trigger=trigger)

        snapshot = {
            "snapshot_id": f"{day_key}_{period}_{utc_now.strftime('%H%M%S')}",
            "date_utc": day_key,
            "briefing_period": period,
            "trigger": trigger,
            "saved_at_utc": utc_now.isoformat(timespec="seconds"),
            "liquidity_data_basis": market_context.get("liquidity_data_basis", LIQUIDITY_DATA_BASIS),
            "account_context": {
                "server": (account or {}).get("server"),
                "demo_verified": (account or {}).get("demo_verified"),
                "balance": (account or {}).get("balance"),
                "equity": (account or {}).get("equity"),
            },
            "symbols": market_context.get("symbols") or [],
            "voice_notes_summary": [
                {
                    "id": n.get("id"),
                    "kicker": n.get("kicker"),
                    "title": n.get("title"),
                    "summary": n.get("summary"),
                }
                for n in (notes or [])
                if isinstance(n, dict)
            ],
        }

        try:
            tmp_path = LATEST_SNAPSHOT_PATH.with_suffix(".json.tmp")
            tmp_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
            tmp_path.replace(LATEST_SNAPSHOT_PATH)
            with HISTORY_SNAPSHOT_PATH.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(snapshot, ensure_ascii=False, default=str) + "\n")
            _LAST_AUTO_SAVE_TS = now_ts
        except OSError:
            pass

    return load_briefing_knowledge_meta(saved_now=True, trigger=trigger)


def load_briefing_knowledge_meta(saved_now: bool = False, trigger: str = "read") -> Dict[str, Any]:
    """Return lightweight metadata about saved Research Lab briefing snapshots."""
    count = 0
    if HISTORY_SNAPSHOT_PATH.is_file():
        try:
            with HISTORY_SNAPSHOT_PATH.open("r", encoding="utf-8") as fh:
                count = sum(1 for line in fh if line.strip())
        except OSError:
            count = 0
    latest = {}
    if LATEST_SNAPSHOT_PATH.is_file():
        try:
            latest = json.loads(LATEST_SNAPSHOT_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            latest = {}
    return {
        "auto_feed_active": True,
        "saved_now": saved_now,
        "last_trigger": latest.get("trigger") or trigger,
        "briefing_period": latest.get("briefing_period") or "—",
        "saved_at_utc": latest.get("saved_at_utc"),
        "total_snapshots": count,
        "latest_path": str(LATEST_SNAPSHOT_PATH),
        "history_path": str(HISTORY_SNAPSHOT_PATH),
    }


def load_briefing_knowledge_summary(limit: int = 6) -> Dict[str, Any]:
    """Load latest snapshot + recent daily archive entries for Research Lab display."""
    latest: Dict[str, Any] = {}
    if LATEST_SNAPSHOT_PATH.is_file():
        try:
            latest = json.loads(LATEST_SNAPSHOT_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            latest = {}
    history: List[Dict[str, Any]] = []
    if HISTORY_SNAPSHOT_PATH.is_file():
        try:
            lines = [ln for ln in HISTORY_SNAPSHOT_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
            for ln in lines[-limit:]:
                try:
                    history.append(json.loads(ln))
                except ValueError:
                    continue
        except OSError:
            pass
    meta = load_briefing_knowledge_meta()
    return {
        "meta": meta,
        "latest": latest,
        "recent_snapshots": list(reversed(history)),
    }


_TUTOR_CACHE: Dict[str, Dict[str, Any]] = {}


def get_live_chart_tutor_data(
    symbol: str = "XAUUSDm",
    timeframe: str = "M5",
    bars_count: int = 100,
    trades: Optional[List[Dict[str, Any]]] = None,
    cache_ttl_seconds: float = 1.2,
) -> Dict[str, Any]:
    """Return real-time MT5 candlesticks (M1/M5/M15/H1), live Bid/Ask, key levels, S/R, Liquidity Heatmap, trades, and Tutor steps."""
    sym = symbol if symbol in ("XAUUSDm", "BTCUSDm", "USTECm") else "XAUUSDm"
    tf_norm = str(timeframe or "M5").upper().strip()
    tf_alias = {"1M": "M1", "5M": "M5", "15M": "M15", "1H": "H1", "M1": "M1", "M5": "M5", "M15": "M15", "H1": "H1"}
    tf_key = tf_alias.get(tf_norm, "M5")
    cache_key = f"{sym}:{tf_key}"
    now_ts = time.time()
    with _CACHE_LOCK:
        cached = _TUTOR_CACHE.get(cache_key)
        if cached and (now_ts - float(cached.get("ts", 0.0))) < cache_ttl_seconds and trades is None:
            return cached["data"]

    ctx = analyze_market_levels_and_liquidity(symbols=("XAUUSDm", "BTCUSDm", "USTECm"), cache_ttl_seconds=30.0)
    sym_ctx = next((s for s in (ctx.get("symbols") or []) if s.get("symbol") == sym), None) or {}
    candles: List[Dict[str, Any]] = []
    live_bid: Optional[float] = sym_ctx.get("bid")
    live_ask: Optional[float] = sym_ctx.get("ask")
    live_spread: Optional[float] = None
    tick_time_utc: Optional[str] = None

    try:
        import MetaTrader5 as mt5
        if mt5.initialize():
            try:
                mt5.symbol_select(sym, True)
                mt5_tf_map = {
                    "M1": mt5.TIMEFRAME_M1,
                    "M5": mt5.TIMEFRAME_M5,
                    "M15": mt5.TIMEFRAME_M15,
                    "H1": mt5.TIMEFRAME_H1,
                }
                mt5_tf = mt5_tf_map.get(tf_key, mt5.TIMEFRAME_M5)
                tick = mt5.symbol_info_tick(sym)
                if tick is not None:
                    live_bid = _round_px(sym, float(tick.bid))
                    live_ask = _round_px(sym, float(tick.ask))
                    if live_bid is not None and live_ask is not None:
                        live_spread = _round_px(sym, live_ask - live_bid)
                    if getattr(tick, "time", None):
                        tick_time_utc = datetime.fromtimestamp(int(tick.time), tz=timezone.utc).strftime("%H:%M:%S UTC")

                rates = mt5.copy_rates_from_pos(sym, mt5_tf, 0, max(40, min(bars_count, 160)))
                if rates is not None:
                    lbl_fmt = "%H:%M" if tf_key in ("M1", "M5", "M15") else "%m-%d %H:%M"
                    for r in rates:
                        ts = int(r["time"])
                        candles.append(
                            {
                                "time": ts,
                                "label": datetime.fromtimestamp(ts, tz=timezone.utc).strftime(lbl_fmt),
                                "open": _round_px(sym, float(r["open"])),
                                "high": _round_px(sym, float(r["high"])),
                                "low": _round_px(sym, float(r["low"])),
                                "close": _round_px(sym, float(r["close"])),
                                "vol": int(r["tick_volume"]) if "tick_volume" in r.dtype.names else 0,
                            }
                        )
            finally:
                mt5.shutdown()
    except Exception:
        pass

    sym_trades = [
        t for t in (trades or [])
        if isinstance(t, dict) and str(t.get("symbol") or "").upper() == sym.upper()
    ][:6]

    price = live_bid or sym_ctx.get("price") or (candles[-1]["close"] if candles else None)
    day_hi = sym_ctx.get("day_high")
    day_lo = sym_ctx.get("day_low")
    pdh = sym_ctx.get("pdh")
    pdl = sym_ctx.get("pdl")
    res_zones = sym_ctx.get("resistance_zones") or []
    sup_zones = sym_ctx.get("support_zones") or []
    liq_pools = sym_ctx.get("liquidity_heatmap") or []
    bsl = [p for p in liq_pools if p.get("side") == "BUY_SIDE"]
    ssl = [p for p in liq_pools if p.get("side") == "SELL_SIDE"]
    period = str(ctx.get("briefing_period") or "DAILY").title()

    def _focus_range(values: List[Optional[float]], pad_pct: float = 0.004) -> Dict[str, Optional[float]]:
        clean = [float(v) for v in values if isinstance(v, (int, float))]
        if not clean:
            return {"min_price": None, "max_price": None}
        lo, hi = min(clean), max(clean)
        span = max(hi - lo, (price or hi) * pad_pct)
        return {"min_price": _round_px(sym, lo - span * 0.25), "max_price": _round_px(sym, hi + span * 0.25)}

    steps: List[Dict[str, Any]] = [
        {
            "id": "overview_extremes",
            "step_num": 1,
            "kicker": f"{period.upper()} BRIEFING · DAILY EXTREMES",
            "title": "Today's Major High / Low & PDH / PDL",
            "bar_window": 56,
            "focus": _focus_range([price, day_hi, day_lo, pdh, pdl]),
            "pointer_price": day_hi if day_hi is not None else price,
            "pointer_label": f"Today High {day_hi}" if day_hi is not None else "Live Price",
            "layers": ["extremes"],
            "narration": (
                f"Step 1: {period} Market Extremes for {sym}. "
                f"Live price is near {price}. Today's range spans from {day_lo} up to {day_hi}. "
                f"Previous day low sits at {pdl} and previous day high sits at {pdh}. "
                "Watch how price behaves when testing these glowing daily boundary lines."
            ),
        },
        {
            "id": "resistance_zones",
            "step_num": 2,
            "kicker": "H4 / H1 SUPPLY STRUCTURE",
            "title": "Major Resistance & Supply Fields",
            "bar_window": 72,
            "focus": _focus_range([price] + [z.get("zone_high") for z in res_zones] + [z.get("zone_low") for z in res_zones]),
            "pointer_price": res_zones[0]["mid"] if res_zones else (day_hi or price),
            "pointer_label": (
                f"{res_zones[0]['timeframe']} Res {res_zones[0]['zone_low']}–{res_zones[0]['zone_high']}"
                if res_zones else "Resistance Zone"
            ),
            "layers": ["extremes", "resistance"],
            "narration": (
                f"Step 2: Major H4 and H1 Resistance Fields on {sym}. "
                + (
                    f"The nearest overhead supply zone is {res_zones[0]['timeframe']} between {res_zones[0]['zone_low']} and {res_zones[0]['zone_high']}, "
                    f"with {res_zones[0]['touches']} historical swing touches, sitting {abs(res_zones[0]['distance_pct']):.2f} percent above live price. "
                    + (
                        f"A secondary resistance field sits near {res_zones[1]['mid']}."
                        if len(res_zones) > 1 else ""
                    )
                    if res_zones
                    else "No overhead H4 or H1 resistance clusters are mapped near current price."
                )
            ),
        },
        {
            "id": "support_zones",
            "step_num": 3,
            "kicker": "H4 / H1 DEMAND STRUCTURE",
            "title": "Major Support & Demand Fields",
            "bar_window": 72,
            "focus": _focus_range([price] + [z.get("zone_low") for z in sup_zones] + [z.get("zone_high") for z in sup_zones]),
            "pointer_price": sup_zones[0]["mid"] if sup_zones else (day_lo or price),
            "pointer_label": (
                f"{sup_zones[0]['timeframe']} Sup {sup_zones[0]['zone_low']}–{sup_zones[0]['zone_high']}"
                if sup_zones else "Support Zone"
            ),
            "layers": ["extremes", "support"],
            "narration": (
                f"Step 3: Major H4 and H1 Support Fields on {sym}. "
                + (
                    f"The nearest demand field below price is {sup_zones[0]['timeframe']} between {sup_zones[0]['zone_low']} and {sup_zones[0]['zone_high']}, "
                    f"confirmed by {sup_zones[0]['touches']} swing reactions, {abs(sup_zones[0]['distance_pct']):.2f} percent below current price. "
                    + (
                        f"Deeper structural support rests around {sup_zones[1]['mid']}."
                        if len(sup_zones) > 1 else ""
                    )
                    if sup_zones
                    else "No nearby H4 or H1 support clusters are mapped below current price."
                )
            ),
        },
        {
            "id": "liquidity_heatmap",
            "step_num": 4,
            "kicker": "LIQUIDITY HEATMAP · OHLC/SWING BASIS",
            "title": "Buy-Side & Sell-Side Liquidity Clusters",
            "bar_window": 84,
            "focus": _focus_range([price] + [p.get("price") for p in liq_pools]),
            "pointer_price": bsl[0]["price"] if bsl else (ssl[0]["price"] if ssl else price),
            "pointer_label": (
                f"BSL Pool {bsl[0]['price']} ({bsl[0]['intensity']})"
                if bsl else (f"SSL Pool {ssl[0]['price']}" if ssl else "Liquidity Pool")
            ),
            "layers": ["resistance", "support", "liquidity"],
            "narration": (
                f"Step 4: Liquidity Heatmap Clusters for {sym}. "
                "These pools are derived from MT5 OHLC swings, equal highs and lows, session extremes, and psychological levels rather than Level 2 order-book depth. "
                + (
                    f"Top buy-side liquidity sits near {bsl[0]['price']} from {', '.join((bsl[0].get('sources') or [])[:2])}. "
                    if bsl else ""
                )
                + (
                    f"Top sell-side liquidity rests near {ssl[0]['price']} from {', '.join((ssl[0].get('sources') or [])[:2])}."
                    if ssl else ""
                )
            ),
        },
        {
            "id": "engine_trades",
            "step_num": 5,
            "kicker": "DEMO ENGINE EXECUTION OVERLAY",
            "title": "Engine Entry, SL & TP Walkthrough",
            "bar_window": 48,
            "focus": _focus_range(
                [price, day_hi, day_lo]
                + [t.get("entry") for t in sym_trades]
                + [t.get("stop_loss") for t in sym_trades]
                + [t.get("take_profit") for t in sym_trades]
            ),
            "pointer_price": (sym_trades[0].get("entry") if sym_trades and sym_trades[0].get("entry") else price),
            "pointer_label": (
                f"{sym_trades[0].get('engine', 'ENGINE')} {sym_trades[0].get('side', '')} @ {sym_trades[0].get('entry')}"
                if sym_trades else f"Live {sym} @ {price}"
            ),
            "layers": ["extremes", "resistance", "support", "liquidity", "trades"],
            "narration": (
                f"Step 5: Engine Execution Overlay on {sym} in verified Demo-only mode. "
                + (
                    f"Latest recorded trade is {sym_trades[0].get('engine') or 'Engine'} {sym_trades[0].get('side')} at {sym_trades[0].get('entry')}, "
                    f"stop loss {sym_trades[0].get('stop_loss') or 'pending'}, take profit {sym_trades[0].get('take_profit') or 'pending'}, "
                    f"status {sym_trades[0].get('status')}."
                    if sym_trades
                    else f"No Demo trades are open on {sym} right now. All four engines are monitoring closed candles around {price} with strict CEO approval and Demo-only guardrails."
                )
            ),
        },
    ]

    out = {
        "symbol": sym,
        "timeframe": tf_key,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tick_time_utc": tick_time_utc,
        "briefing_period": ctx.get("briefing_period", "DAILY"),
        "liquidity_data_basis": ctx.get("liquidity_data_basis", LIQUIDITY_DATA_BASIS),
        "price": price,
        "bid": live_bid,
        "ask": live_ask,
        "spread": live_spread,
        "candles": candles,
        "market_context": sym_ctx,
        "trades": sym_trades,
        "tutor_steps": steps,
    }
    with _CACHE_LOCK:
        _TUTOR_CACHE[cache_key] = {"ts": now_ts, "data": out}
    return out

