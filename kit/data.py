"""
kit/data.py - load whatever price data the organisers give us, and check it before trusting it.

Accepted layouts (detected automatically):
  1. a FOLDER of CSVs, one per asset (file name = asset name), each with Date/Open/High/Low/Close/Volume
  2. one LONG CSV: a date column, an asset column (symbol/ticker/asset/stock), and price columns
  3. one WIDE CSV: a date column and one column of closing prices per asset
  4. one CSV for a SINGLE asset with Date/Open/High/Low/Close/Volume
Column names are matched loosely ("Adj Close", "close_price", "DATE", "timestamp" all work).

If there is no Open column, the open is taken as the previous close (trading at the next open then
means trading at the price we last saw), and the notebook says so.

CODING IDEAS: pattern matching on column names, pivoting long data to wide, defensive checks.
STOCK IDEAS: adjusted vs raw prices, splits, stale prices, survivorship.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ALIASES = {
    "date": ["date", "datetime", "time", "timestamp", "day", "trade_date", "tradedate"],
    "asset": ["symbol", "ticker", "asset", "stock", "name", "instrument", "security", "code"],
    "open": ["open", "open_price", "openprice", "o"],
    "high": ["high", "high_price", "h"],
    "low": ["low", "low_price", "l"],
    "close": ["adj_close", "adjclose", "adjusted_close", "close", "close_price", "closeprice", "price", "last", "c"],
    "volume": ["volume", "vol", "qty", "quantity", "shares_traded", "v"],
}


def _norm(c: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_")


def _find(cols, key):
    normed = {_norm(c): c for c in cols}
    for a in ALIASES[key]:
        if a in normed:
            return normed[a]
    return None


@dataclass
class Panel:
    """Wide tables: one row per day, one column per asset. open/high/low may be None."""
    close: pd.DataFrame
    open: pd.DataFrame
    high: pd.DataFrame | None = None
    low: pd.DataFrame | None = None
    volume: pd.DataFrame | None = None
    notes: list = field(default_factory=list)
    universe: pd.DataFrame | None = None   # True where an asset may be bought that day (point-in-time list)

    @property
    def assets(self):
        return list(self.close.columns)

    @property
    def days(self):
        return self.close.index

    def without(self, names) -> "Panel":
        """A copy without some columns (e.g. an index like NIFTY that is a benchmark, not a stock)."""
        keep = [a for a in self.assets if a not in set(names)]
        sub = lambda df: None if df is None else df[keep]  # noqa: E731
        return Panel(self.close[keep], self.open[keep], sub(self.high), sub(self.low), sub(self.volume),
                     list(self.notes) + [f"removed {sorted(set(names) & set(self.assets))}"], sub(self.universe))

    def __repr__(self):
        d = self.days
        return (f"Panel({len(self.assets)} assets, {len(d)} days, {d[0].date()} to {d[-1].date()}"
                + (f"; notes: {len(self.notes)}" if self.notes else "") + ")")


def _one_frame(df: pd.DataFrame, name: str | None = None) -> dict:
    dc = _find(df.columns, "date")
    if dc is None:
        raise ValueError(f"No date column in {list(df.columns)[:10]}")
    df = df.copy()
    df[dc] = pd.to_datetime(df[dc], errors="coerce", dayfirst=False)
    df = df.dropna(subset=[dc]).sort_values(dc).drop_duplicates(dc, keep="last").set_index(dc)
    out = {}
    for k in ("open", "high", "low", "close", "volume"):
        c = _find(df.columns, k)
        if c is not None:
            out[k] = pd.to_numeric(df[c], errors="coerce").rename(name)
    if "close" not in out:
        raise ValueError(f"No close/price column in {list(df.columns)[:10]}")
    return out


def load(path) -> Panel:
    path = Path(path)
    parts = {}
    if path.is_dir():
        for f in sorted(path.glob("*.csv")):
            parts[f.stem] = _one_frame(pd.read_csv(f), f.stem)
        wide = {k: pd.DataFrame({a: p[k] for a, p in parts.items() if k in p}) for k in ("open", "high", "low", "close", "volume")}
    else:
        df = pd.read_csv(path)
        ac, dc = _find(df.columns, "asset"), _find(df.columns, "date")
        if ac is not None:                                            # long layout
            df[dc] = pd.to_datetime(df[dc], errors="coerce")
            wide = {}
            for k in ("open", "high", "low", "close", "volume"):
                c = _find(df.columns, k)
                if c is not None:
                    wide[k] = df.pivot_table(index=dc, columns=ac, values=c, aggfunc="last").sort_index()
        elif _find(df.columns, "close") is not None:                  # one asset
            one = _one_frame(df, path.stem)
            wide = {k: v.to_frame() for k, v in one.items()}
        else:                                                         # wide closes
            df[dc] = pd.to_datetime(df[dc], errors="coerce")
            df = df.dropna(subset=[dc]).set_index(dc).sort_index()
            wide = {"close": df.apply(pd.to_numeric, errors="coerce")}
    close = wide["close"].sort_index()
    close.index.name = "date"
    idx = close.index
    notes = []
    opn = wide.get("open")
    if opn is None or opn.empty:
        opn = close.shift(1)
        notes.append("No open prices: trades are filled at the previous close (stated in the results).")
    opn = opn.reindex(index=idx, columns=close.columns)
    get = lambda k: wide[k].reindex(index=idx, columns=close.columns) if k in wide and not wide[k].empty else None
    return Panel(close=close, open=opn, high=get("high"), low=get("low"), volume=get("volume"), notes=notes)


def check(p: Panel, jump: float = 0.40, stale_days: int = 10) -> pd.DataFrame:
    """One row per problem found. Nothing is changed: we decide what to do and say it in the notebook."""
    rows = []
    c = p.close
    for a in c.columns:
        s = c[a]
        first, last = s.first_valid_index(), s.last_valid_index()
        if first is None:
            rows.append((a, "no prices at all", "", ""))
            continue
        live = s.loc[first:last]
        miss = int(live.isna().sum())
        if miss:
            rows.append((a, "missing days inside its history", miss, f"{miss / len(live):.1%}"))
        bad = int((live <= 0).sum())
        if bad:
            rows.append((a, "zero or negative price", bad, ""))
        r = live.pct_change(fill_method=None)
        for d, x in r[r.abs() > jump].items():
            ratio = live.shift(1).loc[d] / live.loc[d] if live.loc[d] else np.nan
            hint = f"looks like a {round(ratio)}:1 split" if np.isfinite(ratio) and abs(ratio - round(ratio)) < 0.05 and round(ratio) >= 2 else ""
            rows.append((a, f"one-day move of {x:+.0%}", str(d.date()), hint))
        runs = (live.diff() != 0).cumsum()
        longest = int(live.groupby(runs).size().max())
        if longest >= stale_days:
            rows.append((a, "price unchanged for many days (stale?)", longest, ""))
        if first > c.index[0]:
            rows.append((a, "starts later than the data", str(first.date()), ""))
        if last < c.index[-1]:
            rows.append((a, "stops before the end (delisted?)", str(last.date()), "keep it: dropping it would hide losers"))
    if p.open is not None and p.high is not None and p.low is not None:
        bad = ((p.close > p.high * 1.0001) | (p.close < p.low * 0.9999)).sum().sum()
        if bad:
            rows.append(("(all)", "close outside the day's high-low range", int(bad), ""))
    return pd.DataFrame(rows, columns=["asset", "issue", "count_or_date", "note"])


def fix_split(p: Panel, asset: str, date, ratio: float) -> Panel:
    """Undo an UNADJUSTED split/bonus: divide every price of `asset` before `date` by `ratio`
    and multiply volume. ratio = price before / price after: 2 for a 2:1 split or a 1:1 bonus, 10 for 10:1.
    Only call this after checking the corporate action is real; check() only says 'looks like'."""
    d = pd.Timestamp(date)
    before = p.days < d
    out = Panel(p.close.copy(), p.open.copy(), None if p.high is None else p.high.copy(),
                None if p.low is None else p.low.copy(), None if p.volume is None else p.volume.copy(),
                list(p.notes) + [f"{asset}: prices before {d.date()} divided by {ratio:g} (split/bonus fix)"],
                p.universe)
    for df in (out.close, out.open, out.high, out.low):
        if df is not None:
            df.loc[before, asset] = df.loc[before, asset] / ratio
    if out.volume is not None:
        out.volume.loc[before, asset] = out.volume.loc[before, asset] * ratio
    return out


def top_liquid(p: Panel, n: int = 500, days: int = 63) -> Panel:
    """Point-in-time universe: at each month-end, the n assets with the most money traded on average
    over the previous `days` days (data up to that close only) may be bought until the next month-end.
    This is how an index or a fund really saw the market, and it keeps companies that later collapsed.
    Needs volume. Assets outside the list can still be SOLD; they just cannot be picked."""
    if p.volume is None:
        raise ValueError("top_liquid needs volume")
    value = (p.close * p.volume).rolling(days, min_periods=days // 2).mean()
    month_end = p.days.to_period("M")
    is_end = np.r_[month_end[:-1] != month_end[1:], True]
    rank = value[is_end].rank(axis=1, ascending=False, method="first")
    uni = (rank <= n).reindex(p.days).ffill().fillna(False).astype(bool)
    return Panel(p.close, p.open, p.high, p.low, p.volume,
                 list(p.notes) + [f"universe: top {n} by money traded ({days}-day average), re-ranked monthly"], uni)


NOT_A_SHARE = re.compile(r"BEES$|ETF|IETF|^LIQUID|GOLD|SILVER|NIFTY|SENSEX|^MON100|^MAFANG|^N100|^MOM\d|^HNG|"
                         r"BHARATBOND|EBBETF", re.I)


def load_nse_pit(pkl, etf_list=None, before="2026-12-01") -> Panel:
    """Our own NSE point-in-time panel (bot/pit.py -> data/pit/panel.pkl): every share that traded on NSE,
    including later-delisted ones, with corporate actions repaired. ETFs and index funds are removed."""
    d = pd.read_pickle(pkl)
    keep_days = d["close"].index < pd.Timestamp(before)
    etfs = set()
    if etf_list is not None and Path(etf_list).exists():
        e = pd.read_csv(etf_list)
        etfs = set(e.iloc[:, 0].astype(str).str.strip())
    cols = [c for c in d["close"].columns if c not in etfs and not NOT_A_SHARE.search(str(c))]
    close = d["close"].loc[keep_days, cols]
    close.index.name = "date"
    opn = d["open"].loc[keep_days, cols]
    vol = d["traded"].loc[keep_days, cols] / close          # adjusted shares, so close x volume = rupees
    return Panel(close, opn, None, None, vol,
                 [f"NSE point-in-time data: {len(cols)} shares (incl. later-delisted), "
                  f"{len(d['close'].columns) - len(cols)} ETFs/index funds removed"])
