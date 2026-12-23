"""
STEP 14 (day 14) - four PRE-REGISTERED monthly strategies, one honest exam.
      python step14_strategies.py          on the point-in-time top 500 (needs step13_pit.py first)
      python step14_strategies.py list     on today's Nifty 500 list (biased, for comparison)

Rules were written down on 1 Dec 2026 before any result (data/lab/preregistered.json).
Pass = luck test under 1.25% (5% split across 4 strategies) AND beat the Nifty's Sharpe in both
halves AND beat its return. Nothing here trades. Educational, not advice.
"""
import sys
import time

from bot import factors

source = "list" if "list" in sys.argv else "pit"
t = time.time()
r = factors.load_or_run(refresh=True, source=source)
if not r.get("ready"):
    print("Not ready:", r.get("reason"))
    sys.exit(0)
print(f"{r['universe']}, {r['period']['from']} to {r['period']['to']} ({r['period']['months']} months), "
      f"top {r['top']} each month. Pass bar: luck under {r['bar']:.2%}.  ({time.time() - t:.1f}s)")
n = r["nifty"]
print(f"\n{'Strategy':12}{'A year':>9}{'Sharpe':>8}{'Worst':>9}{'Halves':>13}{'Luck':>8}{'Swaps':>7}  Verdict")
print(f"{'Nifty 50':12}{n['cagr_pct']:>8.2f}%{n['sharpe']:>8}{n['max_dd_pct']:>8.2f}%{str(r['nifty_halves'][0]) + ' / ' + str(r['nifty_halves'][1]):>13}")
for s in r["strategies"]:
    print(f"{s['key']:12}{s['cagr_pct']:>8.2f}%{s['sharpe']:>8}{s['max_dd_pct']:>8.2f}%"
          f"{str(s['half1_sharpe']) + ' / ' + str(s['half2_sharpe']):>13}{s['p_luck']:>8.1%}{s['avg_swaps']:>7}  {s['verdict']['word']}")
print(f"\nRules unchanged since {r['prereg']['registered_on']}: {r['prereg']['unchanged']}")
print(f"Market switch now: {'invested' if r['now']['risk_on'] else 'CASH'} (as of {r['now']['as_of']})")
for k, v in r["now"]["picks"].items():
    print(f"  {k:12} {', '.join(v) if v else 'cash'}")
print("\nSTEP 14 DONE. Open the app -> Strategy Lab -> Strategies.")
