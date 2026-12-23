"""
bot/themes.py - which parts of the market are rising or falling: every NSE index (Bank, Financial
Services, PSU Bank, PSE, IT, Metal, Pharma, Midcap, Smallcap, VIX...) and the gold and silver ETFs,
over 1 day, 5 sessions and about a month.

Sources (both NSE's own end-of-day files, already used by the bot):
  data/nse/index_YYYYMMDD.csv  "ind_close_all" - the close of every NSE index that day
  data/nse/bhav_YYYYMMDD.bin   the day's share and ETF prices (gold/silver ETFs are found by name)
Index names are read from the file itself, never typed in by hand, so a renamed index cannot be
silently missed. Facts only; not investment advice.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from bot import nse_data

GROUPS = [   # how an index or ETF is labelled in the report, by words in its own name (first match wins)
    ("Volatility", r"\bVIX\b"),
    ("PSU / government", r"\bPSU\b|\bPSE\b|\bCPSE\b"),
    ("Banks and finance", r"\bBANK\b|FINANCIAL|\bFIN\b"),
    ("Broad market", r"^NIFTY ?(50|100|200|500|NEXT 50|MIDCAP|SMALLCAP|MICROCAP|LARGEMIDCAP|TOTAL MARKET)"),
    ("Sector", r"\bIT\b|PHARMA|HEALTH|AUTO|FMCG|METAL|REALTY|ENERGY|OIL|MEDIA|INFRA|CONSUMER|CHEMICAL|"
               r"CAPITAL MARKET|DEFENCE|COMMODIT|MANUFACTUR|HOUSING|DIGITAL|TOURISM|RAIL|SERVICES"),
]
MONTH = 21            # sessions in "about a month": the same number the Nifty line of the insights report and the screen use
ETF_PATTERNS = [("Gold ETFs", r"GOLD"), ("Silver ETFs", r"SILV")]


def _group(name: str) -> str:
    return next((g for g, p in GROUPS if re.search(p, name, re.I)), "Other index")


def _index_file(day: pd.Timestamp, fetch: bool):
    f = nse_data.RAW_DIR / f"index_{day:%Y%m%d}.csv"
    raw = f.read_bytes() if f.exists() else None
    if raw is None and fetch:
        for u in nse_data.INDEX_URLS:
            raw = nse_data._get(u.format(dmy=f"{day:%d%m%Y}"))
            if raw:
                break
        if raw:
            t = nse_data.parse_index_close(raw)
            inside = nse_data.file_date(t)
            if inside is not None and inside != day.date():
                return None
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(raw)
    return nse_data.parse_index_close(raw) if raw else None


def _bhav(day: pd.Timestamp):
    f = nse_data.RAW_DIR / f"bhav_{day:%Y%m%d}.bin"
    if not f.exists():
        return None
    try:
        return nse_data.parse_bhavcopy(f.read_bytes(), ("EQ",))
    except Exception:
        return None


def _moves(closes: pd.DataFrame, stale_check: bool = False) -> pd.DataFrame:
    """closes: rows = days (oldest first), columns = names -> day, 5-session and ~month % moves."""
    c = closes.ffill()
    last = closes.iloc[-1]                     # today's own value: a missing close is NOT carried forward
    back = lambda k: c.iloc[-1 - k] if len(c) > k else pd.Series(np.nan, index=c.columns)  # noqa: E731
    if stale_check and len(c) > 1:
        # an index closing at exactly yesterday's value (to the paisa) almost always means NSE's
        # file was not updated for it yet; show it as missing rather than as a 0.00% day
        last = last.where(last != back(1))
    return pd.DataFrame({"close": last, "day_pct": (last / back(1) - 1) * 100,
                         "week_pct": (last / back(5) - 1) * 100, "month_pct": (last / back(MONTH) - 1) * 100})


def build(days: list[pd.Timestamp], fetch: bool = False, index_reader=None, bhav_reader=None) -> dict | None:
    """days: the trading days up to the report day (oldest first; 22 or more for the month column)."""
    index_reader = index_reader or (lambda d: _index_file(d, fetch))
    bhav_reader = bhav_reader or _bhav
    days = list(days)[-(MONTH + 1):]
    idx = {d: index_reader(d) for d in days}
    idx = {d: t for d, t in idx.items() if t is not None and "Close" in t}
    out = {"day": str(days[-1].date()), "indices": [], "etfs": [], "lines": []}
    if days[-1] in idx:
        closes = pd.DataFrame({d: t["Close"] for d, t in idx.items()}).T.sort_index()
        mv = _moves(closes, stale_check=True).dropna(subset=["day_pct"])
        for name, x in mv.iterrows():
            out["indices"].append({"name": name, "group": _group(name),
                                   "close": round(float(x["close"]), 2),
                                   **{k: (None if not np.isfinite(x[k]) else round(float(x[k]), 2))
                                      for k in ("day_pct", "week_pct", "month_pct")}})
    bh = {d: bhav_reader(d) for d in days}
    bh = {d: t for d, t in bh.items() if t is not None}
    if days[-1] in bh:
        today = bh[days[-1]]
        tv = (today["Close"] * today.get("Volume", np.nan)).astype(float)
        for label, pat in ETF_PATTERNS:
            names = [s for s in today.index if re.search(pat, s) and re.search(r"BEES|ETF|IETF|CASE|^[A-Z]*(GOLD|SILV)", s)]
            names = sorted(names, key=lambda s: -(tv.get(s, 0) if np.isfinite(tv.get(s, np.nan)) else 0))[:4]
            if not names:
                continue
            closes = pd.DataFrame({d: t["Close"].reindex(names) for d, t in bh.items()}).T.sort_index()
            mv = _moves(closes)
            for s in names:
                x = mv.loc[s]
                out["etfs"].append({"name": s, "group": label, "close": round(float(x["close"]), 2),
                                    "traded_cr": round(float(tv.get(s, np.nan)) / 1e7, 2) if np.isfinite(tv.get(s, np.nan)) else None,
                                    **{k: (None if not np.isfinite(x[k]) else round(float(x[k]), 2))
                                       for k in ("day_pct", "week_pct", "month_pct")}})
    out["lines"] = lines(out)
    return out if out["indices"] or out["etfs"] else None


def _f(v):
    return "n/a" if v is None else f"{v:+.2f}%"


def lines(t: dict) -> list[str]:
    out = []
    ix = [x for x in t["indices"] if x["group"] in ("Sector", "Banks and finance", "PSU / government")
          and x["week_pct"] is not None]
    if ix:
        up = sorted(ix, key=lambda x: -x["week_pct"])
        out.append("Strongest over 5 sessions: " + ", ".join(f"{x['name']} {_f(x['week_pct'])}" for x in up[:3]) + ".")
        out.append("Weakest over 5 sessions: " + ", ".join(f"{x['name']} {_f(x['week_pct'])}" for x in up[::-1][:3]) + ".")
    for g in ("Banks and finance", "PSU / government"):
        xs = [x for x in t["indices"] if x["group"] == g]
        if xs:
            out.append(f"{g}: " + "; ".join(f"{x['name']} day {_f(x['day_pct'])}, week {_f(x['week_pct'])}, "
                                            f"month {_f(x['month_pct'])}" for x in xs[:4]) + ".")
    vix = next((x for x in t["indices"] if x["group"] == "Volatility"), None)
    if vix:
        out.append(f"{vix['name']} (the market's fear gauge) is {vix['close']}, day {_f(vix['day_pct'])}, "
                   f"week {_f(vix['week_pct'])}.")
    for label, _ in ETF_PATTERNS:
        xs = [x for x in t["etfs"] if x["group"] == label]
        if xs:
            x = xs[0]
            out.append(f"{label}: the most traded, {x['name']}, moved {_f(x['day_pct'])} on the day, {_f(x['week_pct'])} "
                       f"over 5 sessions and {_f(x['month_pct'])} over about a month.")
    return out
