"""
bot/strategies.py - trading rules, written as signals.

A strategy looks at one stock's candles and answers two questions for every day:
  signal: should we hold this stock after today's close? (1 = yes, 0 = no)
  score:  if several stocks say yes, which do we prefer? (higher = better)

THE ONE RULE THAT MATTERS: the value for day t may only use candles up to and
including day t. Never `shift(-1)`, never "tomorrow's" anything. tests/test_lookahead.py
checks this automatically for every strategy.

CODING IDEAS: inheritance (every strategy shares the same shape), rolling windows,
boolean Series turned into 0/1. STOCK IDEAS: moving averages, trend following, momentum.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from bot import indicators as ind


class Strategy:
    """Base class: every strategy must provide signals() and score()."""
    name = "base"
    warmup = 0          # candles needed before signals are meaningful

    def signals(self, df: pd.DataFrame) -> pd.Series:
        raise NotImplementedError

    def score(self, df: pd.DataFrame) -> pd.Series:
        return pd.Series(0.0, index=df.index)

    def describe(self) -> str:
        return self.name

    def atr(self, df: pd.DataFrame) -> pd.Series:
        """Typical daily move in rupees. Used for position size and stop-losses."""
        return ind.atr(df, 14)


class SMATrend(Strategy):
    """Baseline trend follower.

    Hold when the fast average is above the slow average AND the close is above
    the slow average (price and trend agree). Exit when either fails.
    Rank candidates by momentum: return over the last 126 trading days (~6 months).
    """
    name = "SMA trend"

    def __init__(self, fast: int = 20, slow: int = 50, momentum: int = 126):
        if fast >= slow:
            raise ValueError("fast must be shorter than slow")
        self.fast, self.slow, self.momentum = fast, slow, momentum
        self.warmup = max(slow, momentum)

    def signals(self, df):
        close = df["Close"]
        fast = close.rolling(self.fast).mean()
        slow = close.rolling(self.slow).mean()
        hold = (fast > slow) & (close > slow)
        hold[slow.isna()] = False          # not enough history yet
        return hold.astype(int)

    def score(self, df):
        return df["Close"].pct_change(self.momentum)

    def describe(self):
        return f"SMA trend (fast {self.fast}, slow {self.slow})"


def _hold_state(entry: np.ndarray, exit_: np.ndarray, ready: np.ndarray) -> np.ndarray:
    """Turn entry/exit conditions into a 0/1 'holding' series, one day at a time.

    Once in, we stay in until an exit condition appears, even if the entry
    condition flickers off for a day. That flicker-proofing is what cuts whipsaws.
    """
    out = np.zeros(len(entry), dtype=int)
    h = 0
    for i in range(len(entry)):
        if not ready[i]:
            h = 0
        elif h == 0 and entry[i]:
            h = 1
        elif h == 1 and exit_[i]:
            h = 0
        out[i] = h
    return out


class TrendConfirmed(SMATrend):
    """Day 5 baseline: like SMATrend, but only exit on a CONFIRMED break:
    3 closes in a row below the slow average, or the fast average falling below the slow.
    Walk-forward (day 4 experiments): half the trades, better out-of-sample return."""
    name = "Trend (confirmed exits)"

    def __init__(self, fast: int = 20, slow: int = 50, momentum: int = 126, confirm: int = 3):
        super().__init__(fast, slow, momentum)
        self.confirm = confirm

    def _entry_exit(self, df):
        c = df["Close"]
        f, s = ind.sma(c, self.fast), ind.sma(c, self.slow)
        entry = ((f > s) & (c > s)).to_numpy()
        below = (c < s).astype(int).rolling(self.confirm).sum() == self.confirm
        exit_ = (below | (f < s)).to_numpy()
        return entry, exit_, s.notna().to_numpy()

    def signals(self, df):
        e, x, ready = self._entry_exit(df)
        return pd.Series(_hold_state(e, x, ready), index=df.index)

    def describe(self):
        return f"Trend confirmed (fast {self.fast}, slow {self.slow})"


class AnalystPanel(TrendConfirmed):
    """The full bot: trend decides WHEN a stock may be held; the other analysts decide
    WHETHER to enter and WHICH stocks get the free slots.

    Entry needs: trend entry signal + every enabled filter passing.
    Exit: trend's confirmed exit (risk manager stops are added by the engine).
    Ranking: weighted sum of all analyst scores.
    """
    name = "Analyst panel"

    def __init__(self, fast=20, slow=50, bench=None, breadth=None,
                 use_rs=True, use_rsi=False, use_breadth=False,
                 min_breadth=40.0, weights=None, fundamentals=None):
        super().__init__(fast, slow)
        from bot.analysts import (BreadthAnalyst, RelativeStrengthAnalyst, RSIAnalyst,
                                  TrendAnalyst)
        self.use_rs, self.use_rsi, self.use_breadth = use_rs, use_rsi, use_breadth
        self.min_breadth = min_breadth
        self.analysts = {"trend": TrendAnalyst(fast, slow)}
        if bench is not None:
            self.analysts["rs"] = RelativeStrengthAnalyst(bench)
        self.analysts["rsi"] = RSIAnalyst()
        if breadth is not None:
            self.analysts["breadth"] = BreadthAnalyst(breadth)
        self.weights = weights or {"trend": 1.0, "rs": 2.0, "rsi": 0.5, "breadth": 0.5}
        self.fundamentals = fundamentals          # live-only table (see FundamentalAnalyst)

    def signals(self, df):
        e, x, ready = self._entry_exit(df)
        ok = pd.Series(True, index=df.index)
        if self.use_rs and "rs" in self.analysts:
            ok &= ind.relative_strength(df["Close"], self.analysts["rs"].bench) > 0
        if self.use_rsi:
            ok &= ind.rsi(df["Close"]) <= 75
        if self.use_breadth and "breadth" in self.analysts:
            ok &= self.analysts["breadth"].b.reindex(df.index).ffill() >= self.min_breadth
        return pd.Series(_hold_state(e & ok.to_numpy(), x, ready), index=df.index)

    def score(self, df):
        total = pd.Series(0.0, index=df.index)
        for key, a in self.analysts.items():
            total += self.weights.get(key, 0) * a.scores(df)
        return total

    def explain(self, symbol, df, day) -> dict:
        """Every analyst's score and reason for one stock on one day."""
        from bot.analysts import FundamentalAnalyst
        out = {}
        for key, a in self.analysts.items():
            out[a.name] = (round(float(a.scores(df).loc[day]), 2), a.explain(df, day))
        fa = FundamentalAnalyst(self.fundamentals, symbol)
        out[fa.name] = (round(fa.snapshot_score(), 2), fa.explain())
        return out

    def describe(self):
        parts = [f"fast {self.fast}", f"slow {self.slow}"]
        parts += [n for n, on in (("RS filter", self.use_rs), ("RSI filter", self.use_rsi),
                                  ("breadth filter", self.use_breadth)) if on]
        return "Analyst panel (" + ", ".join(parts) + ")"


class Cheater(Strategy):
    """DELIBERATELY BROKEN: peeks at tomorrow's close. Exists only to prove that
    tests/test_lookahead.py catches lookahead bias. Never use it."""
    name = "cheater"

    def signals(self, df):
        tomorrow_up = df["Close"].shift(-1) > df["Close"]     # <- uses the future
        return tomorrow_up.astype(int)
