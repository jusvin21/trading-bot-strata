"""
tests/test_kit.py - proofs that the competition kit cannot cheat and charges what it says.

Run:  python -m pytest tests/test_kit.py -q

  1. lookahead   : cutting off the future does not change any past decision
  2. costs       : one trade costs exactly value x (commission + slippage) + fixed fee
  3. buy & hold  : one asset, no costs -> account grows exactly like the price (open to last close)
  4. loader      : folder, long, wide and single-asset CSVs all give the same closes
  5. luck test   : pure-noise rules are NOT called skilful; a real edge is
  6. holdout lock: the locked period opens for one rule only, even after a restart
  7. None        : a rule that returns None keeps its holdings and pays nothing
  8. split fix   : fix_split removes the jump that check() flagged
"""
import numpy as np
import pandas as pd
import pytest

from kit.data import Panel, check, fix_split, load
from kit.engine import Costs, Result, backtest
from kit.exam import Exam, reality_check
from kit.strategies import BuyAndHold, EqualWeight, Trend, TSMomentum, VolTarget, XSMomentum

ZERO = Costs(0.0, 0.0, 0.0, 0.0)


def fake_panel(n_assets=6, n_days=700, seed=1):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2018-01-01", periods=n_days)
    r = rng.normal(0.0004, 0.015, (n_days, n_assets))
    close = pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), days, [f"A{k}" for k in range(n_assets)])
    opn = close.shift(1) * np.exp(rng.normal(0, 0.003, close.shape))
    opn.iloc[0] = close.iloc[0]
    close.index.name = "date"
    return Panel(close, opn, close * 1.01, close * 0.99, close * 0 + 1e5)


def cut(p, k):
    s = lambda df: None if df is None else df.iloc[:k]  # noqa: E731
    return Panel(p.close.iloc[:k], p.open.iloc[:k], s(p.high), s(p.low), s(p.volume))


@pytest.mark.parametrize("make", [EqualWeight, Trend, TSMomentum, lambda: XSMomentum(top=2),
                                  lambda: VolTarget(XSMomentum(top=2))])
def test_no_lookahead(make):
    p = fake_panel()
    full = backtest(p, make(), freq="M", warmup=260)
    for k in (400, 550, 650):
        part = backtest(cut(p, k), make(), freq="M", warmup=260)
        common = [d for d in part.weights.index if d < p.days[k - 1]]      # last row may be the forced end
        assert len(common) > 3
        np.testing.assert_allclose(part.weights.loc[common], full.weights.loc[common], atol=1e-12)
        np.testing.assert_allclose(part.equity.iloc[:-1], full.equity.iloc[: k - 1], rtol=1e-12)


def test_cost_arithmetic():
    p = fake_panel(1, 300)
    c = Costs(commission=0.001, slippage=0.0005, fixed=20.0)
    r = backtest(p, BuyAndHold(), capital=1_000_000, costs=c, freq="M")
    day = r.costs_paid[r.costs_paid > 0]
    assert len(day) == 1                                            # bought once, never again
    traded = r.traded[day.index[0]]
    assert day.iloc[0] == pytest.approx(traded * 0.0015 + 20.0)
    assert traded + day.iloc[0] == pytest.approx(1_000_000, rel=1e-6)  # fees fit inside the money
    assert r.exposure.max() <= 1 + 1e-6


def test_buy_and_hold_matches_price():
    p = fake_panel(1, 300)
    r = backtest(p, BuyAndHold(), capital=1.0, costs=ZERO, freq="M")
    i = 1                                                           # signal day 0, bought at day 1's open
    expect = p.close.iloc[-1, 0] / p.open.iloc[i, 0]
    assert r.equity.iloc[-1] == pytest.approx(expect, rel=1e-10)


def test_buy_and_hold_buys_the_late_ones_too():
    """No price on the first day must not leave the benchmark in cash: that would flatter every strategy."""
    p = fake_panel(4, 300)
    o = p.open.copy()
    o.iloc[1] = np.nan                                              # a holiday row right after the first decision
    r = backtest(Panel(p.close, o), BuyAndHold(), costs=ZERO, freq="M")
    assert r.exposure.iloc[-1] == pytest.approx(1) and (r.traded > 0).sum() == 1
    o = p.open.copy()
    o.iloc[1, 2] = np.nan                                           # one asset only
    c = p.close.copy()
    c.iloc[200:, 3] = np.nan                                        # and another one leaves the exchange later
    r = backtest(Panel(c, o), BuyAndHold(), capital=1.0, costs=ZERO, freq="M")
    late = int(np.flatnonzero(r.traded.to_numpy() > 0)[1])
    assert late < 40 and r.traded.iloc[late + 1:].sum() == 0 and r.exposure.iloc[-1] == pytest.approx(1)
    first = .25 * (c.iloc[late] / o.iloc[1]).iloc[[0, 1, 3]].sum()  # what the three early ones are worth when the fourth is bought
    assert r.traded.iloc[late] == pytest.approx(.25, rel=.05) and r.equity.iloc[late] == pytest.approx(first + .25, rel=.02)


def test_loader_layouts(tmp_path):
    p = fake_panel(3, 50)
    long_rows = []
    folder = tmp_path / "folder"
    folder.mkdir()
    for a in p.assets:
        df = pd.DataFrame({"Date": p.days.strftime("%Y-%m-%d"), "Open": p.open[a], "High": p.high[a],
                           "Low": p.low[a], "Close": p.close[a], "Volume": p.volume[a]})
        df.to_csv(folder / f"{a}.csv", index=False)
        long_rows.append(df.assign(Symbol=a))
    pd.concat(long_rows).to_csv(tmp_path / "long.csv", index=False)
    wide = p.close.copy()
    wide.index = wide.index.strftime("%Y-%m-%d")
    wide.rename_axis("Date").to_csv(tmp_path / "wide.csv")
    long_rows[0].drop(columns="Symbol").to_csv(tmp_path / "A0.csv", index=False)

    for path in (folder, tmp_path / "long.csv"):
        q = load(path)
        np.testing.assert_allclose(q.close[p.assets].to_numpy(), p.close.to_numpy())
        np.testing.assert_allclose(q.open[p.assets].to_numpy(), p.open.to_numpy())
        assert not q.notes
    w = load(tmp_path / "wide.csv")
    np.testing.assert_allclose(w.close[p.assets].to_numpy(), p.close.to_numpy())
    assert w.notes and "previous close" in w.notes[0]                  # no opens: said out loud
    one = load(tmp_path / "A0.csv")
    np.testing.assert_allclose(one.close["A0"].to_numpy(), p.close["A0"].to_numpy())


def _res(name, rets, days):
    eq = pd.Series(np.cumprod(np.r_[1.0, 1 + rets]), days)
    z = pd.Series(0.0, days)
    return Result(name, eq, pd.DataFrame(), z, z, z + 1)


def test_reality_check():
    rng = np.random.default_rng(3)
    T = 1000
    days = pd.bdate_range("2015-01-01", periods=T + 1)
    bench = _res("bench", rng.normal(0.0004, 0.01, T), days)
    b = bench.returns.iloc[1:].to_numpy()
    noise = [_res(f"n{k}", b + rng.normal(0, 0.004, T), days) for k in range(20)]
    lucky = reality_check(noise, bench, n_boot=500)
    assert lucky["p_value"] > 0.05                                   # 20 coin flips: best is not "skill"
    edge = noise + [_res("edge", b + 0.0015 + rng.normal(0, 0.004, T), days)]
    real = reality_check(edge, bench, n_boot=500)
    assert real["best"] == "edge" and real["p_value"] < 0.05


def test_holdout_lock(tmp_path):
    p = fake_panel(4, 800)
    log = tmp_path / "log.json"
    ex = Exam(p, ZERO, log_path=log)
    ex.develop([EqualWeight(), XSMomentum(top=1)])
    assert ex.luck_test(n_boot=200)["rules_tried"] == 2
    ex.holdout(XSMomentum(top=1))
    ex.holdout(XSMomentum(top=1))                                   # same rule again: allowed (re-display)
    again = Exam(p, ZERO, log_path=log)                             # "restart the notebook"
    with pytest.raises(PermissionError):
        again.holdout(EqualWeight())
    assert again.dev_end < again.hold_start
    other = fake_panel(4, 800, seed=9)
    with pytest.raises(ValueError):
        Exam(other, ZERO, log_path=log)                             # the log belongs to other data


def test_none_means_hold():
    p = fake_panel(3, 300)
    r = backtest(p, BuyAndHold(), costs=Costs(0.001, 0, 0), freq="W")
    assert (r.costs_paid > 0).sum() == 1
    assert len(r.weights) == 1


def test_fix_split():
    p = fake_panel(2, 100)
    d = p.days[50]
    for df in (p.close, p.open, p.high, p.low):
        df.loc[p.days >= d, "A1"] /= 2                               # inject an unadjusted 2:1 split
    flagged = check(p)
    assert flagged["note"].str.contains("2:1 split").any()
    q = fix_split(p, "A1", d, 2)
    assert not check(q)["issue"].str.startswith("one-day move").any()
    assert q.notes and "A1" in q.notes[-1]


# ---------------------------------------------------------------- engine upgrades (day 18b)
class _InOut:
    """Buy everything at the first signal, sell everything at the second, then stay out."""
    name = "in-out"

    def __init__(self):
        self.k = 0

    def weights(self, v):
        self.k += 1
        return np.ones(v.n) / v.n if self.k == 1 else (np.zeros(v.n) if self.k == 2 else None)


def test_india_costs_itemised():
    p = fake_panel(2, 120)
    c = Costs.india_delivery(slippage=0.0)
    r = backtest(p, _InOut(), capital=1_000_000, costs=c, freq="M")
    paid = r.costs_paid[r.costs_paid > 0]
    assert len(paid) == 2
    buy_val, sell_val = r.traded[paid.index[0]], r.traded[paid.index[1]]
    assert paid.iloc[0] == pytest.approx(buy_val * (c.commission + 0.00115))           # STT + stamp
    assert paid.iloc[1] == pytest.approx(sell_val * (c.commission + 0.001) + 2 * 15.93)  # STT + DP x 2 stocks
    assert r.exposure.iloc[-1] == 0


def test_whole_shares():
    p = fake_panel(3, 300)
    r = backtest(p, EqualWeight(), capital=10_000, costs=Costs(), freq="M", whole_shares=True)
    held = r.exposure * r.equity
    assert (r.exposure <= 1 + 1e-9).all() and (held >= 0).all()
    assert r.exposure.iloc[-1] < 1                    # leftover cash: whole shares never fit exactly


def test_volume_cap_and_shortfall():
    p = fake_panel(2, 300)
    p.volume.loc[:, :] = 100.0                        # thin stocks: 100 shares a day at ~100 each
    cap = 0.10
    r = backtest(p, BuyAndHold(), capital=1_000_000, costs=ZERO, freq="M", max_volume=cap, warmup=10)
    first = r.traded[r.traded > 0].iloc[0]
    assert first <= 2 * cap * 100 * p.close.max().max() + 1e-6   # at most 10 shares of each stock
    assert r.shortfall.sum() > 0                       # most of the order could not be filled
    assert r.exposure.iloc[-1] < 0.01


def test_impact_grows_with_size():
    p = fake_panel(3, 300)
    c = Costs(0, 0, impact=1.0)
    small = backtest(p, EqualWeight(), capital=1e4, costs=c, freq="M")
    big = backtest(p, EqualWeight(), capital=1e8, costs=c, freq="M")
    rate = lambda r: r.costs_paid.sum() / r.traded.sum()  # noqa: E731
    assert rate(big) > 10 * rate(small)               # sqrt law: 10,000x size -> ~100x cost rate


def test_no_lookahead_with_upgrades():
    p = fake_panel()
    kw = dict(freq="M", warmup=260, costs=Costs.india_delivery(impact=0.5), whole_shares=True, max_volume=0.5)
    full = backtest(p, XSMomentum(top=2), capital=1e6, **kw)
    part = backtest(cut(p, 500), XSMomentum(top=2), capital=1e6, **kw)
    np.testing.assert_allclose(part.equity.iloc[:-1], full.equity.iloc[:499], rtol=1e-12)


def test_walk_forward_uses_only_the_past(tmp_path):
    p = fake_panel(4, 900)
    ex = Exam(p, ZERO, log_path=tmp_path / "l.json")
    rules = {"eq": EqualWeight, "xs": lambda: XSMomentum(top=1)}
    tab, proc, bench = ex.walk_forward(rules, folds=3)
    assert len(tab) == 3
    for _, row in tab.iterrows():
        picked_end = pd.Timestamp(row.picked_using.split(" to ")[1])
        traded_start = pd.Timestamp(row.traded.split(" to ")[0])
        assert picked_end < traded_start                       # pick strictly before trading
    assert proc.equity.index.max() <= ex.dev_end               # never touches the locked holdout
    assert proc.equity.index.is_unique and len(proc.equity) == len(bench.equity)


def test_sensitivity_grid(tmp_path):
    p = fake_panel(4, 900)
    ex = Exam(p, ZERO, log_path=tmp_path / "l.json")
    t = ex.sensitivity(lambda lookback, skip: XSMomentum(1, lookback, skip),
                       {"lookback": [126, 252], "skip": [0, 21]})
    assert t.shape == (2, 2) and np.isfinite(t.to_numpy()).all()
    assert not ex.log["tried"]                                 # a stability check is not a new rule tried


def test_universe_is_point_in_time():
    from kit.data import top_liquid
    p = fake_panel(8, 400)
    rng = np.random.default_rng(5)
    p.volume.loc[:, :] = rng.uniform(1e4, 1e6, p.volume.shape)
    full = top_liquid(p, n=3).universe
    part = top_liquid(cut(p, 250), n=3).universe
    pd.testing.assert_frame_equal(part.iloc[:249], full.iloc[:249])     # future volume never changes the past list
    assert (full.iloc[100:].sum(axis=1) == 3).all()


def test_strategies_respect_universe():
    from kit.data import top_liquid
    p = fake_panel(8, 500)
    rng = np.random.default_rng(6)
    p.volume.loc[:, :] = rng.uniform(1e4, 1e6, p.volume.shape)
    q = top_liquid(p, n=3)
    for make in (EqualWeight, Trend, TSMomentum, lambda: XSMomentum(top=2)):
        r = backtest(q, make(), freq="M", warmup=260)
        for d, w in r.weights.iterrows():
            assert not (w[~q.universe.loc[d]] > 0).any()
