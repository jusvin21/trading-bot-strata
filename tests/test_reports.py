"""
tests/test_reports.py - the 500-stock screen and the reports system must rank exactly like the order
sheet, explain every share it leaves out, never look ahead, show which books hold a share, never
guess a price, and only ever serve report files from their own two folders.
Run: python -m tests.test_reports
"""
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from bot import lowvol, orders, reports, screen500
from tests.test_lowvol import truncated

CUT = "2025-07-01"


def _si(pn, cut=CUT):
    return max(i for i, d in enumerate(pn.days) if d < pd.Timestamp(cut))


def test_same_ranks_as_order_sheet():
    pn = lowvol.Panel()
    r = orders.ranks(pn, _si(pn))
    s = screen500.snapshot(pn, r=r)
    sheet = orders.sheet(pn, "mom", capital=10**8, prices=pn.close.iloc[r["si"]], r=r)
    buys = sorted(x["symbol"] for x in sheet["rows"] if x["action"] == "BUY")
    top = sorted(x["symbol"] for x in s["rows"] if x["rank"] and x["rank"] <= pn.top)
    assert top == buys, (top, buys)
    ranks = [x["rank"] for x in s["rows"] if x["rank"]]
    assert ranks == list(range(1, len(ranks) + 1)), "ranks must be 1, 2, 3... with no gaps"
    moms = [x["mom_12_1_pct"] for x in s["rows"] if x["rank"]]
    assert all(a >= b for a, b in zip(moms, moms[1:])), "rank 1 must have the highest momentum"
    print(f"PASS ranks: the screen's top {pn.top} are exactly the order sheet's buys; {len(ranks)} ranked in order")


def test_every_exclusion_explained():
    pn = lowvol.Panel()
    si = _si(pn)
    thin, quiet = pn.close.columns[0], pn.close.columns[1]
    pn.volume.loc[pn.days[si - 70]:pn.days[si], thin] = 1.0          # under Rs 10 crore a day
    pn.open.loc[pn.days[si], quiet] = np.nan                         # no trade on the day
    s = screen500.snapshot(pn, r=orders.ranks(pn, si))
    out = [x for x in s["rows"] if x["rank"] is None]
    why = {x["symbol"]: x["why_out"] for x in out}
    assert why.get(thin) == "under Rs 10 crore traded a day" and why.get(quiet) == "no trade on this day", why
    assert all(x["why_out"] and x["zone"] == "Excluded" for x in out)
    assert all(x["why_out"] == "" for x in s["rows"] if x["rank"])
    print(f"PASS reasons: all {len(out)} excluded shares say why ({sorted(set(x['why_out'] for x in out))})")


def test_no_lookahead():
    full, short = lowvol.Panel(), truncated(CUT)
    a = screen500.snapshot(full, r=orders.ranks(full, _si(full)))
    b = screen500.snapshot(short, r=orders.ranks(short, len(short.days) - 1))
    key = lambda s: [(x["symbol"], x["rank"], x["mom_12_1_pct"], x["ret_1m_pct"], x["risk"], x["risk_score"]) for x in s["rows"] if x["rank"]]  # noqa: E731
    assert a["day"] == b["day"] and key(a) == key(b)
    print(f"PASS no lookahead: adding later days changes nothing in the screen of {a['day']}")


def test_risk_levels_are_thirds_and_ordered():
    pn = lowvol.Panel()
    s = screen500.snapshot(pn, r=orders.ranks(pn, _si(pn)))
    elig = [x for x in s["rows"] if x["rank"]]
    n = {g: sum(x["risk"] == g for x in elig) for g in ("Low", "Medium", "High")}
    assert sum(n.values()) == len(elig) and max(n.values()) - min(n.values()) <= 1, n
    lv = s["summary"]["risk_levels"]
    assert lv["Low"]["typical_yearly_swing_pct"] < lv["Medium"]["typical_yearly_swing_pct"] < lv["High"]["typical_yearly_swing_pct"], lv
    assert lv["Low"]["typical_worst_fall_pct"] > lv["High"]["typical_worst_fall_pct"], lv     # falls are negative
    print(f"PASS risk: {n}; typical yearly swing {[lv[g]['typical_yearly_swing_pct'] for g in ('Low', 'Medium', 'High')]}")


def test_held_by_and_no_guessed_price():
    pn = lowvol.Panel()
    r = orders.ranks(pn, _si(pn))
    first = r["syms"][r["order"][0]]
    state = {"books": {"mom": {"pos": {first: {"u": 1}}}, "mom_buf35": {"pos": {first: {"u": 1}}}, "mom_volt": {"pos": {}}}}
    s = screen500.snapshot(pn, r=r, state=state)
    row = next(x for x in s["rows"] if x["symbol"] == first)
    assert row["held_by"] == ["mom", "mom_buf35"] and row["rank"] == 1
    assert all(x["price"] is None for x in s["rows"]), "no raw prices given: price must stay blank"
    p = pn.close.iloc[r["si"]]
    s2 = screen500.snapshot(pn, r=r, prices=p)
    assert next(x for x in s2["rows"] if x["symbol"] == first)["price"] == round(float(p[first]), 2)
    print(f"PASS held/price: {first} shows the 2 books holding it; price is blank without raw NSE prices")


def test_save_list_and_safe_download():
    pn = lowvol.Panel()
    s = screen500.snapshot(pn, r=orders.ranks(pn, _si(pn)))
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        old = dict(reports.FOLDERS)
        reports.FOLDERS.update(reports=folder, orders=folder / "orders")
        try:
            screen500.save(s, folder)
            assert screen500.latest(folder)["day"] == s["day"]
            lst = reports.list_reports()
            e = next(x for x in lst if x["stem"] == f"screen500_{s['day']}")
            assert e["formats"] == ["csv", "md"] and e["kind"] == "500-stock screen" and e["day"] == s["day"]
            assert reports.path_for("reports", f"screen500_{s['day']}.csv") is not None
            for bad in [("reports", "../config.py"), ("reports", "x.py"), ("secret", "a.csv"),
                        ("reports", "..\\x.csv"), ("reports", "missing.csv")]:
                assert reports.path_for(*bad) is None, bad
            df = pd.read_csv(folder / f"screen500_{s['day']}.csv")
            assert len(df) == len(s["rows"])
        finally:
            reports.FOLDERS.clear()
            reports.FOLDERS.update(old)
    print("PASS files: the screen saves as CSV + Markdown, is listed, and downloads refuse any other path")


def test_missed_evenings_are_caught_up():
    """Laptop off for two evenings: their reports are made later, from that day's prices only, and every watch list gets its grade."""
    from bot import forward, insights, themes
    pn, quiet = lowvol.Panel(), lambda *a: None
    n = len(pn.days)
    keep = forward.nse_raw, themes.build
    forward.nse_raw = lambda d: pd.DataFrame({"Open": pn.open.loc[d], "Close": pn.close.loc[d]})
    themes.build = lambda days, fetch=False: None
    try:
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            on_time, broken = Path(a), Path(b)
            for si in range(n - 9, n - 1):                                 # eight evenings in a row, nothing missed
                insights.save(reports.day_insights(pn, si, orders.ranks(pn, si), log=quiet, folder=on_time), on_time)
            assert reports.missed_days(pn, on_time) == [] and reports.missed_days(pn, broken) == []
            for f in on_time.glob("insights_*.json"):
                (broken / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
            gone = [n - 6, n - 5]
            for si in gone:
                (broken / f"insights_{pn.days[si].date()}.json").unlink()
            after = insights.load_day(str(pn.days[n - 4].date()), broken)   # that evening could not grade the missing list
            after["watch"]["graded_yesterday"] = None
            insights.save(after, broken)
            assert reports.missed_days(pn, broken) == gone
            reports.catch_up(pn, log=quiet, folder=broken)
            assert reports.missed_days(pn, broken) == []
            for si in range(n - 9, n - 1):
                x, y = (insights.load_day(str(pn.days[si].date()), f) for f in (on_time, broken))
                assert [r["symbol"] for r in x["watch"]["rows"]] == [r["symbol"] for r in y["watch"]["rows"]]
                assert x["watch"]["graded_yesterday"] == y["watch"]["graded_yesterday"], pn.days[si]
                assert x["nifty"] == y["nifty"] and x["breadth"] == y["breadth"]
                assert bool(y.get("made_late")) == (si in gone)
            assert "later evening" in (broken / f"insights_{pn.days[gone[0]].date()}.md").read_text(encoding="utf-8")
            assert (broken / f"screen500_{pn.days[gone[0]].date()}.csv").exists()
    finally:
        forward.nse_raw, themes.build = keep
    print("PASS catch-up: two missed evenings give the same lists and grades as if the laptop had been on")


def test_books_report_not_ready():
    df, md = reports.books_report({"ready": False, "reason": "not run"})
    assert df.empty and "not run" in md
    print("PASS books report: says so plainly when the paper books have not run")


if __name__ == "__main__":
    test_same_ranks_as_order_sheet()
    test_every_exclusion_explained()
    test_no_lookahead()
    test_held_by_and_no_guessed_price()
    test_save_list_and_safe_download()
    test_books_report_not_ready()
    print("ALL REPORT TESTS PASSED")
