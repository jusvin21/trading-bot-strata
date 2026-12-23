"""
STEP 16 (day 16) - the momentum FORWARD TEST (paper money) and the two pre-registered add-ons.
      python step16_forward.py           (first time: add-on exam on history + open the paper account)
      python step16_forward.py --daily   (every evening: new NSE file -> value the books, rebalance on
                                          the first trading day of a month, grade)

What it does:
  1. Writes the day 16 rules to data/lab/preregistered_day16.json BEFORE anything runs
     (later runs only check the rules have not changed).
  2. Fetches the latest NSE daily files and the Nifty, rebuilds the point-in-time panel.
  3. (first run) Judges the two add-ons against plain momentum on Jan 2023 - Nov 2026.
  4. Runs three paper books of Rs 1,00,000 each from the first trading day of December 2026:
     mom (the official forward test), mom_buf35 and mom_cap10. Whole shares, real NSE open
     prices, every charge. Saved in data/forward/state.json; the grade in data/forward/grade.json.
Nothing here places a real order. Educational, not SEBI-registered advice.
"""
import sys
from datetime import date, timedelta

import config
from bot import forward, nse_data, pit, runlock

_lock = runlock.acquire(wait=runlock.SCHEDULED_WAIT)      # held until this script ends; see bot/runlock.py
daily = "--daily" in sys.argv

pre = forward.preregistration()
print(f"Day 16 rules {pre['hash']} written {pre.get('written_at')}; unchanged: {pre['unchanged']}")
if not pre["unchanged"]:
    print("STOP: the rules in the code differ from the pre-registered ones. Nothing was run.")
    sys.exit(1)

print("Fetching the latest NSE daily files...")
saved = sorted(nse_data.RAW_DIR.glob("bhav_*.bin"))
last = date.fromisoformat(f"{saved[-1].stem[5:9]}-{saved[-1].stem[9:11]}-{saved[-1].stem[11:13]}") if saved else pit.START
pit.download(start=last - timedelta(days=3), log=lambda *a: None)
try:
    from bot.data_layer import update
    update(config.BENCHMARK)                       # the Nifty itself (the panel needs its days)
except Exception as e:
    print(f"Nifty not updated ({e}); using the saved file.")

if not daily:
    print("\nAdd-on exam (history, same costs, rule fixed on 1 Dec 2026)...")
    a = forward.load_addons(refresh=True)
    if a.get("ready"):
        print(f"{a['universe']}, {a['period']['from']} to {a['period']['to']} ({a['period']['months']} months)")
        print(f"{'Book':11}{'A year':>9}{'Sharpe':>8}{'Worst':>9}{'Swaps/mo':>10}{'Max wt':>8}{'Costs':>8}")
        for k, o in a["books"].items():
            print(f"{k:11}{o['cagr_pct']:>8.2f}%{o['sharpe']:>8}{o['max_dd_pct']:>8.2f}%{o['avg_swaps']:>10}"
                  f"{o['max_weight_after_rebalance_pct']:>7.1f}%{o['total_cost_pct']:>7.2f}%")
        for k, v in a["verdicts"].items():
            print(f"  {k}: {'ADOPT' if v['adopt'] else 'do not adopt'} ({v['why']})")
    else:
        print(a)

print("\nPaper account...")
g = forward.run()
print(f"Up to {g['last_day']}. Verdict: {g['verdict']}")
for b, h in g["holdings"].items():
    print(f"  {b:10} value Rs {h['value']:,.0f}, cash Rs {h['cash']:,.0f}, {len(h['stocks'])} stocks")
for r in g["rebalances"]:
    if r["book"] == "mom":
        print(f"\nLatest mom rebalance ({r['entry']}, signal {r['signal']}): bought {len(r['buys'])}, sold {len(r['sells'])}, "
              f"charges Rs {r['charges']:,.2f}, slippage Rs {r['slippage']:,.2f}")
        for x in r["buys"]:
            print(f"    BUY  {x['symbol']:12}{x['shares']:>6} @ Rs {x['price']:>9,.2f} = Rs {x['value']:>9,.0f}  ({x['why']})")
        for x in r["sells"]:
            print(f"    SELL {x['symbol']:12} Rs {x['value']:>9,.0f}  ({x['why']})")
        for note in r["notes"]:
            print(f"    note: {note}")
print(f"\n{g['not_judged']}")
print("STEP 16 DONE.")
