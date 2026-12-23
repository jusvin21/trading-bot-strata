"""
tests/test_risk.py - proofs for kit/risk.py.   Run:  python -m pytest tests/test_risk.py -q

  1. lookahead    : cutting off the future changes no past decision, for every rule and ranking
  2. no-op        : with no rules, "WM" gives the same account as plain monthly momentum
  3. brakes       : each rule cuts when it should and never invests more than 100%
  4. cap          : no holding is decided above the cap, and the total does not change
  5. rank buffer  : fewer trades than plain momentum, always k names
  6. log          : every trade has a reason
"""
import numpy as np
import pandas as pd
import pytest

from kit.data import Panel
from kit.engine import Costs, backtest
from kit.risk import Fixed, Momentum, Monthly, RiskManaged, cap_weights, today, upgraded
from kit.strategies import EqualWeight, XSMomentum
from tests.test_kit import cut, fake_panel

ZERO = Costs(0.0, 0.0, 0.0, 0.0)
CASES = {
    "base": lambda: Momentum(3),
    "nse": lambda: Momentum(3, score="nse"),
    "buffer": lambda: Momentum(3, keep=1.75),
    "vol": lambda: RiskManaged(Momentum(3), ("vol",)),
    "steps": lambda: RiskManaged(Momentum(3), ("steps",)),
    "trend": lambda: RiskManaged(Momentum(3), ("trend",)),
    "all": lambda: RiskManaged(Momentum(3, score="nse", keep=1.75), sizing="invvol", cap=0.4),
}


@pytest.mark.parametrize("case", CASES)
def test_no_lookahead(case):
    p = fake_panel(10, 800, seed=3)
    full = backtest(p, CASES[case](), freq="WM", warmup=280)
    for k in (400, 555, 701):
        part = backtest(cut(p, k), CASES[case](), freq="WM", warmup=280)
        np.testing.assert_allclose(part.equity.iloc[:-1], full.equity.iloc[: k - 1], rtol=1e-12)


def test_no_rules_equals_plain_momentum():
    p = fake_panel(10, 800, seed=4)
    a = backtest(p, RiskManaged(Momentum(3), ()), freq="WM", warmup=260)
    b = backtest(p, XSMomentum(3), freq="M", warmup=260)
    np.testing.assert_allclose(a.equity, b.equity, rtol=1e-12)


def _path(moves):
    days = pd.bdate_range("2015-01-01", periods=len(moves))
    base = np.cumprod(1 + np.asarray(moves))
    c = pd.DataFrame({f"A{k}": 100 * base * (1 + 1e-4 * k * np.arange(len(moves))) for k in range(5)}, days)
    return Panel(c, c.shift(1).fillna(c.iloc[0]))


def test_brakes_cut_in_a_fall_and_come_back():
    calm, wig = [0.001] * 400, [0.002, -0.001]
    moves = calm + [-0.012] * 40 + wig * 200
    p = _path(moves)
    for rule in ("steps", "trend"):
        s = RiskManaged(Momentum(2), (rule,))
        r = backtest(p, s, costs=ZERO, freq="WM", warmup=260)
        d = s.decisions()
        assert (d["invested"] <= 1 + 1e-12).all() and (r.exposure <= 1 + 1e-9).all()
        assert d["invested"].iloc[0] == pytest.approx(1)
        assert d.loc[d.index > p.days[430], "invested"].min() <= 0.5 + 1e-9
        assert d["invested"].iloc[-1] == pytest.approx(1)
    wild = _path([0.001] * 400 + [0.04, -0.035] * 60)
    s = RiskManaged(Momentum(2), ("vol",))
    backtest(wild, s, costs=ZERO, freq="WM", warmup=260)
    assert s.decisions()["invested"].iloc[-1] < 0.5


def test_cap():
    w = cap_weights(np.array([0.5, 0.2, 0.1, 0.1, 0.1, 0.0]), 0.25)
    assert w.max() <= 0.25 + 1e-9 and w.sum() == pytest.approx(1) and w[-1] == 0
    assert cap_weights(np.array([0.7, 0.3]), 0.1).tolist() == [0.5, 0.5]
    p = fake_panel(30, 500, seed=8)
    s = RiskManaged(Momentum(15), (), sizing="invvol", cap=0.08)
    r = backtest(p, s, freq="WM", warmup=260)
    assert r.weights.to_numpy().max() <= 0.08 + 1e-9


def test_buffer_trades_less():
    p = fake_panel(40, 900, seed=5)
    a = backtest(p, Momentum(8), freq="M", warmup=260)
    b = backtest(p, Momentum(8, keep=1.75), freq="M", warmup=260)
    assert b.traded.sum() < a.traded.sum()
    assert ((b.weights > 0).sum(axis=1) == 8).all()


def test_every_trade_has_a_reason():
    p = fake_panel(10, 800, seed=6)
    s = CASES["all"]()
    r = backtest(p, s, freq="WM", warmup=280)
    d = s.decisions()
    assert list(d.index) == list(r.weights.index)
    assert (d["reason"].str.len() > 10).all()


def test_control_is_constant():
    p = fake_panel(10, 700, seed=7)
    r = backtest(p, Fixed(Momentum(3), 0.6), freq="M", warmup=260)
    np.testing.assert_allclose(r.weights.sum(axis=1), 0.6)


def test_picks_change_only_at_month_ends():
    p = fake_panel(12, 800, seed=9)
    for mk in (lambda: Momentum(3), lambda: Momentum(3, score="nse"), lambda: Momentum(3, keep=1.75)):
        a, b = (backtest(p, mk(), freq=f, warmup=280) for f in ("WM", "M"))
        np.testing.assert_allclose(a.equity, b.equity, rtol=1e-12)


def test_monthly_wrapper_and_today_table():
    p = fake_panel(15, 800, seed=10)
    a = backtest(p, Monthly(EqualWeight()), freq="WM", warmup=280)
    b = backtest(p, EqualWeight(), freq="M", warmup=280)
    np.testing.assert_allclose(a.equity, b.equity, rtol=1e-12)
    r = backtest(p, upgraded(5), freq="WM", warmup=280)
    t, score = today(p, r, 5)
    assert len(t) == 5 and t["why"].str.startswith("Rank").all()
    assert t["weight"].sum() == pytest.approx(r.weights.iloc[-1].sum())
