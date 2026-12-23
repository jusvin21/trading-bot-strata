"""
bot/indicators.py - the maths behind the technical analysts.

Every function takes price columns and returns a Series aligned to the same dates.
Every value uses only that day and earlier (no shift(-1), ever).

STOCK IDEAS: SMA, RSI, ATR, relative strength, market breadth.
CODING IDEAS: vectorised pandas (whole columns at once), ewm (exponential averages).
"""
import numpy as np
import pandas as pd


def sma(close: pd.Series, n: int) -> pd.Series:
    """Simple moving average: mean of the last n closes."""
    return close.rolling(n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Relative Strength Index (Wilder). 0-100. Above 70 = stretched up, below 30 = stretched down."""
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(100.0).where(gain.notna())


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Average True Range: the typical daily move in rupees, including overnight gaps."""
    prev = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()],
                   axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def relative_strength(close: pd.Series, bench: pd.Series, n: int = 126) -> pd.Series:
    """Stock return minus Nifty return over the last n days. +0.10 = beat Nifty by 10 points."""
    b = bench.reindex(close.index).ffill()
    return close.pct_change(n) - b.pct_change(n)


def breadth(closes: dict, n: int = 50) -> pd.Series:
    """Market breadth: % of stocks whose close is above their own n-day average, each day."""
    above = pd.DataFrame({s: (c > c.rolling(n).mean()).astype(float)
                                .where(c.rolling(n).mean().notna())
                          for s, c in closes.items()})
    return (above.mean(axis=1) * 100).astype(float).dropna()
