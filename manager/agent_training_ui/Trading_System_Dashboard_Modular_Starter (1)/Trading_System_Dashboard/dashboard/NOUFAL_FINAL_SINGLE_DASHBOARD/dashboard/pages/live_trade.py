def render():
    return """
    <div class="cards">
      <article><h3>Execution Mode</h3><p class="status amber">OFF</p></article>
      <article><h3>MT5 Connection</h3><p>Not connected</p></article>
      <article><h3>Open Positions</h3><p>Broker data not loaded</p></article>
    </div><section class="panel"><h2>Position Monitor</h2><p>Ticket, symbol, volume, entry, SL, TP and floating P/L will be read from reconciled MT5 positions after integration.</p><div class="notice">No order placement, modification, or closing is implemented in this starter.</div></section>
    """
