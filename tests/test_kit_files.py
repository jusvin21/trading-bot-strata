"""
tests/test_kit_files.py - the organisers may write their file in any usual way. The kit must read the same prices from all of them,
or stop with an error, and never lose days quietly.
Run: python -m tests.test_kit_files
"""
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from kit.data import load

DAYS = pd.bdate_range("2015-01-01", "2016-12-30")
RNG = np.random.default_rng(0)
CLOSE = pd.DataFrame(1500 * np.exp(np.cumsum(RNG.normal(3e-4, .015, (len(DAYS), 4)), 0)), DAYS, ["TCS", "INFY", "SBIN", "C"]).round(2)
OPEN = (CLOSE.shift(1).bfill() * 1.001).round(2)
VOLUME = pd.DataFrame(RNG.integers(100_000, 9_000_000, CLOSE.shape), DAYS, CLOSE.columns)


def same(path, names=tuple(CLOSE.columns), with_open=False, volume=False):
    p = load(path)
    assert list(p.days) == list(DAYS), (len(p.days), p.days[:2], p.days[-1])
    assert np.allclose(p.close[list(names)], CLOSE[list(names)], rtol=1e-6)
    if with_open:
        assert np.allclose(p.open[list(names)], OPEN[list(names)], rtol=1e-6)
    if volume:
        assert np.allclose(p.volume[list(names)], VOLUME[list(names)], rtol=0.01)
    return p


def one(a, date="%Y-%m-%d"):
    return pd.DataFrame({"Date": DAYS.strftime(date), "Open": OPEN[a].to_numpy(), "High": (CLOSE[a] * 1.01).to_numpy(), "Low": (CLOSE[a] * .99).to_numpy(),
                         "Close": CLOSE[a].to_numpy(), "Volume": VOLUME[a].to_numpy()})


def test_every_way_to_write_a_date():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "wide.csv"
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d.%m.%Y", "%d-%b-%Y", "%d-%b-%y", "%d %B %Y", "%b %d, %Y", "%d/%m/%y", "%Y%m%d",
                    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT00:00:00+05:30", "%d-%m-%Y %H:%M"):
            CLOSE.set_axis(DAYS.strftime(fmt)).rename_axis("Date").to_csv(f)
            p = same(f)
            if fmt in ("%d-%m-%Y", "%m/%d/%Y"):
                assert any(("day-month-year" if fmt[1] == "d" else "month-day-year") in n for n in p.notes), p.notes
        CLOSE[::-1].rename_axis("Date").to_csv(f)                          # newest first
        same(f)
        CLOSE.to_csv(f)                                                    # the date column has no name
        same(f)
        CLOSE.set_axis((DAYS - pd.Timestamp("1899-12-30")).days).rename_axis("Date").to_csv(f)            # Excel's day numbers
        same(f)
    print("PASS files: 17 ways to write the dates give the same prices")


def test_layouts():
    long = pd.concat([one(a, "%d-%m-%Y").assign(Symbol=a) for a in CLOSE], ignore_index=True)
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        long.to_csv(d / "long.csv", index=False)
        same(d / "long.csv", with_open=True, volume=True)
        long.to_csv(d / "semicolon.csv", index=False, sep=";")
        same(d / "semicolon.csv", with_open=True)
        (d / "titled.csv").write_text("Beat the Market, data set\nSource: organisers\n\n" + long.to_csv(index=False), encoding="utf-8")
        same(d / "titled.csv", with_open=True)
        many = d / "many"
        many.mkdir()
        for a in CLOSE:
            one(a, "%d-%b-%Y").to_csv(many / f"{a}.csv", index=False)
        same(many, with_open=True, volume=True)
        with zipfile.ZipFile(d / "all.zip", "w") as z:
            for a in CLOSE:
                z.write(many / f"{a}.csv", f"data/{a}.csv")
        same(d / "all.zip", with_open=True)
        nse = one("TCS", "%d-%b-%Y").rename(columns=lambda c: c.upper() + " ")
        nse["CLOSE "] = nse["CLOSE "].map("{:,.2f}".format)                # as NSE's own website writes it: "3,012.45"
        nse["VOLUME "] = nse["VOLUME "].map("{:,}".format)
        nse.insert(1, "series ", "EQ")
        nse.to_csv(d / "TCS.csv", index=False)
        same(d / "TCS.csv", names=("TCS",), volume=True)
        inv = pd.DataFrame({"Date": DAYS.strftime("%m/%d/%Y"), "Price": CLOSE["TCS"].map("{:,.2f}".format).to_numpy(), "Open": OPEN["TCS"].to_numpy(),
                            "Vol.": (VOLUME["TCS"] / 1e6).map("{:.2f}M".format).to_numpy(), "Change %": "0.1%"})
        inv.to_csv(d / "INV.csv", index=False)
        p = load(d / "INV.csv")
        assert np.allclose(p.close["INV"], CLOSE["TCS"]) and np.allclose(p.volume["INV"], VOLUME["TCS"], atol=6e3)
    print("PASS files: long, semicolon, title lines, folder, zip, NSE and Investing.com layouts")


def test_yfinance_and_one_file_per_field():
    both = pd.concat({"Close": CLOSE, "Open": OPEN, "Volume": VOLUME}, axis=1, names=["Price", "Ticker"]).rename_axis("Date")
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        both.to_csv(d / "yf.csv")
        same(d / "yf.csv", with_open=True, volume=True)
        both.swaplevel(axis=1).sort_index(axis=1).to_csv(d / "yf2.csv")
        same(d / "yf2.csv", with_open=True, volume=True)
        f = d / "fields"
        f.mkdir()
        for k, t in (("Close", CLOSE), ("Open", OPEN), ("Volume", VOLUME)):
            t.rename_axis("Date").to_csv(f / f"{k}.csv")
        same(f, with_open=True, volume=True)
    print("PASS files: yfinance's two header lines and one file per field")


def test_excel():
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        print("SKIP files: Excel needs openpyxl (pip install -r requirements.txt)")
        return
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        CLOSE.rename_axis("Date").to_excel(d / "wide.xlsx")                # real Excel dates
        same(d / "wide.xlsx")
        CLOSE.set_axis(DAYS.strftime("%d-%m-%Y")).rename_axis("Date").to_excel(d / "text.xlsx")            # dates typed as text
        same(d / "text.xlsx")
        with pd.ExcelWriter(d / "sheets.xlsx") as w:
            pd.DataFrame({"About": ["prices of four shares"]}).to_excel(w, sheet_name="Read me", index=False)
            for a in CLOSE:
                one(a).to_excel(w, sheet_name=a, index=False, startrow=2)
        same(d / "sheets.xlsx", with_open=True, volume=True)
    print("PASS files: Excel with one table, dates as text, and one sheet per share")


def test_it_stops_instead_of_guessing():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "bad.csv"
        x = CLOSE.set_axis(DAYS.strftime("%d-%m-%Y")).rename_axis("Date").reset_index()
        x.loc[x.index % 10 == 0, "Date"] = "some day"
        x.to_csv(f, index=False)
        try:
            load(f)
        except ValueError as e:
            assert "Cannot read" in str(e), e
        else:
            raise AssertionError("a file with a tenth of its dates broken was accepted")
        x = CLOSE.rename_axis("Date").reset_index().astype(object)
        x.loc[len(x)] = ["Source: organisers", None, None, None, None]     # one footer line is fine, and is reported
        x.to_csv(f, index=False)
        assert any("left out" in n for n in same(f).notes)
    print("PASS files: broken dates raise an error, a footer line is left out and reported")


def test_holiday_rows_are_left_out(tmp_path):
    """Yahoo writes a line for some holidays: yesterday's close and no opening price. Orders for that day would be lost."""
    d = pd.bdate_range("2020-01-01", periods=60)
    rng = np.random.default_rng(0)
    rows = []
    for a in ("AAA", "BBB"):
        c = 100 * np.exp(np.cumsum(rng.normal(0, .01, 60)))
        o = c * .999
        for i, day in enumerate(d):
            hol = i in (20, 41)
            rows.append((day.strftime("%Y-%m-%d"), a, "" if hol else round(o[i], 2), round(c[i - 1] if hol else c[i], 2)))
    f = tmp_path / "long.csv"
    pd.DataFrame(rows, columns=["Date", "Symbol", "Open", "Close"]).to_csv(f, index=False)
    p = load(f)
    assert len(p.days) == 58 and d[20] not in p.days and any("holiday rows" in n for n in p.notes)
    x = pd.read_csv(f)
    x.loc[x.Date == d[30].strftime("%Y-%m-%d"), "Open"] = np.nan                               # no open, but the price moved: a gap in the file, the day stays
    x.to_csv(f, index=False)
    assert d[30] in load(f).days


if __name__ == "__main__":
    test_every_way_to_write_a_date()
    test_layouts()
    test_yfinance_and_one_file_per_field()
    test_excel()
    test_it_stops_instead_of_guessing()
