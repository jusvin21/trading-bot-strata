"""
Lookahead tests. Run:  python -m tests.test_lookahead

THE TRUNCATION TEST: if a strategy is honest, its signal for day t must be the
same whether it was computed on all 5 years of data or on data that stops at day t.
If cutting off the future changes a past signal, the strategy was using the future.

We also run the test on a deliberately cheating strategy to prove the test works.
"""
import numpy as np
import pandas as pd

from bot.strategies import Cheater, SMATrend


def fake_prices(n=600, seed=1):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.015, n)))
    idx = pd.bdate_range("2020-01-01", periods=n)
    return pd.DataFrame({"Open": close, "High": close * 1.01, "Low": close * 0.99,
                         "Close": close, "Volume": 1e6}, index=idx)


def uses_future(strategy, df, cuts=None) -> bool:
    # Check many cut points: a cheater can match by luck at a few of them.
    cuts = cuts or range(100, len(df), 7)
    full_sig, full_scr = strategy.signals(df), strategy.score(df)
    for cut in cuts:
        part = df.iloc[: cut + 1]
        s, c = strategy.signals(part), strategy.score(part)
        if not s.equals(full_sig.iloc[: cut + 1]):
            return True
        if not np.allclose(c.fillna(0), full_scr.iloc[: cut + 1].fillna(0)):
            return True
    return False


def test_baseline_is_honest():
    df = fake_prices()
    for fast, slow in [(10, 50), (20, 50), (20, 100), (50, 200)]:
        assert not uses_future(SMATrend(fast, slow), df), f"SMA {fast}/{slow} peeks at the future"


def test_day5_strategies_are_honest():
    from bot.indicators import breadth
    from bot.strategies import AnalystPanel, TrendConfirmed
    df = fake_prices()
    bench = fake_prices(seed=7)["Close"]
    br = breadth({"A": df["Close"], "B": fake_prices(seed=3)["Close"]})
    assert not uses_future(TrendConfirmed(20, 50), df)
    full = AnalystPanel(20, 50, bench=bench, breadth=br, use_rs=True, use_rsi=True, use_breadth=True)
    assert not uses_future(full, df), "the analyst panel peeks at the future"


def test_cheater_is_caught():
    assert uses_future(Cheater(), fake_prices()), "the lookahead test failed to catch a cheater"


def test_engine_trades_next_open():
    """A buy decided at day t's close must fill at day t+1's open, never at day t."""
    from bot.backtest import run_backtest
    df = fake_prices()
    res = run_backtest(SMATrend(20, 50), {"FAKE": df})
    sig = SMATrend(20, 50).signals(df)
    for _, row in res.journal[res.journal["side"] == "BUY"].iterrows():
        t = row["time"]
        prev = df.index[df.index.get_loc(t) - 1]
        assert sig[prev] == 1, f"bought on {t} without a signal the day before"


if __name__ == "__main__":
    for t in [test_baseline_is_honest, test_day5_strategies_are_honest, test_cheater_is_caught,
              test_engine_trades_next_open]:
        t()
        print(f"PASS  {t.__name__}")
    print("\nAll lookahead tests passed: the engine cannot see the future.")
