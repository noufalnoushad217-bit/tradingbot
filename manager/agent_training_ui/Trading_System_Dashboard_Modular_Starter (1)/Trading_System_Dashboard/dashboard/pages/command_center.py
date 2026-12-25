"""
NOUFAL TRADING SYSTEM
AMD / SMC COMMAND CENTER
Read-only monitoring and strategy analysis.

IMPORTANT SAFETY:
- No order placement.
- No order modification.
- No order closing.
- No automatic execution.
- Uses completed M5 candles supplied by market_data service.
"""

from html import escape
from functools import lru_cache
import math


# ============================================================
# ENGINE LOADING
# ============================================================

def _load_engines():
    """
    Load existing AMD and SMC engines.
    Supports the expected project package structure.
    No replacement engines are created.
    """

    amd_class = None
    smc_class = None
    errors = []

    try:
        from manager.modules.amd_engine import AMDEngine
        amd_class = AMDEngine
    except Exception as exc:
        errors.append(
            f"AMD import: {type(exc).__name__}: {exc}"
        )

    try:
        from manager.modules.smc_engine import SMCEngine
        smc_class = SMCEngine
    except Exception as exc:
        errors.append(
            f"SMC import: {type(exc).__name__}: {exc}"
        )

    return amd_class, smc_class, errors


@lru_cache(maxsize=1)
def _get_engine_instances():
    """
    Reuse engine instances between dashboard renders.
    """

    amd_class, smc_class, errors = _load_engines()

    amd_engine = None
    smc_engine = None

    if amd_class is not None:
        try:
            amd_engine = amd_class()
        except Exception as exc:
            errors.append(
                f"AMD initialization: {type(exc).__name__}: {exc}"
            )

    if smc_class is not None:
        try:
            smc_engine = smc_class()
        except Exception as exc:
            errors.append(
                f"SMC initialization: {type(exc).__name__}: {exc}"
            )

    return amd_engine, smc_engine, errors


# ============================================================
# SAFE FORMATTING
# ============================================================

def _text(value):
    if value is None:
        return "Unavailable"

    return escape(str(value))


def _number(value, digits=3):
    try:
        if value is None:
            return "Unavailable"

        num = float(value)
        if not math.isfinite(num):
            return "Unavailable"

        return f"{num:,.{digits}f}"

    except (TypeError, ValueError, OverflowError):
        return "Unavailable"


def _money(value):
    try:
        if value is None:
            return "Unavailable"

        num = float(value)
        if not math.isfinite(num):
            return "Unavailable"

        return f"${num:,.2f}"

    except (TypeError, ValueError, OverflowError):
        return "Unavailable"


def _card(label, value, detail=""):
    return f"""
    <article class="card">
        <div class="card-label">{_text(label)}</div>
        <div class="card-value">{_text(value)}</div>
        <div class="card-footer">{_text(detail)}</div>
    </article>
    """


def _notice(message):
    return f"""
    <div class="notice">
        {_text(message)}
    </div>
    """


def _status_badge(label, good=False):
    css = "green" if good else "amber"

    return (
        f'<div class="status {css}">'
        f'● {_text(label)}</div>'
    )


# ============================================================
# CANDLE DATA CONVERSION
# ============================================================

def _candles_to_dataframe(candles):
    """
    Convert market_data service candle dictionaries to a DataFrame.

    The market_data service is expected to provide completed candles.
    This function does not create synthetic candles.
    """

    import pandas as pd

    if not isinstance(candles, list) or not candles:
        raise ValueError("No candle records received.")

    df = pd.DataFrame(candles)

    required = {"open", "high", "low", "close"}

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Missing OHLC columns: {sorted(missing)}"
        )

    for column in ("open", "high", "low", "close"):
        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    df = df.dropna(
        subset=["open", "high", "low", "close"]
    ).reset_index(drop=True)

    if len(df) < 30:
        raise ValueError(
            f"Only {len(df)} valid candles available; "
            "AMD requires at least 30."
        )

    # Both existing engines use the last row as the signal candle.
    # The service must exclude the currently forming MT5 candle.
    return df


# ============================================================
# ENGINE ANALYSIS
# ============================================================

def _analyse_engine(engine, df, symbol):
    """
    Run the existing engine's manager-report interface.
    This function only analyzes data; it does not execute trades.
    """

    if engine is None:
        return {
            "ok": False,
            "status": "NOT CONNECTED",
            "message": "Engine could not be loaded.",
            "report": {},
        }

    try:
        result = engine.get_manager_report(
            df=df.copy(),
            symbol=symbol,
        )

        if not isinstance(result, dict):
            raise TypeError(
                "Engine returned an unexpected report format."
            )

        report = result.get("report", {})

        if hasattr(report, "to_dict"):
            report = report.to_dict()

        if not isinstance(report, dict):
            raise TypeError(
                "Engine report is not a dictionary."
            )

        return {
            "ok": True,
            "status": str(result.get("status", "ANALYSIS")),
            "message": "Analysis completed.",
            "report": report,
        }

    except Exception as exc:
        return {
            "ok": False,
            "status": "ANALYSIS ERROR",
            "message": f"{type(exc).__name__}: {exc}",
            "report": {},
        }


def _engine_cards(engine_result, engine_name):
    """
    Render a strategy report without inventing missing values.
    """

    report = engine_result.get("report", {})
    ok = engine_result.get("ok", False)

    if not ok:
        return (
            _card(
                engine_name,
                engine_result.get("status", "UNAVAILABLE"),
                engine_result.get("message", ""),
            ),
            _notice(
                f"{engine_name}: analysis output is unavailable."
            ),
        )

    valid = bool(report.get("valid", False))
    direction = report.get("direction") or "NO SIGNAL"
    state = report.get(
        "state",
        report.get("market_structure", "ANALYSIS"),
    )

    confidence = report.get("confidence", 0)

    cards = [
        _card(
            f"{engine_name} STATUS",
            "SIGNAL" if valid else "ANALYSIS ONLY",
            state,
        ),
        _card(
            f"{engine_name} DIRECTION",
            direction,
            "Analysis result; not an execution instruction.",
        ),
        _card(
            f"{engine_name} CONFIDENCE",
            f"{confidence}%",
            "Engine-reported confidence; not a probability guarantee.",
        ),
        _card(
            f"{engine_name} ENTRY",
            _number(report.get("entry")),
            "Reference only",
        ),
        _card(
            f"{engine_name} STOP LOSS",
            _number(report.get("stop_loss")),
            "Reference only",
        ),
        _card(
            f"{engine_name} TARGET",
            _number(report.get("target")),
            "Reference only",
        ),
        _card(
            f"{engine_name} R:R",
            _number(report.get("rr"), 2),
            "Engine-reported risk/reward ratio",
        ),
    ]

    reasons = report.get("reasons") or []

    if not isinstance(reasons, list):
        reasons = [str(reasons)]

    reason_items = "".join(
        f"<li>{_text(reason)}</li>"
        for reason in reasons
    )

    if not reason_items:
        reason_items = "<li>No reason details returned.</li>"

    detail_html = f"""
    <section class="panel">
        <div class="eyebrow">ANALYSIS DETAILS</div>
        <h3>{_text(engine_name)} — Reasons</h3>
        <ul>{reason_items}</ul>
    </section>
    """

    return (
        '<div class="card-grid">'
        + "".join(cards)
        + "</div>",
        detail_html,
    )


# ============================================================
# MAIN DASHBOARD PAGE
# ============================================================

def render():

    from dashboard.services.bot_status import get_status

    from dashboard.services.market_data import (
        get_market_data,
        get_historical_candles,
        get_basic_trend,
    )

    # --------------------------------------------------------
    # READ-ONLY CONNECTIONS
    # --------------------------------------------------------

    try:
        status = get_status()

        if not isinstance(status, dict):
            status = {}

    except Exception as exc:
        status = {
            "connected": False,
            "mt5_connected": False,
            "message": (
                f"{type(exc).__name__}: {exc}"
            ),
        }

    try:
        market = get_market_data()

        if not isinstance(market, dict):
            market = {}

    except Exception as exc:
        market = {
            "connected": False,
            "symbols": {},
            "message": (
                f"{type(exc).__name__}: {exc}"
            ),
        }

    try:
        history = get_historical_candles(
            timeframe="M5",
            count=100,
        )

        if not isinstance(history, dict):
            history = {
                "connected": False,
                "symbols": {},
                "count": 0,
                "message": "Invalid candle response.",
            }

    except Exception as exc:
        history = {
            "connected": False,
            "symbols": {},
            "count": 0,
            "message": (
                f"{type(exc).__name__}: {exc}"
            ),
        }

    # --------------------------------------------------------
    # ENGINE INSTANCES
    # --------------------------------------------------------

    amd_engine, smc_engine, import_errors = (
        _get_engine_instances()
    )

    history_symbols = history.get("symbols", {})

    if not isinstance(history_symbols, dict):
        history_symbols = {}

    # --------------------------------------------------------
    # ANALYSE BOTH SYMBOLS
    # --------------------------------------------------------

    results = {}

    for label, symbol in (
        ("GOLD", "XAUUSDm"),
        ("BTC", "BTCUSDm"),
    ):

        item = history_symbols.get(label, {})

        if not isinstance(item, dict):
            item = {}

        candles = item.get("candles", [])

        try:
            df = _candles_to_dataframe(candles)

            # Existing AMD and SMC analysis only.
            amd_result = _analyse_engine(
                amd_engine,
                df,
                symbol,
            )

            smc_result = _analyse_engine(
                smc_engine,
                df,
                symbol,
            )

            trend_result = get_basic_trend(candles)

            if not isinstance(trend_result, dict):
                trend_result = {
                    "available": False,
                    "trend": "UNAVAILABLE",
                    "message": "Invalid trend response.",
                }

            results[label] = {
                "symbol": symbol,
                "candles": len(df),
                "amd": amd_result,
                "smc": smc_result,
                "trend": trend_result,
                "data_ok": True,
                "error": "",
            }

        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"

            unavailable = {
                "ok": False,
                "status": "DATA UNAVAILABLE",
                "message": error,
                "report": {},
            }

            results[label] = {
                "symbol": symbol,
                "candles": len(candles)
                if isinstance(candles, list)
                else 0,
                "amd": unavailable,
                "smc": unavailable,
                "trend": {
                    "available": False,
                    "trend": "UNAVAILABLE",
                    "message": error,
                },
                "data_ok": False,
                "error": error,
            }

    # --------------------------------------------------------
    # ACCOUNT AND MARKET STATUS
    # --------------------------------------------------------

    mt5_connected = bool(
        status.get(
            "mt5_connected",
            status.get("connected", False),
        )
    )

    market_connected = bool(
        market.get("connected", False)
    )

    demo_only = status.get("demo_only")

    if demo_only is True:
        safety = "DEMO CONFIRMED"
    elif demo_only is False:
        safety = "NOT A DEMO ACCOUNT"
    else:
        safety = "DEMO STATUS NOT VERIFIED"

    execution = status.get("auto_execute", False)

    if execution is False:
        execution_label = "DISABLED"
    elif execution is True and demo_only is True:
        execution_label = "ON (DEMO)"
    else:
        execution_label = "CHECK REQUIRED"

    account_cards = [
        _card(
            "MT5 CONNECTION",
            "CONNECTED" if mt5_connected else "DISCONNECTED",
            status.get("checked_at", ""),
        ),
        _card(
            "ACCOUNT BALANCE",
            _money(status.get("account_balance")),
            "Broker-reported balance",
        ),
        _card(
            "ACCOUNT EQUITY",
            _money(status.get("account_equity")),
            "Broker-reported equity",
        ),
        _card(
            "OPEN POSITIONS",
            status.get("open_positions", "Unavailable"),
            f"Floating P/L: "
            f"{_money(status.get('floating_profit'))}",
        ),
    ]

    # --------------------------------------------------------
    # LIVE PRICES
    # --------------------------------------------------------

    price_cards = []

    market_symbols = market.get("symbols", {})

    if isinstance(market_symbols, dict):

        for label, item in market_symbols.items():

            if not isinstance(item, dict):
                continue

            if not item.get("available", False):
                price_cards.append(
                    _card(
                        label,
                        "UNAVAILABLE",
                        item.get("message", ""),
                    )
                )
                continue

            try:
                digits = max(
                    0,
                    min(8, int(item.get("digits", 3))),
                )
            except (TypeError, ValueError):
                digits = 3

            price_cards.append(
                _card(
                    f"{label} · {item.get('symbol', label)}",
                    f"Bid: {_number(item.get('bid'), digits)}",
                    f"Ask: {_number(item.get('ask'), digits)}"
                    f" | Spread: {_number(item.get('spread'), digits)}",
                )
            )

    if not price_cards:
        price_cards.append(
            _card(
                "MARKET PRICES",
                "UNAVAILABLE",
                market.get("message", ""),
            )
        )

    # --------------------------------------------------------
    # RENDER SYMBOL ANALYSIS
    # --------------------------------------------------------

    analysis_sections = []

    for label in ("GOLD", "BTC"):

        item = results[label]

        trend = item["trend"]

        trend_name = trend.get(
            "trend",
            "UNAVAILABLE",
        )

        amd_cards_html, amd_detail_html = _engine_cards(item["amd"], "AMD")
        smc_cards_html, smc_detail_html = _engine_cards(item["smc"], "SMC")

        analysis_sections.append(f"""
        <section class="panel">
            <div class="eyebrow">
                COMPLETED M5 CANDLE ANALYSIS
            </div>

            <h2 class="panel-title">
                {_text(label)} · {_text(item["symbol"])}
            </h2>

            <div class="card-grid">
                {_card(
                    "CANDLE HISTORY",
                    item["candles"],
                    "Candles supplied to analysis",
                )}

                {_card(
                    "BASIC TREND",
                    trend_name,
                    trend.get("message", ""),
                )}

                {_card(
                    "AMD ENGINE",
                    item["amd"].get("status", "UNAVAILABLE"),
                    item["amd"].get("message", ""),
                )}

                {_card(
                    "SMC ENGINE",
                    item["smc"].get("status", "UNAVAILABLE"),
                    item["smc"].get("message", ""),
                )}
            </div>

            <h3>AMD / PO3 Analysis</h3>
            {amd_cards_html}
            {amd_detail_html}

            <h3>Smart Money Concepts Analysis</h3>
            {smc_cards_html}
            {smc_detail_html}

        </section>
        """)

    # --------------------------------------------------------
    # IMPORT DIAGNOSTICS
    # --------------------------------------------------------

    if import_errors:
        error_html = "".join(
            f"<li>{_text(error)}</li>"
            for error in import_errors
        )

        diagnostics = f"""
        <section class="panel">
            <h3>Engine Import Diagnostics</h3>
            <p>
                One or more existing engines could not be loaded.
                Check the import paths and dependency errors below.
            </p>
            <ul>{error_html}</ul>
        </section>
        """
    else:
        diagnostics = _notice(
            "AMD and SMC engine classes loaded. "
            "Review each symbol's analysis status for actual results."
        )

    # --------------------------------------------------------
    # FINAL HTML
    # --------------------------------------------------------

    return f"""

    <section class="panel">

        <div class="eyebrow">
            STRATEGY CONTROL / ENGINE MONITORING
        </div>

        <h2 class="panel-title">
            AMD / SMC Command Center
        </h2>

        <p class="panel-subtitle">
            Read-only MT5 monitoring, completed M5 candle
            analysis, AMD / PO3 and SMC reports.
        </p>

        <div class="notice">
            MT5 CONNECTION:
            {_text("CONNECTED" if mt5_connected else "DISCONNECTED")}

            <br>

            ACCOUNT SAFETY:
            {_text(safety)}

            <br>

            EXECUTION MODE:
            READ-ONLY MONITORING

            <br>

            AUTOMATIC EXECUTION:
            {_text(execution_label)}
        </div>

    </section>


    <section class="panel">

        <div class="eyebrow">BROKER CONNECTION</div>

        <h2 class="panel-title">MT5 Account Overview</h2>

        <div class="card-grid">
            {''.join(account_cards)}
        </div>

        <p class="panel-subtitle">
            {_text(status.get("message", ""))}
        </p>

    </section>


    <section class="panel">

        <div class="eyebrow">LIVE MARKET MONITOR</div>

        <h2 class="panel-title">Market Prices</h2>

        <div class="card-grid">
            {''.join(price_cards)}
        </div>

        <p class="panel-subtitle">
            {_text(market.get("message", ""))}
        </p>

    </section>


    {''.join(analysis_sections)}

    {diagnostics}


    <section class="panel">

        <div class="eyebrow">SAFETY VALIDATION</div>

        <h2 class="panel-title">Execution Safety</h2>

        <div class="card-grid">

            {_card(
                "ORDER PLACEMENT",
                "DISABLED",
                "Dashboard performs analysis only.",
            )}

            {_card(
                "ORDER MODIFICATION",
                "DISABLED",
                "No SL/TP modification from this page.",
            )}

            {_card(
                "ORDER CLOSING",
                "DISABLED",
                "No position-closing action from this page.",
            )}

            {_card(
                "CEO APPROVAL",
                "REQUIRED",
                "This page does not authorize trades.",
            )}

        </div>

        <div class="notice">
            This page does not place, modify, or close trades.

            <br>

            Engine signals are analysis outputs, not guaranteed
            predictions or instructions to execute a trade.

            <br>

            Existing trading safety controls must remain enabled.
        </div>

    </section>

    """