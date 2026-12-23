"""
bot/walkforward.py - honest testing: tune on the past, score on the unseen next period.

  |---- train 18 months ----|-- test 6 months --|
           |---- train 18 months ----|-- test 6 months --|        (slide 6 months)
                    |---- train 18 months ----|-- test 6 months --|

In each window we try every parameter combination on TRAIN only, pick the best by
Sharpe ratio, then run that one choice on TEST. Only TEST results count. Stitching
the test periods together gives an out-of-sample equity curve: a fair estimate of
how the strategy would have done if we had used this exact process in real time.

CODING IDEAS: nested loops over a parameter grid, itertools.product, date offsets,
chaining returns. STOCK IDEAS: overfitting, in-sample vs out-of-sample, parameter
stability, the holdout set.
"""
from __future__ import annotations

import itertools
from datetime import datetime

import pandas as pd

import config
from bot.backtest import load_benchmark, load_universe, run_backtest
from bot.metrics import equity_stats
from bot.strategies import SMATrend

GRID = {"fast": [10, 20, 30], "slow": [50, 100, 150, 200]}


def windows(first: str = "2022-06-01", train_months: int = 18, test_months: int = 6,
            end: str = config.HOLDOUT_START) -> list[tuple]:
    """List of (train_start, train_end, test_start, test_end) dates."""
    out, t0 = [], pd.Timestamp(first)
    while True:
        tr_end = t0 + pd.DateOffset(months=train_months)
        te_end = tr_end + pd.DateOffset(months=test_months)
        if te_end > pd.Timestamp(end):
            break
        out.append((t0, tr_end, tr_end, te_end))
        t0 = t0 + pd.DateOffset(months=test_months)
    return out


def grid():
    for fast, slow in itertools.product(GRID["fast"], GRID["slow"]):
        if fast < slow:
            yield {"fast": fast, "slow": slow}


def walk_forward(data=None, benchmark=None, progress=print, make=None, make_risk=None) -> dict:
    """make(params) -> strategy (default: the day 3 SMATrend). make_risk() -> fresh RiskManager."""
    data = data or load_universe()
    benchmark = benchmark if benchmark is not None else load_benchmark()
    make = make or (lambda p: SMATrend(**p))
    make_risk = make_risk or (lambda: None)
    rows, pieces, all_trips = [], [], []
    for i, (tr0, tr1, te0, te1) in enumerate(windows(), 1):
        best, best_sharpe, train_table = None, -1e9, []
        for p in grid():
            r = run_backtest(make(p), data, tr0, tr1, risk=make_risk())
            sh = equity_stats(r.equity).get("Sharpe", float("nan"))
            train_table.append((p, sh))
            if pd.notna(sh) and sh > best_sharpe:
                best, best_sharpe = p, sh
        test = run_backtest(make(best), data, te0, te1, risk=make_risk())
        all_trips.append(test.round_trips)
        ts = equity_stats(test.equity)
        bm = benchmark[(benchmark.index >= te0) & (benchmark.index < te1)]
        bs = equity_stats(bm)
        pieces.append(test.equity.pct_change().fillna(0))
        rows.append({
            "Window": i, "Train": f"{tr0:%b %Y} to {tr1:%b %Y}", "Test": f"{te0:%b %Y} to {te1:%b %Y}",
            "Chosen fast/slow": f"{best['fast']}/{best['slow']}",
            "Train Sharpe": round(best_sharpe, 2), "Test Sharpe": ts.get("Sharpe"),
            "Test return %": ts.get("Total return %"), "Nifty return %": bs.get("Total return %"),
            "Test max DD %": ts.get("Max drawdown %"), "Closed trades": len(test.round_trips),
        })
        progress(f"Window {i}: best {best} (train Sharpe {best_sharpe:.2f}) -> "
                 f"test Sharpe {ts.get('Sharpe')}, return {ts.get('Total return %')}% "
                 f"vs Nifty {bs.get('Total return %')}%")

    oos_returns = pd.concat(pieces).sort_index()
    oos_returns = oos_returns[~oos_returns.index.duplicated()]
    oos_equity = config.STARTING_CAPITAL * (1 + oos_returns).cumprod()
    bm = benchmark[(benchmark.index >= oos_equity.index[0]) & (benchmark.index <= oos_equity.index[-1])]
    summary = pd.DataFrame({"Out-of-sample strategy": equity_stats(oos_equity),
                            "Nifty 50 same dates": equity_stats(bm)})
    table = pd.DataFrame(rows)
    trips = pd.concat([t for t in all_trips if not t.empty]) if any(not t.empty for t in all_trips) \
        else pd.DataFrame()
    return {"windows": table, "oos_equity": oos_equity, "summary": summary, "trips": trips,
            "last_choice": best,
            "avg_train_sharpe": table["Train Sharpe"].mean(),
            "avg_test_sharpe": table["Test Sharpe"].mean()}


# ---------------------------------------------------------------- the holdout
HOLDOUT_LOG = config.DATA_DIR / "holdout_log.csv"


def run_holdout(fast: int, slow: int, note: str = "") -> tuple:
    """The final exam: one run on the locked last 12 months. Every run is logged.

    Run this ONCE, when the strategy is final. If you run it, change the strategy,
    and run it again, the holdout is no longer unseen data, and the log shows it.
    """
    data = load_universe(include_holdout=True)
    bm = load_benchmark(include_holdout=True)
    r = run_backtest(SMATrend(fast, slow), data, start=config.HOLDOUT_START)
    st = equity_stats(r.equity)
    b = bm[bm.index >= config.HOLDOUT_START]
    entry = pd.DataFrame([{"when": datetime.now().isoformat(timespec="seconds"),
                           "strategy": r.strategy, "note": note, **st}])
    entry.to_csv(HOLDOUT_LOG, mode="a", index=False, header=not HOLDOUT_LOG.exists())
    previous = len(pd.read_csv(HOLDOUT_LOG))
    return r, pd.DataFrame({"Strategy": st, "Nifty 50": equity_stats(b)}), previous
