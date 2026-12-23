"""
bot/benchmark_tr.py - our momentum vs a TOTAL RETURN index (price + dividends reinvested).

Why: the exam's benchmark (equal weight over the same 500 shares) is built from NSE closing prices,
which leave out dividends. So is our momentum. That makes the exam fair inside itself, but an
outside judge will ask "did it beat an index fund?", and an index fund earns its dividends.
A total return index (TRI), such as Nifty 50 TRI or Nifty 500 TRI, answers that.

This is a REPORTED comparison, not a pass/fail test and not a new strategy: no rule, window or
setting changes (stopping rule). It reads:
  final/final_equity_clean.csv            the frozen exam's daily account values (already on disk)
  data/benchmarks/<name>.csv              a TRI history you download yourself, e.g. from
                                          niftyindices.com > Reports > Historical Data > Total Returns Index
The loader accepts any CSV with a date column and one total-return column; it never guesses values.
Not investment advice.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

import config
from kit.exam import YEAR

ROOT = Path(__file__).resolve().parent.parent
EQUITY = ROOT / "final" / "final_equity_clean.csv"
BENCH_DIR = config.DATA_DIR / "benchmarks"
EXAM = ("2015-01-01", "2021-10-31")
FULL = ("2015-01-01", "2026-11-30")
MIN_COVER = 0.95          # the index must cover 95% of the window's months, or we refuse


def load_tri(path) -> pd.Series:
    """A TRI history as a daily series. Picks the date column and the total-return column by name."""
    df = pd.read_csv(path)
    cols = {c: re.sub(r"[^a-z]", "", str(c).lower()) for c in df.columns}
    date = next((c for c, k in cols.items() if k in ("date", "indexdate", "historicaldate")), None)
    val = (next((c for c, k in cols.items() if "totalreturn" in k or k in ("tri", "trindex")), None)
           or next((c for c, k in cols.items() if k == "close"), None))
    if date is None or val is None:
        raise ValueError(f"{Path(path).name}: need a Date column and a Total Returns Index column; found {list(df.columns)}")
    s = pd.Series(pd.to_numeric(df[val].astype(str).str.replace(",", ""), errors="coerce").to_numpy(),
                  index=pd.to_datetime(df[date], dayfirst=True, errors="coerce"))
    s = s[s.index.notna() & s.notna() & (s > 0)].sort_index()
    s = s[~s.index.duplicated(keep="last")]
    if len(s) < 30:
        raise ValueError(f"{Path(path).name}: only {len(s)} usable rows")
    return s


def _window(s: pd.Series, days: pd.DatetimeIndex) -> pd.Series:
    """The series on the given trading days (last known value carried to a day the index skipped)."""
    return s.reindex(s.index.union(days)).ffill().reindex(days)


def _stats(v: pd.Series) -> dict:
    """The exam's own measures (kit/exam.py scorecard): daily values, trading-day years, Sharpe with rf = 0."""
    v = v.dropna()
    r = v.pct_change().dropna()
    yrs = max(len(v) - 1, 1) / YEAR
    vol = float(r.std(ddof=1) * np.sqrt(YEAR))
    curve = v.to_numpy() / v.iloc[0]
    peak = np.maximum.accumulate(curve)
    return {"cagr_pct": round(float(curve[-1] ** (1 / yrs) - 1) * 100, 2),
            "sharpe": round(float(r.mean() / r.std(ddof=1) * np.sqrt(YEAR)), 2) if vol > 0 else None,
            "worst_fall_pct": round(float((curve / peak - 1).min()) * 100, 2),
            "days": int(len(v))}


def compare(tri: pd.Series, name: str, equity: pd.DataFrame | None = None) -> dict:
    eq = equity if equity is not None else pd.read_csv(EQUITY, index_col=0, parse_dates=True)
    out = {"benchmark": name, "windows": {}}
    for label, w in (("exam 2015-2021", EXAM), ("full 2015-2026", FULL)):
        days = eq.loc[w[0]:w[1]].index
        inside = tri.loc[w[0]:w[1]]
        need = len(days.to_period("M").unique())
        have = len(inside.index.to_period("M").unique())
        # the index must exist on (or before) the first day and cover the window's months
        if need == 0 or tri.index[0] > days[0] + pd.Timedelta(days=7) or have < MIN_COVER * need:
            out["windows"][label] = {"status": f"not enough index data ({have} of {need} months)"}
            continue
        row = {"status": "ok", "from": str(days[0].date()), "to": str(days[-1].date()),
               name: _stats(_window(tri, days))}
        for col in [c for c in eq.columns if c in ("mom", "mom_volt", "Equal weight (benchmark)")]:
            row[col] = _stats(eq.loc[days, col])
        row["mom_minus_index_pct_a_year"] = round(row["mom"]["cagr_pct"] - row[name]["cagr_pct"], 2) if "mom" in row else None
        out["windows"][label] = row
    out["note"] = ("Our momentum and the equal-weight basket are price-only (no dividends); the index is total return. "
                   "So this comparison is tilted AGAINST momentum by roughly its own dividend yield. Reported only; "
                   "it changes no rule and no pass/fail.")
    return out


def run_all(folder=BENCH_DIR) -> list[dict]:
    folder = Path(folder)
    files = sorted(folder.glob("*.csv")) if folder.exists() else []
    if not files:
        return [{"status": "missing", "reason": f"No TRI file in {folder}. Download one (e.g. Nifty 50 TRI, "
                 "1 Jan 2015 to 30 Nov 2026) from niftyindices.com and save it there as a .csv."}]
    return [compare(load_tri(f), f.stem) for f in files]


def to_markdown(results: list[dict]) -> str:
    out = ["# Momentum vs total return indices", ""]
    for res in results:
        if res.get("status") == "missing":
            return "\n".join(out + [res["reason"]])
        name = res["benchmark"]
        out += [f"## {name}", ""]
        for label, row in res["windows"].items():
            if row["status"] != "ok":
                out += [f"*{label}: {row['status']}*", ""]
                continue
            out += [f"**{label}**", "", "| | a year | Sharpe | worst fall |", "|---|---|---|---|"]
            for k in (name, "mom", "mom_volt", "Equal weight (benchmark)"):
                if k in row:
                    s = row[k]
                    out.append(f"| {k} | {s['cagr_pct']}% | {s['sharpe']} | {s['worst_fall_pct']}% |")
            out += ["", f"mom minus {name}: {row['mom_minus_index_pct_a_year']} points a year", ""]
        out += [res["note"], ""]
    return "\n".join(out)
