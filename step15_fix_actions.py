"""
STEP 15 (day 15) - repair bonus/split/demerger days in the point-in-time data, then re-run the exams.
      python step15_fix_actions.py

Day 13 assumed NSE's PREV_CLOSE was adjusted for corporate actions. It is not (TECHM, 30 Nov 2026:
previous close 1813.90, close 950.50), so bonus days looked like -50% crashes. This step:
  1. builds the panel and lists every daily move of -20% or worse / +25% or more,
  2. downloads Yahoo's adjusted history for the shares it could not check yet,
  3. rebuilds the panel using Yahoo's adjusted move where they disagree (else bonus/split ratios),
  4. re-runs the day 12 low-vol exam and the four pre-registered day 14 strategies (rules unchanged).
Every decision is in data/pit/corp_actions.csv. Nothing here trades. Educational, not advice.
"""
import pandas as pd

from bot import factors, lowvol, pit

print("Pass 1: building the panel and finding big daily moves...")
pit.build_panel(refresh=True)
audit = pd.read_csv(pit.ACTIONS)
need = pit.symbols_to_check(audit)
print(f"{len(audit)} big moves; {len(need)} shares not yet checked against Yahoo. Downloading those...")
print(pit.download_yahoo(need))

print("\nPass 2: rebuilding with Yahoo's adjusted moves...")
p = pit.build_panel(refresh=True)
audit = pd.read_csv(pit.ACTIONS)
print(audit["how"].value_counts().to_string())
fixed = audit[audit["how"].str.startswith(("yahoo", "ratio", "impossible"))]
print(f"\nLargest repairs (raw move -> used):")
print(fixed.reindex(fixed["raw_move_pct"].abs().sort_values(ascending=False).index).head(20).to_string(index=False))

print("\nRe-running the exams (same pre-registered rules)...")
lv = lowvol.load_or_run(refresh=True, source="pit")
r = factors.load_or_run(refresh=True, source="pit", revise="day-15 corporate action fix")
n = r["nifty"]
print(f"\n{r['universe']}, {r['period']['from']} to {r['period']['to']} ({r['period']['months']} months). Pass bar {r['bar']:.2%}.")
print(f"{'Strategy':12}{'A year':>9}{'Sharpe':>8}{'Worst':>9}{'Halves':>13}{'Luck':>8}  Verdict")
print(f"{'Nifty 50':12}{n['cagr_pct']:>8.2f}%{n['sharpe']:>8}{n['max_dd_pct']:>8.2f}%{str(r['nifty_halves'][0]) + ' / ' + str(r['nifty_halves'][1]):>13}")
for s in r["strategies"]:
    print(f"{s['key']:12}{s['cagr_pct']:>8.2f}%{s['sharpe']:>8}{s['max_dd_pct']:>8.2f}%"
          f"{str(s['half1_sharpe']) + ' / ' + str(s['half2_sharpe']):>13}{s['p_luck']:>8.1%}  {s['verdict']['word']}")
print(f"\nLow-vol (day 12 exam, point-in-time): {lv['calm']['cagr_pct']}% a year, average stock {lv['avg']['cagr_pct']}%, "
      f"luck {lv['luck']['p_sharpe']:.0%}, {lv['verdict']['word']}")
print(f"Rules unchanged since {r['prereg']['registered_on']}: {r['prereg']['unchanged']}")
print(f"Momentum picks now: {', '.join(r['now']['picks']['mom'])}")
print("\nSTEP 15 DONE.")
