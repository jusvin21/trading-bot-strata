"""
bot/data_layer.py - downloads, cleans, saves and checks price data.

Everything else in the bot (strategies, backtests, paper broker) reads prices
through this file, so if the data is wrong, everything is wrong. That is why
this is step 1.

CODING IDEAS USED HERE
- functions: each job (download, clean, save, load, check) is its own function
- try / except: the internet fails sometimes; we catch the error instead of crashing
- pandas DataFrame: a table with a date index and columns Open/High/Low/Close/Volume
- pathlib: building file paths that work on Windows

STOCK IDEAS USED HERE
- OHLCV candles, tickers (.NS = NSE), adjusted prices (splits and bonuses),
  trading holidays, and why zero-volume days are suspicious
"""
from __future__ import annotations

import io
import time

import pandas as pd
import requests

import config

OHLCV = ["Open", "High", "Low", "Close", "Volume"]


# ---------------------------------------------------------------- universe
def get_universe(refresh: bool = False) -> list[str]:
    """Return the list of NSE symbols we trade, e.g. ['RELIANCE', 'TCS', ...].

    Order of preference: saved file -> download from NSE -> fallback list.
    """
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)

    if config.UNIVERSE_FILE.exists() and not refresh:
        df = pd.read_csv(config.UNIVERSE_FILE)
        return df["Symbol"].tolist()

    headers = {"User-Agent": "Mozilla/5.0"}  # NSE blocks requests without one
    for url in config.NIFTY50_URLS:
        try:
            r = requests.get(url, headers=headers, timeout=15)
            r.raise_for_status()
            df = pd.read_csv(io.StringIO(r.text))
            df.columns = [c.strip() for c in df.columns]
            if "Symbol" in df.columns and len(df) >= 40:
                df.to_csv(config.UNIVERSE_FILE, index=False)
                print(f"Downloaded Nifty 50 list ({len(df)} stocks) from {url}")
                return df["Symbol"].tolist()
        except Exception as e:  # any network or parsing problem
            print(f"Could not get list from {url}: {e}")

    print("Using the built-in fallback list of 10 large stocks.")
    return list(config.FALLBACK_SYMBOLS)


def to_yahoo(symbol: str) -> str:
    """NSE symbol -> Yahoo ticker. RELIANCE -> RELIANCE.NS, M&M -> M&M.NS."""
    if symbol.startswith("^") or symbol.endswith((".NS", ".BO")):
        return symbol
    return f"{symbol}.NS"


# ---------------------------------------------------------------- download
def download(symbol: str, period: str, interval: str = "1d") -> pd.DataFrame:
    """Download OHLCV candles for one symbol from Yahoo Finance."""
    import yfinance as yf  # imported here so the rest of the file works without it

    raw = yf.download(
        to_yahoo(symbol),
        period=period,
        interval=interval,
        auto_adjust=True,   # adjust old prices for splits/bonuses so charts don't jump
        progress=False,
        threads=False,
    )
    return clean(raw)


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Make every price table look the same, whatever yfinance returned."""
    if df is None or df.empty:
        return pd.DataFrame(columns=OHLCV)

    # Newer yfinance returns two header rows (Price, Ticker). Keep only the first.
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df[[c for c in OHLCV if c in df.columns]].copy()
    df.index = pd.to_datetime(df.index)
    if df.index.tz is not None:                     # intraday data has time zones
        df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
    df.index.name = "Date"

    df = df[~df.index.duplicated(keep="last")]      # remove repeated candles
    df = df.dropna(subset=["Close"])                # remove empty rows
    df = df.sort_index()
    return df


# ---------------------------------------------------------------- save/load
def _path(symbol: str, intraday: bool):
    folder = config.INTRADAY_DIR if intraday else config.DAILY_DIR
    folder.mkdir(parents=True, exist_ok=True)
    safe = symbol.replace("^", "IDX_").replace("&", "and")  # file-name safe
    return folder / f"{safe}.csv"


def save(symbol: str, df: pd.DataFrame, intraday: bool = False) -> None:
    df.to_csv(_path(symbol, intraday))


def load(symbol: str, intraday: bool = False) -> pd.DataFrame:
    """Read saved candles. Returns an empty table if we never downloaded it."""
    p = _path(symbol, intraday)
    if not p.exists():
        return pd.DataFrame(columns=OHLCV)
    return pd.read_csv(p, index_col="Date", parse_dates=True)


def update(symbol: str, intraday: bool = False) -> pd.DataFrame:
    """Download fresh candles and merge them with what we already saved.

    Merging means old history is kept even after Yahoo stops serving it
    (important for 15-minute data, which Yahoo keeps for only ~60 days).
    """
    if intraday:
        new = download(symbol, config.INTRADAY_PERIOD, config.INTRADAY_INTERVAL)
    else:
        new = download(symbol, config.DAILY_PERIOD, "1d")

    old = load(symbol, intraday)
    merged = clean(pd.concat([old, new])) if not old.empty else new
    if not merged.empty:
        save(symbol, merged, intraday)
    return merged


# ---------------------------------------------------------------- quality
def check(symbol: str, df: pd.DataFrame) -> list[str]:
    """Return a list of warnings about suspicious data. Empty list = looks fine."""
    problems = []
    if df.empty:
        return [f"{symbol}: no data"]

    bad_hl = (df["High"] < df["Low"]).sum()
    if bad_hl:
        problems.append(f"{symbol}: {bad_hl} candles where High < Low")

    outside = ((df["Close"] > df["High"] * 1.001) | (df["Close"] < df["Low"] * 0.999)).sum()
    if outside:
        problems.append(f"{symbol}: {outside} candles where Close is outside High-Low")

    zero_vol = (df["Volume"] == 0).sum()
    if zero_vol and not symbol.startswith("^"):   # index has no volume, that's normal
        problems.append(f"{symbol}: {zero_vol} candles with zero volume")

    moves = df["Close"].pct_change().abs()
    big = moves[moves > config.MAX_DAILY_MOVE]
    for day, mv in big.items():
        problems.append(f"{symbol}: {mv:.0%} move on {day.date()} (check for split or news)")

    # Gaps: more than 7 calendar days between daily candles = missing data
    gaps = df.index.to_series().diff().dt.days
    for day, g in gaps[gaps > 7].items():
        problems.append(f"{symbol}: {int(g)}-day gap before {day.date()}")

    return problems


def update_all(intraday: bool = False, pause: float = 0.5) -> dict:
    """Update every stock in the universe plus the benchmark. Returns a summary."""
    symbols = get_universe() + [config.BENCHMARK]
    summary = {"ok": [], "failed": [], "warnings": []}
    for i, sym in enumerate(symbols, 1):
        try:
            df = update(sym, intraday)
            if df.empty:
                summary["failed"].append(sym)
                print(f"[{i}/{len(symbols)}] {sym}: FAILED (no data)")
                continue
            warns = [] if intraday else check(sym, df)
            summary["warnings"].extend(warns)
            summary["ok"].append(sym)
            print(f"[{i}/{len(symbols)}] {sym}: {len(df)} candles, "
                  f"{df.index[0].date()} to {df.index[-1].date()}")
        except Exception as e:
            summary["failed"].append(sym)
            print(f"[{i}/{len(symbols)}] {sym}: FAILED ({e})")
        time.sleep(pause)   # be polite to Yahoo, avoid getting rate-limited
    if not intraday:
        # Day 11: check the last 10 days against NSE's own files and fill any day Yahoo missed.
        try:
            from bot.nse_data import sync
            summary["nse"] = sync(days=10)["summary"]
        except Exception as e:   # NSE being unreachable must never stop the daily run
            summary["nse"] = f"NSE check skipped: {e}"
            print(summary["nse"])
    return summary


# ---------------------------------------------------------------- fundamentals (day 5)
def update_fundamentals(pause: float = 0.5) -> "pd.DataFrame":
    """Today's P/E, ROE, debt/equity and earnings growth for every stock, from Yahoo.

    Only TODAY's values are available for free, so these are used for live decisions,
    never in backtests (that would be lookahead bias). Saved to data/fundamentals.csv.
    """
    import yfinance as yf

    rows = []
    for sym in get_universe():
        try:
            info = yf.Ticker(to_yahoo(sym)).info
            rows.append({"symbol": sym, "pe": info.get("trailingPE"),
                         "roe": info.get("returnOnEquity"),
                         "debt_to_equity": info.get("debtToEquity"),   # Yahoo gives this in %
                         "earnings_growth": info.get("earningsGrowth"),
                         "market_cap_cr": (info.get("marketCap") or 0) / 1e7,
                         "sector": info.get("sector"), "updated": pd.Timestamp.today().date()})
            print(f"{sym}: P/E {info.get('trailingPE')}, ROE {info.get('returnOnEquity')}")
        except Exception as e:
            print(f"{sym}: fundamentals failed ({e})")
        time.sleep(pause)
    df = pd.DataFrame(rows).set_index("symbol")
    df.to_csv(config.FUNDAMENTALS_FILE)
    return df
