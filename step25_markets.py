"""
step25_markets.py - build the two exam markets from public daily files. Quality checks only: no strategy runs here.

  US      Microsoft Qlib's public Yahoo set, 2000 - Nov 2020 (github.com/SunsetWolf/qlib_dataset, v2)
          Only shares: symbols on the NASDAQ/NYSE/AMEX share lists, or ever in the S&P 500 / Nasdaq 100.
          Mostly companies that still traded in 2020, so the LEVEL of every return is too high.
  China   github.com/chenditc/investment_data, 2000 - Dec 2026, includes companies that were delisted.
          A share that opens 9.7% or more away from the last close is treated as locked: no fill that day.

  python step25_markets.py FOLDER     FOLDER/us/x = unzipped qlib_data_us_1d_latest.zip (450 MB), FOLDER/us/{nasdaq,nyse,amex}.json =
  *_full_tickers.json from github.com/rreichel3/US-Stock-Symbols, FOLDER/cn/x = unpacked qlib_bin.tar.gz (576 MB).
  The tables it writes (data/exam25/, 1.3 GB) are not copied to the laptop or GitHub.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

DL = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/dl")
OUT = Path(__file__).resolve().parent / "data/exam25"


def bins(root, cal, sym, fields):
    out = {}
    for f in fields:
        p = root / "features" / sym / f"{f}.day.bin"
        if not p.exists():
            return None
        a = np.fromfile(p, "<f4")
        s = int(a[0])
        x = np.full(len(cal), np.nan, "f4")
        x[s: s + len(a) - 1] = a[1: 1 + len(cal) - s]
        out[f] = x
    return out


def build(root, syms):
    cal = pd.to_datetime([x for x in (root / "calendars/day.txt").read_text().split()])
    rows = {}
    for s in syms:
        b = bins(root, cal, s, ("close", "open", "volume"))
        if b is not None:
            rows[s.upper()] = b
    t = {f: pd.DataFrame({k: v[f] for k, v in rows.items()}, index=cal).astype(float) for f in ("close", "open", "volume")}
    c, o, v = t["close"], t["open"], t["volume"]
    bad = ~(c > 0)
    c, o, v = c.mask(bad), o.where(o > 0).mask(bad), v.where(v > 0).mask(bad)
    return c, o, v


def repair(c, o, v, up, down):
    """A one-day move that cannot be real is a data error (missed split or bad print): treat that day as flat.
    Everything before it is rescaled, like bot/pit.py does for NSE. Returns the number of repairs."""
    last = c.ffill()
    r = c / last.shift(1)
    bad = (r > up) | (r < down)
    f = r.where(bad, 1.0).fillna(1.0)
    adj = f[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
    return c * adj, o * adj, v / adj, int(bad.to_numpy().sum())


def quality(name, c, o, v, fixes):
    m = (c * v).rolling(63, min_periods=31).mean().iloc[::63]
    top = m.rank(axis=1, ascending=False) <= 500
    r = c.ffill().pct_change()
    inn = top.reindex(c.index).ffill().fillna(False).astype(bool)
    x = r.where(inn).to_numpy()
    x = x[np.isfinite(x)]
    print(f"{name}: {c.shape[1]} shares, {len(c)} days {c.index[0].date()} to {c.index[-1].date()}, repaired moves {fixes}")
    print("  shares priced per year:", {int(y): int(g.iloc[-1]) for y, g in c.notna().sum(axis=1).groupby(c.index.year)})
    print("  in the top 500: share of days with a move beyond 25%:", round(float((np.abs(x) > .25).mean()) * 1e4, 2), "per 10,000;",
          "open missing:", round(float(o.isna().to_numpy()[inn.to_numpy() & c.notna().to_numpy()].mean()), 4),
          "; stopped trading before the last year:", int((c.apply(pd.Series.last_valid_index) < c.index[-1] - pd.Timedelta(days=365)).sum()))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    us = DL / "us/x"
    listed = {d["symbol"].strip().upper() for e in ("nasdaq", "nyse", "amex") for d in json.loads((DL / f"us/{e}.json").read_text())
              if d.get("sector") and "ETF" not in d["name"].upper() and "FUND" not in d["name"].upper()}
    index = {l.split()[0].upper() for f in ("sp500", "nasdaq100") for l in (us / f"instruments/{f}.txt").read_text().splitlines() if l}
    have = sorted(p.name for p in (us / "features").iterdir())
    c, o, v = build(us, [s for s in have if s.upper() in listed | index])
    c, o, v, n = repair(c, o, v, 3.0, 0.25)
    quality("US", c, o, v, n)
    pd.to_pickle({"close": c, "open": o, "volume": v}, OUT / "us.pkl")

    cn = DL / "cn/x/qlib_bin"
    have = sorted(p.name for p in (cn / "features").iterdir() if p.name[:3] in ("sh6", "sz0", "sz3"))
    c, o, v = build(cn, have)
    c, o, v, n = repair(c, o, v, 2.0, 0.5)
    lock = (o / c.ffill().shift(1) - 1).abs() >= 0.097
    print("China: opens locked at the price limit:", int(lock.to_numpy().sum()))
    o = o.mask(lock)
    quality("China", c, o, v, n)
    pd.to_pickle({"close": c, "open": o, "volume": v}, OUT / "china.pkl")
