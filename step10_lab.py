"""
STEP 10 (day 10) - the Strategy Lab.
      python step10_lab.py              download the outside series, run every example rule and the model
      python step10_lab.py --no-update  use the series already saved in data/macro/

Then open the app -> Prove -> Strategy Lab to build your own rules.
Nothing here trades. Results are educational, not advice.
"""
import sys

from bot import lab, lab_model

if "--no-update" not in sys.argv:
    print("Downloading outside series (oil, rupee, Nasdaq, S&P 500, gold, aluminium, copper, Accenture, India VIX)...")
    lab.download_factors()

mk = lab.Market()
print(f"\nPrices {mk.days[0].date()} to {mk.days[-1].date()}. Fresh exam data from {lab.EXAM_START} is locked.")
print(f"Costs per round trip on a Rs 10,000 trade: {lab.round_trip_cost() * 100:.3f}%\n")
print(f"{'Rule':40} {'Trades':>6} {'After costs':>11} {'vs Nifty':>9} {'Luck':>6}  Verdict")
for ex in lab.EXAMPLES:
    try:
        r = lab.run_rule(ex, mk=mk, log=False)
    except lab.LabError as e:
        print(f"{ex['name'][:40]:40} skipped: {e}")
        continue
    s = r["stats"]
    if not s.get("trades"):
        print(f"{ex['name'][:40]:40} {0:>6}  never fired")
        continue
    print(f"{ex['name'][:40]:40} {s['trades']:>6} {s['avg_net_pct']:>+10.2f}% {s['avg_excess_pct']:>+8.2f}% "
          f"{r['p_luck']:>6.0%}  {r['verdict']['word']}")

print("\nTraining the model year by year (purged walk-forward)...")
m = lab_model.load_or_run(refresh=True)
for f in m.get("folds", []):
    print(f"  test {f['year']}: top 5 vs Nifty {f['model_excess_pct']:+.2f}% per 10 days, all stocks "
          f"{f['all_stocks_excess_pct']:+.2f}%, AUC {f['auc']}, luck {f['p_luck']:.0%}")
if m.get("ready"):
    print(f"  overall: {m['verdict']['word']}. {m['verdict']['text']}")
print("\nSTEP 10 DONE. Open the app -> Strategy Lab.")
