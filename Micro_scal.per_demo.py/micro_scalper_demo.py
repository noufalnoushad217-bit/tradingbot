import asyncio
import ccxt.pro as ccxt
import time
import logging

# ============================================================
# CONFIGURATION — EMA BACKTEST & FAST SCALPER BOT
# ============================================================
SYMBOLS = ['BTC/USDT', 'ETH/USDT', 'SOL/USDT']
INITIAL_CAPITAL = 200.0
current_capital = INITIAL_CAPITAL

# ലോട്ട് സൈസുകൾ
BASE_LOT_SIZES = {
    'BTC/USDT': 0.10,
    'ETH/USDT': 0.05,
    'SOL/USDT': 0.50
}

PROFIT_TARGET_USD = 1.50     # ചെറിയ ഫാസ്റ്റ് TP
MAX_SAFETY_SL_USD = -15.00   # വലിയ സേഫ്റ്റി SL
ESTIMATED_FEE_PER_TRADE = 0.05 

MAX_TOTAL_POSITIONS = 3
MAX_POSITIONS_PER_SYMBOL = 1
MAX_HOLD_TIME_SECONDS = 45   
POLL_INTERVAL = 1

price_histories = {symbol: [] for symbol in SYMBOLS}
active_positions = []
total_trades = 0
winning_trades = 0
losing_trades = 0
latest_prices = {}

logging.basicConfig(level=logging.WARNING, format="%(asctime)s | %(message)s")
logger = logging.getLogger("PaperScalper")

def calculate_pnl(position, current_price):
    entry_price = position['entry_price']
    lot_size = position['lot_size']
    side = position['side']
    
    if side == 'BUY':
        price_diff = current_price - entry_price
    else:
        price_diff = entry_price - current_price

    gross_pnl = price_diff * lot_size
    net_pnl = gross_pnl - ESTIMATED_FEE_PER_TRADE
    return round(net_pnl, 2)

def count_symbol_positions(symbol):
    return sum(1 for p in active_positions if p['symbol'] == symbol)

def open_position(symbol, side, price):
    global total_trades
    if len(active_positions) >= MAX_TOTAL_POSITIONS:
        return False
    if count_symbol_positions(symbol) >= MAX_POSITIONS_PER_SYMBOL:
        return False

    total_trades += 1
    position = {
        'id': total_trades,
        'symbol': symbol,
        'side': side,
        'entry_price': price,
        'lot_size': BASE_LOT_SIZES[symbol],
        'open_time': time.time()
    }
    active_positions.append(position)
    print(f"⚡ [OPEN] #{position['id']} | {symbol} | {side} | Entry: ${price:.2f} | Lot: {position['lot_size']}")
    return True

def monitor_and_close_positions():
    global current_capital, winning_trades, losing_trades
    current_time = time.time()

    for position in active_positions[:]:
        symbol = position['symbol']
        price = latest_prices.get(symbol)
        if price is None:
            continue
            
        pnl = calculate_pnl(position, price)
        hold_duration = current_time - position['open_time']

        reason = None
        if pnl >= PROFIT_TARGET_USD:
            reason = "TP TARGET"
        elif pnl <= MAX_SAFETY_SL_USD:
            reason = "MAX SAFETY SL"
        elif hold_duration >= MAX_HOLD_TIME_SECONDS:
            reason = "TIME-OUT"

        if reason:
            current_capital += pnl
            if pnl >= 0:
                winning_trades += 1
            else:
                losing_trades += 1
                
            active_positions.remove(position)
            icon = "✅" if pnl >= 0 else "❌"
            print(f"{icon} [CLOSED] #{position['id']} ({position['symbol']} {position['side']}) | {reason} | PnL: ${pnl:+.2f} | Capital: ${current_capital:.2f}")

# ============================================================
# SIMPLE BACKTEST FUNCTION (ചരിത്ര ഡാറ്റ പരിശോധിക്കാൻ)
# ============================================================
async def run_backtest_simulation(exchange):
    print("\n🔍 Running Quick Terminal Backtest Simulation...")
    print("-" * 50)
    sim_capital = INITIAL_CAPITAL
    sim_wins = 0
    sim_losses = 0
    sim_trades = 0

    for symbol in SYMBOLS:
        try:
            # കഴിഞ്ഞ 1 മണിക്കൂർ/ഡെയ്‌ലി കാൻഡിൽ ഡാറ്റ എടുക്കുന്നു
            ohlcv = await exchange.fetch_ohlcv(symbol, timeframe='1m', limit=60)
            # Exclude the most recent potentially forming candle to avoid look-ahead.
            completed = ohlcv[:-1] if len(ohlcv) > 3 else []
            print(f"📊 {symbol}: Loaded {len(completed)} completed candles for backtest.")

            lot_size = BASE_LOT_SIZES[symbol]
            for i in range(2, len(completed)):
                # Signal uses strictly completed bars BEFORE bar i opens (no look-ahead).
                prev_prev_close = float(completed[i - 2][4])
                prev_close = float(completed[i - 1][4])
                if prev_close == prev_prev_close:
                    continue

                entry_price = float(completed[i][1])
                bar_high = float(completed[i][2])
                bar_low = float(completed[i][3])
                bar_close = float(completed[i][4])

                if prev_close > prev_prev_close:
                    # BUY simulation: conservative SL check before TP, else settle at bar close.
                    worst_pnl = (bar_low - entry_price) * lot_size - ESTIMATED_FEE_PER_TRADE
                    best_pnl = (bar_high - entry_price) * lot_size - ESTIMATED_FEE_PER_TRADE
                    close_pnl = (bar_close - entry_price) * lot_size - ESTIMATED_FEE_PER_TRADE
                else:
                    # SELL simulation: conservative SL check before TP, else settle at bar close.
                    worst_pnl = (entry_price - bar_high) * lot_size - ESTIMATED_FEE_PER_TRADE
                    best_pnl = (entry_price - bar_low) * lot_size - ESTIMATED_FEE_PER_TRADE
                    close_pnl = (entry_price - bar_close) * lot_size - ESTIMATED_FEE_PER_TRADE

                if worst_pnl <= MAX_SAFETY_SL_USD:
                    realized_pnl = round(MAX_SAFETY_SL_USD, 2)
                elif best_pnl >= PROFIT_TARGET_USD:
                    realized_pnl = round(PROFIT_TARGET_USD, 2)
                else:
                    realized_pnl = round(close_pnl, 2)

                sim_trades += 1
                sim_capital = round(sim_capital + realized_pnl, 2)
                if realized_pnl >= 0:
                    sim_wins += 1
                else:
                    sim_losses += 1
        except Exception as e:
            print(f"⚠️ Backtest error for {symbol}: {e}")

    print("-" * 50)
    print(f"📈 BACKTEST RESULT SUMMARY:")
    print(f"   Simulated Final Capital: ${sim_capital:.2f}")
    print(f"   Estimated Wins: {sim_wins} | Losses: {sim_losses} (Total: {sim_trades})")
    print("-" * 50 + "\n")
    return {
        "final_capital": sim_capital,
        "wins": sim_wins,
        "losses": sim_losses,
        "trades": sim_trades,
    }

# ============================================================
# MAIN LOOP
# ============================================================
async def main():
    exchange = ccxt.binance({'enableRateLimit': True, 'timeout': 15000})
    try:
        await exchange.load_markets()

        # ആദ്യം ടെർമിനലിൽ ബാക്ക്ടെസ്റ്റ് റിസൾട്ട് കാണിക്കും
        await run_backtest_simulation(exchange)

        print("🚀 Starting Live Paper Scalper Bot...\n" + "-" * 50)
        last_trade_times = {symbol: 0.0 for symbol in SYMBOLS}

        while True:
            try:
                current_time = time.time()
                for symbol in SYMBOLS:
                    ticker = await exchange.fetch_ticker(symbol)
                    price = ticker.get('last')
                    if price is not None and price > 0:
                        price = float(price)
                        latest_prices[symbol] = price

                        history = price_histories[symbol]
                        history.append(price)
                        if len(history) > 4:
                            history.pop(0)

                        # ലളിതമായ ട്രെൻഡ് എൻട്രി ഫിൽട്ടർ (per-symbol cooldown)
                        if len(history) == 4 and (current_time - last_trade_times[symbol] > 2.0):
                            if history[-1] > history[-2] > history[-3]:
                                if open_position(symbol, "BUY", price):
                                    last_trade_times[symbol] = current_time
                            elif history[-1] < history[-2] < history[-3]:
                                if open_position(symbol, "SELL", price):
                                    last_trade_times[symbol] = current_time

                monitor_and_close_positions()

                total_floating_pnl = sum(calculate_pnl(p, latest_prices[p['symbol']]) for p in active_positions if p['symbol'] in latest_prices)
                realtime_capital = current_capital + total_floating_pnl

                print(f"📊 [SUMMARY] Open: {len(active_positions)} | Capital: ${realtime_capital:.2f} | Float PnL: ${total_floating_pnl:+.2f} | Trades: {total_trades} (W:{winning_trades}/L:{losing_trades})")
                await asyncio.sleep(POLL_INTERVAL)

            except (asyncio.CancelledError, KeyboardInterrupt):
                print("\nStopped.")
                break
            except Exception as exc:
                logger.warning(f"Error ({exc}). Reconnecting...")
                await asyncio.sleep(3)
    finally:
        await exchange.close()

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")