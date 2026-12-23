"""
step26_us_data.py - the honest US test data: every S&P 500 member on every day, including the companies that died.

Source: github.com/Johnbrick123/sp500-data (public; CRSP, Yahoo, Tiingo, Wiki prices, nightly). Prices include dividends.
It writes three SEPARATE tables, so that the practice loop cannot even load the exam years:

  old       trade 1973-03 to 2000-12   exam      (prices from 1968)
  practice  trade 2001-03 to 2020-10   practice  (years this project already looked at)
  recent    trade 2020-11 to 2026-12   exam      (prices from 2015)

Fills: before 1995 there are no opening prices, so every trade in every table is filled at the NEXT day's CLOSE, a full
day after the decision. No fill on days the source marks as "not a trade". A share that stops trading (takeover,
bankruptcy) can be sold at its last price from the next day on; the money is then free at the next decision.

  python -I step26_us_data.py FOLDER     FOLDER = prices.parquet, membership_intervals.parquet, no_trade_days.csv
Quality checks only. No strategy runs here.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/dl/sp")
OUT = Path(__file__).resolve().parent / "data/us26"
SETS = {"old": ("1968-01-01", "1973-03-01", "2000-12-31"), "practice": ("1995-01-01", "2001-03-01", "2020-10-31"),
        "recent": ("2015-01-01", "2020-11-01", "2026-12-31")}


def build(px, iv, dead, first, last):
    days = pd.DatetimeIndex(sorted(px.loc[(px.ticker == "IBM") & px.date.between(first, last), "date"]))
    member = {}
    for t, a, b in iv.itertuples(index=False):
        x = (days >= a) & ((days < b) if pd.notna(b) else True)
        member[t] = member.get(t, False) | x
    names = sorted(t for t, x in member.items() if x.any())
    q = px[px.ticker.isin(names) & px.date.between(first, last)]
    c = q.pivot(index="date", columns="ticker", values="adj_close").reindex(index=days, columns=names)
    c = c.where(c > 0)
    ratio = (q.adj_close / q.close).where(q.close > 0)
    o = q.assign(o=q.open * ratio).pivot(index="date", columns="ticker", values="o").reindex(index=days, columns=names)
    uni = pd.DataFrame(member, index=days)[names] & c.notna()
    x = c.to_numpy(copy=True)
    d = dead[dead.ticker.isin(names)]
    d = d[d.date.isin(days)]
    x[days.get_indexer(d.date), c.columns.get_indexer(d.ticker)] = np.nan
    fill = pd.DataFrame(x, days, names)
    o = o.where(o > 0).where(fill.notna())
    ended = c.apply(pd.Series.last_valid_index)
    gone = ended[ended < days[-1]]
    for t, e in gone.items():
        i = days.get_loc(e) + 1
        fill.iloc[i:, fill.columns.get_loc(t)] = c.at[e, t]                       # last price, for selling only
        o.iloc[i:, o.columns.get_loc(t)] = c.at[e, t]
    return {"close": c, "fill": fill, "open": o, "universe": uni, "ended": gone}


def quality(name, d, start):
    c, u = d["close"].loc[start:], d["universe"].loc[start:]
    r = d["close"].pct_change(fill_method=None).loc[start:].where(u)
    x = r.to_numpy()[u.to_numpy()]
    m = r.mean(axis=1)
    big = r.stack()
    big = big[big.abs() > 0.6]
    print(f"{name}: {c.shape[1]} companies, trade {c.index[0].date()} to {c.index[-1].date()}, members a day {u.sum(axis=1).min()}-{u.sum(axis=1).max()}, "
          f"stopped trading {len(d['ended'])}")
    print(f"  moves beyond 25%: {(np.abs(x) > .25).mean() * 1e4:.2f} per 10,000; beyond 60%: {len(big)}; missing {np.isnan(x).mean():.5f}; "
          f"no opening price: {d['open'].loc[start:].isna().to_numpy()[u.to_numpy()].mean():.3f}")
    return m, big


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    px = pd.read_parquet(SRC / "prices.parquet", columns=["date", "ticker", "open", "close", "adj_close"])
    px["date"] = pd.to_datetime(px.date)
    iv = pd.read_parquet(SRC / "membership_intervals.parquet")
    dead = pd.read_csv(SRC / "no_trade_days.csv", parse_dates=["date"])
    spy = px[px.ticker == "SPY"].set_index("date").adj_close.sort_index()
    spy.to_pickle(OUT / "spy.pkl")
    for s, (first, start, last) in SETS.items():
        d = build(px, iv, dead, first, last)
        m, big = quality(s, d, start)
        print(big.sort_values().round(2).to_string() if len(big) < 40 else big.describe().to_string())
        b = spy.pct_change().reindex(m.index)
        if b.notna().sum() > 500:
            print("  average member vs SPY, daily correlation:", round(m.corr(b), 3))
        pd.to_pickle(d, OUT / f"{s}.pkl")
