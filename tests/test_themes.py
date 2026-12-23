"""
tests/test_themes.py - sector / PSU / bank indices and gold-silver ETFs: moves computed from NSE's
own daily files, groups taken from the index's own name, no advice words.
Run: python -m tests.test_themes
"""
import numpy as np
import pandas as pd

from bot import insights, themes

DAYS = list(pd.bdate_range("2026-11-02", periods=22))
NAMES = ["NIFTY 50", "NIFTY BANK", "NIFTY FINANCIAL SERVICES", "NIFTY PSU BANK", "NIFTY PSE", "NIFTY IT",
         "NIFTY METAL", "INDIA VIX", "NIFTY MIDCAP 100"]
DRIFT = {"NIFTY PSU BANK": -0.01, "NIFTY FINANCIAL SERVICES": 0.006, "NIFTY IT": 0.0002}   # a real index never closes flat to the paisa for a month


def idx(d):
    k = DAYS.index(d)
    return pd.DataFrame({"Close": [1000 * (1 + DRIFT.get(n, 0.001)) ** k for n in NAMES]}, index=NAMES)


def bhav(d):
    k = DAYS.index(d)
    return pd.DataFrame({"Close": [60 * 1.004 ** k, 90 * 0.998 ** k, 500.0, 70 * 1.01 ** k],
                         "Volume": [1e6, 5e5, 1e5, 2e6]}, index=["GOLDBEES", "SILVERBEES", "RELIANCE", "GOLDIETF"])


def test_moves_groups_and_words():
    t = themes.build(DAYS, index_reader=idx, bhav_reader=bhav)
    ix = {x["name"]: x for x in t["indices"]}
    assert ix["NIFTY PSU BANK"]["group"] == "PSU / government" and ix["NIFTY PSE"]["group"] == "PSU / government"
    assert ix["NIFTY FINANCIAL SERVICES"]["group"] == "Banks and finance"
    assert ix["INDIA VIX"]["group"] == "Volatility" and ix["NIFTY IT"]["group"] == "Sector"
    assert abs(ix["NIFTY PSU BANK"]["week_pct"] - ((0.99 ** 5) - 1) * 100) < 0.01
    assert abs(ix["NIFTY FINANCIAL SERVICES"]["month_pct"] - ((1.006 ** 21) - 1) * 100) < 0.01      # 21 sessions, as in the Nifty line
    gold = [x for x in t["etfs"] if x["group"] == "Gold ETFs"]
    assert gold[0]["name"] == "GOLDIETF" and "RELIANCE" not in [x["name"] for x in t["etfs"]]   # most traded first
    assert any("PSU BANK" in l for l in t["lines"]) and any("Gold ETFs" in l for l in t["lines"])
    assert "PSU BANK" in t["lines"][1]                    # weakest over 5 sessions
    assert not [l for l in t["lines"] if insights.BANNED.search(l)]
    print("PASS themes: PSU, banks/finance, sectors, VIX and gold/silver ETFs measured from NSE files; "
          "falling PSU banks and rising gold named; no advice words")


def test_missing_files():
    assert themes.build(DAYS, index_reader=lambda d: None, bhav_reader=lambda d: None) is None
    print("PASS themes: no NSE files -> no section (nothing invented)")


if __name__ == "__main__":
    test_moves_groups_and_words()
    test_missing_files()


def test_missing_or_stale_index_close_is_not_a_zero_day():
    import pandas as pd
    from bot import themes
    days = pd.bdate_range("2026-11-02", periods=21)
    good = pd.Series(range(100, 121), index=days, dtype=float)
    stale = good.copy(); stale.iloc[-1] = stale.iloc[-2]
    gone = good.copy(); gone.iloc[-1] = float("nan")
    mv = themes._moves(pd.DataFrame({"GOOD": good, "STALE": stale, "GONE": gone}), stale_check=True)
    assert abs(mv.loc["GOOD", "day_pct"] - (120 / 119 - 1) * 100) < 1e-9
    assert pd.isna(mv.loc["STALE", "day_pct"]) and pd.isna(mv.loc["GONE", "day_pct"])
