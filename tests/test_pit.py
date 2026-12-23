"""
tests/test_pit.py - the point-in-time panel, on hand-made NSE files (no internet needed).
Run: python -m tests.test_pit

We write fake daily bhavcopies for ~400 real trading days and check four promises:
  1. a 1:1 bonus does not look like a -50% crash (NSE's previous close is RAW: the ratio is divided out),
     a demerger is corrected from Yahoo's adjusted prices, and a real -28% crash is kept
  2. a company that is delisted half-way is still in the universe BEFORE it disappears
  3. an index fund (NIFTYBEES) never enters the contest
  4. a "holiday" file that really contains the previous day is ignored
"""
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

import config
from bot import lowvol, nse_data, pit

HEAD = "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n"
OLD_CM = b"""SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,
RELIANCE,EQ,2500.0,2520.0,2490.0,2510.0,2511.0,2495.0,1000000,2510000000.0,02-JAN-2023,90000,INE002A01018,
"""


def make_files(raw_dir: Path):
    nifty = pd.read_csv(config.DAILY_DIR / "IDX_NSEI.csv", index_col="Date", parse_dates=True)
    days = nifty.loc["2023-01-01":"2024-08-31"].index
    rng = np.random.default_rng(3)
    syms = [f"S{i:02d}" for i in range(30)] + ["BONUSCO", "GONECO", "NIFTYBEES", "TRACKCO", "DEMERCO", "CRASHCO"]
    vols = {s: 0.006 + 0.0008 * i for i, s in enumerate(syms)}
    price = {s: 100.0 for s in syms}
    nret = nifty["Close"].pct_change().reindex(days).fillna(0).to_numpy()
    bonus_day, gone_day = days[200], days[330]
    yahoo, demer, shift, crash = [], [None], [1.0], [None]
    true_bonus_ret = None
    for k, d in enumerate(days):
        lines = []
        for s in syms:
            if s == "GONECO" and d >= gone_day:
                continue                                       # delisted: simply stops appearing
            r = nret[k] if s == "NIFTYBEES" else nret[k] + rng.normal(0, 0.0005) if s == "TRACKCO" else rng.normal(0, vols[s])
            prev = price[s]
            new = prev * (1 + r)
            shown_prev = prev * shift[0] if (s == "DEMERCO" and d > bonus_day) else prev
            if s == "BONUSCO" and d == bonus_day:              # 1:1 bonus: raw price halves and
                new = new / 2                                  # NSE's previous close stays RAW (as on TECHM)
                true_bonus_ret = r
            if s == "DEMERCO":                                 # Yahoo keeps the value-adjusted path
                yahoo.append((d, new))
                if d == bonus_day:
                    new = new * 0.63                           # demerger: 37% of value moves to a new share
                    demer[0] = r
                    shift[0] = 0.63
                new = new if d <= bonus_day else new * shift[0]
            if s == "CRASHCO" and d == bonus_day:              # a real crash: no Yahoo, no ratio match
                new = prev * 0.72
                crash[0] = -0.28
            price[s] = new if s != "DEMERCO" else (new / shift[0] if d >= bonus_day else new)
            series = "BE" if s == "S05" else "EQ"
            lines.append(f"{s}, {series}, {d:%d-%b-%Y}, {shown_prev:.4f}, {new:.4f}, {new:.4f}, {new:.4f}, {new:.4f}, "
                         f"{new:.4f}, {new:.4f}, {30000000 if s == 'GONECO' else 5000000}, 1, 1, 1, 50\n")
        (raw_dir / f"bhav_{d:%Y%m%d}.bin").write_text(HEAD + "".join(lines))
    # a 'holiday' saved by the old code: the file for days[10] stored again under a weekend date
    fake = days[10] + pd.Timedelta(days=(5 - days[10].weekday()) % 7 or 7)
    (raw_dir / f"bhav_{fake:%Y%m%d}.bin").write_bytes((raw_dir / f"bhav_{days[10]:%Y%m%d}.bin").read_bytes())
    pd.DataFrame(yahoo, columns=["Date", "Close"]).set_index("Date").to_csv(raw_dir / "pit" / "yahoo" / "DEMERCO.csv")
    return days, bonus_day, gone_day, true_bonus_ret, demer[0]


def test_old_cm_format():
    t = nse_data.parse_bhavcopy(OLD_CM)
    assert t.loc["RELIANCE", "Close"] == 2510.0 and t.loc["RELIANCE", "prev_close"] == 2495.0
    assert str(nse_data.file_date(t)) == "2023-01-02"
    print("PASS old format: the pre-July-2024 'cm' bhavcopy is read, including its date")


def test_panel():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        old = (nse_data.RAW_DIR, pit.PIT_DIR, pit.PANEL, pit.ETF_LIST, pit.YAHOO_DIR, pit.ACTIONS)
        nse_data.RAW_DIR, pit.PIT_DIR, pit.PANEL, pit.ETF_LIST = tmp, tmp / "pit", tmp / "pit" / "panel.pkl", tmp / "pit" / "etf.csv"
        pit.YAHOO_DIR, pit.ACTIONS = tmp / "pit" / "yahoo", tmp / "pit" / "actions.csv"
        pit.YAHOO_DIR.mkdir(parents=True)
        try:
            days, bonus_day, gone_day, true_r, demer_r = make_files(tmp)
            p = pit.build_panel(log=lambda *a: None, refresh=True)
            assert p["days"] == len(days), (p["days"], len(days))     # the fake holiday file was ignored
            c = p["close"]["BONUSCO"]
            got = c.loc[bonus_day] / c.shift(1).loc[bonus_day] - 1
            assert abs(got - true_r) < 1e-4, (got, true_r)
            dc = p["close"]["DEMERCO"]
            dgot = dc.loc[bonus_day] / dc.shift(1).loc[bonus_day] - 1
            assert abs(dgot - demer_r) < 1e-3, (dgot, demer_r)               # Yahoo's adjusted move used
            cc = p["close"]["CRASHCO"]
            cgot = cc.loc[bonus_day] / cc.shift(1).loc[bonus_day] - 1
            assert abs(cgot + 0.28) < 1e-3, cgot                             # the real crash is kept
            after = dc.pct_change().loc[bonus_day:].iloc[1:]
            assert after.abs().max() < 0.2, after.abs().max()                # no fake moves after the demerger
            a = pd.read_csv(pit.ACTIONS)
            hows = dict(zip(a["symbol"], a["how"]))
            assert hows["BONUSCO"].startswith("ratio") and hows["DEMERCO"] == "yahoo adjusted" and hows["CRASHCO"].startswith("kept")
            pn = pit.PitPanel(rank_limit=25)
            assert "NIFTYBEES" not in pn.close.columns and "S05" in pn.close.columns
            pn.top = 5
            months, syms = lowvol.build(pn)
            assert months, "no months built"
            before = [m for m in months if m["exit"] <= gone_day]
            after = [m for m in months if m["entry"] > gone_day]
            col = list(syms).index("GONECO")
            assert before and all(col in m["idx"] for m in before), "delisted company missing before it left"
            assert all(col not in m["idx"] for m in after), "delisted company still eligible after it left"
            assert all(len(m["idx"]) <= 25 for m in months)
            tc = list(syms).index("TRACKCO")                  # an index fund with an innocent name
            assert all(tc not in m["idx"] for m in months), "index look-alike entered the contest"
            print(f"PASS panel: bonus day return {got:+.4f} (true {true_r:+.4f}, not -50%), demerger fixed from Yahoo ({dgot:+.4f}), real -28% crash kept, "
                  f"delisted company eligible in {len(before)} months before it left, index fund excluded by name and by its 0.95+ link to the Nifty, "
                  f"holiday duplicate ignored, top-25 limit kept")
        finally:
            nse_data.RAW_DIR, pit.PIT_DIR, pit.PANEL, pit.ETF_LIST, pit.YAHOO_DIR, pit.ACTIONS = old


if __name__ == "__main__":
    test_old_cm_format()
    test_panel()
    print("ALL POINT-IN-TIME TESTS PASSED")
