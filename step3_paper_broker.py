"""
STEP 3 - try the paper broker on real saved prices.
Run:  python -m tests.test_broker      (the maths checks, must all PASS)
      python step3_paper_broker.py     (a demo trade on RELIANCE)
      python step3_paper_broker.py TCS (or any other saved stock)

Demo: 60 trading days ago, buy as many shares as Rs 50,000 allows, place a 5%
stop-loss under the buy price, and replay each day's candle. If the stop isn't
hit, sell at the next open after the last candle.
"""
import sys

from bot.broker import PaperBroker
from bot.data_layer import load

symbol = sys.argv[1].upper() if len(sys.argv) > 1 else "RELIANCE"
df = load(symbol).tail(61)
if len(df) < 61:
    sys.exit(f"Not enough saved data for {symbol}. Run step2_get_data.py first.")

b = PaperBroker()
first = df.iloc[0]
qty = int(50_000 // first["Open"])
b.place_order(symbol, "BUY", qty, reason="demo entry")

stop_placed = False
for day, c in df.iloc[:-1].iterrows():
    b.process_candle(symbol, day.date(), c["Open"], c["High"], c["Low"], c["Close"])
    if symbol in b.positions and not stop_placed:
        stop = round(b.positions[symbol].avg_price * 0.95, 2)
        b.place_order(symbol, "SELL", qty, kind="STOP", price=stop, reason="5% stop-loss")
        stop_placed = True
    b.mark_to_market(day.date(), {symbol: c["Close"]})

if symbol in b.positions:            # stop never hit: exit at the last candle's open
    for o in b.open_orders(symbol):
        b.cancel(o.id)
    b.place_order(symbol, "SELL", qty, reason="demo exit")
    last = df.iloc[-1]
    b.process_candle(symbol, df.index[-1].date(), last["Open"], last["High"], last["Low"], last["Close"])

print("\nJOURNAL")
print(b.journal_df()[["time", "side", "kind", "qty", "price", "charges", "pnl", "reason"]].to_string(index=False))
print("\nSUMMARY")
for k, v in b.summary({symbol: df.iloc[-1]["Close"]}).items():
    print(f"  {k:16} {v}")

b.save_journal("data/demo_journal.csv")
print("\nJournal saved to data/demo_journal.csv. STEP 3 PASSED")
