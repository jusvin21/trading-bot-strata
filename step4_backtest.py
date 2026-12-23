"""
STEP 4 (day 3) - backtest the baseline strategy on 3.5 years of real prices.
Run:  python -m tests.test_lookahead      (must PASS first)
      python step4_backtest.py            (SMA 20/50)
      python step4_backtest.py 10 100     (any fast/slow pair)

Uses data BEFORE the holdout date only. Results here are "in-sample":
we may look at them as much as we like, so they flatter the strategy.
"""
import sys

import pandas as pd

import config
from bot.backtest import load_benchmark, load_universe, run_backtest
from bot.metrics import report
from bot.strategies import SMATrend

fast, slow = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (20, 50)
data, bm = load_universe(), load_benchmark()
print(f"{len(data)} stocks (excluded: {', '.join(config.EXCLUDE)}), "
      f"data before holdout {config.HOLDOUT_START}\n")

r = run_backtest(SMATrend(fast, slow), data, start="2022-06-01")
print(f"{r.strategy}: {r.start.date()} to {r.end.date()}\n")
print(report(r, bm).to_string())

r.round_trips.to_csv("data/backtest_trades.csv", index=False)
r.equity.to_csv("data/backtest_equity.csv")
print("\nTrades saved to data/backtest_trades.csv. STEP 4 PASSED")
