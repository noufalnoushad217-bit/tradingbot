# =============================================================================
# NOUFAL TRADING BOT — DASHBOARD VERSION 2.2
# Existing project dashboard UI
# =============================================================================

import json
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components


# =============================================================================
# PAGE CONFIG
# =============================================================================

st.set_page_config(
    page_title="NOUFAL TRADING BOT | V2.2",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)


# =============================================================================
# PROJECT PATHS
# =============================================================================

def _discover_project_root() -> Path:
    """Locate the real tradingbot root containing manager/system_manager.py."""
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "manager" / "system_manager.py").is_file():
            return parent
    for parent in current.parents:
        if (parent / "manager").is_dir():
            return parent
    return current.parent


ROOT = _discover_project_root()
MANAGER_DIR = ROOT / "manager"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# =============================================================================
# STYLE
# =============================================================================

st.markdown(
    """
    <style>
    .stApp {
        background: radial-gradient(
            ellipse at 15% 0%,
            #142d45 0%,
            #07111f 48%,
            #030811 100%
        );
        color: #eaf5ff;
    }

    [data-testid="stSidebar"] {
        background: #081522;
        border-right: 1px solid #1d435c;
    }

    .block-container {
        padding-top: 1rem;
        max-width: 1800px;
    }

    .hero, .panel {
        border: 1px solid #23617a;
        border-radius: 16px;
        padding: 20px;
        margin-bottom: 16px;
        background: linear-gradient(
            120deg,
            #10283b,
            #091524
        );
        box-shadow: 0 0 25px #00c8ff0c;
    }

    .eyebrow, .label {
        color: #43d9f4;
        font-size: 11px;
        font-weight: 800;
        letter-spacing: 2px;
    }

    .hero h1 {
        color: #f3f8ff;
        font-size: 30px;
        margin: 8px 0;
    }

    .muted {
        color: #91a9bf;
        font-size: 12px;
    }

    .pill {
        display: inline-block;
        padding: 5px 10px;
        border-radius: 25px;
        background: #103d3b;
        color: #4af0bf;
        border: 1px solid #1d716b;
        font-size: 11px;
        margin-right: 5px;
        margin-bottom: 5px;
    }

    .stButton > button {
        border: 1px solid #286780;
        border-radius: 10px;
        background: linear-gradient(
            90deg,
            #103b55,
            #15304d
        );
        color: #e8faff;
        font-weight: 700;
        min-height: 42px;
    }

    div[data-testid="stMetric"] {
        background: #0c1c2c;
        border: 1px solid #1b3b53;
        border-radius: 12px;
        padding: 14px;
    }

    </style>
    """,
    unsafe_allow_html=True,
)


# =============================================================================
# SYSTEM MANAGER
# =============================================================================

@st.cache_resource
def make_manager():
    try:
        from manager.system_manager import SystemManager

        manager = SystemManager()

        # Dashboard defaults.
        # These flags do not replace the bot's complete execution safeguards.
        if hasattr(manager, "config"):
            if hasattr(manager.config, "DEMO_ONLY"):
                manager.config.DEMO_ONLY = True

            if hasattr(manager.config, "REQUIRE_CEO_APPROVAL"):
                manager.config.REQUIRE_CEO_APPROVAL = True

            if hasattr(manager.config, "AUTO_EXECUTE"):
                manager.config.AUTO_EXECUTE = False

        execution_config = getattr(
            manager,
            "execution_config",
            None,
        )

        if execution_config is not None:
            if hasattr(execution_config, "demo_only"):
                execution_config.demo_only = True

        return manager, None

    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


mgr, manager_error = make_manager()


# =============================================================================
# HELPERS
# =============================================================================

def load_json(path):
    try:
        if not path.exists():
            return None

        with path.open("r", encoding="utf-8") as file:
            return json.load(file)

    except Exception:
        return None


def load_mt5(symbol, bars=300):
    """
    Load completed M5 candles only.
    Position 0 is the current candle, so start from position 1.
    """

    try:
        import MetaTrader5 as mt5
        import pandas as pd

    except ImportError as exc:
        return None, f"Required package unavailable: {exc}"

    initialized_here = False

    try:
        if mt5.terminal_info() is None:
            if not mt5.initialize():
                return None, f"MT5 initialization failed: {mt5.last_error()}"
            initialized_here = True

        symbol = str(symbol).strip()
        if not symbol:
            return None, "MT5 symbol is empty. Enter a valid broker symbol."

        symbol_info = mt5.symbol_info(symbol)
        if symbol_info is None:
            return None, f"Symbol '{symbol}' is not available in this MT5 terminal. Check the broker's exact symbol name."

        if not symbol_info.visible and not mt5.symbol_select(symbol, True):
            return None, f"Could not select '{symbol}' in Market Watch: {mt5.last_error()}"

        requested_bars = max(1, min(int(bars), 5000))
        rates = mt5.copy_rates_from_pos(
            symbol,
            mt5.TIMEFRAME_M5,
            1,
            requested_bars,
        )

        if rates is None or len(rates) == 0:
            return None, f"No completed M5 candle data for '{symbol}': {mt5.last_error()}"

        df = pd.DataFrame(rates)
        required_columns = {"time", "open", "high", "low", "close"}
        missing_columns = required_columns.difference(df.columns)
        if missing_columns:
            return None, "MT5 data is missing required columns: " + ", ".join(sorted(missing_columns))

        df["time"] = pd.to_datetime(df["time"], unit="s", errors="coerce")
        df = df.dropna(subset=["time", "open", "high", "low", "close"])
        if df.empty:
            return None, f"MT5 returned no valid completed candles for '{symbol}'."

        return df, None

    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"

    finally:
        if initialized_here:
            mt5.shutdown()


def show_module_files(title, candidates):
    st.markdown(f"### {title}")

    found = []

    for relative_path in candidates:
        path = ROOT / relative_path

        if path.exists():
            found.append(relative_path)

    if found:
        st.success("Project files found.")

        for item in found:
            st.write(f"📄 `{item}`")

    else:
        st.info(
            "Expected files were not found at these locations. "
            "The module may exist under another name or folder."
        )


def read_existing_reports(candidates):
    found = False

    for path in candidates:
        if not path.exists():
            continue

        found = True

        with st.expander(
            str(path.relative_to(ROOT)),
            expanded=False,
        ):
            try:
                if path.suffix.lower() == ".csv":
                    import pandas as pd

                    df = pd.read_csv(path)

                    st.caption(f"Records: {len(df)}")

                    st.dataframe(
                        df.tail(100),
                        use_container_width=True,
                        hide_index=True,
                    )

                elif path.suffix.lower() == ".json":
                    data = load_json(path)

                    if data is None:
                        st.warning("Could not read this JSON file.")
                    else:
                        st.json(data)

                else:
                    st.caption("File exists but is not a supported report format.")

            except Exception as exc:
                st.warning(f"Could not display report: {exc}")

    if not found:
        st.info(
            "No report files found at the configured locations. "
            "No backtest was started."
        )


def speak_malayalam(message):
    payload = json.dumps(str(message), ensure_ascii=False)

    components.html(
        f"""
        <div style="
            padding:14px;
            border:1px solid #286780;
            border-radius:12px;
            background:#0b1b2b;
            color:#eaf6ff;
            font-family:Arial;
        ">
            <button
                id="speak_button"
                style="
                    padding:10px 16px;
                    background:#123e56;
                    color:white;
                    border:1px solid #287c9b;
                    border-radius:8px;
                    cursor:pointer;
                "
            >
                🔊 റിപ്പോർട്ട് കേൾക്കുക
            </button>

            <span id="speech_state" style="margin-left:10px;">
                മലയാളം Voice Output
            </span>

            <script>
                const message = {payload};

                document.getElementById("speak_button").onclick = () => {{
                    if (!("speechSynthesis" in window)) {{
                        document.getElementById("speech_state").textContent =
                            "Speech not supported in this browser";
                        return;
                    }}

                    window.speechSynthesis.cancel();

                    const utterance = new SpeechSynthesisUtterance(message);
                    utterance.lang = "ml-IN";
                    utterance.rate = 0.9;

                    window.speechSynthesis.speak(utterance);

                    document.getElementById("speech_state").textContent =
                        "വായിക്കുന്നു...";
                }};
            </script>
        </div>
        """,
        height=90,
    )


# =============================================================================
# SIDEBAR NAVIGATION — VERSION 2.2
# =============================================================================

PAGES = [
    "Overview",
    "AMD Engine",
    "SMC Engine",
    "Market Analysis",
    "Research Lab",
    "Reports & History",
    "Voice Assistant",
    "System Safety",
]

with st.sidebar:
    st.markdown("## ◈ NOUFAL")
    st.caption("TRADING INTELLIGENCE CONSOLE")

    st.markdown(
        '<span class="pill">DASHBOARD VERSION 2.2</span>',
        unsafe_allow_html=True,
    )

    page = st.radio(
        "NAVIGATION",
        PAGES,
        key="dashboard_v2_navigation",
    )

    st.markdown("---")

    st.markdown(
        '<span class="pill">DEMO WORKSPACE</span>',
        unsafe_allow_html=True,
    )

    st.caption("MT5 · AMD · SMC · Research Lab")
    st.caption("BUILD: DASHBOARD-2026-10-25-C")
    st.caption(f"FILE: {Path(__file__).resolve()}")
    st.caption("Automatic execution is not controlled by this UI.")


# =============================================================================
# HEADER
# =============================================================================

st.markdown(
    f"""
    <div class="hero">
        <div class="eyebrow">
            NOUFAL'S INTELLIGENCE TERMINAL · V2.1
        </div>

        <h1>TRADING COMMAND CENTER ◈</h1>

        <div class="muted">
            AMD ENGINE · SMC ENGINE · MARKET ANALYSIS · RESEARCH LAB
        </div>

        <br>

        <span class="pill">DEMO WORKSPACE</span>
        <span class="pill">CLOSED M5 CANDLES</span>
        <span class="pill">RESEARCH REPORTS</span>

        <div class="muted" style="margin-top:10px">
            {datetime.now():%d %b %Y · %H:%M:%S}
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)


# =============================================================================
# PAGE 1 — OVERVIEW
# =============================================================================

if page == "Overview":

    st.subheader("System Overview")

    c1, c2, c3, c4 = st.columns(4)

    manager_runtime_ok = False
    manager_runtime_label = "OFFLINE"
    if mgr is not None:
        try:
            _manager_status = mgr.get_status()
            manager_runtime_ok = _manager_status is not None
            manager_runtime_label = "STATUS AVAILABLE" if manager_runtime_ok else "STATUS UNKNOWN"
        except Exception:
            manager_runtime_label = "INITIALIZED / STATUS ERROR"

    c1.metric(
        "SYSTEM MANAGER",
        manager_runtime_label,
    )

    c2.metric(
        "DASHBOARD",
        "VERSION 2.2",
    )

    c3.metric(
        "MARKET DATA",
        "ON DEMAND",
    )

    c4.metric(
        "ORDER ACTION",
        "NOT PROVIDED",
    )

    left, right = st.columns([1.5, 1])

    with left:
        st.markdown(
            '<div class="panel"><div class="label">MARKET WORKSPACE</div></div>',
            unsafe_allow_html=True,
        )

        symbol = st.text_input(
            "MT5 Symbol",
            value="XAUUSDm",
            key="overview_symbol",
        )

        bars = st.select_slider(
            "Completed M5 candles",
            options=[100, 200, 300, 500, 1000],
            value=300,
            key="overview_bars",
        )

        if st.button("Load Market Data"):
            df, error = load_mt5(symbol, bars)

            if error:
                st.error(error)
            else:
                st.session_state["market_df"] = df
                st.success(f"Loaded {len(df)} completed candles.")

        df = st.session_state.get("market_df")

        if df is not None:
            st.line_chart(
                df.set_index("time")["close"],
                height=300,
            )

            st.caption(
                f"Latest loaded candle: {df.iloc[-1]['time']} | "
                f"Close: {df.iloc[-1]['close']}"
            )
        else:
            st.info(
                "Load MT5 data to display a real market chart. "
                "No synthetic prices are displayed."
            )

    with right:
        st.markdown(
            '<div class="panel"><div class="label">SYSTEM MANAGER</div></div>',
            unsafe_allow_html=True,
        )

        if mgr:
            try:
                status = mgr.get_status()

                if isinstance(status, dict):
                    st.json(status)
                else:
                    st.write(status)

            except Exception as exc:
                st.warning(f"Could not read system status: {exc}")

        else:
            st.error(manager_error)

        st.markdown(
            """
            <div class="panel">
                <div class="label">DASHBOARD SAFETY DEFAULTS</div>
                <p style="color:#4af0bf">
                    DEMO_ONLY = TRUE<br>
                    REQUIRE_CEO_APPROVAL = TRUE<br>
                    AUTO_EXECUTE = FALSE
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )


# =============================================================================
# PAGE 2 — AMD ENGINE
# =============================================================================

elif page == "AMD Engine":

    st.subheader("AMD Engine")
    st.caption("Accumulation · Manipulation · Distribution")

    st.info(
        "ഇവിടെ നിലവിലുള്ള AMD Engine-ന്റെ സ്ഥിതി പരിശോധിക്കാം. "
        "യഥാർത്ഥ signal module-ൽ നിന്ന് ബന്ധിപ്പിച്ചിട്ടില്ലെങ്കിൽ "
        "വ്യാജ signal സൃഷ്ടിക്കില്ല."
    )

    show_module_files(
        "AMD Module Files",
        [
            "amd_indicator.py",
            "amd_bot.py",
            "amd_engine.py",
            "manager/amd_engine.py",
            "manager/amd_signal_engine.py",
            "manager/modules/amd_engine.py",
        ],
    )

    st.markdown("---")
    st.markdown("### AMD Signal Integration")

    st.write(
        "നിലവിലുള്ള AMD module-ൽ നിന്ന് യഥാർത്ഥ ഫലങ്ങൾ "
        "ബന്ധിപ്പിക്കുമ്പോൾ signal, range, sweep, entry, SL, TP "
        "എന്നിവ ഇവിടെ കാണിക്കാം."
    )


# =============================================================================
# PAGE 3 — SMC ENGINE
# =============================================================================

elif page == "SMC Engine":

    st.subheader("SMC Engine")
    st.caption("Smart Money Concepts")

    st.info(
        "നിലവിലുള്ള SMC module-ന്റെ യഥാർത്ഥ ഫലങ്ങൾ കാണിക്കുന്നതിനുള്ള പേജ്."
    )

    show_module_files(
        "SMC Module Files",
        [
            "smc_engine.py",
            "smc.py",
            "smc_signal_engine.py",
            "manager/smc_engine.py",
            "manager/smc_signal_engine.py",
            "manager/modules/smc_engine.py",
        ],
    )

    c1, c2, c3 = st.columns(3)

    with c1:
        st.markdown(
            """
            <div class="panel">
                <div class="label">MARKET STRUCTURE</div>
                <h4>BOS / CHoCH</h4>
                <div class="muted">Requires existing SMC results</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with c2:
        st.markdown(
            """
            <div class="panel">
                <div class="label">LIQUIDITY</div>
                <h4>Liquidity Sweeps</h4>
                <div class="muted">Requires existing SMC results</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with c3:
        st.markdown(
            """
            <div class="panel">
                <div class="label">PRICE ZONES</div>
                <h4>Order Blocks</h4>
                <div class="muted">Requires existing SMC results</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.warning(
        "ഇവ UI ഘടകങ്ങളാണ്. യഥാർത്ഥ SMC കണക്കുകൾ "
        "നിലവിലുള്ള engine ബന്ധിപ്പിച്ചശേഷം മാത്രമേ ലഭിക്കൂ."
    )


# =============================================================================
# PAGE 4 — MARKET ANALYSIS
# =============================================================================

elif page == "Market Analysis":

    st.subheader("Market Analysis")

    symbol = st.text_input(
        "MT5 Symbol",
        value="XAUUSDm",
        key="analysis_symbol",
    )

    bars = st.select_slider(
        "Completed candles",
        options=[100, 200, 300, 500, 1000],
        value=300,
        key="analysis_bars",
    )

    if st.button("Load Closed M5 Candles"):
        df, error = load_mt5(symbol, bars)

        if error:
            st.error(error)
        else:
            st.session_state["analysis_df"] = df
            st.success(f"Loaded {len(df)} completed candles.")

    df = st.session_state.get("analysis_df")

    if df is not None:
        st.markdown("### Price Chart")

        st.line_chart(
            df.set_index("time")["close"],
            height=300,
        )

        st.markdown("### Recent Candles")

        st.dataframe(
            df.tail(30),
            use_container_width=True,
            hide_index=True,
        )

        st.markdown("### Basic Data Summary")

        a, b, c = st.columns(3)

        a.metric(
            "Latest Close",
            f"{df.iloc[-1]['close']:.5f}",
        )

        b.metric(
            "High of Loaded Data",
            f"{df['high'].max():.5f}",
        )

        c.metric(
            "Low of Loaded Data",
            f"{df['low'].min():.5f}",
        )

        st.caption(
            "ഈ സംഗ്രഹം candle data-യെ അടിസ്ഥാനമാക്കിയുള്ളതാണ്; "
            "ഇത് buy/sell signal അല്ല."
        )

    else:
        st.info(
            "MT5 data ലഭിക്കാൻ മുകളിൽ നിന്ന് symbol തിരഞ്ഞെടുക്കുക "
            "ശേഷം Load Closed M5 Candles അമർത്തുക."
        )


# =============================================================================
# PAGE 5 — RESEARCH LAB
# =============================================================================

elif page == "Research Lab":

    st.subheader("Research Lab")

    st.info(
        "ഈ പേജ് നിലവിലുള്ള റിപ്പോർട്ടുകൾ മാത്രം വായിക്കും. "
        "പുതിയ backtest സ്വയം ആരംഭിക്കില്ല."
    )

    candidates = [
        MANAGER_DIR / "backtest_trades.csv",
        MANAGER_DIR / "backtest_report.json",
        MANAGER_DIR / "research_report.json",
        MANAGER_DIR / "research_lab_report.json",
        MANAGER_DIR / "modules" / "research_lab" / "reports" / "research_lab_latest.json",
        ROOT / "amd_indicator_reports.json",
    ]

    read_existing_reports(candidates)

    st.markdown("---")
    st.markdown("### Research Principles")

    st.write("• Completed candles only.")
    st.write("• Avoid look-ahead bias.")
    st.write("• Record TP, SL and ambiguous outcomes.")
    st.write("• Compare AMD and SMC using verified results.")
    st.write("• Test candidate changes out of sample.")
    st.write("• Research modules should not place trades.")


# =============================================================================
# PAGE 6 — REPORTS & HISTORY
# =============================================================================

elif page == "Reports & History":

    st.subheader("Reports & History")

    candidates = [
        ROOT / "amd_indicator_reports.json",
        ROOT / "amd_indicator_sync_data.json",
        MANAGER_DIR / "backtest_trades.csv",
        MANAGER_DIR / "backtest_report.json",
        MANAGER_DIR / "research_report.json",
        MANAGER_DIR / "research_lab_report.json",
        MANAGER_DIR / "modules" / "research_lab" / "reports" / "research_lab_latest.json",
    ]

    read_existing_reports(candidates)

    if "analysis_df" in st.session_state:
        st.markdown("### Last Loaded Market Data")

        st.dataframe(
            st.session_state["analysis_df"].tail(20),
            use_container_width=True,
            hide_index=True,
        )


# =============================================================================
# PAGE 7 — VOICE ASSISTANT
# =============================================================================

elif page == "Voice Assistant":

    st.subheader("മലയാളം Voice Assistant")

    st.caption(
        "ഈ പതിപ്പിൽ typed command-ുകളും browser voice output-ഉം ലഭ്യമാണ്."
    )

    command = st.text_input(
        "ചോദ്യം എഴുതുക",
        placeholder="സിസ്റ്റത്തിന്റെ സ്ഥിതി പറയൂ",
    )

    if st.button("Generate Response"):

        query = command.lower()

        if any(
            word in query
            for word in ["status", "സ്ഥിതി", "സിസ്റ്റം"]
        ):
            answer = (
                "NOUFAL Dashboard Version 2.2. "
                + (
                    "System Manager ലഭ്യമാണ്."
                    if mgr
                    else "System Manager ലഭ്യമല്ല."
                )
                + " ഈ Dashboard പേജിൽ order execution control നൽകിയിട്ടില്ല."
            )

        elif any(
            word in query
            for word in ["report", "റിപ്പോർട്ട്", "വിശകലനം", "analysis"]
        ):
            answer = (
                "Research Lab അല്ലെങ്കിൽ Reports and History പേജ് തുറന്ന് "
                "നിലവിലുള്ള റിപ്പോർട്ടുകൾ പരിശോധിക്കുക. "
                "പുതിയ backtest സ്വയം ആരംഭിക്കില്ല."
            )

        elif any(
            word in query
            for word in ["gold", "ഗോൾഡ്", "market", "മാർക്കറ്റ്"]
        ):
            answer = (
                "Market Analysis പേജിൽ MT5-ൽ നിന്ന് പൂർത്തിയായ M5 candles "
                "ലോഡ് ചെയ്ത് വില പരിശോധിക്കാം. "
                "ഇത് സ്വതന്ത്രമായ buy അല്ലെങ്കിൽ sell പ്രവചനമല്ല."
            )

        else:
            answer = (
                "ഈ പതിപ്പിൽ System Status, Reports, Market Analysis "
                "എന്നിവയ്ക്കുള്ള അടിസ്ഥാന സഹായമാണ് ലഭ്യം."
            )

        st.session_state["voice_answer"] = answer

    answer = st.session_state.get("voice_answer")

    if answer:
        st.markdown(
            f'<div class="panel">{answer}</div>',
            unsafe_allow_html=True,
        )

        speak_malayalam(answer)

    st.markdown("### Example Commands")

    st.write("• സിസ്റ്റത്തിന്റെ സ്ഥിതി പറയൂ")
    st.write("• റിപ്പോർട്ട് വായിക്കൂ")
    st.write("• Gold Market Analysis എവിടെയാണ്?")


# =============================================================================
# PAGE 8 — SYSTEM SAFETY
# =============================================================================

elif page == "System Safety":

    st.subheader("System Safety")

    st.warning(
        "ഈ പേജ് Dashboard ക്രമീകരണങ്ങൾ മാത്രം കാണിക്കുന്നു. "
        "ഇത് മുഴുവൻ trading runtime സുരക്ഷിതമാണെന്ന് തെളിയിക്കുന്നില്ല."
    )

    if mgr:
        config = getattr(mgr, "config", None)

        settings = {
            "DEMO_ONLY": getattr(config, "DEMO_ONLY", "Unknown"),
            "REQUIRE_CEO_APPROVAL": getattr(
                config,
                "REQUIRE_CEO_APPROVAL",
                "Unknown",
            ),
            "AUTO_EXECUTE": getattr(
                config,
                "AUTO_EXECUTE",
                "Unknown",
            ),
        }

    else:
        settings = {
            "System Manager": "Unavailable",
            "Dashboard default": "No execution controls",
        }

        st.error(manager_error)

    st.json(settings)

    st.markdown("### Dashboard Runtime Check")
    st.code(str(Path(__file__).resolve()), language="text")
    st.caption("Build marker: DASHBOARD-2026-10-25-C")

    st.markdown("---")

    st.markdown("### Important Notes")

    st.write(
        "• Dashboard code does not create new order-placement logic."
    )

    st.write(
        "• MT5 data loading uses completed M5 candles."
    )

    st.write(
        "• Manager or other project modules may have their own execution logic."
    )

    st.write(
        "• Demo account usage does not by itself prove that "
        "the connected account is a demo account."
    )


# =============================================================================
# FOOTER
# =============================================================================

st.markdown("---")

st.caption(
    "NOUFAL TRADING BOT · DASHBOARD V2.2 · "
    "AMD · SMC · MT5 · RESEARCH LAB"
)