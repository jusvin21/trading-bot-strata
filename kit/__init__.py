"""
kit - the Techkriti "Beat the Market" competition kit (day 18).

Works on ANY daily price dataset the organisers hand out (one asset or hundreds, any market):
    data.py        load any CSV layout, check it for gaps, splits and stale prices
    engine.py      our own backtesting engine (no external backtest library): decide at a close,
                   trade at the next open, pay commission + slippage + a fixed fee per order
    strategies.py  a small library of rules from published research, each with fixed settings
    exam.py        the exam: buy-and-hold benchmark, risk metrics, both halves, a locked holdout,
                   and White's reality check (a luck test that counts every strategy we tried)
    plots.py       equity, drawdown and rolling-Sharpe charts
competition.ipynb runs all of it top to bottom.
"""
