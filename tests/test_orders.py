"""
tests/test_orders.py - the monthly order sheet must pick exactly what the paper account buys,
use whole shares inside the cash, respect the rank buffer, never look ahead, and refuse to
guess share counts without raw prices.
Run: python -m tests.test_orders
"""
import numpy as np
import pandas as pd

from bot import forward, lowvol, orders
from tests.test_forward import raw_from
from tests.test_lowvol import truncated

CAPITAL = 100_000_000          # Rs 10 crore: whole-share rounding out of the way for the pick test


def _signal(pn, month_start):
    """Index of the last close before `month_start` (the paper account's signal day)."""
    return max(i for i, d in enumerate(pn.days) if d < pd.Timestamp(month_start))


def test_picks_match_paper():
    pn = lowvol.Panel()
    paper = forward.Paper(pn, raw=raw_from(pn), start="2025-01-01", capital=CAPITAL, save=False)
    state = paper.update(log=lambda *a: None)
    first = next(x for x in state["rebalances"] if x["book"] == "mom")
    si = pn.days.get_loc(pd.Timestamp(first["signal"]))
    s = orders.sheet(pn, "mom", capital=CAPITAL, prices=pn.close.iloc[si], r=orders.ranks(pn, si))
    want = sorted(b["symbol"] for b in first["buys"])
    got = sorted(x["symbol"] for x in s["rows"] if x["action"] == "BUY")
    assert got == want, (got, want)
    print(f"PASS picks: the sheet's {len(got)} buys on {first['signal']} are exactly the paper account's")


def test_whole_shares_inside_cash():
    pn = lowvol.Panel()
    si = _signal(pn, "2025-07-01")
    for book in ("mom", "mom_volt"):
        s = orders.sheet(pn, book, capital=100_000, prices=pn.close.iloc[si], r=orders.ranks(pn, si))
        buys = [x for x in s["rows"] if x["action"] == "BUY"]
        assert all(isinstance(x["shares"], int) and x["shares"] >= 0 for x in buys)
        spent = sum(x["value"] for x in buys) + s["est_buy_charges"]
        assert spent <= 100_000 + 1e-6, spent
        assert s["cash_left_estimate"] >= -1e-6
    print(f"PASS cash: Rs 1 lakh buys whole shares only and never spends more than it has "
          f"(mom_volt exposure {s['exposure']:.0%})")


def test_buffer_keeps_rank_30():
    pn = lowvol.Panel()
    si = _signal(pn, "2025-07-01")
    r = orders.ranks(pn, si)
    sym30 = r["syms"][r["order"][29]]
    if not np.isfinite(r["score"][r["order"][29]]):
        print("SKIP buffer: fewer than 30 eligible shares in this panel")
        return
    held = {sym30: 10}
    p = pn.close.iloc[si]
    top = orders.sheet(pn, "mom", held=held, prices=p, r=r, cash=50_000)
    buf = orders.sheet(pn, "mom_buf35", held=held, prices=p, r=r, cash=50_000)
    assert [x["action"] for x in top["rows"] if x["symbol"] == sym30] == ["SELL"]
    assert [x["action"] for x in buf["rows"] if x["symbol"] == sym30] == ["KEEP"]
    print(f"PASS buffer: {sym30} at rank 30 is sold by mom and kept by mom_buf35")


def test_no_lookahead():
    cut = "2025-07-01"
    full, short = lowvol.Panel(), truncated(cut)
    a = orders.ranks(full, _signal(full, cut))
    b = orders.ranks(short, len(short.days) - 1)
    pick = lambda r: [r["syms"][j] for j in r["order"][:20] if np.isfinite(r["score"][j])]  # noqa: E731
    assert pick(a) == pick(b)
    print(f"PASS no lookahead: adding later days changes none of the {len(pick(a))} picks made on {b['day'].date()}")


def test_no_raw_prices_no_guess():
    pn = lowvol.Panel()
    si = _signal(pn, "2025-07-01")
    s = orders.sheet(pn, "mom", capital=100_000, prices=None, r=orders.ranks(pn, si))
    buys = [x for x in s["rows"] if x["action"] == "BUY"]
    assert buys and all(x["shares"] is None for x in buys)
    assert "| BUY |" in orders.to_markdown(s)
    print("PASS no raw prices: picks are listed, share counts are left blank instead of guessed")


if __name__ == "__main__":
    test_picks_match_paper()
    test_whole_shares_inside_cash()
    test_buffer_keeps_rank_30()
    test_no_lookahead()
    test_no_raw_prices_no_guess()
    print("ALL ORDER SHEET TESTS PASSED")
