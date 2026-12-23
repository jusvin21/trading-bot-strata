"""
tests/test_forward.py - day 16: the paper account must do what the backtest engine assumes,
never see the future, survive a split, and the day 16 rules must stay frozen.
Run: python -m tests.test_forward
"""
import numpy as np
import pandas as pd

from bot import forward, lowvol
from tests.test_lowvol import truncated

FROZEN_HASH = "73725771ad1d"        # the day 16 rules as written on 1 Dec 2026, before any run
START = "2025-01-01"                # the tests replay the forward test on past data


def raw_from(pn, split_after=None):
    """Raw prices = the panel's own prices (Yahoo data is already adjusted).
    split_after: pretend every share split 1:2 after that day (raw halves, adjusted unchanged)."""
    def raw(d):
        if d not in pn.days:
            return None
        t = pd.DataFrame({"Open": pn.open.loc[d], "Close": pn.close.loc[d]})
        if split_after is not None and d > pd.Timestamp(split_after):
            t = t / 2
        return t
    return raw


def paper_run(pn, raw=None, capital=100_000_000):   # Rs 10 crore: whole-share rounding out of the way
    p = forward.Paper(pn, raw=raw or raw_from(pn), start=START, capital=capital, save=False)
    return p, p.update(log=lambda *a: None)


def test_rules_frozen():
    pre = forward.preregistration()
    assert forward._rules_hash() == FROZEN_HASH, "the day 16 rules in code changed after they were registered"
    assert pre["unchanged"]
    print(f"PASS pre-registration: day 16 rules {FROZEN_HASH} unchanged (written {pre.get('written_at')})")


def test_cap_engine():
    W = np.array([[0.30] + [0.70 / 11] * 11])
    Wc, cost = lowvol._apply_cap(W, 0.10, np.full_like(W, 0.001), 0.001, 0.0012, 15.93 / 100_000)
    assert abs(Wc.sum() - 1) < 1e-12 and Wc.max() <= 0.10 + 1e-12, Wc
    assert cost[0] > 0
    W2 = np.full((1, 20), 0.05)
    same, c2 = lowvol._apply_cap(W2, 0.10, np.zeros_like(W2), 0.001, 0.001, 0.0)
    assert np.allclose(same, W2) and c2[0] == 0
    print(f"PASS cap: a 3x overweight stock is trimmed, weights still add to 100%, trimming costs {cost[0] * 100:.3f}%")


def test_buffer_fewer_swaps():
    pn = lowvol.Panel()
    months, _ = lowvol.build(pn)
    months = [m for m in months if m["si"] >= 252]
    _, s_top, _ = forward.engine_replay(pn, months, "mom")
    _, s_buf, _ = forward.engine_replay(pn, months, "mom_buf35")
    assert sum(s_buf) <= sum(s_top), (sum(s_buf), sum(s_top))
    print(f"PASS rank buffer: {sum(s_buf)} swaps vs {sum(s_top)} without it over {len(months)} months")


def test_paper_matches_engine():
    """The paper account (whole shares, rupee charges) must track the engine (fractions) closely."""
    pn = lowvol.Panel(exam=True)
    paper, state = paper_run(pn)
    g = forward.grade(pn, state)
    for b in ("mom", "mom_buf35"):
        ms = g["books"][b]["months"]
        assert len(ms) >= 6, len(ms)
        assert all(x["same_picks"] for x in ms), [(x["entry"], x["only_paper"], x["only_engine"]) for x in ms if not x["same_picks"]]
        worst = max(abs(x["gap_pct"]) for x in ms)
        assert worst <= 0.5, (b, worst)
    volt = g["books"]["mom_volt"]["months"]
    assert all(x["same_picks"] for x in volt)
    assert max(abs(x["gap_pct"]) for x in volt) <= 0.5, [x["gap_pct"] for x in volt]
    ex = [r["exposure"] for r in state["rebalances"] if r["book"] == "mom_volt"]
    assert all(0 < e <= 1 for e in ex) and min(ex) < 1, ex
    cap = g["books"]["mom_cap10"]["months"]
    assert max(abs(x["gap_pct"]) for x in cap) <= 1.0, [x["gap_pct"] for x in cap]
    gaps = [abs(x["gap_pct"]) for x in g["books"]["mom"]["months"]]
    vg = max(abs(x["gap_pct"]) for x in volt)
    print(f"PASS paper = engine: {len(gaps)} months, same picks every month, largest return gap {max(gaps):.3f} points "
          f"(risk-sized book: {vg:.3f}, exposure {min(ex):.0%} to {max(ex):.0%})")


def test_no_lookahead():
    cut = "2025-09-01"
    full = lowvol.Panel(exam=True)
    _, a = paper_run(full)
    short = truncated(cut)
    _, b = paper_run(short)
    ka = [(r["book"], r["entry"], tuple(r["holdings"]), r["value_before"]) for r in a["rebalances"] if r["entry"] < cut]
    kb = [(r["book"], r["entry"], tuple(r["holdings"]), r["value_before"]) for r in b["rebalances"] if r["entry"] < cut]
    assert ka and ka == kb
    print(f"PASS lookahead: {len(ka)} paper rebalances before {cut} identical with and without the future")


def test_split_survives():
    pn = lowvol.Panel(exam=True)
    _, a = paper_run(pn)
    _, b = paper_run(pn, raw=raw_from(pn, split_after="2025-04-15"))
    va = [x["value"] for x in a["marks"] if x["book"] == "mom"]
    vb = [x["value"] for x in b["marks"] if x["book"] == "mom"]
    gap = max(abs(x / y - 1) for x, y in zip(va, vb))
    assert gap < 0.002, gap
    print(f"PASS split: every share 'split 1:2' mid-test, account value differs by at most {gap * 100:.3f}% (whole-share rounding)")


if __name__ == "__main__":
    test_rules_frozen()
    test_cap_engine()
    test_buffer_fewer_swaps()
    test_paper_matches_engine()
    test_no_lookahead()
    test_split_survives()
    print("ALL FORWARD TESTS PASSED")
