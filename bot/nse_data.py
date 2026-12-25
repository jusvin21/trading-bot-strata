"""
bot/nse_data.py - NSE's own end-of-day files (day 11). Free, official, one file per day.

WHY: until now every price came from Yahoo Finance through yfinance, an unofficial library.
Yahoo can lag (its Nifty was a day behind on 30 Nov 2026), skip days, or silently change.
NSE publishes the exchange's own numbers every evening:

  1. The "bhavcopy" (Hindi bhav = price): every stock's open, high, low, close, volume,
     and how many shares were actually taken for delivery.
        https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv
        (newer format, same numbers: .../content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip)
  2. Every index's close (Nifty 50, Bank Nifty...):
        https://nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv

HOW WE USE THEM (Yahoo stays as the backup and the long history):
  - CROSS-CHECK: for each recent day, compare NSE's close with the saved close. A difference
    of more than 0.5% is written to data/cache/nse_check.json and shown in the app.
  - FILL GAPS: if NSE has a day the saved file is missing (Yahoo lagging), add NSE's candle.
  - NEVER FAKE A CRASH: NSE prices are RAW. On a split or bonus day the raw price halves
    (or worse) although nobody lost money; Yahoo's history is ADJUSTED for that. So a gap is
    filled only when NSE's "previous close" matches our last close (no corporate action that
    day). Otherwise the day is left for Yahoo, which adjusts it, and the check says why.

CODING IDEAS: HTTP downloads with headers, zip files in memory, flexible column names,
caching raw files on disk, merging time series safely.
STOCK IDEAS: bhavcopy, raw vs adjusted prices, corporate actions (split, bonus), delivery %.
"""
from __future__ import annotations

import io
import json
import time
import zipfile
from datetime import date, datetime, timedelta

import pandas as pd

import config
from bot.data_layer import OHLCV, clean, get_universe, load, save

RAW_DIR = config.DATA_DIR / "nse"           # raw daily files, kept so we never download twice
CHECK_FILE = config.DATA_DIR / "cache" / "nse_check.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/126.0 Safari/537.36",
           "Accept": "text/csv,application/zip,*/*", "Referer": "https://www.nseindia.com/"}

BHAV_URLS = [
    "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{dmy}.csv",
    "https://archives.nseindia.com/products/content/sec_bhavdata_full_{dmy}.csv",
    "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip",
    # the old "cm" bhavcopy (NSE stopped it in July 2024; older days are still in the archive)
    "https://nsearchives.nseindia.com/content/historical/EQUITIES/{yyyy}/{mon}/cm{dd}{mon}{yyyy}bhav.csv.zip",
    "https://archives.nseindia.com/content/historical/EQUITIES/{yyyy}/{mon}/cm{dd}{mon}{yyyy}bhav.csv.zip",
]
INDEX_URLS = ["https://nsearchives.nseindia.com/content/indices/ind_close_all_{dmy}.csv",
              "https://archives.nseindia.com/content/indices/ind_close_all_{dmy}.csv"]

# The two bhavcopy formats name the same thing differently. Upper-case, spaces removed.
ALIASES = {
    "symbol": ["SYMBOL", "TCKRSYMB"], "series": ["SERIES", "SCTYSRS"],
    "Open": ["OPEN_PRICE", "OPEN", "OPNPRIC"], "High": ["HIGH_PRICE", "HIGH", "HGHPRIC"],
    "Low": ["LOW_PRICE", "LOW", "LWPRIC"], "Close": ["CLOSE_PRICE", "CLOSE", "CLSPRIC"],
    "prev_close": ["PREV_CLOSE", "PREVCLOSE", "PRVSCLSGPRIC"],
    "Volume": ["TTL_TRD_QNTY", "TOTTRDQTY", "TTLTRADGVOL"],
    "deliv_pct": ["DELIV_PER"],
    "trade_date": ["DATE1", "TRADDT", "TIMESTAMP"],
}


def _get(url: str, timeout: int = 20) -> bytes | None:
    import requests
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout)
        if r.status_code == 200 and len(r.content) > 200:
            return r.content
    except Exception:
        pass
    return None


def parse_bhavcopy(raw: bytes, series: tuple = ("EQ",)) -> pd.DataFrame:
    """Any NSE format -> one row per stock in `series`: symbol, OHLC, prev_close, Volume, deliv_pct.
    EQ = normal shares. BE = shares under trade-for-trade surveillance (often troubled companies:
    the point-in-time panel keeps them, because dropping them would hide exactly the losers)."""
    if raw[:2] == b"PK":                                  # a zip file: open the CSV inside
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            raw = z.read(z.namelist()[0])
    df = pd.read_csv(io.BytesIO(raw), dtype=str, skipinitialspace=True)
    df.columns = [c.strip().upper().replace(" ", "") for c in df.columns]
    out = {}
    for name, opts in ALIASES.items():
        col = next((c for c in opts if c in df.columns), None)
        if col is not None:
            out[name] = df[col].astype(str).str.strip()
    if "symbol" not in out or "Close" not in out:
        raise ValueError(f"Unknown bhavcopy format. Columns: {list(df.columns)[:12]}")
    t = pd.DataFrame(out)
    if "series" in t:
        t = t[t["series"].isin(series)]                  # normal shares only (not bonds, REITs, block deals...)
    for c in ("Open", "High", "Low", "Close", "prev_close", "Volume", "deliv_pct"):
        if c in t:
            t[c] = pd.to_numeric(t[c].replace({"-": None, "": None}), errors="coerce")
    return t.drop_duplicates("symbol").set_index("symbol")


def file_date(t: pd.DataFrame, col: str = "trade_date"):
    """The trading date printed INSIDE a file (None if the file has no date column).
    NSE sometimes answers a request for a holiday with the previous day's file, so the
    name we asked for is not proof of the date. The date inside the file is."""
    if col not in t.columns or t[col].dropna().empty:
        return None
    txt = t[col].dropna().astype(str).str.strip().iloc[0]
    iso = len(txt) >= 10 and txt[4] == "-"                 # 2026-11-27 (UDiFF) vs 27-Nov-2026 / 27-11-2026
    v = pd.to_datetime(txt, dayfirst=not iso, errors="coerce")
    return None if pd.isna(v) else v.date()


def parse_index_close(raw: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw), dtype=str, skipinitialspace=True)
    df.columns = [c.strip() for c in df.columns]
    df["Index Name"] = df["Index Name"].str.strip()
    t = pd.DataFrame({"Open": df["Open Index Value"], "High": df["High Index Value"],
                      "Low": df["Low Index Value"], "Close": df["Closing Index Value"],
                      "Volume": df.get("Volume", 0)})
    t.index = df["Index Name"].str.upper()
    t = t.apply(pd.to_numeric, errors="coerce")
    if "Index Date" in df.columns:
        t["trade_date"] = df["Index Date"].astype(str).str.strip().values
    return t


def holiday_note(d: date, settled: bool = False):
    """The saved note that NSE answered a request for `d` with an older file, or None.
    On the day itself NSE may only be late, so with settled=True a note written on `d` does not count yet."""
    f = RAW_DIR / f"holiday_{d:%Y%m%d}.txt"
    if not f.exists() or (settled and date.fromtimestamp(f.stat().st_mtime) <= d):
        return None
    return f


def fetch_day(d: date, log=None, with_index: bool = True, series: tuple = ("EQ",),
              pause: float = 0.3) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Stocks and indices for one day, from the disk cache or NSE. (None, None) on holidays.
    A file whose own date is not `d` is refused (that is how a holiday shows up) and not kept."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    dmy, ymd = d.strftime("%d%m%Y"), d.strftime("%Y%m%d")
    parts = {"dmy": dmy, "ymd": ymd, "dd": d.strftime("%d"), "mon": d.strftime("%b").upper(), "yyyy": d.strftime("%Y")}
    stocks = idx = None
    holiday = RAW_DIR / f"holiday_{ymd}.txt"
    if holiday_note(d, settled=True):        # a note written on the day itself is checked once more later
        return None, None
    f = RAW_DIR / f"bhav_{ymd}.bin"
    raw = f.read_bytes() if f.exists() else None
    fresh = raw is None
    if raw is None:
        for u in BHAV_URLS:
            raw = _get(u.format(**parts))
            if raw:
                break
            time.sleep(pause)
    if raw:
        try:
            stocks = parse_bhavcopy(raw, series)
        except Exception as e:                 # an HTML error page saved as a "file", etc.
            (log or print)(f"{d}: unreadable NSE file ({e}). Skipped.")
            return None, None
        inside = file_date(stocks)
        if inside is not None and inside != d:
            msg = f"NSE answered {d} with the file for {inside}: {d} was a holiday. Ignored."
            (log or print)(msg)
            holiday.write_text(msg, encoding="utf-8")
            if f.exists():
                f.rename(RAW_DIR / f"wrongdate_bhav_{ymd}.bin")   # kept for inspection, never read again
            return None, None
        if fresh:
            f.write_bytes(raw)
        if holiday.exists():                   # NSE was only late that evening: a trading day after all
            holiday.replace(RAW_DIR / f"late_{ymd}.txt")
    if not with_index:
        return stocks, None
    fi = RAW_DIR / f"index_{ymd}.csv"
    raw = fi.read_bytes() if fi.exists() else None
    fresh = raw is None
    if raw is None:
        for u in INDEX_URLS:
            raw = _get(u.format(dmy=dmy))
            if raw:
                break
    if raw:
        idx = parse_index_close(raw)
        inside = file_date(idx)
        if inside is not None and inside != d:
            idx = None
        elif fresh:
            fi.write_bytes(raw)
    return stocks, idx


def _weekdays_back(n: int, end: date | None = None) -> list[date]:
    d, out = end or date.today(), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return sorted(out)


def merge_day(saved: pd.DataFrame, day: pd.Timestamp, row: pd.Series, tol: float = 0.005):
    """Compare / fill ONE day for one symbol. Returns (new_saved, status, note)."""
    if day in saved.index:
        mine = float(saved.loc[day, "Close"])
        diff = row["Close"] / mine - 1 if mine else 0.0
        if abs(diff) <= tol:
            return saved, "match", None
        why = ("probably Yahoo lowering old prices after a dividend" if 0 < diff < 0.04
               else "large gap: check this day")
        return saved, "mismatch", f"NSE close {row['Close']:.2f} vs saved {mine:.2f} ({diff:+.2%}), {why}"
    before = saved[saved.index < day]
    if before.empty:
        return saved, "skip", "no history before this day"
    last = float(before["Close"].iloc[-1])
    prev = row.get("prev_close")
    if prev is None or pd.isna(prev) or abs(prev / last - 1) > tol:
        return saved, "corporate_action", (f"NSE previous close {prev} vs saved {last:.2f}: "
                                           f"possible split, bonus or adjustment. Left for Yahoo.")
    new = pd.DataFrame([{k: row[k] for k in OHLCV}], index=pd.DatetimeIndex([day], name=saved.index.name or "Date"))
    return clean(pd.concat([saved, new])), "filled", f"added {day.date()} from NSE"


def sync(days: int = 10, fill: bool = True, symbols: list[str] | None = None, log=print) -> dict:
    """Cross-check the last `days` weekdays against NSE, fill gaps, save a report."""
    symbols = symbols or [s for s in get_universe() if s not in config.EXCLUDE]
    report = {"checked_at": datetime.now().isoformat(timespec="seconds"), "days": [], "match": 0,
              "mismatch": [], "filled": [], "corporate_action": [], "missing_in_nse": [], "nse_days": 0}
    cache = {s: load(s) for s in symbols + [config.BENCHMARK]}
    changed = set()
    for d in _weekdays_back(days):
        stocks, idx = fetch_day(d, log=log)
        if stocks is None and idx is None:
            continue                                         # holiday, weekend file missing, or NSE unreachable
        report["nse_days"] += 1
        report["days"].append(str(d))
        day = pd.Timestamp(d)
        if stocks is not None:
            for s in symbols:
                df = cache[s]
                if df.empty:
                    continue
                if s not in stocks.index:
                    report["missing_in_nse"].append(f"{s} {d}")
                    continue
                new, st, note = merge_day(df, day, stocks.loc[s])
                if st == "match":
                    report["match"] += 1
                elif st in ("mismatch", "corporate_action"):
                    report[st].append(f"{s} {d}: {note}")
                elif st == "filled" and fill:
                    cache[s] = new
                    changed.add(s)
                    report["filled"].append(f"{s} {d}")
        if idx is not None and "NIFTY 50" in idx.index:
            r = idx.loc["NIFTY 50"]
            nf = cache[config.BENCHMARK]
            if not nf.empty:
                if day in nf.index:
                    diff = r["Close"] / float(nf.loc[day, "Close"]) - 1
                    if abs(diff) > 0.001:
                        report["mismatch"].append(f"Nifty 50 {d}: NSE {r['Close']:.2f} vs saved {float(nf.loc[day, 'Close']):.2f}")
                    else:
                        report["match"] += 1
                elif fill and day > nf.index[-1] - pd.Timedelta(days=30):
                    add = pd.DataFrame([{k: (r[k] if pd.notna(r[k]) else 0) for k in OHLCV}],
                                       index=pd.DatetimeIndex([day], name=nf.index.name or "Date"))
                    cache[config.BENCHMARK] = clean(pd.concat([nf, add]))
                    changed.add(config.BENCHMARK)
                    report["filled"].append(f"Nifty 50 {d}")
    for s in changed:
        save(s, cache[s])
    report["adjusted"] = _explain_adjusted(report, cache)
    report["ok"] = report["nse_days"] > 0 and not report["mismatch"]
    report["summary"] = (f"NSE files for {report['nse_days']} days. {report['match']} closes match, "
                         f"{len(report['mismatch'])} differ, {len(report['filled'])} gaps filled, "
                         f"{len(report['adjusted'])} explained by a split/bonus, "
                         f"{len(report['corporate_action'])} left for Yahoo (split/bonus).") \
        if report["nse_days"] else "Could not reach NSE (no internet, or NSE blocked the request). Yahoo data kept."
    CHECK_FILE.parent.mkdir(parents=True, exist_ok=True)
    CHECK_FILE.write_text(json.dumps(report, indent=1), encoding="utf-8")
    log(report["summary"])
    for line in report["mismatch"][:10] + report["corporate_action"][:10]:
        log("  " + line)
    return report


def _explain_adjusted(report: dict, cache: dict) -> list[str]:
    """If EVERY mismatch of a stock has the same NSE/saved ratio (e.g. exactly 2.00) and that
    ratio is far from 1, Yahoo has scaled the stock's older prices for a split or bonus.
    NSE's file shows raw prices, so this is expected, not an error. Moves those lines out of
    'mismatch' into 'adjusted'."""
    import re
    by = {}
    for line in report["mismatch"]:
        m = re.match(r"(\S+) (\d{4}-\d{2}-\d{2}): NSE close ([\d.]+) vs saved ([\d.]+)", line)
        if m:
            by.setdefault(m.group(1), []).append(float(m.group(3)) / float(m.group(4)))
    out = []
    for sym, ratios in by.items():
        r = sorted(ratios)
        if len(r) >= 2 and abs(r[0] - 1) > 0.2 and (r[-1] / r[0] - 1) < 0.005:
            report["mismatch"] = [x for x in report["mismatch"] if not x.startswith(sym + " ")]
            out.append(f"{sym}: NSE raw prices are {r[0]:.2f}x the saved ones on all {len(r)} days. "
                       f"Yahoo adjusted the history for a split/bonus. Not an error.")
    return out


def last_check() -> dict | None:
    return json.loads(CHECK_FILE.read_text(encoding="utf-8")) if CHECK_FILE.exists() else None


if __name__ == "__main__":       # python -m bot.nse_data
    sync()
