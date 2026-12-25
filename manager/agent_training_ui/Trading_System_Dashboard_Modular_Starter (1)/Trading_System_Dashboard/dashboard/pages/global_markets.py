
"""Global Markets dashboard page.

Read-only MT5 market monitoring and completed M5 candle analysis.
No trade execution or position management is performed here.
"""

from datetime import datetime
from html import escape
import importlib
import math


# ============================================================
# CONFIGURATION
# ============================================================

AUTO_REFRESH_SECONDS = 5
TIMEFRAME = "M5"
CANDLE_COUNT = 100

MARKET_SYMBOLS = {
    "BTC": {
        "label": "Bitcoin",
        "symbol": "BTCUSDm",
        "display_symbol": "BTCUSD",
        "icon": "₿",
        "category": "CRYPTO / 01",
    },
    "GOLD": {
        "label": "Gold",
        "symbol": "XAUUSDm",
        "display_symbol": "XAUUSD",
        "icon": "🥇",
        "category": "PRECIOUS METAL / 02",
    },
}


# ============================================================
# LOAD MARKET DATA ADAPTER
# ============================================================

def _load_market_adapter():
    """Load the existing read-only MT5 adapter."""

    module_names = (
        "dashboard.services.market_data",
        "services.market_data",
    )

    errors = []

    for module_name in module_names:
        try:
            module = importlib.import_module(module_name)

            live_getter = getattr(
                module,
                "get_market_data",
                None,
            )

            candle_getter = getattr(
                module,
                "get_historical_candles",
                None,
            )

            trend_getter = getattr(
                module,
                "get_basic_trend",
                None,
            )

            if not callable(live_getter):
                errors.append(
                    f"{module_name}: get_market_data() missing"
                )
                continue

            return {
                "live": live_getter,
                "candles": candle_getter,
                "trend": trend_getter,
            }, None

        except Exception as exc:
            errors.append(
                f"{module_name}: {type(exc).__name__}: {exc}"
            )

    return None, "; ".join(errors)


# ============================================================
# FETCH LIVE MARKET DATA
# ============================================================

def _fetch_live_data(adapter):
    """Fetch actual live ticks without placing orders."""

    try:
        result = adapter["live"]()

        if not isinstance(result, dict):
            raise ValueError(
                "Market data adapter returned an invalid response."
            )

        return result

    except Exception as exc:
        return {
            "connected": False,
            "symbols": {},
            "message": (
                f"{type(exc).__name__}: {exc}"
            ),
            "checked_at": datetime.now().isoformat(
                timespec="seconds"
            ),
        }


# ============================================================
# FETCH COMPLETED HISTORICAL CANDLES
# ============================================================

def _fetch_candle_data(adapter):
    """Fetch completed M5 candles for BTC and Gold."""

    getter = adapter.get("candles")

    if not callable(getter):
        return {
            "connected": False,
            "symbols": {},
            "message": (
                "get_historical_candles() is unavailable."
            ),
        }

    try:
        result = getter(
            timeframe=TIMEFRAME,
            count=CANDLE_COUNT,
        )

        if not isinstance(result, dict):
            raise ValueError(
                "Historical candle adapter returned invalid data."
            )

        return result

    except Exception as exc:
        return {
            "connected": False,
            "symbols": {},
            "message": (
                f"{type(exc).__name__}: {exc}"
            ),
        }


# ============================================================
# SAFE HTML AND NUMBER HELPERS
# ============================================================

def _safe_text(value):
    return escape(str(value))


def _format_price(value, digits=2, allow_zero=False):
    try:
        price = float(value)

        if not math.isfinite(price):
            return "Unavailable"

        if allow_zero:
            if price < 0:
                return "Unavailable"
        elif price <= 0:
            return "Unavailable"

        digits = max(0, min(int(digits), 8))

        return f"{price:,.{digits}f}"

    except (TypeError, ValueError, OverflowError):
        return "Unavailable"


def _format_percent(value):
    try:
        num = float(value)
        if not math.isfinite(num):
            return "Unavailable"
        return f"{num:+.4f}%"
    except (TypeError, ValueError, OverflowError):
        return "Unavailable"


# ============================================================
# VALIDATE LIVE SYMBOL DATA
# ============================================================

def _get_symbol_data(result, label, expected_symbol):
    """Return validated live price data for the expected symbol."""

    symbols = result.get("symbols", {})

    if not isinstance(symbols, dict):
        return None

    item = symbols.get(label)

    if not isinstance(item, dict):
        return None

    if not item.get("available", False):
        return None

    if item.get("symbol") != expected_symbol:
        return None

    try:
        bid = float(item["bid"])
        ask = float(item["ask"])
        digits = int(item.get("digits", 2))

        if (
            not math.isfinite(bid)
            or not math.isfinite(ask)
            or bid <= 0
            or ask <= 0
            or ask < bid
        ):
            return None

        return {
            "symbol": expected_symbol,
            "bid": bid,
            "ask": ask,
            "spread": ask - bid,
            "digits": digits,
            "time": item.get("time"),
        }

    except (KeyError, TypeError, ValueError, OverflowError):
        return None


# ============================================================
# VALIDATE CANDLE DATA
# ============================================================

def _get_completed_candles(result, label, expected_symbol):
    """Return validated completed candles in chronological order."""

    symbols = result.get("symbols", {})

    if not isinstance(symbols, dict):
        return []

    item = symbols.get(label)

    if not isinstance(item, dict):
        return []

    if not item.get("available", False):
        return []

    if item.get("symbol") != expected_symbol:
        return []

    raw_candles = item.get("candles", [])

    if not isinstance(raw_candles, list):
        return []

    valid = []

    for candle in raw_candles:
        if not isinstance(candle, dict):
            continue

        try:
            timestamp = int(candle["time"])
            open_price = float(candle["open"])
            high = float(candle["high"])
            low = float(candle["low"])
            close = float(candle["close"])

            if min(
                open_price,
                high,
                low,
                close,
            ) <= 0:
                continue

            if high < max(open_price, close, low):
                continue

            if low > min(open_price, close, high):
                continue

            valid.append({
                "time": timestamp,
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
            })

        except (KeyError, TypeError, ValueError, OverflowError):
            continue

    valid.sort(key=lambda item: item["time"])

    # Remove duplicate candle timestamps.
    unique = {}
    for candle in valid:
        unique[candle["time"]] = candle

    return list(unique.values())


# ============================================================
# CALCULATE DESCRIPTIVE TREND
# ============================================================

def _calculate_trend(adapter, candles):
    """Use the adapter's basic trend function when available."""

    trend_getter = adapter.get("trend")

    if not callable(trend_getter):
        return {
            "available": False,
            "trend": "PENDING",
            "change_percent": None,
            "candle_count": len(candles),
            "message": (
                "Basic trend function is unavailable."
            ),
        }

    try:
        result = trend_getter(candles)

        if not isinstance(result, dict):
            raise ValueError(
                "Trend function returned invalid data."
            )

        return result

    except Exception as exc:
        return {
            "available": False,
            "trend": "PENDING",
            "change_percent": None,
            "candle_count": len(candles),
            "message": (
                f"{type(exc).__name__}: {exc}"
            ),
        }


# ============================================================
# LIVE MARKET CARD
# ============================================================

def _render_market_card(label, config, live_data):
    """Render a card using actual MT5 tick values only."""

    title = _safe_text(config["label"])
    display_symbol = _safe_text(config["display_symbol"])
    broker_symbol = _safe_text(config["symbol"])
    category = _safe_text(config["category"])
    icon = config["icon"]

    item = _get_symbol_data(
        live_data,
        label,
        config["symbol"],
    )

    if item is None:
        raw_symbols = live_data.get("symbols", {})
        raw_item = (
            raw_symbols.get(label, {})
            if isinstance(raw_symbols, dict)
            else {}
        )

        if isinstance(raw_item, dict):
            error = raw_item.get(
                "message",
                live_data.get(
                    "message",
                    "Valid market tick data is unavailable.",
                ),
            )
        else:
            error = live_data.get(
                "message",
                "Valid market tick data is unavailable.",
            )

        return f"""
        <article class="card">
            <div class="eyebrow">{category}</div>
            <h3>{icon} {title}</h3>

            <div class="card-label">SYMBOL</div>
            <div class="card-value">{display_symbol}</div>

            <div class="card-footer">
                Broker symbol: {broker_symbol}
            </div>

            <div class="card-footer">Bid: Unavailable</div>
            <div class="card-footer">Ask: Unavailable</div>

            <div class="status amber">
                ● FEED UNAVAILABLE
            </div>

            <p class="page-description">
                {_safe_text(error)}
            </p>
        </article>
        """

    digits = item["digits"]

    return f"""
    <article class="card">
        <div class="eyebrow">{category}</div>
        <h3>{icon} {title}</h3>

        <div class="card-label">DISPLAY SYMBOL</div>
        <div class="card-value">{display_symbol}</div>

        <div class="card-footer">
            Broker symbol: {broker_symbol}
        </div>

        <div class="card-label">BID PRICE</div>
        <div class="card-value">
            {_format_price(item["bid"], digits)}
        </div>

        <div class="card-label">ASK PRICE</div>
        <div class="card-value">
            {_format_price(item["ask"], digits)}
        </div>

        <div class="card-footer">
            Spread:
            {_format_price(item["spread"], digits, allow_zero=True)}
        </div>

        <div class="status green">
            ● LIVE TICK RECEIVED
        </div>
    </article>
    """


# ============================================================
# TREND CARD
# ============================================================

def _render_trend_card(label, title, trend_data, candles):
    """Display a descriptive trend only when candle data exists."""

    safe_label = _safe_text(label)
    safe_title = _safe_text(title)

    if len(candles) < 2:
        return f"""
        <article class="card">
            <div class="card-label">{safe_label} TREND</div>
            <h3>{safe_title}</h3>

            <div class="card-value">PENDING</div>

            <div class="card-footer">
                Completed M5 candle history is unavailable
                or insufficient.
            </div>

            <div class="status amber">
                ● CANDLE DATA REQUIRED
            </div>
        </article>
        """

    if not trend_data.get("available", False):
        message = trend_data.get(
            "message",
            "Trend analysis is unavailable.",
        )

        return f"""
        <article class="card">
            <div class="card-label">{safe_label} TREND</div>
            <h3>{safe_title}</h3>

            <div class="card-value">PENDING</div>

            <div class="card-footer">
                {_safe_text(message)}
            </div>

            <div class="status amber">
                ● TREND UNAVAILABLE
            </div>
        </article>
        """

    trend = str(
        trend_data.get("trend", "PENDING")
    ).upper()

    allowed_trends = {
        "BULLISH",
        "BEARISH",
        "SIDEWAYS",
    }

    if trend not in allowed_trends:
        trend = "PENDING"

    change = trend_data.get("change_percent")
    count = trend_data.get(
        "candle_count",
        len(candles),
    )

    if trend == "BULLISH":
        status_class = "green"
    elif trend == "BEARISH":
        status_class = "amber"
    else:
        status_class = "amber"

    change_text = (
        _format_percent(change)
        if change is not None
        else "Unavailable"
    )

    return f"""
    <article class="card">
        <div class="card-label">{safe_label} TREND</div>
        <h3>{safe_title}</h3>

        <div class="card-value">
            {_safe_text(trend)}
        </div>

        <div class="card-footer">
            Price change across {int(count)} completed candles:
            {_safe_text(change_text)}
        </div>

        <div class="card-footer">
            Timeframe: {TIMEFRAME}
        </div>

        <div class="status {status_class}">
            ● DESCRIPTIVE TREND
        </div>

        <p class="page-description">
            This is a basic price-change summary, not a validated
            AMD/SMC signal or a trade recommendation.
        </p>
    </article>
    """


# ============================================================
# CONNECTION STATUS
# ============================================================

def _render_connection_status(live_data, candle_data):
    connected = bool(live_data.get("connected", False))

    checked_at = _safe_text(
        live_data.get(
            "checked_at",
            datetime.now().isoformat(timespec="seconds"),
        )
    )

    if connected:
        status_title = "MT5 TERMINAL CONNECTED"
        status_class = "green"
        status_message = (
            "The MT5 adapter reports a connected terminal. "
            "Each symbol's tick and candle availability is shown "
            "separately."
        )
    else:
        status_title = "MARKET DATA DISCONNECTED"
        status_class = "amber"
        status_message = live_data.get(
            "message",
            "MT5 market data is unavailable.",
        )

    candle_message = candle_data.get(
        "message",
        "No candle status returned.",
    )

    return f"""
    <section class="panel">
        <div class="eyebrow">
            MARKET INTELLIGENCE / LIVE FEED
        </div>

        <h2 class="panel-title">Global Markets</h2>

        <p class="panel-subtitle">
            Read-only market prices and completed M5 candles
            retrieved from MetaTrader 5.
        </p>

        <div class="status {status_class}">
            ● {_safe_text(status_title)}
        </div>

        <div class="notice">
            {_safe_text(status_message)}
        </div>

        <div class="card-footer">
            Last checked: {checked_at}
        </div>

        <div class="card-footer">
            Candle status: {_safe_text(candle_message)}
        </div>

        <div class="card-footer">
            Automatic browser refresh: every
            {AUTO_REFRESH_SECONDS} seconds.
        </div>
    </section>
    """


# ============================================================
# MAIN PAGE RENDERER
# ============================================================

def render():
    """Render Global Markets with live ticks and candle analysis."""

    adapter, import_error = _load_market_adapter()

    if adapter is None:
        live_data = {
            "connected": False,
            "symbols": {},
            "message": (
                "Market data adapter could not be loaded: "
                + str(import_error)
            ),
            "checked_at": datetime.now().isoformat(
                timespec="seconds"
            ),
        }

        candle_data = {
            "connected": False,
            "symbols": {},
            "message": str(import_error),
        }

        trend_getter_available = False

    else:
        live_data = _fetch_live_data(adapter)
        candle_data = _fetch_candle_data(adapter)
        trend_getter_available = callable(adapter.get("trend"))

    btc_card = _render_market_card(
        "BTC",
        MARKET_SYMBOLS["BTC"],
        live_data,
    )

    gold_card = _render_market_card(
        "GOLD",
        MARKET_SYMBOLS["GOLD"],
        live_data,
    )

    btc_candles = _get_completed_candles(
        candle_data,
        "BTC",
        MARKET_SYMBOLS["BTC"]["symbol"],
    )

    gold_candles = _get_completed_candles(
        candle_data,
        "GOLD",
        MARKET_SYMBOLS["GOLD"]["symbol"],
    )

    if adapter is not None and trend_getter_available:
        btc_trend = _calculate_trend(
            adapter,
            btc_candles,
        )

        gold_trend = _calculate_trend(
            adapter,
            gold_candles,
        )
    else:
        btc_trend = {
            "available": False,
            "trend": "PENDING",
            "message": "Trend function is unavailable.",
        }

        gold_trend = {
            "available": False,
            "trend": "PENDING",
            "message": "Trend function is unavailable.",
        }

    btc_trend_card = _render_trend_card(
        "BTCUSD",
        "Bitcoin",
        btc_trend,
        btc_candles,
    )

    gold_trend_card = _render_trend_card(
        "GOLD",
        "Gold",
        gold_trend,
        gold_candles,
    )

    connection_html = _render_connection_status(
        live_data,
        candle_data,
    )

    chart_actions_html = """
    <section class="panel"><div class="eyebrow">META TRADER 5</div><h2>Open a chart</h2><p>These buttons ask the chart-only MT5 bridge to open the matching Demo symbol on M5. They cannot place orders.</p><div style="display:flex;gap:12px;flex-wrap:wrap"><a class="btn btn-primary" href="/open-chart?symbol=XAUUSDm">Open Gold chart in MT5</a><a class="btn btn-primary" href="/open-chart?symbol=BTCUSDm">Open Bitcoin chart in MT5</a></div></section>
    """

    return f"""
    {connection_html}
    {chart_actions_html}

    <section class="card-grid">
        {btc_card}
        {gold_card}
    </section>

    <section class="panel">
        <div class="eyebrow">TECHNICAL ANALYSIS</div>

        <h2 class="panel-title">
            Market Trend Analysis
        </h2>

        <p class="panel-subtitle">
            Basic descriptive trends calculated from completed
            M5 candles. These are not validated trading signals.
        </p>

        <div class="card-grid">
            {btc_trend_card}
            {gold_trend_card}
        </div>
    </section>

    <section class="panel">
        <div class="eyebrow">STRATEGY CONTEXT</div>

        <h2 class="panel-title">
            AMD / SMC Market Context
        </h2>

        <div class="card-grid">

            <article class="card">
                <h3>AMD / PO3</h3>

                <p>
                    Accumulation, manipulation and distribution
                    analysis requires strategy-specific validation.
                    A basic price-change trend is not an AMD signal.
                </p>

                <div class="status amber">
                    ● STRATEGY VALIDATION REQUIRED
                </div>
            </article>

            <article class="card">
                <h3>SMC</h3>

                <p>
                    Market structure and liquidity analysis require
                    separate SMC rules and verified candle data.
                    This page does not generate SMC entry signals.
                </p>

                <div class="status amber">
                    ● STRATEGY VALIDATION REQUIRED
                </div>
            </article>

        </div>
    </section>

    <div class="notice">
        READ-ONLY MODE: Prices and candle history are requested from
        the configured MT5 symbols. Trend classification uses only
        the completed candles returned by the adapter. No orders are
        opened, modified or closed.
    </div>
    """
