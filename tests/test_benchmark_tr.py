"""
tests/test_benchmark_tr.py - the total-return comparison reads NSE-style CSVs, refuses thin data,
and computes the same numbers as the frozen exam for the exam's own columns.
Run: python -m tests.test_benchmark_tr
"""
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from bot import benchmark_tr as bt


def _tri_csv(folder, start="2014-12-01", end="2026-12-05", growth=0.12, name="NIFTY 50 TRI"):
    d = pd.bdate_range(start, end)
    v = 10_000 * (1 + growth) ** (np.arange(len(d)) / 252)
    df = pd.DataFrame({"Index Name": name, "Date": d.strftime("%d %b %Y"),
                       "Total Returns Index": [f"{x:,.2f}" for x in v]})
    f = Path(folder) / "nifty50_tri.csv"
    df.to_csv(f, index=False)
    return f


def test_reads_nse_format_and_compares():
    with tempfile.TemporaryDirectory() as t:
        tri = bt.load_tri(_tri_csv(t))
        res = bt.compare(tri, "nifty50_tri")
    ex = res["windows"]["exam 2015-2021"]
    assert ex["status"] == "ok"
    assert abs(ex["nifty50_tri"]["cagr_pct"] - 12.0) < 1.0, ex["nifty50_tri"]
    assert abs(ex["mom"]["cagr_pct"] - 18.63) < 0.05 and ex["mom"]["sharpe"] == 0.84, ex["mom"]   # frozen exam
    assert ex["nifty50_tri"]["worst_fall_pct"] == 0.0
    print(f"PASS TRI: NSE-style CSV read (commas, '01 Jan 2015' dates); mom {ex['mom']['cagr_pct']}% "
          f"vs a 12% index -> {ex['mom_minus_index_pct_a_year']} points")


def test_refuses_thin_data():
    with tempfile.TemporaryDirectory() as t:
        tri = bt.load_tri(_tri_csv(t, start="2020-01-01"))
    res = bt.compare(tri, "x")
    assert res["windows"]["exam 2015-2021"]["status"].startswith("not enough")
    print("PASS TRI: an index that starts in 2020 is refused for the 2015 window, not stretched")


def test_bad_columns_and_missing_folder():
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "bad.csv"
        pd.DataFrame({"when": ["2015-01-01"], "price": [1]}).to_csv(f, index=False)
        try:
            bt.load_tri(f)
            raise AssertionError("should refuse")
        except ValueError as e:
            assert "Total Returns" in str(e)
        miss = bt.run_all(Path(t) / "nothing")
    assert miss[0]["status"] == "missing" and "niftyindices" in miss[0]["reason"]
    print("PASS TRI: wrong columns refused with a clear message; no file -> says where to get one")


if __name__ == "__main__":
    test_reads_nse_format_and_compares()
    test_refuses_thin_data()
    test_bad_columns_and_missing_folder()
