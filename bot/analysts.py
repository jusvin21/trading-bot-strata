"""
bot/analysts.py - the analyst panel. Each analyst looks at one stock and gives:
    a SCORE from -1 (strongly against) to +1 (strongly for), for every day
    a REASON in plain English, for any one day (shown in reports and the dashboard)

The strategy (bot/strategies.py, AnalystPanel) combines them. Every analyst must
earn its place: it stays only if the walk-forward test improves with it.

STOCK IDEAS: trend, relative strength, RSI, market breadth, fundamentals (P/E, ROE,
debt-to-equity, earnings growth). CODING IDEAS: a common interface (scores/explain)
so the panel can hold any mix of analysts; np.clip; f-strings for reports.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config
from bot import indicators as ind


class Analyst:
    name = "analyst"

    def scores(self, df: pd.DataFrame) -> pd.Series:
        raise NotImplementedError

    def explain(self, df: pd.DataFrame, day) -> str:
        raise NotImplementedError


class TrendAnalyst(Analyst):
    """Is the stock in an uptrend? Fast average above slow, price above slow."""
    name = "Trend"

    def __init__(self, fast=20, slow=50):
        self.fast, self.slow = fast, slow

    def scores(self, df):
        c = df["Close"]
        f, s = ind.sma(c, self.fast), ind.sma(c, self.slow)
        sc = ((f > s).astype(float) + (c > s).astype(float)) - 1.0     # -1, 0 or +1
        return sc.where(s.notna(), 0.0)

    def explain(self, df, day):
        c = df["Close"]
        f, s = ind.sma(c, self.fast).loc[day], ind.sma(c, self.slow).loc[day]
        px = c.loc[day]
        trend = "above" if f > s else "below"
        where = "above" if px > s else "below"
        return (f"{self.fast}-day avg Rs {f:,.0f} is {trend} {self.slow}-day avg Rs {s:,.0f}; "
                f"price Rs {px:,.0f} is {where} the {self.slow}-day avg")


class RelativeStrengthAnalyst(Analyst):
    """Is it beating the Nifty 50? Leaders tend to keep leading for a while."""
    name = "Relative strength"

    def __init__(self, bench: pd.Series, n=126):
        self.bench, self.n = bench, n

    def scores(self, df):
        rs = ind.relative_strength(df["Close"], self.bench, self.n)
        return (rs / 0.20).clip(-1, 1).fillna(0.0)      # beating Nifty by 20 pts = +1

    def explain(self, df, day):
        c, b = df["Close"], self.bench.reindex(df.index).ffill()
        sr, br = c.pct_change(self.n).loc[day], b.pct_change(self.n).loc[day]
        verdict = "beating" if sr > br else "lagging"
        return f"{sr:+.1%} over ~{self.n // 21} months vs Nifty {br:+.1%} ({verdict} the market)"


class RSIAnalyst(Analyst):
    """Is the move stretched? Avoid buying after a vertical spike (RSI above 75)."""
    name = "RSI"

    def __init__(self, n=14):
        self.n = n

    def scores(self, df):
        r = ind.rsi(df["Close"], self.n)
        sc = pd.Series(0.0, index=df.index)
        sc[(r >= 50) & (r <= 70)] = 0.5      # healthy upward momentum
        sc[r > 75] = -0.5                    # stretched: wait for a pause
        sc[r < 40] = -0.5                    # weak
        return sc

    def explain(self, df, day):
        r = ind.rsi(df["Close"], self.n).loc[day]
        mood = ("stretched, likely to pause" if r > 75 else "healthy momentum" if r >= 50
                else "weak momentum" if r < 40 else "neutral")
        return f"RSI {r:.0f} ({mood})"


class BreadthAnalyst(Analyst):
    """Market context: how many Nifty stocks are in uptrends? Same score for every stock."""
    name = "Market breadth"

    def __init__(self, breadth: pd.Series):
        self.b = breadth

    def scores(self, df):
        return ((self.b.reindex(df.index).ffill() - 50) / 50).clip(-1, 1).fillna(0.0)

    def explain(self, df, day):
        v = self.b.reindex(df.index).ffill().loc[day]
        mood = "broad rally" if v > 65 else "weak market" if v < 35 else "mixed market"
        return f"{v:.0f}% of Nifty stocks are above their 50-day average ({mood})"


class FundamentalAnalyst(Analyst):
    """Company quality from today's fundamentals (data/fundamentals.csv).

    IMPORTANT: free data only gives TODAY's P/E, ROE and debt, not their values in
    2023. Using today's values to judge a 2023 trade would be lookahead bias. So this
    analyst scores 0 (neutral) in backtests and is used only for live decisions.
    """
    name = "Fundamentals"
    live_only = True

    def __init__(self, table: pd.DataFrame | None = None, symbol: str | None = None):
        self.table, self.symbol = table, symbol

    def _row(self):
        if self.table is None or self.symbol not in self.table.index:
            return None
        return self.table.loc[self.symbol]

    def snapshot_score(self) -> float:
        r = self._row()
        if r is None:
            return 0.0
        s = 0.0
        if pd.notna(r.get("roe")):
            s += 0.4 if r["roe"] >= 0.15 else -0.3 if r["roe"] < 0.08 else 0.0
        if pd.notna(r.get("debt_to_equity")):
            s += 0.3 if r["debt_to_equity"] < 50 else -0.4 if r["debt_to_equity"] > 150 else 0.0
        if pd.notna(r.get("earnings_growth")):
            s += 0.3 if r["earnings_growth"] > 0.10 else -0.4 if r["earnings_growth"] < 0 else 0.0
        if pd.notna(r.get("pe")) and r["pe"] > 80:
            s -= 0.2                                       # very expensive
        return float(np.clip(s, -1, 1))

    def scores(self, df):
        return pd.Series(0.0, index=df.index)              # neutral in backtests (see above)

    def explain(self, df=None, day=None):
        r = self._row()
        if r is None:
            return "no fundamentals saved (run: python step2_get_data.py fundamentals)"
        def f(v, fmt):
            return "n/a" if pd.isna(v) else format(v, fmt)
        return (f"P/E {f(r.get('pe'), '.1f')}, ROE {f(r.get('roe'), '.0%')}, "
                f"debt/equity {f(r.get('debt_to_equity'), '.0f')}%, "
                f"earnings growth {f(r.get('earnings_growth'), '+.0%')} "
                f"-> quality score {self.snapshot_score():+.1f}")
