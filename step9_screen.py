"""
step9_screen.py - screen NEW market patterns the same honest way we tested oil.

Part A: outside forces (like oil). For each candidate, every stock's weekly return is
        explained by the Nifty + that ONE force. A link is "clear" if |t| > 2 and it keeps
        its sign in both halves of the data. With 49 stocks, about 2.5 clear links per force
        appear by pure luck, so a force only matters if it beats that AND the per-stock
        sensitivities agree between halves (corr > 0.3).
Part B: calendar and behaviour patterns that need only the prices we already have
        (turn of month, momentum, reversal, low volatility, 52-week high, sector lead-lag,
        US overnight -> Nifty gap, India VIX spikes). Each one: the effect size, a t-stat,
        and whether it points the same way in both halves.

Nothing here trades. It writes data/cache/screen.json and prints a summary.
Run:  venv\\Scripts\\python step9_screen.py
"""
from __future__ import annotations

import json
import warnings

import numpy as np
import pandas as pd

import config

warnings.filterwarnings("ignore")
DAILY = config.DATA_DIR / "daily"
OUT = config.DATA_DIR / "cache" / "screen.json"

# name: (ticker, label, how to turn price into a weekly change)
CANDIDATES = {
    "us10y": ("^TNX", "US 10-year bond yield", "diff"),
    "us3m": ("^IRX", "US 3-month bill yield", "diff"),
    "dollar": ("DX-Y.NYB", "US dollar index", "pct"),
    "sp500": ("^GSPC", "S&P 500", "pct"),
    "semis": ("^SOX", "US chip stocks (SOX)", "pct"),
    "accenture": ("ACN", "Accenture share price", "pct"),
    "copper": ("HG=F", "Copper", "pct"),
    "aluminium": ("ALI=F", "Aluminium", "pct"),
    "natgas": ("NG=F", "Natural gas", "pct"),
    "wheat": ("ZW=F", "Wheat", "pct"),
    "sugar": ("SB=F", "Sugar", "pct"),
    "hangseng": ("^HSI", "Hong Kong / China (Hang Seng)", "pct"),
    "indiavix": ("^INDIAVIX", "India VIX (fear gauge)", "pct"),
    "bitcoin": ("BTC-USD", "Bitcoin", "pct"),
}


def load_prices():
    data = {}
    for p in DAILY.glob("*.csv"):
        df = pd.read_csv(p, index_col="Date", parse_dates=True)
        df = df[~df.index.duplicated(keep="last")].sort_index()
        data[p.stem] = df
    nifty = data.pop("IDX_NSEI")
    return data, nifty


def weekly(s: pd.Series, how="pct"):
    w = s.resample("W-FRI").last()
    return w.diff() if how == "diff" else w.pct_change(fill_method=None)


def ols(y, X):
    """Least squares with t-stats. X already has a constant column."""
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    dof = len(y) - X.shape[1]
    if dof <= 5:
        return beta, np.full(len(beta), np.nan)
    s2 = resid @ resid / dof
    cov = s2 * np.linalg.pinv(X.T @ X)
    return beta, beta / np.sqrt(np.diag(cov))


def factor_links(data, nifty, f: pd.Series, how):
    fx = weekly(f, how).rename("f")
    nx = weekly(nifty["Close"]).rename("n")
    rows = []
    for sym, df in data.items():
        d = pd.concat([weekly(df["Close"]).rename("y"), nx, fx], axis=1).dropna()
        if len(d) < 80:
            continue
        mid = d.index[len(d) // 2]
        out = {"symbol": sym}
        for tag, part in (("full", d), ("a", d[d.index < mid]), ("b", d[d.index >= mid])):
            X = np.column_stack([np.ones(len(part)), part["n"], part["f"]])
            b, t = ols(part["y"].to_numpy(), X)
            out[f"beta_{tag}"], out[f"t_{tag}"] = b[2], t[2]
        rows.append(out)
    r = pd.DataFrame(rows)
    if r.empty:
        return None
    clear = r[(r.t_full.abs() > 2) & (np.sign(r.beta_a) == np.sign(r.beta_b))]
    corr = r.beta_a.corr(r.beta_b)
    top = clear.reindex(clear.beta_full.abs().sort_values(ascending=False).index).head(6)
    return {
        "stocks": len(r), "clear": int(len(clear)), "luck": round(0.05 * len(r), 1),
        "half_corr": round(float(corr), 2),
        "verdict": "real" if len(clear) > 2 * 0.05 * len(r) and corr > 0.3 else
                   ("maybe" if len(clear) > 0.05 * len(r) and corr > 0.15 else "luck"),
        "top": [{"symbol": x.symbol, "beta": round(float(x.beta_full), 3), "t": round(float(x.t_full), 1)}
                for x in top.itertuples()],
    }


def tstat(x):
    x = pd.Series(x).dropna()
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std() > 0 else np.nan


def halves(series: pd.Series):
    s = series.dropna()
    mid = len(s) // 2
    a, b = s.iloc[:mid].mean(), s.iloc[mid:].mean()
    return float(a), float(b), bool(np.sign(a) == np.sign(b))


def summarise(name, series, unit="% per period", scale=100):
    s = series.dropna()
    a, b, same = halves(s)
    t = tstat(s)
    return {"pattern": name, "n": int(len(s)), "mean": round(float(s.mean()) * scale, 3),
            "t": round(t, 2), "first_half": round(a * scale, 3), "second_half": round(b * scale, 3),
            "same_sign": same, "unit": unit,
            "verdict": "real" if abs(t) > 2 and same else ("maybe" if abs(t) > 1.5 and same else "luck")}


def calendar_and_behaviour(data, nifty, extra):
    res = []
    close = pd.DataFrame({s: df["Close"] for s, df in data.items()}).sort_index()
    n = nifty["Close"]
    r = n.pct_change()

    # 1. Turn of month: last trading day + first 3 trading days of each month.
    month = r.index.to_period("M")
    pos = r.groupby(month).cumcount()
    rev = r.groupby(month).cumcount(ascending=False)
    tom = (pos < 3) | (rev == 0)
    diff = r[tom].groupby(month[tom]).mean() - r[~tom].groupby(month[~tom]).mean()
    res.append(summarise("Turn of month: Nifty daily return on the 4 turn-of-month days minus other days", diff, "% per day"))

    # 2. Day of week (Nifty), Monday vs Friday shown as the spread.
    dow = r.groupby(r.index.dayofweek).mean() * 100
    res.append({"pattern": "Day of week: average Nifty return by weekday", "by_day_pct":
                {d: round(float(v), 3) for d, v in zip(["Mon", "Tue", "Wed", "Thu", "Fri"], dow.reindex(range(5)))},
                "verdict": "info"})

    # Month-end dates for cross-sectional tests (21 trading days ~ 1 month).
    me = close.index[::21]
    fwd = close.shift(-21) / close - 1

    def spread(rank_frame, top=10):
        out = []
        for d in me:
            if d not in rank_frame.index:
                continue
            rk = rank_frame.loc[d].dropna()
            nxt = fwd.loc[d].reindex(rk.index).dropna()
            rk = rk.reindex(nxt.index)
            if len(rk) < 30:
                continue
            hi = nxt[rk.nlargest(top).index].mean()
            lo = nxt[rk.nsmallest(top).index].mean()
            out.append((d, hi - lo))
        return pd.Series(dict(out))

    # 3. Momentum 12-1: winners of the last year (skipping the latest month) vs losers.
    mom = close.shift(21) / close.shift(252) - 1
    res.append(summarise("Momentum (12-1): top 10 past-year winners minus bottom 10, next month", spread(mom), "% per month"))

    # 4. Short-term reversal: last month's losers minus winners, next month.
    rev1 = -(close / close.shift(21) - 1)
    res.append(summarise("Reversal (1 month): last month's 10 losers minus 10 winners, next month", spread(rev1), "% per month"))

    # 5. Low volatility: calmest 10 minus wildest 10 by past-year volatility, next month.
    vol = -close.pct_change().rolling(252).std()
    res.append(summarise("Low volatility: 10 calmest minus 10 wildest stocks, next month", spread(vol), "% per month"))

    # 6. 52-week high: 10 closest to their 52-week high minus 10 furthest, next month.
    near = close / close.rolling(252).max()
    res.append(summarise("52-week high: 10 nearest their yearly high minus 10 furthest, next month", spread(near), "% per month"))

    # 7. US overnight -> Nifty opening gap next morning.
    sp = extra.get("sp500")
    if sp is not None:
        gap = (nifty["Open"] / nifty["Close"].shift(1) - 1).rename("gap")
        us = sp.pct_change().rename("us")
        us.index = us.index + pd.Timedelta(days=1)          # US closes after India; affects next Indian day
        d = pd.concat([gap, us.reindex(gap.index, method="ffill", limit=3)], axis=1).dropna()
        d = d[d["us"] != 0]
        mid = len(d) // 2
        c_all, c_a, c_b = d.corr().iloc[0, 1], d.iloc[:mid].corr().iloc[0, 1], d.iloc[mid:].corr().iloc[0, 1]
        b, t = ols(d["gap"].to_numpy(), np.column_stack([np.ones(len(d)), d["us"]]))
        res.append({"pattern": "US overnight: S&P 500 daily move vs the Nifty's opening gap next morning",
                    "n": len(d), "corr": round(float(c_all), 2), "corr_first_half": round(float(c_a), 2),
                    "corr_second_half": round(float(c_b), 2), "beta": round(float(b[1]), 2), "t": round(float(t[1]), 1),
                    "verdict": "real" if abs(t[1]) > 2 and np.sign(c_a) == np.sign(c_b) else "luck"})

    # 8. India VIX spikes: Nifty's next 20 days after VIX is in its top 10% vs all days.
    vix = extra.get("indiavix")
    if vix is not None:
        v = vix.reindex(n.index, method="ffill")
        f20 = n.shift(-20) / n - 1
        hi = v > v.rolling(252, min_periods=120).quantile(0.9)
        after = f20[hi].dropna()
        res.append({"pattern": "Fear spikes: Nifty return over the next 20 days when India VIX is in its top 10%",
                    "n_days": int(len(after)), "after_spike_pct": round(float(after.mean()) * 100, 2),
                    "all_days_pct": round(float(f20.dropna().mean()) * 100, 2),
                    "note": "overlapping 20-day windows: far fewer independent episodes than days",
                    "verdict": "info"})

    # 9. Sector lead-lag from our own stocks: does sector A last week predict sector B this week?
    prof = config.DATA_DIR / "company_profiles.json"
    if prof.exists():
        profiles = json.loads(prof.read_text())
        sect = {s: (profiles.get(s) or {}).get("sector") for s in close.columns}
        wk = close.resample("W-FRI").last().pct_change(fill_method=None)
        sec = wk.T.groupby(pd.Series(sect)).mean().T.dropna(axis=1, how="all")
        sec = sec.loc[:, sec.count() > 100]
        hits, tests, best = 0, 0, []
        mid = sec.index[len(sec) // 2]
        for a in sec.columns:
            for b in sec.columns:
                if a == b:
                    continue
                d = pd.concat([sec[a].shift(1), sec[b]], axis=1, keys=["lead", "lag"]).dropna()
                if len(d) < 80:
                    continue
                tests += 1
                c = d.corr().iloc[0, 1]
                t = c * np.sqrt((len(d) - 2) / max(1e-9, 1 - c * c))
                ca = d[d.index < mid].corr().iloc[0, 1]
                cb = d[d.index >= mid].corr().iloc[0, 1]
                if abs(t) > 2 and np.sign(ca) == np.sign(cb):
                    hits += 1
                    best.append({"lead": a, "lag": b, "corr": round(float(c), 2), "t": round(float(t), 1)})
        res.append({"pattern": "Sector lead-lag: last week's sector move predicting another sector this week",
                    "pairs_tested": tests, "clear_pairs": hits, "luck": round(0.05 * tests, 1),
                    "best": sorted(best, key=lambda x: -abs(x["t"]))[:5],
                    "verdict": "real" if hits > 2 * 0.05 * tests else ("maybe" if hits > 0.05 * tests else "luck")})
    return res


def main():
    import yfinance as yf
    data, nifty = load_prices()
    start = nifty.index[0].strftime("%Y-%m-%d")
    extra, factor_res, failed = {}, {}, []
    for name, (tk, label, how) in CANDIDATES.items():
        try:
            s = yf.download(tk, start=start, progress=False, auto_adjust=True)["Close"]
            s = s.iloc[:, 0] if isinstance(s, pd.DataFrame) else s
            s = s.dropna()
            if len(s) < 300:
                raise ValueError(f"only {len(s)} rows")
            s.index = pd.to_datetime(s.index).tz_localize(None)
            extra[name] = s
            res = factor_links(data, nifty, s, how)
            if res:
                factor_res[name] = {"ticker": tk, "label": label, **res}
        except Exception as e:  # keep going if one ticker fails
            failed.append({"name": name, "ticker": tk, "error": str(e)[:120]})

    behaviour = calendar_and_behaviour(data, nifty, extra)
    out = {"run_at": pd.Timestamp.now().isoformat(timespec="seconds"),
           "data_from": start, "data_to": str(nifty.index[-1].date()),
           "factors": factor_res, "behaviour": behaviour, "failed": failed}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, default=str))

    print(f"Data {start} to {nifty.index[-1].date()}\n")
    print("PART A  outside forces (clear links vs about 2.5 by luck; half_corr > 0.3 = stable)")
    for k, v in sorted(factor_res.items(), key=lambda kv: -kv[1]["clear"]):
        tops = ", ".join(f"{x['symbol']} {x['beta']:+.2f}" for x in v["top"][:4])
        print(f"  {v['label']:<32} clear {v['clear']:>2}  half_corr {v['half_corr']:+.2f}  {v['verdict']:<5}  {tops}")
    print("\nPART B  calendar and behaviour")
    for b in behaviour:
        print("  " + json.dumps(b, default=str))
    if failed:
        print("\nFailed downloads:", failed)
    print(f"\nSaved {OUT}")


if __name__ == "__main__":
    main()
