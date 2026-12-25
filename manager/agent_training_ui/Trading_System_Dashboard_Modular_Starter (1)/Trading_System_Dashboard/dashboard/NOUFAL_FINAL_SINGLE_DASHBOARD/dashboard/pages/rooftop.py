from html import escape


def _market_panel():
    """Show only verified MT5 prices; never substitute sample values."""
    try:
        from dashboard.services.market_data import get_market_data
        data = get_market_data({"GOLD": "XAUUSDm", "BTC": "BTCUSDm"})
    except Exception as exc:
        data = {"connected": False, "symbols": {}, "message": str(exc)}

    symbols = data.get("symbols", {}) if isinstance(data, dict) else {}
    connected = bool(data.get("connected")) if isinstance(data, dict) else False

    def row(label, symbol, icon, accent):
        item = symbols.get(label, {}) if isinstance(symbols, dict) else {}
        if item.get("available"):
            try:
                bid = float(item["bid"])
                ask = float(item["ask"])
                price = f"{bid:,.{int(item.get('digits', 2))}f}"
                detail = f"BID {price} · ASK {ask:,.{int(item.get('digits', 2))}f}"
                state = "LIVE · MT5"
            except (TypeError, ValueError, KeyError):
                detail, state = "Verified tick unavailable", "WAITING"
        else:
            detail, state = "Waiting for verified MT5 tick", "UNAVAILABLE"
            price = "—"
        return f"""
        <div class="hq-market-symbol">
          <span class="hq-market-symbol-icon {accent}">{icon}</span>
          <div class="hq-market-price-wrap">
            <strong>{escape(symbol)}</strong>
            <small>{escape(detail)}</small>
          </div>
          <em>{escape(state)}</em>
        </div>
        """

    badge = "● LIVE (MT5)" if connected else "○ WAITING FOR MT5"
    return f"""
    __LIVE_MARKET_PANEL__
    """


"""Visitor-ready Rooftop page for NOUFAL Trading Headquarters.

Presentation-only overview. It deliberately displays no fabricated market,
performance, account, or trade values and exposes no order-execution actions.
"""


def render():
    page = """
    <section class="hq-visitor-hero">
      <div class="hq-hero-grid"></div>
      <div class="hq-hero-orbit hq-orbit-one"></div>
      <div class="hq-hero-orbit hq-orbit-two"></div>
      <div class="hq-hero-copy">
        <div class="hq-kicker">ONE COMMAND CENTER. MULTIPLE INTELLIGENCE ENGINES.</div>
        <h2>NOUFAL TRADING<br><span>HEADQUARTERS</span></h2>
        <p class="hq-hero-lead">Modular trading workspace combining market intelligence, AMD &amp; SMC strategy analysis, deep research, confirmation systems, risk management and CEO oversight — all in one place.</p>
        <div class="hq-hero-actions"></div>
        <div class="hq-hero-footnote"><span class="hq-lock-icon">◉</span> DEMO / PRESENTATION MODE<br><b>ORDER EXECUTION DISABLED</b></div>
      </div>
      <div class="hq-hero-visual" aria-label="NOUFAL trading manager artwork">
        <div class="hq-radar-ring ring-a"></div>
        <div class="hq-radar-ring ring-b"></div>
        <img class="hq-robot-art" src="/static/hero_robot.png" alt="NOUFAL AI trading manager robot artwork">
        <div class="hq-visual-caption">NOUFAL AI TRADING MANAGER</div>
      </div>
    </section>


    <aside class="hq-market-panel" aria-label="Live market overview">
      <div class="hq-market-head">
        <span>LIVE MARKET OVERVIEW</span>
        <b>MT5 FEED · VERIFY</b>
      </div>
      <div class="hq-market-symbol">
        <span class="hq-market-symbol-icon">Au</span>
        <div><strong>XAUUSDm</strong><small>GOLD · MARKET DATA</small></div>
        <em>OPEN MARKET ↗</em>
      </div>
      <div class="hq-market-symbol">
        <span class="hq-market-symbol-icon btc">₿</span>
        <div><strong>BTCUSDm</strong><small>BITCOIN · MARKET DATA</small></div>
        <em>OPEN MARKET ↗</em>
      </div>
      <div class="hq-market-note">
        Price and sentiment are intentionally not shown until verified backend data is available.
      </div>
      <a class="hq-market-button" href="/global-markets">
        GO TO GLOBAL MARKETS <span>↗</span>
      </a>
    </aside>

    <section class="hq-metric-strip" aria-label="Dashboard facts">
      <article class="hq-metric"><span class="hq-metric-icon">▦</span><div><strong>08</strong><small>DASHBOARD SECTIONS</small></div></article>
      <article class="hq-metric"><span class="hq-metric-icon">⌘</span><div><strong>14</strong><small>RESEARCH LAB FILES</small></div></article>
      <article class="hq-metric"><span class="hq-metric-icon">↻</span><div><strong>05s</strong><small>SELECTED PAGE REFRESH</small></div></article>
      <article class="hq-metric hq-metric-safe"><span class="hq-metric-icon">⛨</span><div><strong>LOCKED</strong><small>LIVE ORDER EXECUTION</small></div></article>
    </section>

    <section class="hq-section-head">
      <div><div class="hq-section-kicker">THE WORKSPACE</div><h3>Inside the Headquarters</h3></div>
      <p>Eight dedicated areas. One consistent interface.<br>Each module has a clear role in the workflow.</p>
    </section>

    <section class="hq-module-grid">
      <a class="hq-module-card hq-module-featured" href="/global-markets">
        <div class="hq-module-top"><span class="hq-module-icon">◉</span><span class="hq-module-number">01 / MARKET</span></div>
        <h4>Global Markets</h4><p>Read-only market workspace for supported MT5 symbols, prices and completed-candle context.</p><span class="hq-module-link">OPEN MARKET VIEW <b>↗</b></span>
      </a>
      <a class="hq-module-card" href="/command-center">
        <div class="hq-module-top"><span class="hq-module-icon">⌘</span><span class="hq-module-number">02 / DECISION</span></div>
        <h4>Command Center</h4><p>A single view for strategy analysis, manager status and decision workflow.</p><span class="hq-module-link">OPEN COMMAND CENTER <b>↗</b></span>
      </a>
      <a class="hq-module-card" href="/research-lab">
        <div class="hq-module-top"><span class="hq-module-icon">✧</span><span class="hq-module-number">03 / INTELLIGENCE</span></div>
        <h4>Deep Research Lab</h4><p>AMD and SMC research, pattern discovery, risk studies and evidence-based reports.</p><span class="hq-module-link">OPEN RESEARCH LAB <b>↗</b></span>
      </a>
      <a class="hq-module-card" href="/backtest">
        <div class="hq-module-top"><span class="hq-module-icon">▥</span><span class="hq-module-number">04 / VALIDATION</span></div>
        <h4>Backtest &amp; Analysis</h4><p>Review stored historical findings and compare strategy evidence without silently rerunning tests.</p><span class="hq-module-link">OPEN BACKTEST <b>↗</b></span>
      </a>
      <a class="hq-module-card" href="/live-trade">
        <div class="hq-module-top"><span class="hq-module-icon">⛨</span><span class="hq-module-number">05 / SAFETY</span></div>
        <h4>Live Trade Monitor</h4><p>Reserved for reconciled account and position monitoring. Order controls remain disabled.</p><span class="hq-module-link">VIEW TRADE MONITOR <b>↗</b></span>
      </a>
      <a class="hq-module-card" href="/reports">
        <div class="hq-module-top"><span class="hq-module-icon">▤</span><span class="hq-module-number">06 / RECORDS</span></div>
        <h4>Reports &amp; History</h4><p>A dedicated destination for research reports, system decisions and recorded outcomes.</p><span class="hq-module-link">OPEN REPORTS <b>↗</b></span>
      </a>
      <a class="hq-module-card" href="/settings">
        <div class="hq-module-top"><span class="hq-module-icon">⚙</span><span class="hq-module-number">07 / CONTROL</span></div>
        <h4>Settings &amp; Safety</h4><p>Configuration overview and safety boundaries for the current demo workspace.</p><span class="hq-module-link">OPEN SETTINGS <b>↗</b></span>
      </a>
      <a class="hq-module-card hq-module-manager" href="/rooftop">
        <div class="hq-module-top"><span class="hq-module-icon">◈</span><span class="hq-module-number">08 / OVERVIEW</span></div>
        <h4>Headquarters Rooftop</h4><p>The system overview and starting point for navigating the full modular workspace.</p><span class="hq-module-link">YOU ARE HERE <b>●</b></span>
      </a>
    </section>

    <section class="hq-bottom-grid">
      <article class="hq-status-panel">
        <div class="hq-panel-heading"><div><div class="hq-section-kicker">CURRENT OPERATING BOUNDARIES</div><h3>System Status</h3></div><span class="hq-demo-pill">DEMO ONLY</span></div>
        <div class="hq-status-chips">
          <span><i class="mark-green"></i>System Manager <b>MODULE PRESENT</b></span>
          <span><i class="mark-amber"></i>MT5 Connection <b>VERIFY</b></span>
          <span><i class="mark-green"></i>AMD Engine <b>PRESENT</b></span>
          <span><i class="mark-green"></i>SMC Engine <b>PRESENT</b></span>
          <span><i class="mark-green"></i>CEO Approval <b>REQUIRED</b></span>
          <span><i class="mark-green"></i>Research Lab <b>14 MODULES</b></span>
          <span><i class="mark-amber"></i>Risk Review <b>MANAGER CHECK</b></span>
          <span><i class="mark-red"></i>Live Execution <b>DISABLED</b></span>
        </div>
      </article>
      <article class="hq-principles-panel">
        <div class="hq-section-kicker">DESIGN PRINCIPLES</div><h3>Evidence Before Execution.</h3>
        <p>Market context and strategy reports are reviewed alongside research findings, management oversight and risk controls. The dashboard is an information and monitoring interface — not proof of profitability and not an automatic trading switch.</p>
        <div class="hq-principle-tags"><span>AMD / PO3</span><span>SMC</span><span>MT5</span><span>RESEARCH FIRST</span><span>RISK GATE</span></div>
      </article>
    </section>

    <div class="hq-disclaimer"><b>TRANSPARENT DEMO:</b> This presentation highlights the system architecture and available dashboard sections. Any live values, broker connection, strategy signal or performance figure must come from a verified backend feed. Unavailable data is intentionally not invented. Live order execution is disabled.</div>
    """
    return page.replace("__LIVE_MARKET_PANEL__", _market_panel())
