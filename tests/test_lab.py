"""
tests/test_lab.py - the Strategy Lab must never see the future.
Run: python -m tests.test_lab

Same idea as day 3's lookahead test: cut the data off at a date. Anything decided BEFORE that
date must come out exactly the same with or without the future attached. If a rule or a model
clue changes when we add future data, it was peeking.
"""
import numpy as np
import pandas as pd

from bot import lab, lab_model


def truncated(cut):
    mk = lab.Market()
    cut = pd.Timestamp(cut)
    mk.data = {s: df[df.index < cut] for s, df in mk.data.items()}
    mk.nifty = mk.nifty[mk.nifty.index < cut]
    mk.days = mk.nifty.index
    mk._factors = {}
    return mk


def test_rule_no_lookahead():
    rule = {"when": [{"series": "oil", "measure": "change", "days": 5, "op": "<", "value": -3},
                     {"series": "SELF", "measure": "vs_sma", "days": 50, "op": ">", "value": 0}],
            "then": {"all": True, "hold": 5, "stop": 5}}
    full = lab.run_rule(rule, mk=lab.Market(), log=False, max_trades=None)["trades"]
    cut = "2025-06-01"
    short = lab.run_rule(rule, mk=truncated(cut), log=False, max_trades=None)["trades"]
    key = lambda t: (t["symbol"], t["entry_date"], t["exit_date"], t["net"])
    a = sorted(key(t) for t in full if t["exit_date"] < cut)
    b = sorted(key(t) for t in short if t["exit_date"] < cut)
    assert a and a == b, "a trade before the cut changed when future data was added"
    print(f"PASS rule: {len(a)} trades before {cut} identical with and without the future")


def test_model_clues_no_lookahead():
    cut = "2025-06-01"
    full = lab_model.features(lab.Market())
    short = lab_model.features(truncated(cut))
    cols = [c for c in short.columns if c not in ("fwd_excess", "symbol", "date")]
    m = full.merge(short, on=["symbol", "date"], suffixes=("", "_s"))
    m = m[m["date"] < pd.Timestamp(cut)]
    worst = max(float(np.nanmax(np.abs(m[c] - m[f"{c}_s"]))) for c in cols)
    assert worst < 1e-9, f"a model clue changed when future data was added (max diff {worst})"
    print(f"PASS model: {len(m)} rows x {len(cols)} clues identical before {cut}")


def test_costs():
    c = lab.round_trip_cost() * 100
    assert 0.25 < c < 0.8, c
    print(f"PASS costs: {c:.3f}% per Rs 10,000 round trip")


if __name__ == "__main__":
    test_costs()
    test_rule_no_lookahead()
    test_model_clues_no_lookahead()
    print("ALL LAB TESTS PASSED")
