"""
tests/test_letter.py - the monthly letter has all 8 sections, its scorecard matches the paper
books' own marks, it records the books' notes as mistakes, it uses no tip or forecast words, and
its HTML escapes everything.
Run: python -m tests.test_letter
"""
import copy

import pandas as pd

from bot import forward, insights, letter, lowvol
from tests.test_forward import raw_from


def _demo():
    pn = lowvol.Panel()
    paper = forward.Paper(pn, raw=raw_from(pn), start="2026-06-01", save=False)
    st = paper.update(log=lambda *a: None)
    return pn, st, forward.grade(pn, st)


PN, ST, GR = _demo()


def test_sections_and_scorecard():
    L = letter.build(ST, GR, PN.nifty_close, month="2026-09")
    assert [s["title"] for s in L["sections"]] == list(letter.SECTIONS)
    mom = next(r for r in L["scorecard"] if r["book"] == "mom")
    marks = [m for m in ST["marks"] if m["book"] == "mom"]
    end = [m for m in marks if m["day"] <= "2026-09-30"][-1]
    before = [m for m in marks if m["day"] < "2026-09-01"][-1]
    assert mom["value"] == end["value"]
    assert abs(mom["month_pct"] - (end["value"] / before["value"] - 1) * 100) < 0.01
    assert L["complete"]
    print(f"PASS letter: 8 sections; Sep 2026 scorecard {mom['month_pct']:+.2f}% equals the paper marks")


def test_notes_become_mistakes():
    st = copy.deepcopy(ST)
    reb = next(r for r in st["rebalances"] if r["book"] == "mom" and r["entry"].startswith("2026-09"))
    reb["notes"].append("TESTCO: price Rs 99,999 above the cash left, skipped")
    L = letter.build(st, GR, PN.nifty_close, month="2026-09")
    mist = next(s for s in L["sections"] if s["title"] == "Mistakes and surprises")["paragraphs"]
    assert any("TESTCO" in p for p in mist), mist
    print("PASS letter: a skipped order in the books' notes is written up under Mistakes")


def test_no_tips_and_escaped_html():
    L = letter.build(ST, GR, PN.nifty_close)
    text = " ".join(p for s in L["sections"] if s["title"] != "What we will not do" for p in s["paragraphs"])
    assert not insights.BANNED.search(text), insights.BANNED.search(text).group(0)
    L["sections"][0]["paragraphs"].append("<script>alert(1)</script>")
    h = letter.to_html(L)
    assert "<script>alert" not in h and "&lt;script&gt;" in h
    assert h.startswith("<!DOCTYPE html>") and "@media print" in h
    md = letter.to_markdown(L)
    assert md.count("\n## ") == 8
    print("PASS letter: no tip or forecast words; HTML escapes text and is print-ready")


def test_refuses_empty_and_future():
    for st, m in (({"marks": []}, None), (ST, "2030-01")):
        try:
            letter.build(st, GR, PN.nifty_close, month=m)
            raise AssertionError("should refuse")
        except ValueError:
            pass
    print("PASS letter: no marks or a future month -> refused, not invented")


if __name__ == "__main__":
    test_sections_and_scorecard()
    test_notes_become_mistakes()
    test_no_tips_and_escaped_html()
    test_refuses_empty_and_future()
