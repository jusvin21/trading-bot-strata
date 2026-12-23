"""
bot/screen500.py - the 500-STOCK SCREEN (app build, part 1).

WHAT IT DOES
  For one day's close, lists every share the momentum rule looks at: the point-in-time top 500 by
  money traded, plus the ones just outside it. For each share it says
    - its momentum rank among the eligible shares (the same rank the order sheet and the paper
      books use: it calls bot/orders.ranks, so the three can never disagree),
    - the numbers behind that rank (12-1 momentum, 1, 3 and 6 month returns, volatility, money traded),
    - its zone: "Top 20" (the books buy these), "Watch 21-35" (close to the line; mom_buf35 keeps a
      held share down to 35), "Eligible" (in the 500, not near the top) or "Excluded",
    - WHY an excluded share is out (no trade that day, under a year of prices, under Rs 10 crore a
      day, an index fund in disguise, outside the top 500),
    - which paper books hold it now.

WHAT IT IS NOT
  Not a buy list and not advice. Momentum ranks are one frozen rule's view, and that rule's own
  evidence is borderline (p = 0.046). Returns here use the repaired, adjusted closes.

CODING IDEAS: one scoring function shared by every screen (no copy = no drift), plain records out
  (easy to test, CSV and JSON), explain every exclusion instead of silently dropping rows.
STOCK IDEAS: 12-1 momentum, liquidity filters, rank buffers, breadth (how many shares are rising).
"""
from __future__ import annotations

import json
import warnings
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

import config
from bot import lowvol, orders, risk_groups

REPORTS_DIR = config.DATA_DIR / "reports"
TOP, WATCH = 20, 35
SHOW_OUTSIDE = 100            # also list the 100 busiest shares that are just outside the 500


def _ret(c: np.ndarray, i: int, back: int) -> np.ndarray:
    if i - back < 0:
        return np.full(c.shape[1], np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        return c[i] / c[i - back] - 1


def _industry(pn) -> dict:
    ind = dict(getattr(pn, "industry", {}) or {})
    if not ind and lowvol.LIST500.exists():        # the PIT panel has no industries: borrow today's list
        try:
            lst = pd.read_csv(lowvol.LIST500)
            ind = dict(zip(lst["Symbol"], lst["Industry"]))
        except Exception:
            pass
    prof = config.DATA_DIR / "company_profiles.json"      # fill gaps from the saved company profiles
    if prof.exists():
        try:
            for k, x in json.loads(prof.read_text(encoding="utf-8")).items():
                v = (x.get("industry") or x.get("sector")) if isinstance(x, dict) else None
                if isinstance(v, str) and not isinstance(ind.get(k), str):
                    ind[k] = v
        except Exception:
            pass
    for k, v in _extra_industries().items():              # last resort: shares outside NSE's own list of 500
        if not isinstance(ind.get(k), str):
            ind[k] = v
    return {k: v for k, v in ind.items() if isinstance(v, str)}


@lru_cache(maxsize=1)
def _extra_industries() -> dict:
    """bot/content/industry_extra.json (the file says where it comes from). It describes a share; no rule picks by it."""
    f = Path(__file__).parent / "content" / "industry_extra.json"
    return json.loads(f.read_text(encoding="utf-8"))["industries"] if f.exists() else {}


def held_by(state: dict | None) -> dict:
    """{symbol: [books holding it]} from the paper account's state.json."""
    out = {}
    for book, bk in ((state or {}).get("books") or {}).items():
        for s in (bk.get("pos") or {}):
            out.setdefault(s, []).append(book)
    return out


def risk_levels(pn, si: int, c: np.ndarray, keep: np.ndarray, window: int = 252) -> dict:
    """Low / Medium / High risk for the shares in `keep`, with the same recipe as bot/risk_groups.py
    (40% volatility, 25% beta, 25% worst fall, 10% how little it trades), over the year up to day si.
    Thirds are cut among the kept shares only, so 'Low' means calm compared with the other big NSE shares.
    Uses only data up to si (no look-ahead). Returns {column index: {risk, risk_score, beta, worst_fall_pct}}."""
    lo = max(0, si - window + 1)
    px = c[lo:si + 1]
    if len(px) < 60:
        return {}
    with np.errstate(invalid="ignore", divide="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)     # shares with no prices in the window: NaN, expected
        r = px[1:] / px[:-1] - 1
        nx = getattr(pn, "nifty_close", None)
        n = None
        if nx is not None:
            n = pn.nifty_close.reindex(pn.days).ffill().to_numpy()[lo:si + 1]
            n = n[1:] / n[:-1] - 1
        vol = np.nanstd(r, axis=0) * np.sqrt(252)
        dd = np.nanmin(px / np.fmax.accumulate(np.where(np.isfinite(px), px, -np.inf), axis=0) - 1, axis=0)
        beta = np.full(c.shape[1], np.nan)
        if n is not None:
            nm = np.isfinite(n)
            for j in np.flatnonzero(keep):
                m = nm & np.isfinite(r[:, j])
                if m.sum() > 60 and np.var(n[m]) > 0:
                    beta[j] = np.cov(r[m, j], n[m])[0, 1] / np.var(n[m], ddof=1)
    _, traded = lowvol.scores(pn)
    tv = traded.iloc[si].to_numpy()
    idx = [j for j in np.flatnonzero(keep) if np.isfinite(vol[j]) and np.isfinite(dd[j])]
    if len(idx) < 3:
        return {}
    t = pd.DataFrame({"volatility": vol[idx], "beta": beta[idx], "max_drawdown": dd[idx], "traded": tv[idx]}, index=idx)
    pr = pd.DataFrame({"volatility": t["volatility"].rank(pct=True),
                       "beta": t["beta"].rank(pct=True).fillna(0.5),
                       "max_drawdown": (-t["max_drawdown"]).rank(pct=True),
                       "illiquidity": (-t["traded"]).rank(pct=True).fillna(0.5)})
    score = sum(pr[k] * w for k, w in risk_groups.WEIGHTS.items()) * 100
    group = pd.qcut(score.rank(method="first"), 3, labels=risk_groups.LABELS).astype(str)
    return {int(j): {"risk": group[j], "risk_score": round(float(score[j]), 1),
                     "beta": round(float(t.at[j, "beta"]), 2) if np.isfinite(t.at[j, "beta"]) else None,
                     "worst_fall_pct": round(float(t.at[j, "max_drawdown"]) * 100, 1)} for j in idx}


def _risk_summary(elig: list) -> dict:
    """Per risk level: how many shares, and the middle share's yearly swing, worst fall and beta,
    so 'Low' and 'High' come with plain numbers instead of just a word."""
    out = {}
    for g in risk_groups.LABELS:
        xs = [x for x in elig if x.get("risk") == g]
        med = lambda k: (round(float(np.nanmedian([x[k] for x in xs if x.get(k) is not None])), 1)   # noqa: E731
                         if any(x.get(k) is not None for x in xs) else None)
        out[g] = {"count": len(xs), "typical_yearly_swing_pct": med("vol_pct"),
                  "typical_worst_fall_pct": med("worst_fall_pct"), "typical_beta": med("beta"),
                  "typical_1m_pct": med("ret_1m_pct")}
    return out


def snapshot(pn, si: int | None = None, state: dict | None = None, r: dict | None = None,
             prices: pd.Series | None = None) -> dict:
    """Every share the rule considers at day si's close, ranked and explained.
    prices: RAW closes from that day's NSE file. The panel's closes are repaired and chained, so after a
    split they are not the traded price (CUPID showed Rs 34,219); without raw prices the price is left blank."""
    r = r or orders.ranks(pn, si)
    si = r["si"]
    vol, traded = lowvol.scores(pn)
    v, t = vol.iloc[si].to_numpy(), traded.iloc[si].to_numpy()
    c = pn.close.ffill().to_numpy()
    o = pn.open.to_numpy()
    syms, sc, rank = r["syms"], r["score"], r["rank"]
    ok = np.isfinite(sc)
    holders = held_by(state)
    ind = _industry(pn)
    r1, r3, r6 = _ret(c, si, 21), _ret(c, si, 63), _ret(c, si, 126)
    mom_raw = _ret(c, si - 21, 231) if si >= 252 else np.full(len(syms), np.nan)   # c[si-21]/c[si-252]-1

    # Why each share is out, checked in the same order as lowvol.eligible
    traded_today = np.isfinite(o[si])
    has_year = np.isfinite(v)
    liquid = np.isfinite(t) & (t >= lowvol.MIN_TRADED)
    base = has_year & liquid & traded_today
    not_fund = pn.extra_ok(si) if hasattr(pn, "extra_ok") else np.ones(len(syms), bool)
    limit = getattr(pn, "rank_limit", None)
    tv = np.where(np.isfinite(t), t, -np.inf)
    by_money = np.empty(len(syms), int)
    by_money[np.argsort(-tv, kind="stable")] = np.arange(len(syms))

    def reason(j):
        if ok[j]:
            return ""
        if not traded_today[j]:
            return "no trade on this day"
        if not has_year[j]:
            return "under a year of prices"
        if not liquid[j]:
            return "under Rs 10 crore traded a day"
        if not not_fund[j]:
            return "moves almost exactly with the Nifty (index fund in disguise)"
        if limit and base[j]:
            return f"outside the top {limit} by money traded"
        if not np.isfinite(sc[j]):
            return "no 12-1 momentum yet (needs 13 months)"
        return "not eligible"

    def raw_px(sym):
        p = prices.get(sym, np.nan) if prices is not None else np.nan
        return round(float(p), 2) if np.isfinite(p) and p > 0 else None

    pct = lambda x: None if not np.isfinite(x) else round(float(x) * 100, 2)   # noqa: E731
    # keep: every eligible share, plus the busiest excluded ones (the shares "just outside")
    want = set(np.flatnonzero(ok))
    outside = [j for j in np.argsort(-tv, kind="stable") if not ok[j] and np.isfinite(tv[j])][:SHOW_OUTSIDE]
    want |= set(outside)
    risk = risk_levels(pn, si, c, ok)
    rows = []
    for j in want:
        rk = int(rank[j]) + 1 if ok[j] else None
        zone = ("Top 20" if rk <= TOP else "Watch 21-35" if rk <= WATCH else "Eligible") if rk else "Excluded"
        rows.append({
            "symbol": str(syms[j]), "rank": rk, "zone": zone,
            "mom_12_1_pct": pct(sc[j]) if ok[j] else pct(mom_raw[j]),
            "ret_1m_pct": pct(r1[j]), "ret_3m_pct": pct(r3[j]), "ret_6m_pct": pct(r6[j]),
            "vol_pct": pct(v[j] * np.sqrt(252)) if np.isfinite(v[j]) else None,
            "traded_cr": round(float(t[j]) / lowvol.CRORE, 1) if np.isfinite(t[j]) else None,
            "money_rank": int(by_money[j]) + 1 if np.isfinite(tv[j]) else None,
            "price": raw_px(str(syms[j])),
            "industry": ind.get(str(syms[j])),
            "held_by": holders.get(str(syms[j]), []),
            "why_out": reason(j),
            **risk.get(int(j), {"risk": None, "risk_score": None, "beta": None, "worst_fall_pct": None}),
        })
    rows.sort(key=lambda x: (x["rank"] is None, x["rank"] or 0, x["money_rank"] or 10**9))

    elig = [x for x in rows if x["rank"]]
    moms = np.array([x["mom_12_1_pct"] for x in elig], float)
    top = [x for x in elig if x["rank"] <= TOP]
    sectors = pd.Series([x["industry"] or "Unknown" for x in top]).value_counts()
    held_syms = set(holders)
    excluded_counts = pd.Series([x["why_out"] for x in rows if not x["rank"]]).value_counts()
    return {
        "day": str(pd.Timestamp(r["day"]).date()), "universe": getattr(pn, "universe", ""),
        "made": datetime.now().isoformat(timespec="seconds"),
        "summary": {
            "eligible": len(elig),
            "positive_momentum_pct": round(float((moms > 0).mean() * 100), 1) if len(moms) else None,
            "median_momentum_pct": round(float(np.median(moms)), 2) if len(moms) else None,
            "top20_cutoff_pct": top[-1]["mom_12_1_pct"] if len(top) == TOP else None,
            "rank35_cutoff_pct": elig[WATCH - 1]["mom_12_1_pct"] if len(elig) >= WATCH else None,
            "top20_sectors": [{"industry": k, "count": int(n)} for k, n in sectors.items()],
            "held_symbols": len(held_syms),
            "held_outside_top35": sorted(x["symbol"] for x in rows if x["symbol"] in held_syms
                                         and (x["rank"] is None or x["rank"] > WATCH)),
            "excluded_shown": {k: int(n) for k, n in excluded_counts.items()},
            "risk_levels": _risk_summary([x for x in rows if x["rank"]]),
        },
        "rows": rows,
        "honesty": "One frozen rule's ranking on paper. Not a buy list and not advice. "
                   "The rule's own evidence is borderline (p = 0.046).",
    }


def to_markdown(s: dict, top_n: int = WATCH) -> str:
    m = s["summary"]
    f = lambda v: "-" if v is None else f"{v:+.1f}%"   # noqa: E731
    vf = lambda v: "-" if v is None else f"{v:.1f}%"   # noqa: E731
    lines = [f"# 500-stock momentum screen, close of {s['day']}", "",
             f"Universe: {s['universe']}. Eligible shares: {m['eligible']}. "
             f"Rising over 12-1 months: {m['positive_momentum_pct']}%. Median 12-1 momentum: {f(m['median_momentum_pct'])}.",
             f"Line for the top 20: {f(m['top20_cutoff_pct'])}. Line for rank 35: {f(m['rank35_cutoff_pct'])}.", "",
             s["honesty"] + (" Made on a later evening, with the prices up to this close only." if s.get("made_late") else ""), "",
             f"## Top {top_n}", "",
             "| Rank | Symbol | Zone | Risk | 12-1 mom | 1m | 3m | 6m | Vol (yr) | Rs cr/day | Held by |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for x in [x for x in s["rows"] if x["rank"] and x["rank"] <= top_n]:
        lines.append(f"| {x['rank']} | {x['symbol']} | {x['zone']} | {x.get('risk') or '-'} | {f(x['mom_12_1_pct'])} | {f(x['ret_1m_pct'])} "
                     f"| {f(x['ret_3m_pct'])} | {f(x['ret_6m_pct'])} | {vf(x['vol_pct'])} | {x['traded_cr'] or '-'} "
                     f"| {', '.join(x['held_by']) or '-'} |")
    lv = m.get("risk_levels") or {}
    if lv:
        lines += ["", "## Risk levels (thirds of the eligible shares, past year only)", "",
                  "| Level | Shares | Typical yearly swing | Typical worst fall | Typical beta | Typical last month |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for g, x in lv.items():
            lines.append(f"| {g} | {x['count']} | {vf(x['typical_yearly_swing_pct'])} | {f(x['typical_worst_fall_pct'])} "
                         f"| {x['typical_beta'] if x['typical_beta'] is not None else '-'} | {f(x['typical_1m_pct'])} |")
    if m["top20_sectors"]:
        lines += ["", "## Top 20 by industry", ""] + [f"- {x['industry']}: {x['count']}" for x in m["top20_sectors"]]
    if m["held_outside_top35"]:
        lines += ["", "## Held by a paper book but outside the top 35", "",
                  ", ".join(m["held_outside_top35"])]
    return "\n".join(lines) + "\n"


def save(s: dict, folder=REPORTS_DIR) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"screen500_{s['day']}"
    df = pd.DataFrame(s["rows"])
    df["held_by"] = df["held_by"].map(lambda x: " ".join(x))
    for k in ("rank", "money_rank"):                  # whole numbers in Excel, not 1.0
        df[k] = df[k].astype("Int64")
    df.to_csv(folder / f"{stem}.csv", index=False)
    (folder / f"{stem}.md").write_text(to_markdown(s), encoding="utf-8")
    (folder / f"{stem}.json").write_text(json.dumps(s, default=str), encoding="utf-8")
    return {"csv": str(folder / f"{stem}.csv"), "md": str(folder / f"{stem}.md")}


def latest(folder=REPORTS_DIR) -> dict | None:
    files = sorted(folder.glob("screen500_*.json")) if folder.exists() else []
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None
