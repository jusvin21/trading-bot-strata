"""
tests/test_dryrun.py - the month-end dry run must find no difference when the order sheet and the
paper books agree, and must flag one when they do not.
Run: python -m tests.test_dryrun
"""
import copy

from bot import dryrun, forward, lowvol
from tests.test_forward import raw_from

CAPITAL = 100_000_000          # Rs 10 crore: whole-share rounding out of the way


def _state(pn):
    paper = forward.Paper(pn, raw=raw_from(pn), start="2025-01-01", capital=CAPITAL, save=False)
    return paper.update(log=lambda *a: None)


def test_names_match_every_month():
    pn = lowvol.Panel()
    st = _state(pn)
    res = dryrun.compare(pn, st, raw=raw_from(pn), capital=CAPITAL)
    assert res["checked"] >= 8, res["checked"]
    bad = [r for r in res["rows"] if r["status"] == "MISMATCH"]
    assert not bad, bad[:2]
    print(f"PASS dry run: {res['checked']} book-months, the sheet names exactly what the paper books traded")


def test_flags_a_planted_difference():
    pn = lowvol.Panel()
    st = copy.deepcopy(_state(pn))
    first = next(r for r in st["rebalances"] if r["book"] == "mom")
    first["holdings"] = sorted(first["holdings"])[1:] + ["NOT_A_SHARE"]
    res = dryrun.compare(pn, st, raw=raw_from(pn), capital=CAPITAL)
    row = next(r for r in res["rows"] if r["book"] == "mom")
    assert row["status"] == "MISMATCH" and "NOT_A_SHARE" in row["paper_only_buys"], row
    assert res["verdict"].startswith("FAIL")
    print("PASS dry run: a planted wrong buy is caught and the verdict says FAIL")


def test_markdown_and_empty():
    assert dryrun.compare(lowvol.Panel(), {"rebalances": []})["verdict"].startswith("No rebalances")
    pn = lowvol.Panel()
    md = dryrun.to_markdown(dryrun.compare(pn, _state(pn), raw=raw_from(pn), capital=CAPITAL))
    assert "| Book |" in md and "broker" in md
    print("PASS dry run: empty state handled, report renders")


def test_no_open_on_entry_is_explained():
    """A held share with no open on the entry day: the paper book drops it, the sheet cannot know. Explained."""
    pn = lowvol.Panel()
    st = copy.deepcopy(_state(pn))
    rb = [r for r in st["rebalances"] if r["book"] == "mom_buf35"]
    k = next(i for i in range(1, len(rb)) if set(rb[i - 1]["holdings"]) & set(rb[i]["holdings"]))
    kept = sorted(set(rb[k - 1]["holdings"]) & set(rb[k]["holdings"]))[0]
    rb[k]["holdings"] = sorted((set(rb[k]["holdings"]) - {kept}) | {"REPLACEMENT"})
    base = raw_from(pn)

    def raw(d):
        t = base(d)
        return t.drop(index=kept) if t is not None and str(d.date()) == rb[k]["entry"] else t
    res = dryrun.compare(pn, st, raw=raw, capital=CAPITAL)
    row = next(r for r in res["rows"] if r["book"] == "mom_buf35" and r["entry"] == rb[k]["entry"])
    assert row["status"] == "explained" and any(kept in x for x in row["explained"]), row      # other shares may be missing too
    print(f"PASS dry run: {kept} not opening on {rb[k]['entry']} is reported as an explained difference, not a bug")


if __name__ == "__main__":
    test_no_open_on_entry_is_explained()
    test_names_match_every_month()
    test_flags_a_planted_difference()
    test_markdown_and_empty()
