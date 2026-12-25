"""NOUFAL Trading Headquarters — compact, read-only analysis dashboard.

Uses the existing SystemManager and reads CLOSED MT5 M5 candles.
This dashboard never starts the trading system or sends an order.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys
from typing import Any

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent


st.set_page_config(
    page_title="NOUFAL Trading Headquarters",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ---------------------------------------------------------------------
# Compact responsive theme
# ---------------------------------------------------------------------
st.markdown(
    """
    <style>
    :root {
        color-scheme: dark;
        --bg: #030d19;
        --panel: #07182a;
        --panel2: #0a2036;
        --border: #155078;
        --cyan: #17c8ff;
        --text: #e8f3ff;
        --muted: #a9c2da;
    }

    .stApp {
        background:
            radial-gradient(ellipse at 50% 0%, rgba(0, 115, 190, .16), transparent 52%),
            var(--bg);
        color: var(--text);
    }

    [data-testid="stHeader"] { background: rgba(3, 13, 25, .88); }

    [data-testid="stMainBlockContainer"] {
        max-width: 1680px;
        padding-top: .55rem;
        padding-bottom: .65rem;
    }

    [data-testid="stVerticalBlockBorderWrapper"] {
        background: linear-gradient(145deg, rgba(9, 30, 52, .96), rgba(4, 17, 31, .98));
        border: 1px solid var(--border) !important;
        border-radius: 13px;
    }

    h1, h2, h3 { color: var(--text); letter-spacing: -.02em; }
    h1 { font-size: clamp(1.35rem, 2.1vw, 2rem) !important; line-height: 1.1 !important; }
    h2 { font-size: clamp(1.05rem, 1.4vw, 1.3rem) !important; }
    h3 { font-size: clamp(.95rem, 1.2vw, 1.1rem) !important; }
    p, label, [data-testid="stCaptionContainer"] { color: var(--muted); }

    [data-testid="stMetric"] {
        background: rgba(5, 24, 43, .9);
        border: 1px solid var(--border);
        border-radius: 10px;
        padding: .55rem .7rem;
        min-height: 78px;
    }
    [data-testid="stMetricLabel"] { color: var(--muted); }
    [data-testid="stMetricValue"] { color: var(--text); }

    .stButton > button {
        min-height: 2.35rem;
        color: #e8f7ff;
        background: linear-gradient(180deg, #075293, #06396a);
        border: 1px solid #0788e9;
        border-radius: 9px;
        font-weight: 650;
    }
    .stButton > button:hover {
        color: white;
        border-color: var(--cyan);
        background: linear-gradient(180deg, #0872bb, #064a80);
    }

    [data-testid="stTabs"] button {
        color: #c5d9ee;
        font-weight: 650;
    }
    [data-testid="stTabs"] button[aria-selected="true"] {
        color: var(--cyan);
    }
    [data-testid="stAlert"] { border-radius: 10px; }
    hr { border-color: rgba(31, 115, 164, .4); margin: .45rem 0; }

    /* Keep the interface compact while allowing readable reflow. */
    @media (max-width: 900px) {
        [data-testid="stMainBlockContainer"] {
            padding-left: .85rem;
            padding-right: .85rem;
        }
    }
    @media (max-width: 600px) {
        [data-testid="stMainBlockContainer"] {
            padding-left: .55rem;
            padding-right: .55rem;
        }
        [data-testid="stMetric"] { min-height: 70px; padding: .4rem .5rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------
# Helpers and safety
# ---------------------------------------------------------------------
def safe_dict(value: Any) -> dict:
    """Convert a result object into a displayable dictionary."""
    if hasattr(value, "to_dict"):
        try:
            converted = value.to_dict()
            return converted if isinstance(converted, dict) else {"result": converted}
        except Exception:
            pass
    if isinstance(value, dict):
        return value
    if hasattr(value, "__dict__"):
        return {
            key: item for key, item in vars(value).items()
            if not key.startswith("_")
        }
    return {"result": str(value)}


def display_value(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "അതെ" if value else "ഇല്ല"
    if isinstance(value, (dict, list, tuple)):
        return str(value)
    return str(value)


def enforce_safety(system: Any) -> None:
    """Force the dashboard's analysis path to remain demo/read-only."""
    system.config.DEMO_ONLY = True
    system.config.REQUIRE_CEO_APPROVAL = True
    system.config.AUTO_EXECUTE = False

    execution_config = getattr(system, "execution_config", None)
    if execution_config is not None and hasattr(execution_config, "demo_only"):
        execution_config.demo_only = True

    execution = getattr(system, "execution", None)
    execution_cfg = getattr(execution, "cfg", None)
    if execution_cfg is not None and hasattr(execution_cfg, "demo_only"):
        execution_cfg.demo_only = True


@st.cache_resource
def create_system():
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    from manager.system_manager import SystemManager
    return SystemManager()


def verify_mt5_demo_account(mt5: Any) -> tuple[bool, str]:
    """Verify the connected MT5 terminal is logged into a Demo account."""
    if mt5 is None:
        return False, "MT5 module is unavailable."
    try:
        account = mt5.account_info()
    except Exception as exc:
        return False, f"Could not inspect MT5 account info: {exc}"
    if account is None:
        return False, "MT5 account info is unavailable; cannot confirm DEMO account."

    demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0)
    trade_mode = getattr(account, "trade_mode", None)
    if trade_mode != demo_mode:
        return (
            False,
            "Connected MT5 account is NOT a Demo account. Blocked by DEMO_ONLY safety.",
        )

    login = getattr(account, "login", "N/A")
    server = getattr(account, "server", "")
    return True, f"Verified MT5 Demo account ({login} @ {server})"


def ensure_mt5_symbol_visible(mt5: Any, symbol: str) -> tuple[bool, str]:
    """Ensure the requested symbol exists and is selected in MT5 Market Watch."""
    clean_symbol = str(symbol or "").strip()
    if not clean_symbol:
        return False, "MT5 symbol is empty."

    info = mt5.symbol_info(clean_symbol)
    if info is None:
        if not mt5.symbol_select(clean_symbol, True):
            return (
                False,
                f"Symbol '{clean_symbol}' not found or could not be selected in MT5 Market Watch.",
            )
        info = mt5.symbol_info(clean_symbol)
        if info is None:
            return False, f"Symbol '{clean_symbol}' is unavailable in MT5."

    if not getattr(info, "visible", False):
        if not mt5.symbol_select(clean_symbol, True):
            return (
                False,
                f"Could not make symbol '{clean_symbol}' visible in MT5 Market Watch.",
            )

    return True, clean_symbol


def get_system():
    system = create_system()
    enforce_safety(system)
    return system


def friendly_label(key: str) -> str:
    labels = {
        "symbol": "വിപണി / Symbol",
        "status": "വിശകലന നില",
        "direction": "സൂചിപ്പിച്ച ദിശ",
        "approved": "അംഗീകാരം ലഭിച്ചോ?",
        "execution_attempted": "ഓർഡർ അയയ്ക്കാൻ ശ്രമിച്ചോ?",
        "execution_success": "ഓർഡർ വിജയിച്ചോ?",
        "message": "വിശദീകരണം",
        "timestamp": "സമയം",
    }
    return labels.get(key, key.replace("_", " ").title())


# ---------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------
brand, status_col = st.columns([4, 1.35], vertical_alignment="center")
with brand:
    st.markdown("## 🟦 NOUFAL TRADING HEADQUARTERS")
    st.caption("MARKET ANALYSIS • AMD / SMC • RESEARCH • RISK OVERSIGHT")
with status_col:
    st.success("DEMO MODE\nഓർഡർ അയയ്ക്കൽ OFF")

st.divider()

# Load actual project manager. If unavailable, explain rather than invent status.
try:
    system = get_system()
    status = system.get_status() or {}
except Exception as exc:
    st.error(
        "SystemManager ലോഡ് ചെയ്യാൻ കഴിഞ്ഞില്ല. Dashboard പ്രോജക്റ്റിന്റെ "
        "പ്രധാന ഫോൾഡറിൽ നിന്ന് പ്രവർത്തിപ്പിക്കുക."
    )
    st.exception(exc)
    st.stop()

enforce_safety(system)

running = bool(status.get("running"))
has_result = bool(status.get("last_result"))
last_report = st.session_state.get("noufal_last_analysis")
candles = st.session_state.get("noufal_last_candles")

# ---------------------------------------------------------------------
# Compact overview strip
# ---------------------------------------------------------------------
m1, m2, m3, m4 = st.columns(4)
m1.metric("System", display_value(status.get("system", "N/A")))
m2.metric("Version", display_value(status.get("version", "N/A")))
m3.metric("System Running", "അതെ" if running else "ഇല്ല")
m4.metric("Analysis Report", "ലഭ്യമാണ്" if last_report else "ഇതുവരെ ഇല്ല")

# One-page navigation: each workspace is a tab, not a separate fake page.
overview_tab, analysis_tab, report_tab, candles_tab, safety_tab = st.tabs(
    ["🏠 Overview", "🌐 Market Analysis", "🧠 AI Result", "📊 Candles", "🛡️ Safety"]
)

# ---------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------
with overview_tab:
    left, right = st.columns([2.1, 1], vertical_alignment="center")
    with left:
        with st.container(border=True):
            st.markdown("### Welcome to your trading workspace")
            st.write(
                "ഈ Dashboard മാർക്കറ്റ് വിവരങ്ങൾ വായിച്ച് നിലവിലുള്ള "
                "SystemManager വഴി വിശകലനം നടത്തുന്നു."
            )
            st.info(
                "ഇവിടെ Analysis മാത്രം. ഈ Dashboard സ്വയം BUY/SELL ഓർഡർ അയയ്ക്കില്ല."
            )
    with right:
        with st.container(border=True):
            st.markdown("### നിലവിലെ സിസ്റ്റം നില")
            st.write(f"**System:** {display_value(status.get('system', 'N/A'))}")
            st.write(f"**Running:** {'അതെ' if running else 'ഇല്ല'}")
            st.write(f"**കഴിഞ്ഞ Analysis:** {'ലഭ്യമാണ്' if last_report else 'ഇല്ല'}")

    st.markdown("### Headquarters Modules")
    module_data = [
        ("🌐 Global Markets", "MT5-ൽ നിന്ന് ലഭിക്കുന്ന market candles"),
        ("🎛️ Command Center", "SystemManager analysis നില"),
        ("🧪 Research Lab", "നിലവിലുള്ള Research Lab; ഈ പേജിൽ നിന്ന് പ്രവർത്തിപ്പിക്കുന്നില്ല"),
        ("📈 Backtest", "നിലവിലുള്ള Backtest; ഈ പേജിൽ നിന്ന് പ്രവർത്തിപ്പിക്കുന്നില്ല"),
        ("📄 Reports", "ഈ Dashboard-ൽ ലഭിച്ച ഏറ്റവും പുതിയ റിപ്പോർട്ട്"),
        ("⚙️ Settings", "Demo, approval, execution സുരക്ഷാ നില"),
        ("🛡️ Risk Manager", "യഥാർത്ഥ Risk റിപ്പോർട്ട് ലഭിച്ചാൽ മാത്രം കാണിക്കും"),
        ("🏠 Rooftop", "പ്രധാന Dashboard Overview"),
    ]
    cols = st.columns(4)
    for index, (title, description) in enumerate(module_data):
        with cols[index % 4]:
            with st.container(border=True):
                st.markdown(f"**{title}**")
                st.caption(description)

# ---------------------------------------------------------------------
# Market analysis controls: closed candles only
# ---------------------------------------------------------------------
with analysis_tab:
    st.markdown("### Market Analysis")
    st.caption(
        "MT5-ൽ നിന്ന് പൂർത്തിയായ M5 candles മാത്രം വായിക്കും. "
        "നിലവിലുള്ള SystemManager analysis pipeline ആണ് ഉപയോഗിക്കുന്നത്."
    )

    with st.container(border=True):
        c1, c2, c3 = st.columns([2.2, 1, 1.5], vertical_alignment="bottom")
        with c1:
            symbol = st.text_input(
                "MT5 Symbol",
                value=system.config.DEFAULT_SYMBOL,
                help="MT5 Market Watch-ൽ ലഭ്യമായ symbol നൽകുക.",
            )
        with c2:
            bars = st.selectbox("Closed Candles", [300, 500, 1000], index=1)
        with c3:
            run_analysis = st.button(
                "Connect MT5 & Analyse",
                type="primary",
                use_container_width=True,
            )

    st.caption(
        "MT5 connection ഇവിടെ candles വായിക്കാൻ മാത്രം. "
        "start(), execute_approved_trade(), order_send() എന്നിവ വിളിക്കുന്നില്ല."
    )

    if run_analysis:
        connected_here = False
        try:
            existing_mt5 = getattr(system.execution, "mt5", None)
            already_connected = bool(getattr(system.execution, "connected", False))
            if not already_connected and existing_mt5 is not None:
                try:
                    already_connected = existing_mt5.terminal_info() is not None
                except Exception:
                    already_connected = False

            if already_connected:
                connected = True
                if getattr(system.execution, "mt5", None) is None and hasattr(system.execution, "_load_mt5"):
                    system.execution._load_mt5()
            else:
                connected = bool(system.execution.connect())
                connected_here = connected

            if not connected:
                st.error(
                    "MT5 connection പരാജയപ്പെട്ടു. Terminal തുറന്നിട്ടുണ്ടോ എന്നും "
                    "Symbol ലഭ്യമാണോ എന്നും പരിശോധിക്കുക."
                )
            else:
                mt5 = system.execution.mt5
                demo_ok, demo_msg = verify_mt5_demo_account(mt5)
                if not demo_ok:
                    st.error(demo_msg)
                else:
                    sym_ok, sym_result = ensure_mt5_symbol_visible(mt5, symbol)
                    if not sym_ok:
                        st.error(sym_result)
                    else:
                        clean_symbol = sym_result
                        rates = mt5.copy_rates_from_pos(
                            clean_symbol,
                            mt5.TIMEFRAME_M5,
                            1,  # Last completed candle; excludes the currently forming candle.
                            int(bars),
                        )

                        if rates is None or len(rates) == 0:
                            st.error(
                                f"{clean_symbol}-ന് closed M5 candle data ലഭിച്ചില്ല. "
                                "MT5 Market Watch പരിശോധിക്കുക."
                            )
                        else:
                            frame = pd.DataFrame(rates)
                            frame.columns = [str(column).lower() for column in frame.columns]
                            if "time" in frame.columns:
                                frame["time"] = pd.to_datetime(
                                    frame["time"], unit="s", utc=True, errors="coerce"
                                )
                            ohlc_cols = [c for c in ("time", "open", "high", "low", "close") if c in frame.columns]
                            if ohlc_cols:
                                frame = frame.dropna(subset=ohlc_cols).reset_index(drop=True)

                            if frame.empty:
                                st.error(
                                    f"{clean_symbol}-ന് valid closed M5 candle data ലഭിച്ചില്ല."
                                )
                            else:
                                enforce_safety(system)
                                system.config.AUTO_EXECUTE = False
                                result = system.analyze(frame, clean_symbol)
                                report = safe_dict(result)

                                st.session_state["noufal_last_analysis"] = report
                                st.session_state["noufal_last_candles"] = frame.tail(100).copy()
                                st.session_state["noufal_last_symbol"] = clean_symbol

                                st.success(
                                    f"{clean_symbol}-ന് {len(frame)} closed M5 candles ലഭിച്ചു ({demo_msg}). "
                                    "Analysis പൂർത്തിയായി. ഓർഡർ അയച്ചിട്ടില്ല."
                                )
        except Exception as exc:
            st.error("Analysis പൂർത്തിയാക്കാൻ കഴിഞ്ഞില്ല.")
            st.exception(exc)
        finally:
            if connected_here:
                try:
                    system.execution.disconnect()
                except Exception:
                    pass

# ---------------------------------------------------------------------
# Plain-language result view
# ---------------------------------------------------------------------
with report_tab:
    st.markdown("### ഏറ്റവും പുതിയ Analysis Result")
    report = st.session_state.get("noufal_last_analysis")

    if not report:
        st.info("ഇതുവരെ Analysis നടത്തിയിട്ടില്ല. Market Analysis ടാബിൽ നിന്ന് തുടങ്ങാം.")
    else:
        key_order = [
            "symbol", "status", "direction", "approved",
            "execution_attempted", "execution_success", "message", "timestamp",
        ]
        shown = [(key, report[key]) for key in key_order if key in report]

        if shown:
            cols = st.columns(min(4, len(shown)))
            for i, (key, value) in enumerate(shown):
                with cols[i % len(cols)]:
                    with st.container(border=True):
                        st.caption(friendly_label(key))
                        st.write(display_value(value))

        # A short explanation based only on fields actually returned.
        st.markdown("#### ലളിതമായ വിശദീകരണം")
        if "message" in report and report["message"]:
            st.write(str(report["message"]))
        elif "direction" in report:
            st.write(
                f"Analysis-ൽ ലഭിച്ച direction: **{display_value(report['direction'])}**. "
                "ഇത് മാത്രം ട്രേഡ് അംഗീകരിച്ചതായി അർത്ഥമാക്കുന്നില്ല."
            )
        else:
            st.write(
                "SystemManager റിപ്പോർട്ട് ലഭിച്ചു. കൂടുതൽ വിശദാംശങ്ങൾ താഴെയുള്ള "
                "Full Technical Report-ൽ കാണാം."
            )

        with st.expander("Full Technical Report", expanded=False):
            st.json(report, expanded=False)

# ---------------------------------------------------------------------
# Recent candles
# ---------------------------------------------------------------------
with candles_tab:
    st.markdown("### Recent Closed M5 Candles")
    candle_frame = st.session_state.get("noufal_last_candles")

    if not isinstance(candle_frame, pd.DataFrame) or candle_frame.empty:
        st.info("ഇതുവരെ MT5 candle data ലഭിച്ചിട്ടില്ല.")
    else:
        candle_symbol = st.session_state.get("noufal_last_symbol", "")
        st.caption(f"Symbol: {candle_symbol} • അവസാനമായി ലഭിച്ച 100 candles-ൽ നിന്നുള്ള കാഴ്ച")
        chart_col, table_col = st.columns([1, 1.4])
        if "close" in candle_frame.columns:
            with chart_col:
                with st.container(border=True):
                    st.caption("MT5 Close Price")
                    chart_data = candle_frame[["close"]].dropna()
                    if not chart_data.empty:
                        st.line_chart(chart_data, height=190)

        with table_col:
            with st.container(border=True):
                display_columns = [
                    col for col in
                    ["time", "open", "high", "low", "close", "tick_volume"]
                    if col in candle_frame.columns
                ]
                if display_columns:
                    st.dataframe(
                        candle_frame[display_columns].tail(12),
                        use_container_width=True,
                        hide_index=True,
                        height=260,
                    )

# ---------------------------------------------------------------------
# Safety status
# ---------------------------------------------------------------------
with safety_tab:
    st.markdown("### Trading Safety")
    with st.container(border=True):
        s1, s2, s3 = st.columns(3)
        s1.metric(
            "DEMO_ONLY",
            "ON" if bool(system.config.DEMO_ONLY) else "OFF",
        )
        s2.metric(
            "CEO Approval Required",
            "ON" if bool(system.config.REQUIRE_CEO_APPROVAL) else "OFF",
        )
        s3.metric(
            "AUTO_EXECUTE",
            "ON" if bool(system.config.AUTO_EXECUTE) else "OFF",
        )

        st.warning(
            "ഈ Dashboard-ൽ AUTO_EXECUTE നിർബന്ധമായും OFF ആണ്. "
            "ഈ പേജ് trade order അയയ്ക്കുന്നില്ല."
        )
        st.caption(
            "കുറിപ്പ്: SystemManager-ന്റെ മറ്റ് ഭാഗങ്ങളിലെ സുരക്ഷാ പരിശോധനകൾ "
            "ഈ Dashboard മാത്രം പരിശോധിച്ച് പൂർണ്ണമായി ഉറപ്പാക്കാനാവില്ല."
        )

st.divider()
st.caption(
    f"NOUFAL Trading Headquarters • Dashboard refreshed: "
    f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} • Demo / Analysis Only"
)
