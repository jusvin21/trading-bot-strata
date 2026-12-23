"""
STEP 13 (day 13) - point-in-time data: test on the market as it really was.
      python step13_pit.py              download ~5 years of NSE daily files (about an hour the first
                                        time; stop and restart any time, saved days are skipped), then test
      python step13_pit.py --no-update  use the files already in data/nse/

It builds data/pit/panel.pkl (every share that traded, split-adjusted with NSE's own previous close),
then runs the day 12 low-volatility exam twice:
   A. on TODAY's Nifty 500 list (survivors only)    B. on each month's real top 500 (point-in-time)
The gap between A and B is how much survivorship bias was flattering the past.
Nothing here trades. Educational, not advice.
"""
import sys

from bot import lowvol, pit

if "--no-update" not in sys.argv:
    print("Downloading NSE daily files since Nov 2021 (saved days are skipped)...")
    res = pit.download()
    print(f"Trading days saved: {res['trading_days']} of {res['weekdays']} weekdays. "
          f"Not found (not holidays): {len(res['missing'])} {res['missing'][:10]}")

print("\nBuilding the point-in-time panel...")
p = pit.build_panel(refresh=True)
if not p.get("days"):
    print("No NSE files found in data/nse/. Run without --no-update first.")
    sys.exit(0)

print("\nRunning the low-vol exam on both lists (1,000 random portfolios each)...")
A = lowvol.load_or_run(refresh=True, source="list")
B = lowvol.load_or_run(refresh=True, source="pit")
for r in (A, B):
    if not r.get("ready"):
        print("Not ready:", r.get("reason"))
        sys.exit(0)

print(f"\n{'':34}{'Survivors list':>16}{'Point-in-time':>16}")
print(f"{'Universe':34}{A['universe']:>16}{B['universe'][-16:]:>16}")
print(f"{'Period':34}{A['period']['from'] + '..':>16}{B['period']['from'] + '..':>16}")
print(f"{'Stocks eligible per month':34}{A['eligible_avg']:>16}{B['eligible_avg']:>16}")
rows = [("Calmest 20, a year (after costs)", "calm", "cagr_pct"), ("Calmest 20, Sharpe", "calm", "sharpe"),
        ("Calmest 20, worst fall", "calm", "max_dd_pct"), ("Wildest 20, a year", "wild", "cagr_pct"),
        ("Average stock, a year", "avg", "cagr_pct"), ("Nifty 50, a year", "nifty", "cagr_pct")]
for label, k, m in rows:
    print(f"{label:34}{A[k][m]:>16}{B[k][m]:>16}")
print(f"{'Luck test (random as good)':34}{A['luck']['p_sharpe']:>16.0%}{B['luck']['p_sharpe']:>16.0%}")
print(f"{'Verdict':34}{A['verdict']['word']:>16}{B['verdict']['word']:>16}")
gap = A["avg"]["cagr_pct"] - B["avg"]["cagr_pct"]
print(f"\nSurvivorship bias in 'the average stock': {gap:+.1f} percentage points a year.")
print(f"Point-in-time verdict: {B['verdict']['why']}")
print(f"Calmest now (point-in-time, as of {B['now']['as_of']}): " + ", ".join(x["symbol"] for x in B["now"]["picks"]))
print("\nSTEP 13 DONE. Open the app -> Strategy Lab -> Low-vol portfolio -> Point-in-time.")
