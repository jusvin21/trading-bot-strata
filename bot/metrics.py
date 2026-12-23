"""
bot/metrics.py - turn an equity curve and a list of trades into report-card numbers.

CODING IDEAS: vectorised maths on Series (no loops), cumulative max, dictionaries
as reports. STOCK IDEAS: CAGR, volatility, Sharpe ratio, max drawdown, Calmar,
win rate, expectancy, profit factor, exposure, benchmark comparison.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config


def equity_stats(equity: pd.Series) -> dict:
    """Numbers that describe an account-value curve."""
    equity = equity.dropna()
    if len(equity) < 2:
        return {}
    rets = equity.pct_change().dropna()
    years = len(equity) / config.TRADING_DAYS
    total = equity.iloc[-1] / equity.iloc[0] - 1
    cagr = (1 + total) ** (1 / years) - 1 if years > 0 and total > -1 else np.nan
    vol = rets.std() * np.sqrt(config.TRADING_DAYS)
    excess = rets - config.RISK_FREE / config.TRADING_DAYS
    sharpe = excess.mean() / rets.std() * np.sqrt(config.TRADING_DAYS) if rets.std() > 0 else np.nan
    peak = equity.cummax()
    dd = equity / peak - 1
    max_dd = dd.min()
    return {
        "Total return %": round(total * 100, 2),
        "CAGR %": round(cagr * 100, 2),
        "Volatility %": round(vol * 100, 2),
        "Sharpe": round(sharpe, 2),
        "Max drawdown %": round(max_dd * 100, 2),
        "Calmar": round(cagr / abs(max_dd), 2) if max_dd < 0 else np.nan,
    }


def drawdown(equity: pd.Series) -> pd.Series:
    return equity / equity.cummax() - 1


def trade_stats(trips: pd.DataFrame) -> dict:
    """Numbers that describe the individual trades."""
    if trips is None or trips.empty:
        return {"Trades": 0}
    pnl = trips["net_pnl"]
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    days = (pd.to_datetime(trips["exit_time"]) - pd.to_datetime(trips["entry_time"])).dt.days
    return {
        "Trades": len(trips),
        "Win rate %": round(len(wins) / len(trips) * 100, 1),
        "Avg win Rs": round(wins.mean(), 0) if len(wins) else 0,
        "Avg loss Rs": round(losses.mean(), 0) if len(losses) else 0,
        "Expectancy Rs/trade": round(pnl.mean(), 0),
        "Expectancy %/trade": round(trips["return_pct"].mean(), 3),
        "Profit factor": round(wins.sum() / abs(losses.sum()), 2) if losses.sum() != 0 else np.nan,
        "Avg holding days": round(days.mean(), 1),
        "Charges Rs": round(trips["charges"].sum(), 0),
    }


def report(result, benchmark: pd.Series | None = None) -> pd.DataFrame:
    """Strategy vs benchmark, side by side, over exactly the same dates."""
    eq = result.equity
    rows = {"Strategy": {**equity_stats(eq), **trade_stats(result.round_trips)}}
    if benchmark is not None:
        bm = benchmark[(benchmark.index >= eq.index[0]) & (benchmark.index <= eq.index[-1])]
        rows["Nifty 50 buy & hold"] = equity_stats(bm)
    return pd.DataFrame(rows)
