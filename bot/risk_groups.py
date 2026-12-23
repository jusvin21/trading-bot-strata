"""
bot/risk_groups.py - sort every stock into LOW, MEDIUM or HIGH risk (predictor phase 1).

Risk score (0 = calmest, 100 = riskiest), from the last 252 trading days (~1 year):
    40%  volatility        how much the price swings
    25%  beta              how much it moves when the Nifty moves
    25%  max drawdown      the worst fall from a peak
    10%  liquidity         average rupees traded per day (less = riskier)
Each measure is turned into a percentile rank among all stocks, then weighted.
The lowest third = LOW, middle third = MEDIUM, top third = HIGH.

Unlike "will it go up?", risk is fairly predictable: jumpy stocks tend to stay jumpy.
validate() checks that on history: the next month's real volatility should be
lowest for LOW and highest for HIGH, every year.

CODING IDEAS: rank(pct=True), weighted sums, qcut into equal groups, groupby.
STOCK IDEAS: volatility, beta, drawdown, liquidity, volatility persistence.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config

WEIGHTS = {"volatility": 0.40, "beta": 0.25, "max_drawdown": 0.25, "illiquidity": 0.10}
LABELS = ["Low", "Medium", "High"]


def stock_metrics(df: pd.DataFrame, bench: pd.Series, day=None, window: int = 252) -> dict | None:
    """Risk measures for one stock using the `window` trading days up to `day` (inclusive)."""
    d = df if day is None else df[df.index <= day]
    d = d.tail(window)
    if len(d) < window * 0.8:
        return None
    r = d["Close"].pct_change().dropna()
    b = bench.reindex(d.index).ffill().pct_change().dropna()
    both = pd.concat([r, b], axis=1, join="inner").dropna()
    beta = both.iloc[:, 0].cov(both.iloc[:, 1]) / both.iloc[:, 1].var() if len(both) > 20 else np.nan
    close = d["Close"]
    return {
        "volatility": float(r.std() * np.sqrt(config.TRADING_DAYS)),
        "beta": float(beta),
        "max_drawdown": float((close / close.cummax() - 1).min()),
        "traded_value_cr": float((d["Close"] * d["Volume"]).tail(63).mean() / 1e7),
        "monthly_sigma": float(r.std() * np.sqrt(21)),
        "last_close": float(close.iloc[-1]),
    }


def score_table(data: dict[str, pd.DataFrame], bench: pd.Series, day=None) -> pd.DataFrame:
    rows = {}
    for s, df in data.items():
        m = stock_metrics(df, bench, day)
        if m:
            rows[s] = m
    t = pd.DataFrame(rows).T
    if t.empty:
        return t
    pct = pd.DataFrame({
        "volatility": t["volatility"].rank(pct=True),
        "beta": t["beta"].rank(pct=True),
        "max_drawdown": (-t["max_drawdown"]).rank(pct=True),       # deeper fall = riskier
        "illiquidity": (-t["traded_value_cr"]).rank(pct=True),     # less traded = riskier
    })
    t["risk_score"] = sum(pct[k] * w for k, w in WEIGHTS.items()) * 100
    t["group"] = pd.qcut(t["risk_score"].rank(method="first"), 3, labels=LABELS).astype(str)
    return t.sort_values("risk_score")


def validate(data: dict[str, pd.DataFrame], bench: pd.Series, horizon: int = 21) -> pd.DataFrame:
    """At every month-end, group the stocks, then measure each group's REAL volatility over
    the next `horizon` days. Returns average forward volatility per group per year."""
    all_days = sorted(set().union(*[df.index for df in data.values()]))
    month_ends = pd.Series(all_days, index=all_days).groupby(pd.Grouper(freq="ME")).last().dropna()
    rows = []
    for d in month_ends:
        t = score_table(data, bench, d)
        if t.empty:
            continue
        for s, g in t["group"].items():
            fut = data[s][data[s].index > d].head(horizon + 1)["Close"].pct_change().dropna()
            if len(fut) >= horizon * 0.8:
                rows.append({"date": d, "group": g, "fwd_vol": fut.std() * np.sqrt(config.TRADING_DAYS)})
    v = pd.DataFrame(rows)
    v["year"] = pd.to_datetime(v["date"]).dt.year
    out = v.groupby(["year", "group"])["fwd_vol"].mean().unstack()[LABELS] * 100
    return out.round(1)
