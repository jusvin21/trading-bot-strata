"""
tests/test_risk2.py - proofs for kit/risk2.py.   Run:  python -m pytest tests/test_risk2.py -q

  1. no changes = version 1, to the last rupee
  2. lookahead  : cutting off the future changes no past decision, for every option that was tried
  3. committee  : one ranking voting four times = that ranking alone; money is split equally; the 10% cap holds
  4. exits      : a sold weak holding waits in cash until the next month-end
  5. every trade and every holding has a reason
  6. new listings: a share needs a full year of prices before any ranking may choose it
"""
import numpy as np
import pytest

from kit.engine import backtest
from kit.risk import upgraded
from kit.risk2 import Momentum2, build, version2, votes
from tests.test_kit import cut, fake_panel

FOUR = [dict(), dict(residual=True), dict(near_high=True), dict(looks=(63, 126, 189, 252))]
CASES = {"version2": lambda: version2(4), "mean": lambda: build(4, combine="mean"), "back": lambda: build(4, back_days=100),
         "breadth": lambda: build(4, breadth=True), "smooth": lambda: build(4, smooth=True), "jumps": lambda: build(4, no_jumps=0.1),
         "weeks": lambda: build(4, weeks=4), "parts": lambda: build(4, sleeves=4), "spread": lambda: build(4, spread=True),
         "exit": lambda: build(4, exit_days=100), "votes": lambda: build(4, votes=True),
         "stagger": lambda: build(4, sleeves=4, committee=[Momentum2(4, **r) for r in FOUR])}


def test_no_changes_is_version_1():
    p = fake_panel(25, 900, seed=1)
    a, b = backtest(p, upgraded(5), freq="WM", warmup=280), backtest(p, build(5), freq="WM", warmup=280)
    np.testing.assert_allclose(a.equity, b.equity, rtol=1e-12)


@pytest.mark.parametrize("case", CASES)
def test_no_lookahead(case):
    p = fake_panel(16, 760, seed=2)
    full = backtest(p, CASES[case](), freq="WM", warmup=300)
    assert full.traded.sum() > 0
    for k in (420, 633):
        part = backtest(cut(p, k), CASES[case](), freq="WM", warmup=300)
        np.testing.assert_allclose(part.equity.iloc[:-1], full.equity.iloc[: k - 1], rtol=1e-12)


def test_four_equal_votes_change_nothing():
    p = fake_panel(25, 900, seed=3)
    a = backtest(p, build(5, committee=[Momentum2(5) for _ in range(4)]), freq="WM", warmup=280)
    b = backtest(p, build(5), freq="WM", warmup=280)
    np.testing.assert_allclose(a.equity, b.equity, rtol=1e-9)


def test_committee_split_and_cap():
    p = fake_panel(80, 700, seed=4)
    s = version2(15)
    r = backtest(p, s, freq="WM", warmup=300)
    assert r.weights.to_numpy().max() <= 0.10 + 1e-9 and r.weights.sum(axis=1).max() <= 1 + 1e-9
    assert all(m.held.sum() == 15 for m in s.part) and [w.sum() for w in s.pw] == pytest.approx([1] * 4)
    assert 15 <= (r.weights.iloc[-1] > 0).sum() <= 60


def test_sold_holdings_wait_in_cash():
    p = fake_panel(12, 900, seed=5)
    s = build(3, exit_days=60)
    r = backtest(p, s, freq="WM", warmup=300)
    d = s.decisions()
    sold = d.index[d["action"] == "weak holding sold"]
    assert len(sold) > 0
    for day in sold:
        now, before = r.weights.loc[day] > 0, r.weights.loc[:day].iloc[-2] > 0
        assert now.sum() < before.sum() and not (now & ~before).any()


def test_reasons():
    p = fake_panel(25, 900, seed=6)
    s = version2(5)
    r = backtest(p, s, freq="WM", warmup=300)
    d = s.decisions()
    assert list(d.index) == list(r.weights.index) and (d["reason"].str.len() > 10).all()
    t, n = votes(p, r, s)
    assert t["votes"].between(1, 4).all() and t["why"].str.contains("of 4 rankings").all()
    assert t["weight"].sum() == pytest.approx(r.weights.iloc[-1].sum()) and n.sum() == 20


def test_new_listings_wait_a_year():
    p = fake_panel(30, 800, seed=7)
    late = p.assets[0]
    for t in (p.close, p.open):
        t.iloc[:560, 0] = np.nan
        t.iloc[560:, 0] = 100 * 1.01 ** np.arange(240)            # the strongest riser there is, but only 240 days old
    s = version2(5)
    r = backtest(p, s, freq="WM", warmup=300)
    assert (r.weights[late] == 0).all()
