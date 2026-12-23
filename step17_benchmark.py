"""
STEP 17 (day 17) - is our momentum bot better than simply BUYING the momentum index fund?
      python step17_benchmark.py

NSE publishes the Nifty200 Momentum 30 index (30 strongest Nifty 200 stocks by 6- and 12-month
volatility-adjusted momentum, rebalanced every June and December). Fund houses, e.g. Motilal Oswal
(MOMOMENTUM) and ICICI (MOM30IETF), sell ETFs on it. If our bot cannot beat an ETF you can buy in
one click, after our costs, the bot adds work and risk but no value. This compares, on the SAME
months and the SAME open-to-open dates, our pre-registered momentum (day 14/15 result) with every
momentum ETF found in NSE's daily files. Nothing is tuned; it is a benchmark, not a new strategy.
"""
import json
import sys

import numpy as np
import pandas as pd

from bot import lowvol, pit

p = pit.build_panel()
o, c, tv = p["open"], p["close"].ffill(), p["traded"]
cands = sorted(s for s in o.columns if "MOM" in str(s).upper())
print("Momentum-like symbols in NSE files:", cands)
d = json.load(open("data/cache/factors_pit.json"))
t = pd.to_datetime(d["curves"]["time"])
print(f"Same dates as the exam: {t[0].date()} to {t[-1].date()} ({len(t) - 1} months)")
mom = np.array(d["curves"]["mom"], float)
nif = np.array(d["curves"]["nifty"], float)
rm, rn = mom[1:] / mom[:-1] - 1, nif[1:] / nif[:-1] - 1
h = len(rm) // 2
sm = lowvol.stats(rm, rn)
print(f"\nOUR MOMENTUM (after all costs): {sm['cagr_pct']}% a year, Sharpe {sm['sharpe']}, worst fall {sm['max_dd_pct']}%")
print(f"NIFTY 50: {lowvol.stats(rn)['cagr_pct']}% a year")
rows = []
for s in cands:
    first = o[s].first_valid_index()
    med = tv[s].rolling(60, min_periods=20).median().iloc[-1]
    x = o[s].reindex(t)
    x = x.fillna(c[s].reindex(t))                       # no trade at the open that day -> last close
    print(f"\n{s}: first traded {first.date() if first is not None else '-'}, "
          f"median traded Rs {float(med) / 1e7 if pd.notna(med) else float('nan'):.2f} crore a day, "
          f"{int(x.isna().sum())} of {len(t)} dates missing")
    if x.isna().any():
        continue
    r = x.values[1:] / x.values[:-1] - 1
    r[0] -= 0.0013                                      # one buy (STT/stamp/fees + slippage), held throughout
    r[-1] -= 0.0013                                     # one sell
    se = lowvol.stats(r, rn)
    diff = rm - r
    tstat = diff.mean() / diff.std(ddof=1) * np.sqrt(len(diff))
    print(f"  ETF: {se['cagr_pct']}% a year, Sharpe {se['sharpe']}, worst fall {se['max_dd_pct']}%")
    print(f"  Sharpe by half: ETF {lowvol.stats(r[:h])['sharpe']} / {lowvol.stats(r[h:])['sharpe']}, "
          f"ours {lowvol.stats(rm[:h])['sharpe']} / {lowvol.stats(rm[h:])['sharpe']}")
    print(f"  Ours minus ETF: {diff.mean() * 100:+.2f}% a month on average, t-stat {tstat:.2f}, "
          f"ours ahead in {(diff > 0).sum()} of {len(diff)} months, correlation {np.corrcoef(rm, r)[0, 1]:.2f}")
    rows.append({"symbol": s, **{f"etf_{k}": v for k, v in se.items()}, "diff_month_pct": round(diff.mean() * 100, 3),
                 "t_stat": round(float(tstat), 2), "ahead": int((diff > 0).sum()), "months": len(diff)})
json.dump({"ours": sm, "etfs": rows, "from": str(t[0].date()), "to": str(t[-1].date())},
          open("data/cache/benchmark_etf.json", "w"), indent=1, default=str)
print("\nA t-stat above 2 would mean our bot's lead over the ETF is unlikely to be luck. Below 2: not shown.")
print("STEP 17 DONE.")
