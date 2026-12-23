"""
STEP 2 - download and save price history for the Nifty 50 and check its quality.
Run:  python step2_get_data.py            (daily candles, 5 years)
      python step2_get_data.py intraday   (15-minute candles, last ~60 days)
      python step2_get_data.py fundamentals (today's P/E, ROE, debt for every stock)
Run it again any day: it only adds new candles to what is already saved.
"""
import sys

from bot.data_layer import update_all, update_fundamentals

if len(sys.argv) > 1 and sys.argv[1] == "fundamentals":
    df = update_fundamentals()
    print(f"\nSaved fundamentals for {len(df)} stocks to data/fundamentals.csv")
    sys.exit()

intraday = len(sys.argv) > 1 and sys.argv[1] == "intraday"
print(f"Updating {'15-minute' if intraday else 'daily'} candles...\n")
s = update_all(intraday=intraday)

print(f"\nDone. {len(s['ok'])} succeeded, {len(s['failed'])} failed.")
if s["failed"]:
    print("Failed:", ", ".join(s["failed"]), "(run again; Yahoo sometimes drops requests)")
if s["warnings"]:
    print(f"\n{len(s['warnings'])} data warnings (read these, most are real events like splits):")
    for w in s["warnings"]:
        print("  -", w)
print("\nSaved in the data/ folder. STEP 2 PASSED" if not s["failed"] else "")
