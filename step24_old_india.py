"""
step24_old_india.py - build an Indian price panel for 1996-2013, years the bot has never seen.

SOURCE  : public copies of NSE's own daily files, one CSV per share (GitHub: PrasathRamR/Stock-Dashboard,
          plus shares missing there from vivekys/thinker, which keeps later failures such as SATYAMCOMP).
REPAIRS : the frozen rule of final/data_fix_rule.json: a -20% / +25% day is a bonus or split only if it
          matches a standard ratio, the price was at least Rs 10 and it does not come back within 10 days;
          other moves beyond +-50% are set to 0. One known real crash is kept: SATYAMCOMP, 7 Jan 2009.
LIMIT   : most companies that died before about 2019 are missing (survivorship bias). It flatters every
          rule on this data, so only the COMPARISON between rules is used, never the level.

    python step24_old_india.py SCRIP_FOLDER THINKER_FOLDER   -> data/pit/panel_old_india.pkl
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent / "data" / "pit" / "panel_old_india.pkl"
RATIOS = [1 / 2, 1 / 3, 2 / 3, 1 / 4, 3 / 4, 1 / 5, 1 / 10, 2.0, 5.0, 10.0]
KEEP_REAL = {("SATYAMCOMP", pd.Timestamp("2009-01-07"))}
END = "2013-12-31"


def one(args):
    path, sym = args
    cols = ["Date", "Series", "Prev Close", "Open", "Close", "Volume"]
    if not set(cols) <= set(pd.read_csv(path, nrows=0).columns):
        return None                                     # not an NSE daily file (counted in the report)
    d = pd.read_csv(path, usecols=cols)
    d["Date"] = pd.to_datetime(d["Date"], errors="coerce")
    d = d[(d["Series"].isin(["EQ", "BE"])) & (d["Date"] <= END) & (d["Close"] > 0)]
    d = d.dropna(subset=["Date"]).drop_duplicates("Date", keep="last").set_index("Date").sort_index()
    if len(d) < 60:
        return None
    c, prev = d["Close"], d["Prev Close"].where(d["Prev Close"] > 0)
    r = (c / prev.fillna(c.shift(1)) - 1).fillna(0.0)
    big = r[(r <= -0.20) | (r >= 0.25)]
    fixed = []
    for day, x in big.items():
        if (sym, day) in KEEP_REAL:
            fixed.append((sym, day.date(), x, x, "kept: known real crash"))
            continue
        i = c.index.get_loc(day)
        p0 = prev.iloc[i] if np.isfinite(prev.iloc[i]) else c.iloc[i - 1]
        back = bool(((c.iloc[i:i + 11] / p0 - 1).abs() <= 0.10).any())
        hit = [f for f in RATIOS if abs((1 + x) / f - 1) < 0.03]
        new, how = x, "kept: real move"
        if hit and p0 >= 10 and not back:
            new, how = (1 + x) / hit[0] - 1, "ratio repaired"
        elif not hit and abs(x) > 0.5:
            new, how = 0.0, "impossible: set to 0"
        r[day] = new
        fixed.append((sym, day.date(), x, new, how))
    adj = (1 + r).cumprod()
    adj = adj / adj.iloc[0] * c.iloc[0]
    o = d["Open"].where(d["Open"] > 0, c) * adj / c
    return sym, adj, o, c * d["Volume"], fixed


def main(scrip, thinker):
    a = {f.stem: f for f in Path(scrip).glob("*.csv")}
    b = {f.name[4:-10]: f for f in Path(thinker).glob("NSE:*_unadj.csv")}
    extra = {k: f for k, f in b.items() if k not in a}
    jobs = [(f, s) for s, f in sorted({**a, **extra}.items())]
    with ProcessPoolExecutor(4) as ex:
        res = [x for x in ex.map(one, jobs, chunksize=20) if x]
    close = pd.DataFrame({s: x for s, x, *_ in res}).sort_index()
    opn = pd.DataFrame({s: o for s, _, o, *_ in res}).reindex_like(close)
    traded = pd.DataFrame({s: t for s, _, _, t, _ in res}).reindex_like(close)
    busy = close.notna().sum(axis=1)
    odd = busy < 0.3 * busy.rolling(21, center=True, min_periods=5).median()      # stray half-empty days
    close, opn, traded = close[~odd], opn[~odd], traded[~odd]
    fix = pd.DataFrame([f for *_, fx in res for f in fx], columns=["symbol", "date", "raw", "used", "how"])
    fix.to_csv(OUT.with_name("old_india_repairs.csv"), index=False)
    pd.to_pickle({"open": opn, "close": close, "traded": traded}, OUT)
    ratio = close.max() / close.min()
    print(f"{close.shape[1]} shares ({len(extra)} from the second source), {len(close)} days, "
          f"{close.index[0].date()} to {close.index[-1].date()}, {int(odd.sum())} stray days dropped")
    print(fix["how"].value_counts().to_dict(), "| max/min above 1000x:", ratio[ratio > 1000].round(0).to_dict())


if __name__ == "__main__":
    main(*sys.argv[1:3])
