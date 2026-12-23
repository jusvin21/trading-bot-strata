"""
tests/test_firms.py - day 17: the three firm-inspired rules must never see the future,
the rules must stay as registered, and cutting exposure must pay the DP charge.
Run: python -m tests.test_firms
"""
import numpy as np
import pandas as pd

import config
from bot import firms, lowvol
from tests.test_lowvol import truncated

FROZEN_HASH = "c8adda4717e8"        # registered on the laptop, 2 Dec 2026 12:45, before the first run


def decisions(pn, cut):
    months, syms = lowvol.build(pn)
    months = [m for m in months if m["si"] >= 252 and m["exit"] < pd.Timestamp(cut)]
    fn, forecast_vol = firms.firm_scores(pn)
    out = []
    for m in months:
        row = [str(m["entry"].date())]
        for name in ("mom", "mom_ra", "mom_fip"):
            sc = np.where(m["elig"], fn[name](m), -np.inf)
            top = np.argsort(-sc, kind="stable")[:pn.top]
            row.append(tuple(syms[top]))
        v = forecast_vol(m, top)
        row.append(round(v, 10) if np.isfinite(v) else None)
        out.append(tuple(row))
    return out


def test_rules_frozen():
    assert firms._rules_hash() == FROZEN_HASH
    print(f"PASS pre-registration: day 17 rules {FROZEN_HASH} unchanged, luck bar {firms.BAR:.2%}")


def test_no_lookahead():
    cut = "2025-06-01"
    a = decisions(lowvol.Panel(), cut)
    b = decisions(truncated(cut), cut)
    assert a and a == b, "a pick or a volatility forecast before the cut changed when future data was added"
    print(f"PASS lookahead: {len(a)} months of picks (3 rules) and risk forecasts identical with and without the future")


def test_exposure_cut_pays_dp():
    months = [{"slip_full": np.zeros(30)} for _ in range(3)]
    H = [np.arange(20)[None, :]] * 3
    R = np.zeros((1, 3))
    f = np.array([1.0, 0.5, 0.5])
    costs = []
    firms._scale(R, f, months, H, 0.001, 0.0012, capital=100_000, costs_out=costs)
    dp = config.COSTS["CNC"]["dp_per_sell"]
    want = 0.5 * 0.001 + 20 * dp / 100_000
    assert abs(costs[1][0] - want) < 1e-9, (costs[1][0], want)
    assert costs[2][0] < 1e-3                                         # drift only, small trim
    print(f"PASS exposure cut: halving exposure on Rs 1 lakh costs {costs[1][0] * 100:.3f}% (incl. DP on 20 stocks)")


if __name__ == "__main__":
    test_rules_frozen()
    test_no_lookahead()
    test_exposure_cut_pays_dp()
    print("ALL FIRMS TESTS PASSED")
