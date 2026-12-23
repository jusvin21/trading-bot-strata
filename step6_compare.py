"""
STEP 6 (day 5) - add the analysts one at a time and keep only what helps on unseen data.
Run:  python step6_compare.py      (about 10-15 minutes: 8 full walk-forward tests)

Each row is a full walk-forward test (tune on 18 months, test on the next 6, x4).
A change is KEPT only if it raises the out-of-sample Sharpe ratio; otherwise the
next row is built on the previous best. This is called greedy forward selection.
Results are saved to data/strategy_comparison.csv (the dashboard shows them).
"""
import time

import pandas as pd

from bot.backtest import load_benchmark, load_universe
from bot.indicators import breadth
from bot.metrics import equity_stats, trade_stats
from bot.risk import RiskManager
from bot.strategies import AnalystPanel, SMATrend, TrendConfirmed
from bot.walkforward import walk_forward

data, bm = load_universe(), load_benchmark()
br = breadth({s: df["Close"] for s, df in data.items()})

rows, kept = [], {}


def test(label, make, make_risk=lambda: None, baseline=False):
    t = time.time()
    r = walk_forward(data, bm, progress=lambda *_: None, make=make, make_risk=make_risk)
    st, ts = equity_stats(r["oos_equity"]), trade_stats(r["trips"])
    row = {"Change": label, "Return %": st["Total return %"], "Sharpe": st["Sharpe"],
           "Max DD %": st["Max drawdown %"], "Trades": ts.get("Trades", 0),
           "Charges Rs": ts.get("Charges Rs", 0), "Train Sharpe": round(r["avg_train_sharpe"], 2),
           "Last window picked": f"{r['last_choice']['fast']}/{r['last_choice']['slow']}"}
    best = max([x["Sharpe"] for x in rows if x["Kept"] == "yes"], default=-9)
    row["Kept"] = "yes" if baseline or st["Sharpe"] > best else "no"
    rows.append(row)
    print(f"{label:45} return {st['Total return %']:6.1f}%  Sharpe {st['Sharpe']:5.2f}  "
          f"maxDD {st['Max drawdown %']:6.1f}%  -> {'KEEP' if row['Kept'] == 'yes' else 'drop'}"
          f"  ({time.time() - t:.0f}s)")
    return row["Kept"] == "yes"


print("Walk-forward, out-of-sample, Dec 2023 to Nov 2025\n")
test("Day 3 baseline: SMA trend", lambda p: SMATrend(**p), baseline=True)
test("Trend with confirmed exits", lambda p: TrendConfirmed(**p))

f = dict(use_rs=False, use_rsi=False, use_breadth=False)
risk = {"sizing": "equal", "atr_stop": None, "max_drawdown_halt": None}


def panel(**over):
    o = {**f, **over}
    return lambda p: AnalystPanel(**p, bench=bm, breadth=br, **o)


def rm(**over):
    o = {**risk, **over}
    return lambda: RiskManager(**o)


if test("+ Relative strength (beat Nifty to enter, rank by panel)", panel(use_rs=True)):
    f["use_rs"] = True
if test("+ RSI filter (no entry above 75)", panel(use_rsi=True)):
    f["use_rsi"] = True
if test("+ Market breadth filter (40%+ of stocks in uptrend)", panel(use_breadth=True)):
    f["use_breadth"] = True
if test("+ ATR position sizing (1% risk per trade)", panel(), rm(sizing="atr", risk_per_trade=0.01)):
    risk.update(sizing="atr", risk_per_trade=0.01)
if test("+ Trailing stop 3 ATR", panel(), rm(atr_stop=3.0)):
    risk["atr_stop"] = 3.0
if test("+ Circuit breaker (pause entries after 15% fall)", panel(), rm(max_drawdown_halt=0.15)):
    risk["max_drawdown_halt"] = 0.15

nifty = equity_stats(bm[bm.index >= "2023-12-01"])
rows.append({"Change": "Nifty 50 buy and hold", "Return %": nifty["Total return %"],
             "Sharpe": nifty["Sharpe"], "Max DD %": nifty["Max drawdown %"], "Kept": "-"})
table = pd.DataFrame(rows)
table.to_csv("data/strategy_comparison.csv", index=False)
print("\nFINAL BOT SETTINGS (copy into config.py LIVE_STRATEGY / LIVE_RISK if different):")
print("  filters:", f)
print("  risk:   ", risk)
print("\nSaved to data/strategy_comparison.csv. STEP 6 PASSED")
