"""
tests/test_factors.py - the day 14 strategies must never see the future, and the rules must not drift.
Run: python -m tests.test_factors
"""
import numpy as np
import pandas as pd

from bot import factors, lowvol
from tests.test_lowvol import truncated


def picks_before(pn, cut):
    months, syms = lowvol.build(pn)
    fn, risk_on = factors.score_table(pn)
    out = []
    for m in months:
        if m["exit"] >= pd.Timestamp(cut):
            continue
        for name, f in fn.items():
            sc = np.where(m["elig"], f(m), -np.inf)
            out.append((str(m["entry"].date()), name, tuple(syms[np.argsort(-sc, kind="stable")[:10]]), risk_on(m)))
    return out


def test_no_lookahead():
    cut = "2025-06-01"
    a = picks_before(lowvol.Panel(), cut)
    b = picks_before(truncated(cut), cut)
    assert a and a == b, "a pick before the cut changed when future data was added"
    print(f"PASS lookahead: {len(a)} strategy-months of picks (and the market switch) identical with and without the future")


def test_registry_frozen():
    pre = factors.preregistration()
    assert pre["unchanged"], "the strategy rules in code no longer match the pre-registered ones"
    assert abs(pre["bar"] - 0.05 / len(factors.REGISTRY)) < 1e-12
    print(f"PASS pre-registration: {len(factors.REGISTRY)} rules written on {pre['registered_on']}, unchanged, pass bar {pre['bar']:.2%}")


if __name__ == "__main__":
    test_no_lookahead()
    test_registry_frozen()
    print("ALL FACTOR TESTS PASSED")
