"""
STEP 8 - download the outside forces (oil, rupee, US tech, gold) and company profiles,
then measure how every stock moves with each force.

Run:  python step8_patterns.py            (download + measure; needs internet)
      python step8_patterns.py --offline  (measure only, from saved files)
Saves data/macro/*.csv, data/company_profiles.json, data/macro_sensitivity.csv
"""
import sys

import config
from bot.backtest import load_benchmark, load_universe
from bot.macro import (LABELS, describe, load_factors, sensitivity_table, stability,
                       update_macro, update_profiles)

data = load_universe(include_holdout=True)
nifty = load_benchmark(include_holdout=True)

if "--offline" not in sys.argv:
    print("Downloading oil, rupee, Nasdaq and gold...\n")
    update_macro()
    print("\nDownloading company profiles (about a minute)...\n")
    update_profiles(sorted(data))

f = load_factors()
print(f"\nFactors loaded: {list(f.columns)}, {len(f)} days")
t = sensitivity_table(data, nifty)
t.round(3).to_csv(config.DATA_DIR / "macro_sensitivity.csv")
print(f"Saved data/macro_sensitivity.csv ({len(t)} stocks)\n")

for n in f.columns:
    s = t.sort_values(n)
    clear = (t[f"{n}_t"].abs() > 2).sum()
    print(f"== {LABELS[n]}: {clear} of {len(t)} stocks have a clear link (|t|>2)")
    print("   most hurt:  " + ", ".join(f"{i} {v:+.2f} (t {s.loc[i, n + '_t']:.1f})" for i, v in s[n].head(4).items()))
    print("   most helped:" + ", ".join(f" {i} {v:+.2f} (t {s.loc[i, n + '_t']:.1f})" for i, v in s[n].tail(4)[::-1].items()))

print("\n== Do the links hold? First half vs second half of the data")
mid = f.index[len(f) // 2]
print(f"   split at {mid.date()}")
print(stability(data, nifty, mid).round(2).to_string())

print("\n== Examples in plain English")
for sym in ["ONGC", "RELIANCE", "ASIANPAINT", "INDIGO", "TCS", "INFY", "SUNPHARMA", "HINDALCO"]:
    if sym in t.index:
        lines = describe(sym, t.loc[sym]) or [f"{sym}: no clear link to any outside force."]
        for line in lines:
            print("  -", line)
print("\nSTEP 8 DONE")
