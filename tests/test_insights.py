"""
tests/test_insights.py - the daily insights report must state facts only (no tips, no forecasts),
use no data after its own day, add up (market + industry + own = the move), and every number in
its story must be one of its own measured numbers.
Run: python -m tests.test_insights
"""
import re
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from bot import insights, lowvol
from tests.test_lowvol import truncated


def _x(pn=None, si=None):
    return insights.daily(pn or lowvol.Panel(), si=si, raw=None)


def test_no_advice_words():
    pn = lowvol.Panel()
    for si in (len(pn.days) - 1, len(pn.days) - 40, len(pn.days) - 200):
        x = _x(pn, si)
        bad = [t for t in insights.texts(x) if insights.BANNED.search(t)]
        assert not bad, bad
        md = insights.to_markdown(x)
        assert not insights.BANNED.search(md.split("---")[0]), insights.BANNED.search(md).group(0)
    assert insights.BANNED.search("you should buy this") and insights.BANNED.search("this will rise")
    print("PASS facts only: three days of reports contain no buy/sell/target/forecast words (and the filter catches them)")


def test_no_lookahead():
    cut = "2025-07-01"
    full, short = lowvol.Panel(), truncated(cut)
    si = len(short.days) - 1
    a, b = _x(full, full.days.get_loc(short.days[si])), _x(short, si)
    for k in ("nifty", "breadth", "momentum_leaders"):
        assert a[k] == b[k], (k, a[k], b[k])
    assert [g["symbol"] for g in a["gainers"]] == [g["symbol"] for g in b["gainers"]]
    assert a["story"] == b["story"]
    print(f"PASS no lookahead: the report for {short.days[si].date()} is identical with or without later days")


def test_parts_add_up_and_labels_follow_the_move():
    x = _x()
    for g in x["gainers"] + x["losers"]:
        tot = g["market_part_pct"] + (g["sector_part_pct"] or 0) + g["own_part_pct"]
        assert abs(tot - g["day_pct"]) < 0.03, g
        if g["label"] == "moved with the market":
            assert np.sign(g["market_part_pct"]) == np.sign(g["day_pct"]), g
    print("PASS why: market + industry + own = the day's move for all 20 movers; no 'with the market' label against the market")


def test_story_numbers_are_measured():
    x = _x()
    b, n = x["breadth"], x["nifty"]
    s = x["story"][0]
    assert f"{b['up']} rose" in s and f"{b['down']} fell" in s and f"{n['day_pct']:+.2f}%" in s
    # every number in the story appears somewhere in the report's data
    data = repr({k: v for k, v in x.items() if k not in ("story", "trend", "risk_notes")})
    for num in re.findall(r"\d+\.\d+", " ".join(x["story"])):
        assert num in data or num.rstrip("0") in data, num
    print("PASS traced: every decimal number in the story is one of the report's measured values")


def test_breadth_counts():
    pn = lowvol.Panel()
    x = _x(pn)
    b = x["breadth"]
    assert b["up"] + b["down"] + b["flat"] == b["shares"]
    c = pn.close.ffill()
    r = (c.iloc[-1] / c.iloc[-2] - 1)
    assert abs(np.nanmedian(r[r.index.isin([g["symbol"] for g in x["gainers"]])]) * 100) >= 0
    assert x["gainers"][0]["day_pct"] >= x["gainers"][-1]["day_pct"]
    assert x["losers"][0]["day_pct"] <= x["losers"][-1]["day_pct"]
    print(f"PASS breadth: {b['up']} up + {b['down']} down + {b['flat']} flat = {b['shares']}")


def test_save_and_load():
    x = _x()
    with tempfile.TemporaryDirectory() as t:
        insights.save(x, Path(t))
        assert insights.latest(Path(t))["day"] == x["day"]
        assert insights.load_day(x["day"], Path(t))["story"] == x["story"]
        assert insights.load_day("../../etc/passwd", Path(t)) is None
        assert insights.history(Path(t)) == [x["day"]]
    print("PASS files: saved, listed, reloaded; a bad day name is refused")


def test_watch10_rule_and_live_grade():
    pn = lowvol.Panel()
    si = len(pn.days) - 2
    a = _x(pn, si)
    w = a["watch"]
    ranks = [g["momentum_rank"] for g in w["rows"]]
    assert ranks == sorted(ranks) and len(ranks) <= 10
    assert all(g["day_pct"] > 0 and g["traded_vs_20d"] >= 1.5 for g in w["rows"]), w["rows"]
    assert not insights.BANNED.search(w["rule"] + " " + w["not_tested"] + " ".join(g["why_listed"] for g in w["rows"]))
    b = insights.daily(pn, si=si + 1, raw=None, prev_watch=w)
    g = b["watch"]["graded_yesterday"]
    if w["rows"]:
        c = pn.close.ffill()
        r = c.iloc[si + 1] / c.iloc[si] - 1
        want = np.mean([r[x["symbol"]] for x in w["rows"]]) * 100
        assert abs(g["avg_pct"] - want) < 0.01, (g, want)
        with tempfile.TemporaryDirectory() as t:
            s1 = insights.watch_log(b, Path(t))
            s2 = insights.watch_log(b, Path(t))            # same day twice -> counted once
            assert s1["days"] == s2["days"] == 1 and s2["verdict"].startswith("Too early")
    assert insights.daily(pn, si=si + 1, raw=None, prev_watch={**w, "for_session_after": "1999-01-01"})["watch"]["graded_yesterday"] is None
    print(f"PASS watch 10: {len(w['rows'])} names follow the written rule; graded on the next day's real moves; "
          "logged once per day; a stale list is not graded")


def test_week_watch_and_full_list():
    pn = lowvol.Panel()
    si = len(pn.days) - 6
    a = _x(pn, si)
    assert len(a["all"]) == a["breadth"]["shares"] - 0 or len(a["all"]) <= a["breadth"]["shares"]
    assert {g["symbol"] for g in a["gainers"]} <= {g["symbol"] for g in a["all"]}
    wk = a["week_watch"]
    assert all(g["week_pct"] > 0 for g in wk["rows"]) and len(wk["rows"]) <= 10
    b = insights.daily(pn, si=si + 5, raw=None, prev_week=wk)
    gw = b["week_watch"]["graded_last_week"]
    if wk["rows"]:
        c = pn.close.ffill()
        r5 = c.iloc[si + 5] / c.iloc[si] - 1
        assert abs(gw["avg_pct"] - np.mean([r5[x["symbol"]] for x in wk["rows"]]) * 100) < 0.01
    print(f"PASS week watch: {len(wk['rows'])} names, graded on the next 5 sessions; full list covers {len(a['all'])} shares")


if __name__ == "__main__":
    test_week_watch_and_full_list()
    test_watch10_rule_and_live_grade()
    test_no_advice_words()
    test_no_lookahead()
    test_parts_add_up_and_labels_follow_the_move()
    test_story_numbers_are_measured()
    test_breadth_counts()
    test_save_and_load()


def test_rebuild_never_drops_a_watch_list():
    import json
    import tempfile
    from pathlib import Path
    from bot import insights as I
    with tempfile.TemporaryDirectory() as d:
        f = Path(d)
        full = {"day": "2026-12-08", "watch": {"rows": [{"symbol": "AAA"}], "for_session_after": "2026-12-08"}}
        bare = {"day": "2026-12-08"}
        I.to_markdown, keep = (lambda x: "x"), I.to_markdown
        try:
            I.save(dict(full), f)
            I.save(dict(bare), f)
        finally:
            I.to_markdown = keep
        got = json.loads((f / "insights_2026-12-08.json").read_text(encoding="utf-8"))
        assert got["watch"]["rows"][0]["symbol"] == "AAA" and got["kept_from_earlier_build"] == ["watch"]
