def render():
    return """
    <div class="cards">
      <article><h3>AMD Results</h3><p>Stored results: not loaded</p></article>
      <article><h3>SMC Results</h3><p>Stored results: not loaded</p></article>
      <article><h3>Out-of-sample Validation</h3><p>Pending stored test reports</p></article>
    </div><section class="panel"><h2>AMD vs SMC</h2><p>Win rate, expectancy, net R, drawdown, ambiguous candle outcomes, commissions and slippage will be displayed from existing reports. This page will not rerun backtests automatically.</p></section>
    """
