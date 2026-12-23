"""
tests/test_library.py - proofs for kit/library.py.   Run:  python -m pytest tests/test_library.py -q

  1. lookahead  : cutting off the future changes no past decision, for every strategy and every option used in step 26
  2. sanity     : no borrowing, no short positions, only shares on that day's list, something is traded
  3. meaning    : each score puts the share it is meant to like on top
  4. calendar   : turn of month holds exactly the last day and the first three
  5. a share that stops trading is sold at its last price and the money is used again
"""
import numpy as np
import pandas as pd
import pytest

from kit.data import Panel
from kit.engine import backtest
from kit.library import DAILY, KINDS, SCORES, Calendar, Dips, make
from tests.test_kit import fake_panel

OPTIONS = {"slow": [dict(top=4), dict(top=4, keep=1.75), dict(top=4, calm_sizes=True), dict(top=4, brakes=True)],
           "dips": [dict(slots=4, below=30.0)], "breakout": [dict(slots=4)], "share trend": [{}, dict(brakes=True)],
           "market": [{}, dict(brakes=True)]}
CASES = [(k, o) for k in KINDS for o in (OPTIONS["slow"] if k in SCORES or k == "learner" else [dict(top=4)] if k == "version 2" else OPTIONS.get(k, [{}]))]


def panel(n=14, days=1500, seed=3):
    p = fake_panel(n, days, seed)
    rng = np.random.default_rng(seed)
    uni = pd.DataFrame(True, p.days, p.close.columns)
    for a in range(0, n, 3):                                     # some shares join late or leave early
        i = int(rng.integers(days // 4, days - 50))
        uni.iloc[i:, a] = False
    return Panel(p.close, p.close, universe=uni)


def cut(p, k):
    return Panel(p.close.iloc[:k], p.open.iloc[:k], universe=p.universe.iloc[:k])


def ids(c):
    return f"{c[0]}-{'-'.join(c[1]) or 'plain'}"


@pytest.mark.parametrize("case", CASES, ids=ids)
def test_no_lookahead_and_sane(case):
    kind, o = case
    p = panel(32 if kind == "learner" else 14)                     # the learner refuses to learn from fewer than 20 shares
    run = lambda q: (lambda s, f: backtest(q, s, freq=f, start=p.days[1290]))(*make({"kind": kind, **o}, p if kind in DAILY else q))  # noqa: E731
    full = run(p)
    assert full.traded.sum() > 0
    w = full.weights
    assert (w.to_numpy() >= 0).all() and w.sum(axis=1).max() <= 1 + 1e-9
    assert not (w.to_numpy()[~p.universe.loc[w.index].to_numpy()] > 0).any()
    k = 1412
    part = run(cut(p, k))
    np.testing.assert_allclose(part.equity.iloc[:-1], full.equity.iloc[: k - 1 - 1290], rtol=1e-12)


def test_scores_like_the_right_share():
    n, t = 1400, np.arange(1400)
    rng = np.random.default_rng(0)
    noise = rng.normal(0, 1, (n, 8))
    c = 100 * np.exp(np.cumsum(noise * 0.01, axis=0))
    up = c.copy()
    up[:, 0] = 100 * np.exp(0.002 * t + 0.001 * noise[:, 0])      # a calm, steady winner at its high
    e = np.ones(8, bool)
    for k in ("momentum", "near its high", "calm", "no lottery", "calm winners"):
        assert np.nanargmax(SCORES[k](up, e)) == 0, k
    dn = c.copy()
    dn[-5:, 1] *= np.linspace(0.95, 0.6, 5)
    assert np.nanargmax(SCORES["week losers"](dn, e)) == 1 and np.nanargmax(SCORES["month losers"](dn, e)) == 1
    old = c.copy()
    old[:, 2] = 100 * np.exp(-0.003 * t)
    assert np.nanargmax(SCORES["old losers"](old, e)) == 2
    s = np.full((n, 8), 0.0) + noise * 1e-4
    for y in range(1, 6):
        s[n - 252 * y: n - 252 * y + 21, 3] += 0.01               # share 3 rises in the coming month of every past year
    assert np.nanargmax(SCORES["same month"](100 * np.exp(np.cumsum(s, axis=0)), e)) == 3
    m = rng.normal(0, 0.01, n)
    b = 100 * np.exp(np.cumsum(m[:, None] * np.linspace(0.2, 2, 8) + noise * 1e-3, axis=0))
    assert np.nanargmax(SCORES["low beta"](b, e)) == 0


def test_turn_of_month_days():
    p = panel(4, 400)
    r = backtest(p, Calendar("turn of month", p.days), freq="D")
    held = r.exposure.shift(1).fillna(0) > 0.5                     # held from yesterday's close through today
    k = p.days.to_period("M")
    pos = pd.Series(1, p.days).groupby(k).cumsum()
    left = pd.Series(1, p.days)[::-1].groupby(k[::-1]).cumsum()[::-1]
    want = (pos <= 3) | (left == 1)
    assert (held == want).iloc[45:-30].all()


def test_rsi2_by_hand():
    c = np.array([[10.0], [11.0], [10.5]])
    up = (((0 + 1) / 2) + 0) / 2
    dn = (0 + 0.5) / 2
    assert Dips.rsi2(c)[0] == pytest.approx(100 * up / (up + dn))


def test_dead_share_pays_out():
    p = panel(6, 700, 5)
    c, o, u = p.close.copy(), p.close.copy(), p.universe.copy()
    u[:] = True
    c.iloc[500:, 0] = np.nan
    u.iloc[500:, 0] = False
    o.iloc[500:, 0] = c.iloc[499, 0]                                # as step26_us_data.py writes it
    r = backtest(Panel(c, o, universe=u), make({"kind": "market"}, p)[0], freq="M")
    assert r.exposure.iloc[-60:].min() > 0.99
