"""
kit/data.py - load whatever price data the organisers give us, and check it before trusting it.

Accepted layouts (detected automatically), as .csv, .xlsx or .zip:
  1. a FOLDER of files, or a workbook with one sheet per asset (name = asset), each with Date/Open/High/Low/Close/Volume
  2. one LONG table: a date column, an asset column (symbol/ticker/asset/stock), and price columns
  3. one WIDE table: a date column and one column of closing prices per asset
  4. one table for a SINGLE asset with Date/Open/High/Low/Close/Volume
  5. what yfinance writes (two header lines), and one file per field (open.csv, close.csv, volume.csv)
Column names are matched loosely ("Adj Close", "close_price", "DATE", "timestamp" all work). Dates may be written day first or month
first: the whole column decides, and the notebook prints how they were read. Commas in numbers are fine.

If there is no Open column, the open is taken as the previous close (trading at the next open then
means trading at the price we last saw), and the notebook says so.

CODING IDEAS: pattern matching on column names, pivoting long data to wide, defensive checks.
STOCK IDEAS: adjusted vs raw prices, splits, stale prices, survivorship.
"""
from __future__ import annotations

import csv
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ALIASES = {
    "date": ["date", "datetime", "time", "timestamp", "day", "trade_date", "tradedate"],
    "asset": ["symbol", "ticker", "asset", "stock", "name", "instrument", "security", "code", "company", "stock_name", "symbol_name", "tckrsymb"],
    "open": ["open", "open_price", "openprice", "o"],
    "high": ["high", "high_price", "h"],
    "low": ["low", "low_price", "l"],
    "close": ["adj_close", "adjclose", "adjusted_close", "close", "close_price", "closeprice", "closing_price", "price", "last", "ltp", "c"],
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


DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y", "%d-%b-%Y", "%d-%B-%Y", "%b-%d-%Y", "%B-%d-%Y", "%d-%m-%y", "%m-%d-%y", "%d-%b-%y")
FIELDS = ("open", "high", "low", "close", "volume")
SHEETS = (".xlsx", ".xlsm", ".xls")


def _dates(col: pd.Series, notes: list | None = None) -> pd.Series:
    """Dates in any usual writing. Whether the day or the month comes first is decided once, from the WHOLE column: guessing it row by
    row turns 03-04-2015 into March and loses 13-04-2015. Raises when more than one date in twenty cannot be read."""
    if pd.api.types.is_datetime64_any_dtype(col):
        return pd.Series(pd.DatetimeIndex(col).tz_localize(None).normalize(), col.index)
    code, seen = pd.factorize(col.astype(str).str.strip().where(col.notna(), ""))              # long tables repeat every date: read each once
    t = pd.Series(seen, dtype=object).astype(str).str.replace(r"\.0$", "", regex=True).str.replace(r"[T ]\d{1,2}:\d{2}.*$", "", regex=True)
    t = t.where(~t.str.lower().isin(["", "nan", "nat", "none"]))
    if t.isna().all():
        raise ValueError("The date column is empty")
    back = lambda d: pd.Series(d.to_numpy()[code], col.index)  # noqa: E731
    if t.dropna().str.fullmatch(r"\d+").all():
        x = pd.to_numeric(t)
        m = x.median()
        if 19000101 <= m <= 21001231:
            return back(pd.to_datetime(t, format="%Y%m%d", errors="coerce"))
        if 20000 <= m <= 80000:                                            # Excel's day numbers
            return back(pd.Timestamp("1899-12-30") + pd.to_timedelta(x, unit="D"))
        return back(pd.to_datetime(x, unit="ms" if m > 1e11 else "s", errors="coerce").dt.normalize())
    t = t.str.replace(r"[\s/.,_-]+", "-", regex=True)
    best = None
    for f in DATE_FORMATS:
        d = pd.to_datetime(t, format=f, errors="coerce")
        if d.notna().any():                                                # most dates read, then fewest weekends, then the calmest order
            score = (int(d.notna().sum()), -int((d.dt.dayofweek > 4).sum()), -float(d.dropna().diff().abs().dt.days.sum()))
            if best is None or score > best[0]:
                best = (score, f, d)
    lines = np.bincount(code, minlength=len(t))
    lost = t[t.notna() & (best[2].isna() if best else True)]
    n, full = int(lines[lost.index].sum()), int(lines[t.notna()].sum())
    if best is None or n > 0.05 * full:
        raise ValueError(f"Cannot read {n} of {full} dates, for example {seen[lost.index[0]]!r}")
    if notes is not None:
        if best[1] in ("%d-%m-%Y", "%m-%d-%Y", "%d-%m-%y", "%m-%d-%y") and not any(x.startswith("Dates read as") for x in notes):
            i = best[2].first_valid_index()
            notes.append(f"Dates read as {'day-month-year' if best[1].startswith('%d') else 'month-day-year'}: {seen[i]} is {best[2][i]:%d %B %Y}.")
        if len(lost):
            notes.append(f"{n} line(s) without a readable date left out, for example {seen[lost.index[0]]!r}.")
    return back(best[2])


def _numbers(col: pd.Series) -> pd.Series:
    """1,234.50 and Rs 1,234 and 3.2M are numbers too."""
    if pd.api.types.is_numeric_dtype(col):
        return col.astype(float)
    t = col.astype(str).str.replace(r"[,\s'₹$€£]|^(?:Rs\.?|INR)", "", regex=True)
    unit = t.str[-1:].str.upper().map({"K": 1e3, "M": 1e6, "B": 1e9}).fillna(1.0)
    return pd.to_numeric(t.where(unit == 1, t.str[:-1]), errors="coerce") * unit


def _start(rows: list[list]) -> int:
    """The line with the column names: the first one with a date column in it, below any title lines."""
    for i, r in enumerate(rows):
        if len(r) > 1 and _find([x for x in r if isinstance(x, str)], "date") is not None:
            return i
    return 0


def _tables(path: Path) -> dict:
    """{name: table} of one file. A workbook gives one table per sheet."""
    double = lambda r: len(r) > 1 and {str(x[0]).strip().lower() for x in r[:2] if x} == {"price", "ticker"}  # noqa: E731
    if path.suffix.lower() in SHEETS:
        out = {}
        for k, d in pd.read_excel(path, sheet_name=None, header=None).items():
            d = d.dropna(how="all").dropna(axis=1, how="all")
            if len(d) < 2:
                continue
            head = d.head(15).values.tolist()
            if double(head):
                t = d.iloc[2:].reset_index(drop=True)
                t.columns = pd.MultiIndex.from_arrays(d.iloc[:2].ffill(axis=1).values.tolist())
            else:
                i = _start(head)
                t = d.iloc[i + 1:].reset_index(drop=True)
                t.columns = [x if isinstance(x, str) and x.strip() else (f"Unnamed: {j}" if pd.isna(x) else str(x)) for j, x in enumerate(d.iloc[i])]
            out[str(k)] = t.infer_objects()
        return out if len(out) != 1 else {path.stem: next(iter(out.values()))}
    for enc in ("utf-8-sig", "cp1252"):
        try:
            with open(path, encoding=enc, newline="") as f:
                lines = [x for x in (f.readline() for _ in range(15)) if x.strip()]
                f.read()                                                   # the whole file must be readable in this encoding
            break
        except UnicodeDecodeError:
            continue
    sep = max(",;\t|", key=lambda q: sum(x.count(q) for x in lines))
    rows = list(csv.reader(lines, delimiter=sep))
    if double(rows):                                                       # as written by yfinance: prices on one line, tickers on the next
        t = pd.read_csv(path, sep=sep, header=[0, 1], encoding=enc)
        return {path.stem: t[t.iloc[:, 0].astype(str).str.strip().str.lower() != "date"].reset_index(drop=True)}
    return {path.stem: pd.read_csv(path, sep=sep, skiprows=_start(rows), encoding=enc, skipinitialspace=True)}


def _date_column(df: pd.DataFrame):
    c = _find(df.columns, "date")
    if c is None:                                                          # a table saved with a nameless first column of dates
        try:
            _dates(df.iloc[:, 0].head(200))
            c = df.columns[0]
        except (ValueError, TypeError):
            raise ValueError(f"No date column in {list(df.columns)[:10]}") from None
    return c


def _wide(df: pd.DataFrame, name: str, notes: list) -> dict:
    """One table in any layout -> {"close": days x assets, "open": ...}"""
    if isinstance(df.columns, pd.MultiIndex):                              # yfinance: (Price, Ticker) or (Ticker, Price)
        day = _dates(df.iloc[:, 0], notes)
        d = df.iloc[:, 1:]
        k = 0 if str(df.columns[0][0]).strip().lower() == "price" else 1    # which of the two lines holds Open, Close...
        out = {}
        for key in FIELDS:
            c = _find(d.columns.get_level_values(k), key)
            if c is not None:
                w = d.loc[:, d.columns.get_level_values(k) == c]
                out[key] = w.set_axis(w.columns.get_level_values(1 - k), axis=1).apply(_numbers).set_axis(day)
        return {q: _tidy(w) for q, w in out.items()}
    dc, ac = _date_column(df), _find(df.columns, "asset")
    known = sum(_find(df.columns, k) is not None for k in FIELDS)
    prices = _find(df.columns, "close") is not None and (known >= 0.3 * df.shape[1] or df.shape[1] <= 4)     # else C, V or LOW are tickers
    df = df.assign(**{dc: _dates(df[dc], notes)}).dropna(subset=[dc])
    if ac is not None and prices:                                          # long: one line per day and asset
        df = df.dropna(subset=[ac])
        df[ac] = df[ac].astype(str).str.strip()
        out = {}
        for key in FIELDS:
            c = _find(df.columns, key)
            if c is not None:
                out[key] = df.assign(_x=_numbers(df[c])).pivot_table(index=dc, columns=ac, values="_x", aggfunc="last")
        return {q: _tidy(w) for q, w in out.items()}
    df = df.set_index(dc)
    if prices:                                                             # one asset
        return {k: _tidy(_numbers(df[c]).to_frame(name)) for k in FIELDS if (c := _find(df.columns, k)) is not None}
    return {"close": _tidy(df.apply(_numbers).dropna(axis=1, how="all"))}  # one column of closes per asset


def _tidy(w: pd.DataFrame) -> pd.DataFrame:
    w = w[w.index.notna()].sort_index(kind="stable")
    w = w[~w.index.duplicated(keep="last")]
    w.columns = [str(c).strip() for c in w.columns]
    return w


def load(path) -> Panel:
    path, notes, tmp = Path(path), [], None
    if path.suffix.lower() == ".zip":
        tmp = tempfile.TemporaryDirectory()
        with zipfile.ZipFile(path) as z:
            z.extractall(tmp.name)
        path = Path(tmp.name)
    files = [path] if path.is_file() else sorted(f for f in path.rglob("*") if f.suffix.lower() in (".csv", ".txt", *SHEETS) and not f.name.startswith(("~$", ".", "__")))
    if not files:
        raise ValueError(f"No .csv or Excel file in {path}")
    parts, skipped = {}, []
    for f in files:
        for name, df in _tables(f).items():
            try:
                parts[name] = _wide(df, name, notes)
            except ValueError as e:
                if len(files) == 1 and not f.suffix.lower() in SHEETS:
                    raise
                skipped.append(f"{name} ({e})")
    if tmp:
        tmp.cleanup()
    if not parts:
        raise ValueError("No table with dates and prices found: " + "; ".join(skipped[:3]))
    if skipped:
        notes.append(f"Not used: {'; '.join(skipped[:5])}")
    by_field = {_norm(k): v for k, v in parts.items()}
    if len(parts) > 1 and set(by_field) <= set(FIELDS) and "close" in by_field:         # open.csv, close.csv, volume.csv
        wide = {k: v["close"] for k, v in by_field.items()}
    else:
        wide = {}
        for k in FIELDS:
            w = [p[k] for p in parts.values() if k in p]
            if w:
                t = pd.concat(w, axis=1).sort_index()
                wide[k] = t.loc[:, ~t.columns.duplicated()]
    close = wide["close"].sort_index()
    close.index.name = "date"
    idx = close.index
    opn = wide.get("open")
    if opn is None or opn.empty:
        opn = close.shift(1)
        notes.append("No open prices: trades are filled at the previous close (stated in the results).")
    opn = opn.reindex(index=idx, columns=close.columns)
    quiet = ~(opn > 0).any(axis=1) & (close.ffill().diff().abs().sum(axis=1) == 0)          # nobody has an opening price and no close moved: a holiday row
    if len(quiet):
        quiet.iloc[0] = False
    if 0 < quiet.sum() < len(quiet) / 2:
        notes.append(f"{int(quiet.sum())} days on which nothing was traded were left out (holiday rows), the first on {quiet.idxmax().date()}.")
        close, opn, idx = close[~quiet], opn[~quiet], idx[~quiet]
    get = lambda k: wide[k].reindex(index=idx, columns=close.columns) if k in wide and not wide[k].empty else None  # noqa: E731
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
