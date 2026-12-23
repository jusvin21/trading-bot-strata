"""
STEP 17 (day 17) - three rules borrowed from big firms, pre-registered on 2 Dec 2026 (bot/firms.py).
      python step17_firms.py
Re-runs the exam once more after ONE bug fix that only makes mom_volt look worse: cutting the
invested share sells part of every stock, so the Rs 15.93 DP charge is now paid per stock.
The rules (hash c8adda4717e8) are unchanged. Nothing here trades. Educational, not advice.
"""
from bot import firms

pre = firms.preregistration()
print(f"Day 17 rules {pre['hash']} written {pre['written_at']}; unchanged: {pre['unchanged']}")
r = firms.load_or_run(refresh=True)
m, n = r["mom"], r["nifty"]
print(f"{r['universe']}, {r['period']['from']} to {r['period']['to']} ({r['period']['months']} months). Luck bar {r['bar']:.2%}")
print(f"{'Rule':10}{'A year':>9}{'Sharpe':>8}{'Worst':>9}{'Halves':>13}{'Luck':>8}  Adopt")
print(f"{'Nifty':10}{n['cagr_pct']:>8.2f}%{n['sharpe']:>8}{n['max_dd_pct']:>8.2f}%")
print(f"{'mom':10}{m['cagr_pct']:>8.2f}%{m['sharpe']:>8}{m['max_dd_pct']:>8.2f}%{str(m['half1_sharpe']) + ' / ' + str(m['half2_sharpe']):>13}")
for s in r["strategies"]:
    print(f"{s['key']:10}{s['cagr_pct']:>8.2f}%{s['sharpe']:>8}{s['max_dd_pct']:>8.2f}%"
          f"{str(s['half1_sharpe']) + ' / ' + str(s['half2_sharpe']):>13}{s['p_luck']:>8.2%}  {s['adopt']}  {s['checks']}")
print(f"mom_volt invested share: {r['exposure']['min_pct']}% to {r['exposure']['max_pct']}%")
print("STEP 17 DONE.")
