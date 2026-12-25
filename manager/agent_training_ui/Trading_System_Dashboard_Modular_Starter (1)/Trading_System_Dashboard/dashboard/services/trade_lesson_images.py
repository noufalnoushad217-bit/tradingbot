"""Create locally stored, annotated learning images for NOUFAL Demo fills."""
from collections import deque
from datetime import datetime, timezone
from html import escape
from pathlib import Path

try:
    from dashboard.services.engine_attribution import KNOWN_NOUFAL_SOURCES
except ImportError:
    from services.engine_attribution import KNOWN_NOUFAL_SOURCES
import json
import math
import os
import uuid

try:
    from dashboard.services.bot_status import get_status
    from dashboard.services.learning_center import find_project_root
    from dashboard.services.market_data import get_historical_candles
except ImportError:
    from services.bot_status import get_status
    from services.learning_center import find_project_root
    from services.market_data import get_historical_candles

SYMBOLS = {"XAUUSDm": "GOLD", "BTCUSDm": "BTC"}
DASHBOARD_DIR = Path(__file__).resolve().parents[1]
LESSON_IMAGE_DIR = DASHBOARD_DIR / "static" / "trade_lessons"
CACHE_VERSION = "v3"


def _safe_str(value, default=""):
    if value is None:
        return default
    return str(value)


def _finite(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _parse_timestamp(value):
    """Parse ISO strings (aware or naive) or Unix epoch seconds to a float timestamp."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        num = float(value)
        return num if math.isfinite(num) and num > 0 else None
    text = str(value).strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.timestamp()
    except (ValueError, TypeError, OSError):
        try:
            num = float(text)
            return num if math.isfinite(num) and num > 0 else None
        except (ValueError, TypeError):
            return None


def _decisions(root, max_records=1500, max_bytes=2 * 1024 * 1024):
    """Tail recent decision_history.jsonl records without reading full multi-MB files."""
    path = root / "manager" / "decision_history.jsonl"
    records = deque(maxlen=max_records)
    try:
        size = path.stat().st_size
        with path.open("rb") as stream:
            if max_bytes and size > max_bytes:
                stream.seek(size - max_bytes)
                stream.readline()  # discard partial first line
            raw = stream.read().decode("utf-8", errors="replace")
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict) and isinstance(item.get("result"), dict):
                records.append(item)
    except OSError:
        pass
    return list(records)


def _decision_for(root, deal, decisions=None):
    """Match a fill to the nearest recorded decision within 30 minutes (requires valid fill time)."""
    fill_time = _parse_timestamp(deal.get("time"))
    if fill_time is None:
        return None

    symbol = deal.get("symbol")
    if not symbol:
        return None

    records = decisions if decisions is not None else _decisions(root)
    best = None
    best_delta = float("inf")
    for record in records:
        result = record.get("result", {})
        if not isinstance(result, dict) or result.get("symbol") != symbol:
            continue
        when = _parse_timestamp(record.get("logged_at") or result.get("timestamp"))
        if when is None:
            continue
        delta = abs(when - fill_time)
        if delta < best_delta and delta <= 1800:
            best, best_delta = record, delta
    return best


def _concepts(result):
    """Extract recorded SMC, AMD, and Market concepts using actual engine field names."""
    details = result.get("details", {}) if isinstance(result, dict) else {}
    items = []
    field_map = (
        (
            "SMC",
            (
                "market_structure",
                "bos",
                "choch",
                "liquidity_sweep",
                "fvg",
                "order_block",
                "zone",
                "premium_discount",
            ),
        ),
        (
            "AMD",
            (
                "state",
                "sweep_side",
                "ema_bias",
                "phase",
                "liquidity_event",
                "market_structure",
            ),
        ),
        (
            "Market",
            (
                "trend",
                "market_condition",
                "bias",
                "momentum",
                "volatility",
                "regime",
            ),
        ),
    )
    for section, fields in field_map:
        group = details.get(section.lower(), {}) if isinstance(details, dict) else {}
        report = group.get("report", {}) if isinstance(group, dict) else {}
        if not isinstance(report, dict):
            continue
        for key in fields:
            value = report.get(key)
            if value not in (None, "", [], {}, False):
                label = key.replace("_", " ").title()
                if isinstance(value, (str, int, float, bool)):
                    text = str(value).replace("_", " ").title()
                else:
                    continue
                items.append(f"{section}: {label} — {text}")
    return items[:8]


def _zones(result):
    """Return explicitly reported FVG, order-block, dealing-range, or AMD range price bounds."""
    details = result.get("details", {}) if isinstance(result, dict) else {}
    zones = []
    for module in ("smc", "amd"):
        group = details.get(module, {}) if isinstance(details, dict) else {}
        report = group.get("report", {}) if isinstance(group, dict) else {}
        if not isinstance(report, dict):
            continue
        for key, label, color in (
            ("fvg_zone", "FVG", "#8f78ff"),
            ("order_block_zone", "ORDER BLOCK", "#f2b84b"),
        ):
            zone = report.get(key)
            if not isinstance(zone, dict):
                continue
            low = _finite(zone.get("low", zone.get("lower", zone.get("bottom"))))
            high = _finite(zone.get("high", zone.get("upper", zone.get("top"))))
            if low is not None and high is not None and low != high:
                zones.append((label, min(low, high), max(low, high), color))

        # Also support the actual SMC dealing range and AMD accumulation range fields.
        if module == "smc":
            dr_low = _finite(report.get("dealing_range_low"))
            dr_high = _finite(report.get("dealing_range_high"))
            if dr_low is not None and dr_high is not None and dr_low != dr_high:
                zones.append(("SMC RANGE", min(dr_low, dr_high), max(dr_low, dr_high), "#8f78ff"))
        elif module == "amd":
            r_low = _finite(report.get("range_low"))
            r_high = _finite(report.get("range_high"))
            if r_low is not None and r_high is not None and r_low != r_high:
                zones.append(("AMD RANGE", min(r_low, r_high), max(r_low, r_high), "#f2b84b"))
    return zones[:3]


def _candles_cover_fill(candles, deal):
    """Check whether fetched candles overlap the recorded fill timestamp window."""
    fill_time = _parse_timestamp(deal.get("time"))
    if fill_time is None or not candles:
        return False
    candle_times = [_parse_timestamp(c.get("time")) for c in candles if isinstance(c, dict)]
    candle_times = [t for t in candle_times if t is not None]
    if not candle_times:
        return False
    # Allow a 15-minute tolerance around the fetched candle window.
    return (min(candle_times) - 900) <= fill_time <= (max(candle_times) + 900)


def _atomic_write_text(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _render_svg(deal, candles, decision, position):
    width, height = 1100, 620
    left, right, top, bottom = 90, 45, 110, 95
    plot_w, plot_h = width - left - right, height - top - bottom
    candles = list(candles[-72:]) if isinstance(candles, list) else []
    window_matches_fill = _candles_cover_fill(candles, deal)
    plot_candles = candles if window_matches_fill else []

    numbers = [_finite(c.get(k)) for c in plot_candles for k in ("low", "high") if isinstance(c, dict)]
    numbers = [n for n in numbers if n is not None]
    price = _finite(deal.get("price"))
    if price is not None:
        numbers.append(price)
    result = decision.get("result", {}) if isinstance(decision, dict) else {}
    detail = result.get("details", {}) if isinstance(result, dict) else {}
    ceo = detail.get("ceo", {}) if isinstance(detail, dict) else {}
    for key in ("stop_loss", "take_profit"):
        value = _finite(position.get("stop_loss" if key == "stop_loss" else "take_profit")) if isinstance(position, dict) else None
        if value is None:
            value = _finite(ceo.get(key) if isinstance(ceo, dict) else None)
        if value is not None:
            numbers.append(value)

    concepts = _concepts(result) if isinstance(result, dict) else []
    zones = _zones(result) if isinstance(result, dict) else []
    for _, z_low, z_high, _ in zones:
        numbers.extend([z_low, z_high])

    low = min(numbers) if numbers else 0.0
    high = max(numbers) if numbers else 1.0
    pad = max((high - low) * 0.12, abs(high or 1) * 0.0002)
    low, high = low - pad, high + pad

    def y(value):
        return top + (high - value) / (high - low) * plot_h

    sym_text = escape(_safe_str(deal.get("symbol")))
    side_text = escape(_safe_str(deal.get("side")))
    time_text = escape(_safe_str(deal.get("time")))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="Annotated Demo trade chart">',
        '<rect width="100%" height="100%" rx="18" fill="#0b1220"/>',
        '<text x="44" y="46" fill="#f4f7fb" font-size="23" font-family="Arial" font-weight="700">DEMO TRADE LESSON · MT5 M5</text>',
        f'<text x="44" y="78" fill="#aebbd0" font-size="15" font-family="Arial">{sym_text} · {side_text} · {time_text}</text>',
        f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" fill="#101a2a" stroke="#26354a"/>',
    ]
    for i in range(5):
        yy = top + plot_h * i / 4
        val = high - (high - low) * i / 4
        parts.append(f'<line x1="{left}" y1="{yy:.1f}" x2="{left + plot_w}" y2="{yy:.1f}" stroke="#26354a"/>')
        parts.append(f'<text x="{left - 12}" y="{yy + 5:.1f}" text-anchor="end" fill="#aebbd0" font-size="12" font-family="Arial">{val:.5f}</text>')

    candle_width = max(3, min(10, plot_w / max(1, len(plot_candles)) * 0.58))
    for i, candle in enumerate(plot_candles):
        if not isinstance(candle, dict):
            continue
        vals = {k: _finite(candle.get(k)) for k in ("open", "high", "low", "close")}
        if any(v is None for v in vals.values()):
            continue
        x = left + (i + 0.5) * plot_w / max(1, len(plot_candles))
        color = "#44d7a8" if vals["close"] >= vals["open"] else "#ff7185"
        parts.append(f'<line x1="{x:.1f}" y1="{y(vals["high"]):.1f}" x2="{x:.1f}" y2="{y(vals["low"]):.1f}" stroke="{color}" stroke-width="1.5"/>')
        rect_y = min(y(vals["open"]), y(vals["close"]))
        rect_h = max(1.5, abs(y(vals["open"]) - y(vals["close"])))
        parts.append(f'<rect x="{x - candle_width / 2:.1f}" y="{rect_y:.1f}" width="{candle_width:.1f}" height="{rect_h:.1f}" fill="{color}"/>')

    if not plot_candles:
        note_text = (
            "Fill predates the latest M5 candle window; showing recorded fill/decision levels only."
            if candles
            else "Historical MT5 candles unavailable; showing recorded fill/decision levels only."
        )
        parts.append(
            f'<text x="{left + plot_w / 2:.1f}" y="{top + plot_h / 2:.1f}" text-anchor="middle" '
            f'fill="#8ca7bd" font-size="13" font-family="Arial">{escape(note_text)}</text>'
        )

    for key, label, color in (("stop_loss", "STOP LOSS", "#ff7185"), ("take_profit", "TAKE PROFIT", "#44d7a8")):
        value = _finite(position.get("stop_loss" if key == "stop_loss" else "take_profit")) if isinstance(position, dict) else None
        if value is None:
            value = _finite(ceo.get(key) if isinstance(ceo, dict) else None)
        if value is not None:
            yy = y(value)
            parts.append(f'<line x1="{left}" y1="{yy:.1f}" x2="{left + plot_w}" y2="{yy:.1f}" stroke="{color}" stroke-width="2" stroke-dasharray="8 6"/>')
            parts.append(f'<text x="{left + 8}" y="{yy - 6:.1f}" fill="{color}" font-size="12" font-family="Arial">{label} · {value}</text>')

    for label, zone_low, zone_high, zone_color in zones:
        top_y, bottom_y = y(zone_high), y(zone_low)
        parts.append(f'<rect x="{left + plot_w * 0.52:.1f}" y="{top_y:.1f}" width="{plot_w * 0.46:.1f}" height="{max(2, bottom_y - top_y):.1f}" fill="{zone_color}" fill-opacity="0.22" stroke="{zone_color}" stroke-dasharray="6 4"/>')
        parts.append(f'<text x="{left + plot_w * 0.53:.1f}" y="{top_y - 5:.1f}" fill="{zone_color}" font-size="12" font-family="Arial">{escape(label)} · {zone_low}–{zone_high}</text>')

    if price is not None:
        yy = y(price)
        color = "#55b8ff"
        parts.append(f'<line x1="{left}" y1="{yy:.1f}" x2="{left + plot_w}" y2="{yy:.1f}" stroke="{color}" stroke-width="2.4"/>')
        parts.append(f'<text x="{left + plot_w - 8}" y="{yy - 7:.1f}" text-anchor="end" fill="{color}" font-size="13" font-family="Arial" font-weight="700">ENTRY · {price}</text>')

    if concepts:
        for index, concept in enumerate(concepts[:3]):
            parts.append(f'<text x="{left + 12}" y="{top + 19 + index * 17}" fill="#e9dcff" font-size="12" font-family="Arial">CONCEPT · {escape(concept[:100])}</text>')
    else:
        parts.append(f'<text x="{left + 12}" y="{top + 20}" fill="#f2c96d" font-size="12" font-family="Arial">CONCEPT EVIDENCE · No matching AMD/SMC decision was saved; no range/zone is drawn.</text>')

    candle_caption = (
        f"{len(plot_candles)} completed candles · chart data from MT5 · entry and levels from recorded fill/decision"
        if plot_candles
        else "Recorded fill and decision levels only (recent M5 window did not cover fill timestamp)"
    )
    parts.append(f'<text x="{left}" y="{height - 44}" fill="#aebbd0" font-size="12" font-family="Arial">{escape(candle_caption)}</text>')
    strategy = result.get("strategy") if isinstance(result, dict) else None
    direction = result.get("direction") if isinstance(result, dict) else None
    parts.append(
        f'<text x="44" y="{height - 17}" fill="#dbe8f7" font-size="13" font-family="Arial">'
        f'Strategy: {escape(_safe_str(strategy, "Not matched"))} · '
        f'Direction: {escape(_safe_str(direction or deal.get("side"), "Unknown"))}</text>'
    )
    parts.append('</svg>')
    return "".join(parts)


def _render_cached_snapshots(limit=3):
    """Display already-saved local Demo trade lesson SVGs without querying MT5."""
    if not LESSON_IMAGE_DIR.is_dir():
        return (
            '<section class="panel"><h2>Demo Trade Lessons</h2>'
            '<p>No local Demo trade lesson snapshots saved yet. Open <a href="/live-trade">Live Trade</a> '
            'while MT5 Demo is connected to generate annotated fill snapshots.</p></section>'
        )

    def _safe_mtime(path):
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    images = sorted(
        LESSON_IMAGE_DIR.glob("deal_*.svg"),
        key=_safe_mtime,
        reverse=True,
    )[:limit]
    if not images:
        return (
            '<section class="panel"><h2>Demo Trade Lessons</h2>'
            '<p>No local Demo trade lesson snapshots saved yet. Open <a href="/live-trade">Live Trade</a> '
            'while MT5 Demo is connected to generate annotated fill snapshots.</p></section>'
        )

    cards = []
    for img in images:
        name = escape(img.name)
        cards.append(
            f'<article class="panel trade-lesson-card"><h3>Saved Snapshot · {name}</h3>'
            f'<img src="/static/trade_lessons/{name}" alt="Saved Demo trade lesson {name}" '
            'style="display:block;width:100%;height:auto;border-radius:12px;border:1px solid #26354a">'
            '<p>Cached local snapshot from a verified Demo fill. Refresh from <a href="/live-trade">Live Trade</a>.</p></article>'
        )
    return (
        '<section class="learning-report-list"><h2>Demo Trade Lessons</h2>'
        '<p>Locally cached snapshots from verified Demo fills (read-only; no extra MT5 check on this page).</p>'
        '<div class="learning-report-grid">' + "".join(cards) + '</div></section>'
    )


def _should_refresh_cache(image_path, decision):
    """Refresh cached SVG if missing, empty, or previously unmatched when a decision now exists."""
    if not image_path.is_file():
        return True
    try:
        content = image_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True
    if not content.strip():
        return True
    if decision and "No matching AMD/SMC decision was saved" in content:
        return True
    return False


def render_trade_lesson_images(status=None, limit=3, allow_live_mt5=True):
    """Show annotated local chart images for verified NOUFAL Demo entry fills."""
    if not isinstance(status, dict):
        if not allow_live_mt5:
            return _render_cached_snapshots(limit=limit)
        status = get_status()

    if not isinstance(status, dict) or status.get("demo_only") is not True:
        return '<section class="panel"><h2>Demo Trade Lessons</h2><p>Trade screenshots are hidden until the MT5 Demo account is verified.</p></section>'

    root = find_project_root()
    if root is None:
        return ''

    history = status.get("trade_history", [])
    if not isinstance(history, list):
        history = []

    positions_list = status.get("positions", [])
    if not isinstance(positions_list, list):
        positions_list = []
    positions = {
        int(p.get("ticket", 0)): p
        for p in positions_list
        if isinstance(p, dict) and str(p.get("ticket", "")).isdigit()
    }

    fills = [
        d for d in history
        if isinstance(d, dict)
        and d.get("source") in KNOWN_NOUFAL_SOURCES
        and d.get("entry") == "OPEN"
        and d.get("symbol") in SYMBOLS
    ]
    fills = list(reversed(fills[-limit:]))
    if not fills:
        return '<section class="panel"><h2>Demo Trade Lessons</h2><p>No NOUFAL Demo entry fill is recorded in the recent history yet. A WAIT decision does not create a trade screenshot.</p></section>'

    recent_decisions = _decisions(root)
    candle_cache = {}
    out = []

    for deal in fills:
        try:
            ticket = int(deal.get("ticket", 0) or 0)
        except (TypeError, ValueError):
            continue
        if ticket <= 0:
            continue

        symbol = str(deal["symbol"])
        sym_label = SYMBOLS[symbol]
        image_name = f"deal_{ticket}_{CACHE_VERSION}.svg"
        image_path = LESSON_IMAGE_DIR / image_name

        decision = _decision_for(root, deal, decisions=recent_decisions)
        result = decision.get("result", {}) if isinstance(decision, dict) else {}
        try:
            pos_id = int(deal.get("position_id", 0) or 0)
        except (TypeError, ValueError):
            pos_id = 0
        position = positions.get(pos_id, {})

        if _should_refresh_cache(image_path, decision):
            if symbol not in candle_cache:
                try:
                    data = get_historical_candles(
                        symbols={sym_label: symbol},
                        timeframe="M5",
                        count=90,
                    )
                    candle_cache[symbol] = (
                        data.get("symbols", {}).get(sym_label, {}).get("candles", [])
                        if isinstance(data, dict)
                        else []
                    )
                except Exception:
                    candle_cache[symbol] = []
            try:
                _atomic_write_text(
                    image_path,
                    _render_svg(deal, candle_cache[symbol], decision or {}, position),
                )
            except OSError:
                pass

        concepts = _concepts(result) if isinstance(result, dict) else []
        concept_html = (
            ''.join(f'<li>{escape(item)}</li>' for item in concepts)
            if concepts
            else '<li>No nearby decision history matches this fill. No FVG, order-block, or range zone is drawn without recorded price levels.</li>'
        )
        explanation = "A chart is evidence of the recorded fill, not proof that the setup will work again. Only concepts present in the saved strategy report are listed."
        side_str = escape(_safe_str(deal.get("side")))
        time_str = escape(_safe_str(deal.get("time")))
        price_str = escape(_safe_str(deal.get("price"), "—"))
        vol_str = escape(_safe_str(deal.get("volume"), "—"))
        out.append(
            f'<article class="panel trade-lesson-card">'
            f'<h3>{escape(sym_label)} · {side_str} · Demo fill {ticket}</h3>'
            f'<p>{time_str} · Entry {price_str} · Volume {vol_str}</p>'
            f'<img src="/static/trade_lessons/{escape(image_name)}" '
            f'alt="Annotated {escape(sym_label)} Demo trade chart for fill {ticket}" '
            f'style="display:block;width:100%;height:auto;border-radius:12px;border:1px solid #26354a">'
            f'<h4>Concepts recorded for this trade</h4><ul>{concept_html}</ul>'
            f'<p>{explanation}</p></article>'
        )

    return (
        '<section class="learning-report-list"><h2>Demo Trade Lessons</h2>'
        '<p>Dashboard-only snapshots from verified Demo fills. They refresh when this page reloads.</p>'
        '<div class="learning-report-grid">' + "".join(out) + '</div></section>'
    )
