"""
tests/test_lowvol.py - the low-vol portfolio must never see the future, and costs must add up.
Run: python -m tests.test_lowvol
"""
import numpy as np
import pandas as pd

import config
from bot import lowvol


def truncated(cut):
    pn = lowvol.Panel()
    keep = pn.days < pd.Timestamp(cut)
    for a in ("open", "close", "volume"):
        setattr(pn, a, getattr(pn, a).loc[keep])
    pn.nifty_open, pn.nifty_close = pn.nifty_open.loc[keep], pn.nifty_close.loc[keep]
    pn.days = pn.days[keep]
    return pn


def test_no_lookahead():
    cut = "2025-06-01"
    full, _ = lowvol.build(lowvol.Panel())
    short, _ = lowvol.build(truncated(cut))
    key = lambda m: (str(m["entry"].date()), tuple(np.sort(m["idx"][np.argsort(m["vol"])[:10]])), round(float(m["ret"].sum()), 10))
    a = [key(m) for m in full if m["exit"] < pd.Timestamp(cut)]
    b = [key(m) for m in short if m["exit"] < pd.Timestamp(cut)]
    assert a and a == b, "a month before the cut changed when future data was added"
    print(f"PASS lookahead: {len(a)} months of picks and returns before {cut} identical with and without the future")


def test_costs():
    # Rs 1 lakh portfolio, sell 10% and buy 10%, one stock each way, liquid (0.05% slippage)
    c = lowvol._trade_cost(0.10, 0.10, 0.10 * 0.0005, 0.10 * 0.0005, 1, 100_000)
    cc = config.COSTS["CNC"]
    stt_stamp = 0.10 * cc["stt_sell"] + 0.10 * (cc["stt_buy"] + cc["stamp_buy"])
    dp = cc["dp_per_sell"] / 100_000
    assert stt_stamp + dp < c < stt_stamp + dp + 0.0002, c
    print(f"PASS costs: swapping 10% of Rs 1 lakh costs {c * 100:.3f}% of the portfolio (Rs {c * 100_000:.0f})")


def test_random_same_turnover():
    months, _ = lowvol.build(lowvol.Panel())
    calm, swaps, _ = lowvol.simulate(months, lowvol._calm(10))
    rng = np.random.default_rng(1)
    _, rswaps, _ = lowvol.simulate(months, lowvol._random(10, swaps, rng))
    assert rswaps == swaps, (swaps[:12], rswaps[:12])
    print(f"PASS luck test fairness: random portfolios swap exactly as many stocks as ours ({sum(swaps)} swaps)")


def test_fast_engine_same_answer():
    """The numpy slot engine (day 14) must give EXACTLY the loop's answer for the same strategy,
    and its random portfolios must swap exactly as many stocks as asked."""
    months, _ = lowvol.build(lowvol.Panel())
    a, sw, _ = lowvol.simulate(months, lowvol._calm(10))

    def calm(k, m):
        v = np.full(len(m["elig"]), np.inf)
        v[m["idx"]] = m["vol"]
        return -v
    b, sw2 = lowvol.simulate_slots(months, lowvol.chooser_top(calm, 10), 1, 10)
    assert np.abs(a - b[0]).max() < 1e-12 and sw == sw2
    rng = np.random.default_rng(5)
    choose = lowvol.chooser_random(10, sw, 200, rng)
    H, _ = choose(0, months[0], None)
    for k in range(1, len(months)):
        H2, dropped = choose(k, months[k], H)
        forced = (~months[k]["elig"][H]).sum(1)
        assert (dropped.sum(1) == np.maximum(sw[k], forced)).all()
        assert all(len(set(row)) == 10 for row in H2)                 # never the same stock twice
        H = H2
    print("PASS fast engine: identical to the loop to 1e-12, and 200 random portfolios swap exactly as asked")


if __name__ == "__main__":
    test_no_lookahead()
    test_costs()
    test_random_same_turnover()
    test_fast_engine_same_answer()
    print("ALL LOW-VOL TESTS PASSED")
