"""
bot/macro.py - how each stock moves with the big outside forces ("patterns"), and
each company's profile (what it does, who runs it, sales and profit history).

The idea you had: "oil prices rise then oil companies grow". Instead of writing such
rules by hand (they are often wrong: Indian refiners FALL when oil rises), we MEASURE
them on 5 years of real prices:

    weekly stock return = a + b_mkt x Nifty + b_oil x Brent + b_inr x USD/INR
                            + b_tech x Nasdaq + b_gold x Gold + noise

b_oil = how much the stock moved, on average, in a week when oil moved 1% and the
Nifty, rupee, Nasdaq and gold did not. That separates "oil" from "the whole market".
The t-stat says how sure we are: |t| > 2 is a clear link, below that it may be luck.

Weekly, not daily: US and Indian markets close at different hours, so a daily US move
shows up in India the NEXT day. Weekly returns line them up.

CODING IDEAS: least-squares regression with numpy, resampling to weeks, JSON files.
STOCK IDEAS: factor sensitivity (beta to oil, currency, US tech), hedging, export vs
import businesses, multiple-testing caution (49 stocks x 4 factors = 196 tests; about
5% of them, ~10, will look "clear" by pure luck).
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

import config
from bot.data_layer import clean

MACRO_DIR = config.DATA_DIR / "macro"
PROFILE_FILE = config.DATA_DIR / "company_profiles.json"

# name -> (Yahoo ticker, what a rise means)
FACTORS = {
    "oil": ("BZ=F", "Brent crude oil price rose"),
    "usdinr": ("INR=X", "the rupee weakened (more rupees per dollar)"),
    "nasdaq": ("^IXIC", "US tech stocks (Nasdaq) rose"),
    "gold": ("GC=F", "gold price rose"),
}
LABELS = {"oil": "Crude oil", "usdinr": "Weak rupee", "nasdaq": "US tech", "gold": "Gold"}


# ---------------------------------------------------------------- download (needs internet)
def update_macro(period: str = "5y") -> dict:
    import yfinance as yf
    MACRO_DIR.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, (ticker, _) in FACTORS.items():
        raw = yf.download(ticker, period=period, interval="1d", auto_adjust=True,
                          progress=False, threads=False)
        df = clean(raw)
        df.to_csv(MACRO_DIR / f"{name}.csv")
        out[name] = len(df)
        print(f"{name} ({ticker}): {len(df)} days, last {df.index[-1].date() if len(df) else '-'}")
    return out


def update_profiles(symbols, pause: float = 0.5) -> dict:
    """What each company does, who runs it, and 4 years of sales and profit (Yahoo)."""
    import yfinance as yf
    from bot.data_layer import to_yahoo
    profiles = {}
    for sym in symbols:
        try:
            t = yf.Ticker(to_yahoo(sym))
            info = t.info
            officers = [{"name": o.get("name"), "title": o.get("title")}
                        for o in (info.get("companyOfficers") or [])[:3]]
            years = {}
            try:
                inc = t.income_stmt                       # columns = fiscal year ends
                for col in inc.columns[:4]:
                    rev = inc.loc["Total Revenue", col] if "Total Revenue" in inc.index else None
                    ni = inc.loc["Net Income", col] if "Net Income" in inc.index else None
                    years[str(pd.Timestamp(col).date())] = {
                        "revenue_cr": None if rev is None or pd.isna(rev) else float(rev) / 1e7,
                        "net_income_cr": None if ni is None or pd.isna(ni) else float(ni) / 1e7}
            except Exception:
                pass
            profiles[sym] = {
                "name": info.get("longName") or info.get("shortName"),
                "summary": info.get("longBusinessSummary"),
                "sector": info.get("sector"), "industry": info.get("industry"),
                "website": info.get("website"), "employees": info.get("fullTimeEmployees"),
                "city": info.get("city"), "officers": officers,
                "profit_margin": info.get("profitMargins"), "revenue_growth": info.get("revenueGrowth"),
                "dividend_yield": info.get("dividendYield"), "pb": info.get("priceToBook"),
                "years": years, "updated": str(pd.Timestamp.today().date()),
                "source": f"Yahoo Finance profile for {to_yahoo(sym)}",
            }
            print(f"{sym}: {profiles[sym]['name']} | {profiles[sym]['industry']} | {len(years)} years")
        except Exception as e:
            print(f"{sym}: profile failed ({e})")
        time.sleep(pause)
    PROFILE_FILE.write_text(json.dumps(profiles, indent=1, default=str), encoding="utf-8")
    return profiles


# ---------------------------------------------------------------- analysis (offline)
def load_factors() -> pd.DataFrame:
    cols = {}
    for name in FACTORS:
        p = MACRO_DIR / f"{name}.csv"
        if p.exists():
            cols[name] = pd.read_csv(p, index_col="Date", parse_dates=True)["Close"]
    return pd.DataFrame(cols)


def weekly_returns(s: pd.Series | pd.DataFrame):
    return s.resample("W-FRI").last().pct_change(fill_method=None)


def sensitivity(close: pd.Series, nifty: pd.Series, factors: pd.DataFrame,
                start=None, end=None) -> dict | None:
    """Regress the stock's weekly return on the Nifty and each factor. Returns, per factor,
    beta (stock % per 1% factor move, market held still) and its t-stat."""
    X = pd.concat([weekly_returns(nifty).rename("nifty"), weekly_returns(factors)], axis=1)
    y = weekly_returns(close).rename("stock")
    d = pd.concat([y, X], axis=1)
    if start is not None:
        d = d[d.index >= pd.Timestamp(start)]
    if end is not None:
        d = d[d.index < pd.Timestamp(end)]
    d = d.replace([np.inf, -np.inf], np.nan).dropna()
    if len(d) < 52:
        return None
    names = ["nifty"] + [c for c in factors.columns]
    A = np.column_stack([np.ones(len(d))] + [d[c].to_numpy() for c in names])
    b, *_ = np.linalg.lstsq(A, d["stock"].to_numpy(), rcond=None)
    resid = d["stock"].to_numpy() - A @ b
    dof = len(d) - A.shape[1]
    s2 = resid @ resid / dof
    se = np.sqrt(np.diag(s2 * np.linalg.inv(A.T @ A)))
    r2 = 1 - resid.var() / d["stock"].var()
    out = {"weeks": int(len(d)), "r2": float(r2)}
    for i, n in enumerate(names, start=1):
        out[n] = {"beta": float(b[i]), "t": float(b[i] / se[i])}
    return out


def sensitivity_table(data: dict, nifty: pd.Series, start=None, end=None) -> pd.DataFrame:
    f = load_factors()
    if f.empty:
        return pd.DataFrame()
    rows = []
    for s, df in data.items():
        r = sensitivity(df["Close"], nifty, f, start, end)
        if not r:
            continue
        row = {"symbol": s, "weeks": r["weeks"], "r2": r["r2"], "market_beta": r["nifty"]["beta"]}
        for n in f.columns:
            row[n] = r[n]["beta"]
            row[f"{n}_t"] = r[n]["t"]
        rows.append(row)
    return pd.DataFrame(rows).set_index("symbol")


def stability(data: dict, nifty: pd.Series, split: str) -> pd.DataFrame:
    """Do the links hold? Measure on the first half and the second half separately.
    A real pattern keeps its sign in both halves; luck usually does not."""
    a = sensitivity_table(data, nifty, end=split)
    b = sensitivity_table(data, nifty, start=split)
    rows = []
    for n in load_factors().columns:
        both = pd.concat([a[n], b[n]], axis=1, keys=["first", "second"]).dropna()
        clear = a[a[f"{n}_t"].abs() > 2].index
        same = (np.sign(both.loc[both.index.intersection(clear), "first"]) ==
                np.sign(both.loc[both.index.intersection(clear), "second"]))
        rows.append({"factor": n, "corr_first_vs_second": both["first"].corr(both["second"]),
                     "clear_in_first_half": len(clear),
                     "same_sign_in_second_half": int(same.sum())})
    return pd.DataFrame(rows).set_index("factor")


def describe(sym: str, row: pd.Series) -> list[str]:
    """Plain-English sentences for the report, only for clear links (|t| > 2)."""
    out = []
    for n, (_, rise) in FACTORS.items():
        if n not in row or pd.isna(row[n]):
            continue
        b, t = row[n], row[f"{n}_t"]
        if abs(t) < 2:
            continue
        move = "rose" if b > 0 else "fell"
        out.append(f"In weeks when {rise} by 1%, {sym} {move} about {abs(b):.2f}% "
                   f"more than the market explains (t = {t:.1f}, clear link).")
    return out


# ---------------------------------------------------------------- links we trust enough to show
def link_table(data: dict, nifty: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every stock x factor link with a status the app can show:
        clear    = |t| > 2, same direction in both halves, AND the factor as a whole is stable
        possible = |t| > 2 and same direction in both halves, but the factor is not stable overall
        none     = everything else (most likely luck)
    Returns (links, factor_summary)."""
    f = load_factors()
    if f.empty:
        return pd.DataFrame(), pd.DataFrame()
    mid = f.index[len(f) // 2]
    full = sensitivity_table(data, nifty)
    first = sensitivity_table(data, nifty, end=mid)
    second = sensitivity_table(data, nifty, start=mid)
    summary = stability(data, nifty, mid)
    summary["clear_full"] = [(full[f"{n}_t"].abs() > 2).sum() for n in summary.index]
    summary["expected_by_luck"] = round(len(full) * 0.05, 1)
    summary["stable"] = summary["corr_first_vs_second"] > 0.3
    rows = []
    for s in full.index:
        for n in f.columns:
            b, t = full.loc[s, n], full.loc[s, f"{n}_t"]
            b1 = first[n].get(s, np.nan)
            b2 = second[n].get(s, np.nan)
            same = bool(np.sign(b1) == np.sign(b2) == np.sign(b))
            status = "none"
            if abs(t) > 2 and same:
                status = "clear" if summary.loc[n, "stable"] else "possible"
            rows.append({"symbol": s, "factor": n, "beta": b, "t": t, "beta_first": b1,
                         "beta_second": b2, "status": status})
    summary.index.name = "factor"
    return pd.DataFrame(rows), summary


def recent_change(days: int = 63) -> dict:
    """How much each factor moved over the last ~3 months (63 trading days)."""
    f = load_factors().ffill()
    if len(f) <= days:
        return {}
    return {n: float(f[n].iloc[-1] / f[n].iloc[-1 - days] - 1) for n in f.columns}


def sentence(sym: str, factor: str, beta: float, t: float, status: str) -> str:
    rise = FACTORS[factor][1]
    move = "rose" if beta > 0 else "fell"
    sure = "clear link" if status == "clear" else "possible link, not stable over time"
    return (f"In weeks when {rise} by 1%, {sym} {move} about {abs(beta):.2f}% more than "
            f"the market explains ({sure}, t = {t:.1f}).")
