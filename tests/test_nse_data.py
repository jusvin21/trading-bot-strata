"""
tests/test_nse_data.py - NSE file parsing and the safe merge rules, with small hand-made files.
Run: python -m tests.test_nse_data   (no internet needed)
"""
import io
import zipfile

import pandas as pd

from bot.nse_data import _explain_adjusted, file_date, merge_day, parse_bhavcopy, parse_index_close

FULL = b"""SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER
RELIANCE, EQ, 27-Nov-2026, 1500.00, 1502.00, 1520.00, 1495.50, 1510.00, 1511.20, 1508.1, 5000000, 75405.0, 120000, 2500000, 50.00
RELIANCE, BL, 27-Nov-2026, 1500.00, 1505.00, 1505.00, 1505.00, 1505.00, 1505.00, 1505.0, 1000, 15.0, 1, -, -
TCS, EQ, 27-Nov-2026, 3200.00, 3210.00, 3250.00, 3190.00, 3240.00, 3241.00, 3230.0, 900000, 29070.0, 50000, 600000, 66.67
"""

UDIFF_CSV = b"""TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,XpryDt,FininstrmActlXpryDt,StrkPric,OptnTp,FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,UndrlygPric,SttlmPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd,SsnId,NewBrdLotQty,Rmks,Rsvd1,Rsvd2,Rsvd3,Rsvd4
2026-11-27,2026-11-27,CM,NSE,STK,2885,INE002A01018,RELIANCE,EQ,,,,,RELIANCE INDUSTRIES LTD,1502.00,1520.00,1495.50,1511.20,1510.00,1500.00,,1511.20,,,5000000,7540500000,120000,F1,1,,,,,
"""

INDEX = b"""Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,Closing Index Value,Points Change,Change(%),Volume,Turnover (Rs. Cr.),P/E,P/B,Div Yield
Nifty 50,27-11-2026,25700.10,25800.00,25600.00,25611.95,-276.40,-1.07,300000000,25000.00,22.1,3.5,1.2
Nifty Bank,27-11-2026,58000.00,58200.00,57700.00,57800.00,-100.00,-0.17,100000000,9000.00,15.0,2.4,0.9
"""


def test_formats():
    a = parse_bhavcopy(FULL)
    assert list(a.index) == ["RELIANCE", "TCS"], a.index        # BL (block) series dropped
    assert a.loc["RELIANCE", "Close"] == 1511.20 and a.loc["TCS", "deliv_pct"] == 66.67
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("BhavCopy_NSE_CM_0_0_0_20261127_F_0000.csv", UDIFF_CSV)
    b = parse_bhavcopy(buf.getvalue())
    for c in ("Open", "High", "Low", "Close", "prev_close", "Volume"):
        assert a.loc["RELIANCE", c] == b.loc["RELIANCE", c], c
    i = parse_index_close(INDEX)
    assert i.loc["NIFTY 50", "Close"] == 25611.95
    print("PASS formats: old full bhavcopy, new zipped UDiFF and index file give the same numbers")


def saved(closes, start="2026-11-23"):
    idx = pd.bdate_range(start, periods=len(closes))
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": 1}, index=idx)


def test_merge_rules():
    s = saved([1490.0, 1495.0, 1498.0, 1500.0])             # 23-26 Nov
    row = parse_bhavcopy(FULL).loc["RELIANCE"]               # 27 Nov, prev close 1500
    day = pd.Timestamp("2026-11-27")
    new, st, _ = merge_day(s, day, row)
    assert st == "filled" and new.index[-1] == day and new["Close"].iloc[-1] == 1511.20, st
    _, st, _ = merge_day(new, day, row)
    assert st == "match", st
    bad = row.copy(); bad["Close"] = 1600.0
    _, st, note = merge_day(new, day, bad)
    assert st == "mismatch" and "large gap" in note, (st, note)
    split = row.copy(); split["prev_close"] = 750.0          # 1:1 bonus: NSE halves the previous close
    _, st, note = merge_day(s, day, split)
    assert st == "corporate_action", st
    print("PASS merge: fills a missing day, matches, flags a 6% gap, refuses a split/bonus day")


def test_holiday_and_adjusted():
    # NSE answered a request for 24 Nov (a holiday) with the 23 Nov file: the date INSIDE decides
    from datetime import date
    assert file_date(parse_bhavcopy(FULL)) == date(2026, 11, 27)
    assert file_date(parse_index_close(INDEX)) == date(2026, 11, 27)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("x.csv", UDIFF_CSV)
    assert file_date(parse_bhavcopy(buf.getvalue())) == date(2026, 11, 27)
    # TECHM-style: NSE exactly 2x the saved close every day = Yahoo adjusted for a bonus, not an error
    rep = {"mismatch": [f"TECHM 2026-11-{d}: NSE close {2 * p:.2f} vs saved {p:.2f} (+100.00%), large gap: check this day"
                        for d, p in (("18", 875.0), ("19", 861.5), ("20", 873.1))]
           + ["INFY 2026-11-20: NSE close 1500.00 vs saved 1450.00 (+3.45%), large gap: check this day"]}
    adj = _explain_adjusted(rep, {})
    assert len(adj) == 1 and adj[0].startswith("TECHM") and len(rep["mismatch"]) == 1, (adj, rep)
    print("PASS dates: the date printed inside each file is read (so a holiday reply is refused); a steady 2x gap is explained as a split/bonus")


def test_a_late_file_is_not_a_holiday_forever(tmp_path, monkeypatch):
    """At 7 PM NSE may still answer with yesterday's file. That note must be checked once more on a later
    day; a note confirmed on a later day is final and asks NSE nothing."""
    import os
    from datetime import date, datetime
    from bot import nse_data
    thu, fri, asked = date(2026, 11, 26), date(2026, 11, 27), []
    answer = {"file": FULL.replace(b"27-Nov-2026", b"26-Nov-2026")}
    monkeypatch.setattr(nse_data, "RAW_DIR", tmp_path)
    monkeypatch.setattr(nse_data, "_get", lambda u: asked.append(u) or answer["file"])
    note = tmp_path / "holiday_20261127.txt"
    stamp = lambda day: os.utime(note, (datetime(2026, 11, day, 19).timestamp(),) * 2)

    assert nse_data.fetch_day(fri, log=str, with_index=False) == (None, None) and note.exists()
    stamp(27)
    assert nse_data.holiday_note(fri) == note and nse_data.holiday_note(fri, settled=True) is None
    asked.clear()
    assert nse_data.fetch_day(fri, log=str, with_index=False) == (None, None) and asked      # a real holiday: asked again...
    stamp(30)
    asked.clear()
    assert nse_data.fetch_day(fri, log=str, with_index=False) == (None, None) and not asked  # ...and then never more

    stamp(27)
    answer["file"] = FULL                                                                    # it was only late
    stocks, _ = nse_data.fetch_day(fri, log=str, with_index=False)
    assert list(stocks.index) == ["RELIANCE", "TCS"]
    assert not note.exists() and (tmp_path / "bhav_20261127.bin").exists() and nse_data.holiday_note(thu) is None


if __name__ == "__main__":
    test_formats()
    test_merge_rules()
    test_holiday_and_adjusted()
    print("ALL NSE DATA TESTS PASSED")
