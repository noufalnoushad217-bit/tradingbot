import MetaTrader5 as mt5

print("=" * 45)
print("NOUFAL SYSTEM - MT5 CONNECTION TEST")
print("=" * 45)

# Connect to the currently open MT5 terminal
if not mt5.initialize():
    print("MT5 CONNECTION FAILED")
    print("Error:", mt5.last_error())
    raise SystemExit

print("MT5 CONNECTION: SUCCESS")

account = mt5.account_info()

if account is None:
    print("ACCOUNT INFO NOT AVAILABLE")
    print("Error:", mt5.last_error())
    mt5.shutdown()
    raise SystemExit

print("Account login:", account.login)
print("Server:", account.server)
print("Demo/test account check: verify in MT5")

# Test the two symbols used by our bot
for symbol in ("XAUUSDm", "BTCUSDm"):
    info = mt5.symbol_info(symbol)

    if info is None:
        print(f"\n{symbol}: SYMBOL NOT FOUND")
        continue

    if not info.visible:
        if not mt5.symbol_select(symbol, True):
            print(f"\n{symbol}: COULD NOT SELECT")
            continue

    tick = mt5.symbol_info_tick(symbol)

    print(f"\nSymbol: {symbol}")
    if tick is None:
        print("TICK DATA: NOT AVAILABLE")
    else:
        print("Bid:", tick.bid)
        print("Ask:", tick.ask)
        print("Tick data: RECEIVED")

    rates = mt5.copy_rates_from_pos(
        symbol, mt5.TIMEFRAME_M5, 1, 5
    )

    if rates is None or len(rates) == 0:
        print("M5 CANDLE DATA: NOT AVAILABLE")
        print("Error:", mt5.last_error())
    else:
        print("M5 CANDLES RECEIVED:", len(rates))
        print("Latest completed candle close:", rates[-1]["close"])

mt5.shutdown()
print("\nTEST FINISHED - NO ORDERS SENT")