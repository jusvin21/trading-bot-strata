"""
bot/insights.py - the daily equity insights report: what the market did today, where, and why.

Written for someone who trades intraday and wants to understand the day, not be told what to do.
Built at the close from the same price panel the momentum books use (the most-traded 500 NSE
shares), plus the day's raw NSE file when it is on disk (high, low, delivery %).

THE RULES
  * Every number comes from the panel or the NSE file of that day, or the paper books' own files.
    Nothing is downloaded from news sites and nothing is guessed.
  * Facts and measurements only. No forecasts, no tips, no buy or sell words. A test checks.
  * Point in time: the report for day d uses data up to day d's close only. A test checks.

"Why did it move?" (the same split as the founder's note):
    market part = the share's beta x the Nifty's move   (beta from its last 250 daily returns)
    sector part = the median of its industry peers' moves beyond their own market parts
    own part    = what is left: news or events about this company
The largest part names the move. A label is a measurement, not proof of a cause.
Paper trading project. Not investment advice.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

import warnings

import numpy as np
import pandas as pd

from bot import orders, screen500

warnings.filterwarnings("ignore", message="(All-NaN slice|Mean of empty slice|Degrees of freedom)")

BETA_DAYS = 250
VOL_SPIKE = 3.0          # traded value at least 3x its 20-day median
SECTOR_MIN = 3           # an industry needs 3 shares in the universe to be ranked
TOP_N = 10
REPORTS_DIR = screen500.REPORTS_DIR

# words a fact report must never contain (checked in tests/test_insights.py)
BANNED = re.compile(r"\b(buy|buying|sell|selling|target|stop[- ]?loss|recommend\w*|should|will (rise|fall|go)|"
                    r"expect\w*|forecast\w*|tip|sure[- ]shot|guarantee\w*|bullish|bearish)\b", re.I)


def _pct(x, nd=2):
    return None if x is None or not np.isfinite(x) else round(float(x) * 100, nd)


def _f(x):
    return "n/a" if x is None else f"{x:+.2f}%"


def raw_day(day: pd.Timestamp):
    """The day's NSE file with high, low, previous close and delivery %, or None if not on disk."""
    from bot import nse_data, pit
    f = nse_data.RAW_DIR / f"bhav_{day:%Y%m%d}.bin"
    if not f.exists():
        return None
    try:
        return nse_data.parse_bhavcopy(f.read_bytes(), pit.SERIES)
    except Exception:
        return None


def _industry(pn) -> dict:
    return screen500._industry(pn)


# ---------------------------------------------------------------- watch 10 (an UNTESTED rule, graded live)
WATCH_RULE = {
    "name": "Watch 10",
    "written_on": "2026-12-08",
    "rule": ("Among the eligible top-500 shares: the 10 with the best 12-1 momentum rank that also closed UP today "
             "on at least 1.5x their 20-day median traded value. If fewer than 10 qualify, the list is shorter."),
    "graded_by": "next trading day's close-to-close return of the 10 (equal weight) minus the median share's",
    "not_tested": ("This rule was written on 8 Dec 2026 and was NOT tested on past data (the stopping rule forbids "
                   "new history tests). Its only evidence is the live scorecard. Until 60 graded days exist, "
                   "treat any result as noise."),
}
WATCH_MIN_VOL, WATCH_N, WATCH_JUDGE_DAYS = 1.5, 10, 60
WEEK_RULE = {
    "name": "Week watch 10",
    "written_on": "2026-12-08",
    "rule": ("Among the eligible top-500 shares: the 10 with the best 12-1 momentum rank that also rose over the "
             "last 5 sessions on at least 1.2x their usual traded value (5-day median vs the 20 days before)."),
    "graded_by": "the next 5 sessions' return of the 10 (equal weight) minus the median share's",
    "not_tested": WATCH_RULE["not_tested"].replace("60 graded days", "12 graded weeks"),
}


def daily(pn, si: int | None = None, r: dict | None = None, raw=raw_day, books: dict | None = None,
          prev_watch: dict | None = None, prev_week: dict | None = None, themes: dict | None = None) -> dict:
    """The insights for the close of day `si` (default: the panel's last day)."""
    si = len(pn.days) - 1 if si is None else si
    if si < 60:
        raise ValueError("need at least 60 trading days of history before the report day")
    r = r or orders.ranks(pn, si)
    day, prev = pn.days[si], pn.days[si - 1]
    syms = np.array(pn.close.columns)
    c = pn.close.ffill().to_numpy()
    o = pn.open.to_numpy()
    tv = (pn.close * pn.volume).to_numpy()
    universe = np.isfinite(r["score"])
    traded_today = np.isfinite(pn.close.to_numpy()[si])
    u = universe & traded_today
    n = int(u.sum())

    with np.errstate(invalid="ignore", divide="ignore"):
        ret = c[si] / c[si - 1] - 1
        gap = o[si] / c[si - 1] - 1
        intra = c[si] / o[si] - 1
        med20 = np.nanmedian(tv[si - 20:si], axis=0)
        vol_x = tv[si] / med20
        ma50 = np.nanmean(c[si - 49:si + 1], axis=0)
        ma200 = np.nanmean(c[max(0, si - 199):si + 1], axis=0)
        ma50_prev5 = np.nanmean(c[si - 54:si - 4], axis=0)
        hi52 = np.nanmax(c[max(0, si - 251):si], axis=0)
        lo52 = np.nanmin(c[max(0, si - 251):si], axis=0)
        ret5 = c[si] / c[si - 5] - 1

    # Nifty
    nc = pn.nifty_close.reindex(pn.days).ffill().to_numpy()
    nr = np.diff(nc) / nc[:-1]
    nifty = {
        "close": round(float(nc[si]), 2),
        "day_pct": _pct(nc[si] / nc[si - 1] - 1),
        "week_pct": _pct(nc[si] / nc[si - 5] - 1),
        "month_pct": _pct(nc[si] / nc[si - 21] - 1) if si >= 21 else None,
        "vs_20d_avg_pct": _pct(nc[si] / np.nanmean(nc[si - 19:si + 1]) - 1),
        "vs_50d_avg_pct": _pct(nc[si] / np.nanmean(nc[si - 49:si + 1]) - 1),
        "vs_200d_avg_pct": _pct(nc[si] / np.nanmean(nc[max(0, si - 199):si + 1]) - 1),
        "vol_20d_pct": _pct(np.nanstd(nr[si - 20:si], ddof=1) * np.sqrt(252)),
        "vol_1y_pct": _pct(np.nanstd(nr[max(0, si - 250):si], ddof=1) * np.sqrt(252)),
        "day_move_in_sd": round(float((nc[si] / nc[si - 1] - 1) / np.nanstd(nr[max(0, si - 250):si - 1], ddof=1)), 2),
    }

    # betas (last 250 daily returns, up to today)
    R = np.diff(c[max(0, si - BETA_DAYS):si + 1], axis=0) / c[max(0, si - BETA_DAYS):si][:]
    M = nr[max(0, si - BETA_DAYS):si]
    beta = np.full(len(syms), np.nan)
    for j in np.where(u)[0]:
        ok = np.isfinite(R[:, j]) & np.isfinite(M)
        if ok.sum() >= 60 and np.var(M[ok]) > 0:
            beta[j] = np.cov(R[ok, j], M[ok])[0, 1] / np.var(M[ok], ddof=1)
    nday = nc[si] / nc[si - 1] - 1
    mkt_part = np.where(np.isfinite(beta), beta, 1.0) * nday
    excess = ret - mkt_part

    # breadth
    up, down = int((ret[u] > 0.0005).sum()), int((ret[u] < -0.0005).sum())
    above50 = np.isfinite(ma50) & u
    breadth = {
        "shares": n, "up": up, "down": down, "flat": n - up - down,
        "up_pct": round(up / n * 100, 1) if n else None,
        "median_move_pct": _pct(np.nanmedian(ret[u])),
        "above_50d_avg_pct": round(float((c[si][above50] > ma50[above50]).mean() * 100), 1) if above50.any() else None,
        "above_50d_avg_5d_ago_pct": round(float((c[si - 5][above50] > ma50_prev5[above50]).mean() * 100), 1) if above50.any() else None,
        "above_200d_avg_pct": round(float((c[si][u] > ma200[u]).mean() * 100), 1),
        "new_52w_highs": int((u & (c[si] > hi52)).sum()),
        "new_52w_lows": int((u & (c[si] < lo52)).sum()),
        "up_3pct_or_more": int((u & (ret >= 0.03)).sum()),
        "down_3pct_or_more": int((u & (ret <= -0.03)).sum()),
    }

    # sectors
    ind = _industry(pn)
    sec_of = np.array([ind.get(str(s)) or "Unknown" for s in syms])
    sec_rows = []
    for name in sorted(set(sec_of[u])):
        m = u & (sec_of == name)
        if m.sum() < SECTOR_MIN or name == "Unknown":
            continue
        sec_rows.append({"industry": name, "shares": int(m.sum()), "day_pct": _pct(np.nanmedian(ret[m])),
                         "week_pct": _pct(np.nanmedian(ret5[m])), "up": int((ret[m] > 0.0005).sum()),
                         "beyond_market_pct": _pct(np.nanmedian(excess[m]))})
    sec_rows.sort(key=lambda x: -(x["day_pct"] or 0))
    sector_excess = {x["industry"]: x for x in sec_rows}

    # raw NSE file (high, low, delivery) if on disk
    rd = raw(day) if raw else None

    def raw_of(s):
        if rd is None or s not in rd.index:
            return {}
        x = rd.loc[s]
        out = {}
        for k in ("Open", "High", "Low", "Close", "deliv_pct"):
            v = x.get(k) if hasattr(x, "get") else None
            if v is not None and np.isfinite(v):
                out[k] = float(v)
        if {"High", "Low", "Close"} <= out.keys() and out["High"] > out["Low"]:
            out["close_in_range_pct"] = round((out["Close"] - out["Low"]) / (out["High"] - out["Low"]) * 100, 1)
        return out

    rank = r["rank"]

    def why(j):
        s = str(syms[j])
        sec = sec_of[j]
        peers = u & (sec_of == sec)
        peers[j] = False
        known = sec != "Unknown" and peers.sum() >= SECTOR_MIN - 1
        sector_part = float(np.nanmedian(excess[peers])) if known else 0.0
        own = float(ret[j] - mkt_part[j] - sector_part)
        parts = {"market": float(mkt_part[j]), "sector": sector_part, "own": own}
        # the largest part pushing the SAME way as the move names it (a share that rose on a down day
        # did not "move with the market"); if no part pushes that way, the move is the company's own
        same = {k: v for k, v in parts.items() if np.sign(v) == np.sign(ret[j]) and v != 0}
        big = max(same, key=lambda k: abs(same[k])) if same else "own"
        label = {"market": "moved with the market", "sector": "whole industry moved",
                 "own": "company-specific move"}[big]
        return {"label": label, "market_part_pct": _pct(parts["market"]), "sector_part_pct": _pct(sector_part) if known else None,
                "own_part_pct": _pct(own), "beta": None if not np.isfinite(beta[j]) else round(float(beta[j]), 2),
                "industry": None if sec == "Unknown" else sec, "_s": s}

    def row(j):
        w = why(j)
        s = w.pop("_s")
        rk = int(rank[j]) + 1 if np.isfinite(r["score"][j]) else None
        rw = raw_of(s)
        return {"symbol": s, "day_pct": _pct(ret[j]), "gap_pct": _pct(gap[j]), "open_to_close_pct": _pct(intra[j]),
                "week_pct": _pct(ret5[j]), "traded_vs_20d": None if not np.isfinite(vol_x[j]) else round(float(vol_x[j]), 1),
                "traded_cr": None if not np.isfinite(tv[si, j]) else round(float(tv[si, j]) / 1e7, 1),
                "momentum_rank": rk, "momentum_zone": ("Top 20" if rk and rk <= 20 else "Watch 21-35" if rk and rk <= 35 else None),
                "new_52w_high": bool(c[si, j] > hi52[j]), "new_52w_low": bool(c[si, j] < lo52[j]),
                "price": rw.get("Close"),            # raw NSE close only; never the adjusted panel value
                "close_in_range_pct": rw.get("close_in_range_pct"), "delivery_pct": rw.get("deliv_pct"),
                **w}

    idx = np.where(u & np.isfinite(ret))[0]
    by_ret = idx[np.argsort(-ret[idx], kind="stable")]
    gainers = [row(j) for j in by_ret[:TOP_N]]
    losers = [row(j) for j in by_ret[::-1][:TOP_N]]
    gidx = idx[np.isfinite(gap[idx])]
    by_gap = gidx[np.argsort(-gap[gidx], kind="stable")]
    gap_rows = lambda js: [dict(row(j), gap_kept_pct=(round(float(ret[j] / gap[j]) * 100) if abs(gap[j]) > 1e-4 else None))  # noqa: E731
                           for j in js]
    gap_up = gap_rows([j for j in by_gap[:TOP_N] if gap[j] >= 0.01][:5])
    gap_down = gap_rows([j for j in by_gap[::-1][:TOP_N] if gap[j] <= -0.01][:5])
    vidx = idx[np.isfinite(vol_x[idx]) & (vol_x[idx] >= VOL_SPIKE)]
    spikes = [row(j) for j in vidx[np.argsort(-vol_x[vidx], kind="stable")][:TOP_N]]
    highs = sorted([str(syms[j]) for j in idx if c[si, j] > hi52[j]])
    lows = sorted([str(syms[j]) for j in idx if c[si, j] < lo52[j]])

    # how the momentum leaders did
    top20 = [j for j in r["order"][:orders_top(pn)] if np.isfinite(r["score"][j]) and u[j]]
    mom = {"top20_median_pct": _pct(np.nanmedian(ret[top20])) if top20 else None,
           "top20_up": int(sum(ret[j] > 0.0005 for j in top20)), "top20_count": len(top20)}
    if mom["top20_median_pct"] is not None and breadth["median_move_pct"] is not None:
        mom["vs_all_points"] = round(mom["top20_median_pct"] - breadth["median_move_pct"], 2)

    # watch 10 for the next session (facts at today's close only)
    cand = [j for j in r["order"] if u[j] and np.isfinite(r["score"][j]) and ret[j] > 0.0005
            and np.isfinite(vol_x[j]) and vol_x[j] >= WATCH_MIN_VOL][:WATCH_N]
    watch = {**WATCH_RULE, "for_session_after": str(day.date()),
             "rows": [dict(row(j), why_listed=f"momentum rank {int(rank[j]) + 1}, closed {_f(_pct(ret[j]))} on "
                                              f"{vol_x[j]:.1f}x usual traded value") for j in cand]}
    # grade the previous list on today's moves
    graded = None
    if prev_watch and prev_watch.get("for_session_after") == str(prev.date()) and prev_watch.get("rows"):
        col = {s_: j for j, s_ in enumerate(syms)}
        got = [(x["symbol"], ret[col[x["symbol"]]]) for x in prev_watch["rows"]
               if x["symbol"] in col and np.isfinite(ret[col[x["symbol"]]])]
        if got:
            avg = float(np.mean([g for _, g in got]))
            med = float(np.nanmedian(ret[u]))
            graded = {"list_day": str(prev.date()), "graded_on": str(day.date()), "shares": len(got),
                      "avg_pct": _pct(avg), "median_share_pct": _pct(med), "edge_pts": round((avg - med) * 100, 2),
                      "beat_median": int(sum(g > med for _, g in got)),
                      "each": [{"symbol": s_, "day_pct": _pct(g)} for s_, g in got]}
    watch["graded_yesterday"] = graded

    # week watch 10 (next 5 sessions) and the grade of the list made 5 sessions ago
    with np.errstate(invalid="ignore", divide="ignore"):
        tv5 = np.nanmedian(tv[si - 4:si + 1], axis=0) / np.nanmedian(tv[si - 24:si - 4], axis=0)
    wc = [j for j in r["order"] if u[j] and np.isfinite(r["score"][j]) and np.isfinite(ret5[j]) and ret5[j] > 0
          and np.isfinite(tv5[j]) and tv5[j] >= 1.2][:WATCH_N]
    week = {**WEEK_RULE, "for_week_after": str(day.date()),
            "rows": [dict(row(j), week_pct=_pct(ret5[j]), why_listed=f"momentum rank {int(rank[j]) + 1}, "
                                                                     f"week {_f(_pct(ret5[j]))} on {tv5[j]:.1f}x usual traded value")
                     for j in wc]}
    wgraded = None
    if prev_week and si >= 5 and prev_week.get("for_week_after") == str(pn.days[si - 5].date()) and prev_week.get("rows"):
        col = {s_: j for j, s_ in enumerate(syms)}
        got = [(x["symbol"], ret5[col[x["symbol"]]]) for x in prev_week["rows"]
               if x["symbol"] in col and np.isfinite(ret5[col[x["symbol"]]])]
        if got:
            avg, med = float(np.mean([g for _, g in got])), float(np.nanmedian(ret5[u]))
            wgraded = {"list_day": prev_week["for_week_after"], "graded_on": str(day.date()), "shares": len(got),
                       "avg_pct": _pct(avg), "median_share_pct": _pct(med), "edge_pts": round((avg - med) * 100, 2),
                       "beat_median": int(sum(g > med for _, g in got)),
                       "each": [{"symbol": s_, "week_pct": _pct(g)} for s_, g in got]}
    week["graded_last_week"] = wgraded

    # every share, so the report covers the whole list, not only the extremes
    all_rows = [row(j) for j in idx]

    res = {
        "kind": "daily_insights", "day": str(day.date()), "previous_day": str(prev.date()), "watch": watch,
        "week_watch": week, "all": all_rows, "themes": themes,
        "made": datetime.now().isoformat(timespec="seconds"),
        "universe": f"{n} of the most-traded NSE shares that traded on {day.date()}",
        "raw_file": rd is not None,
        "nifty": nifty, "breadth": breadth,
        "sectors": {"leaders": sec_rows[:5], "laggards": sec_rows[::-1][:5], "all": sec_rows},
        "gainers": gainers, "losers": losers, "gap_up": gap_up, "gap_down": gap_down,
        "volume_spikes": spikes, "new_highs": highs, "new_lows": lows,
        "momentum_leaders": mom, "books": books_line(books),
    }
    res["trend"] = trend_lines(res)
    res["risk_notes"] = risk_notes(res)
    res["story"] = story(res)
    return res


def orders_top(pn) -> int:
    return int(getattr(pn, "top", 20))


def books_line(g: dict | None) -> dict | None:
    """The momentum paper books' scorecard, from data/forward/grade.json (no new numbers)."""
    if not g or not g.get("ready"):
        return None
    out = {"last_day": g.get("last_day"), "books": {}}
    for b, h in (g.get("holdings") or {}).items():
        out["books"][b] = {"value": h.get("value"), "since_start_pct": round((h["value"] / 100_000 - 1) * 100, 2)
                           if h.get("value") else None, "shares": len(h.get("stocks", []))}
    return out


def trend_lines(x: dict) -> list[str]:
    n, b = x["nifty"], x["breadth"]
    out = []
    pos = [k for k, lab in (("vs_20d_avg_pct", "20-day"), ("vs_50d_avg_pct", "50-day"), ("vs_200d_avg_pct", "200-day"))
           if n[k] is not None]
    above = [lab for k, lab in (("vs_20d_avg_pct", "20-day"), ("vs_50d_avg_pct", "50-day"), ("vs_200d_avg_pct", "200-day"))
             if n[k] is not None and n[k] > 0]
    below = [lab for k, lab in (("vs_20d_avg_pct", "20-day"), ("vs_50d_avg_pct", "50-day"), ("vs_200d_avg_pct", "200-day"))
             if n[k] is not None and n[k] <= 0]
    if pos:
        join = lambda xs: xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]  # noqa: E731
        avg = lambda xs: "average" if len(xs) == 1 else "averages"  # noqa: E731
        s = "The Nifty closed " + (f"above its {join(above)} {avg(above)}" if above else "")
        s += ("; " if above and below else "") + (f"below its {join(below)} {avg(below)}" if below else "")
        out.append(s + f" (week {_f(n['week_pct'])}, month {_f(n['month_pct'])}).")
    if b["above_50d_avg_pct"] is not None:
        d = b["above_50d_avg_pct"] - (b["above_50d_avg_5d_ago_pct"] or b["above_50d_avg_pct"])
        word = "up from" if d > 0.5 else "down from" if d < -0.5 else "about the same as"
        out.append(f"{b['above_50d_avg_pct']}% of the {b['shares']} shares are above their own 50-day average, "
                   f"{word} {b['above_50d_avg_5d_ago_pct']}% five sessions ago.")
    if n["vol_20d_pct"] is not None and n["vol_1y_pct"]:
        ratio = n["vol_20d_pct"] / n["vol_1y_pct"]
        word = "higher than" if ratio > 1.2 else "lower than" if ratio < 0.8 else "close to"
        out.append(f"The Nifty's day-to-day swings over the last 20 sessions ({n['vol_20d_pct']}% a year) are {word} "
                   f"its 1-year level ({n['vol_1y_pct']}%).")
    return out


def risk_notes(x: dict) -> list[str]:
    n, b, m = x["nifty"], x["breadth"], x["momentum_leaders"]
    out = []
    if n["day_move_in_sd"] is not None and abs(n["day_move_in_sd"]) >= 2:
        out.append(f"Large index day: the Nifty's move was {abs(n['day_move_in_sd']):.1f} times its usual daily "
                   f"size over the last year.")
    if b["up_pct"] is not None and (b["up_pct"] >= 80 or b["up_pct"] <= 20):
        out.append(f"One-sided day: {b['up']} up and {b['down']} down. When almost everything moves together, "
                   f"single-share moves say little about the company.")
    if n["vol_20d_pct"] and n["vol_1y_pct"] and n["vol_20d_pct"] >= 1.5 * n["vol_1y_pct"]:
        out.append("Swings are at least 1.5 times their 1-year level: intraday ranges are wider than usual.")
    if b["above_50d_avg_pct"] is not None and b["above_50d_avg_pct"] < 30:
        out.append(f"Only {b['above_50d_avg_pct']}% of shares are above their 50-day average: most are in "
                   f"short-term downtrends.")
    if m.get("vs_all_points") is not None and m["vs_all_points"] <= -1.5:
        out.append(f"The momentum top 20 lagged the rest by {abs(m['vs_all_points']):.1f} points today "
                   f"(the paper books hold these shares).")
    if b["down_3pct_or_more"] >= max(25, 0.1 * b["shares"]):
        out.append(f"{b['down_3pct_or_more']} shares fell 3% or more.")
    if not out:
        out.append("No unusual market-wide reading today on the measures this report tracks.")
    return out


def story(x: dict) -> list[str]:
    """The 'what happened and why' paragraph: each sentence from a number above."""
    n, b, s = x["nifty"], x["breadth"], x["sectors"]
    out = [f"On {x['day']} the Nifty moved {_f(n['day_pct'])}. Of {b['shares']} shares, {b['up']} rose and "
           f"{b['down']} fell; the middle share moved {_f(b['median_move_pct'])}."]
    if s["leaders"]:
        lead, lag = s["leaders"][0], s["laggards"][0]
        out.append(f"Strongest industry: {lead['industry']} (middle share {_f(lead['day_pct'])}, {lead['up']} of "
                   f"{lead['shares']} up). Weakest: {lag['industry']} ({_f(lag['day_pct'])}, {lag['up']} of {lag['shares']} up).")
    labels = pd.Series([g["label"] for g in x["gainers"] + x["losers"]]).value_counts()
    if len(labels):
        out.append(f"Of the {len(x['gainers']) + len(x['losers'])} biggest movers, {int(labels.get('company-specific move', 0))} "
                   f"were mostly company-specific, {int(labels.get('whole industry moved', 0))} moved with their industry "
                   f"and {int(labels.get('moved with the market', 0))} with the market.")
    if x["volume_spikes"]:
        v = x["volume_spikes"][0]
        k = len(x['volume_spikes'])
        out.append(f"{k} share{'s' if k != 1 else ''} traded at least {VOL_SPIKE:.0f} times their usual value; "
                   f"the largest was {v['symbol']} at {v['traded_vs_20d']}x, moving {_f(v['day_pct'])}.")
    out.append(f"New 52-week highs: {b['new_52w_highs']}; new 52-week lows: {b['new_52w_lows']}.")
    allr = x.get("all") or []
    if s["all"] and allr:
        by = {}
        for g in allr:
            if g.get("industry"):
                by.setdefault(g["industry"], []).append(g)
        for sec in s["leaders"][:3] + s["laggards"][:2]:
            mem = sorted(by.get(sec["industry"], []), key=lambda g: -(g["day_pct"] or 0))
            if mem:
                out.append(f"{sec['industry']} ({_f(sec['day_pct'])} middle share, {sec['up']} of {sec['shares']} up): "
                           f"best {mem[0]['symbol']} {_f(mem[0]['day_pct'])}, weakest {mem[-1]['symbol']} {_f(mem[-1]['day_pct'])}.")
        wk = sorted(s["all"], key=lambda z: -(z["week_pct"] or 0))
        out.append(f"Over the last 5 sessions the Nifty moved {_f(n['week_pct'])}; strongest industry {wk[0]['industry']} "
                   f"({_f(wk[0]['week_pct'])}), weakest {wk[-1]['industry']} ({_f(wk[-1]['week_pct'])}).")
        m = x.get("momentum_leaders") or {}
        if m.get("top20_median_pct") is not None:
            out.append(f"The momentum leaders (top {m['top20_count']}) moved {_f(m['top20_median_pct'])} (middle share), "
                       f"{m['top20_up']} of them up.")
    return out


# ---------------------------------------------------------------- output
def watch_log(x: dict, folder=None, key: str = "watch") -> dict:
    """Append the newest grade to data/reports/<watch10|week10>_log.csv (once per day); return the running score."""
    folder = folder or REPORTS_DIR
    f = folder / ("watch10_log.csv" if key == "watch" else "week10_log.csv")
    g = (x.get(key) or {}).get("graded_yesterday" if key == "watch" else "graded_last_week")
    judge = WATCH_JUDGE_DAYS if key == "watch" else 12
    df = pd.read_csv(f) if f.exists() else pd.DataFrame(columns=["list_day", "graded_on", "shares", "avg_pct",
                                                                  "median_share_pct", "edge_pts", "beat_median"])
    if g and g["graded_on"] not in set(df["graded_on"].astype(str)):
        df = pd.concat([df, pd.DataFrame([{k: g[k] for k in df.columns}])], ignore_index=True)
        df = df.sort_values("graded_on", key=lambda s: s.astype(str), kind="stable")       # a missed evening is graded later
        folder.mkdir(parents=True, exist_ok=True)
        df.to_csv(f, index=False)
    n = len(df)
    e = pd.to_numeric(df["edge_pts"], errors="coerce") if n else pd.Series(dtype=float)
    score = {"days": n, "avg_edge_pts": round(float(e.mean()), 3) if n else None,
             "days_beating_median": int((e > 0).sum()) if n else 0,
             "t_stat": round(float(e.mean() / e.std(ddof=1) * np.sqrt(n)), 2) if n > 2 and e.std(ddof=1) > 0 else None,
             "verdict": (f"Too early: {n} of {judge} graded {'days' if key == 'watch' else 'weeks'}. Any result so far is noise." if n < judge
                         else "Enough days to judge: look at the average edge and t-stat; above 2 would be worth a closer look.")}
    if x.get(key) is not None:
        x[key]["score"] = score
    return score


def texts(x: dict) -> list[str]:
    """Every sentence the report shows (for the no-advice test)."""
    rows = x["gainers"] + x["losers"] + x["gap_up"] + x["gap_down"] + x["volume_spikes"]
    return x["story"] + x["trend"] + x["risk_notes"] + [g["label"] for g in rows] + ((x.get("themes") or {}).get("lines") or [])


def to_markdown(x: dict) -> str:
    b, n = x["breadth"], x["nifty"]

    def table(rows, extra=()):
        if not rows:
            return ["(none today)"]
        head = ["Share", "Day", "Gap", "Open to close", "Traded vs 20d", "Why", "Market / industry / own", "Momentum rank"] + \
            [e[0] for e in extra]
        out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
        for g in rows:
            cells = [g["symbol"], _f(g["day_pct"]), _f(g["gap_pct"]), _f(g["open_to_close_pct"]),
                     f"{g['traded_vs_20d']}x" if g["traded_vs_20d"] else "n/a", g["label"],
                     f"{_f(g['market_part_pct'])} / {_f(g['sector_part_pct'])} / {_f(g['own_part_pct'])}",
                     str(g["momentum_rank"] or "-")] + [str(g.get(k)) for _, k in extra]
            out.append("| " + " | ".join(cells) + " |")
        return out

    late = ["*Made on a later evening, with the prices up to this day's close only.*", ""] if x.get("made_late") else []
    L = [f"# Daily equity insights: {x['day']}", "", f"*{x['universe']}. Facts from NSE data, not advice.*", "", *late,
         "## What happened and why", ""] + x["story"] + ["", "## Trend", ""] + [f"- {t}" for t in x["trend"]]
    th = x.get("themes")
    if th:
        L += ["", "## Themes: sectors, PSU, banks, gold and silver", ""] + [f"- {t}" for t in th["lines"]]
        L += ["", "| Index or ETF | Group | Day | 5 sessions | ~Month |", "|---|---|---|---|---|"]
        for z in sorted(th["indices"] + th["etfs"], key=lambda z: -(z["week_pct"] if z["week_pct"] is not None else -999)):
            L.append(f"| {z['name']} | {z['group']} | {_f(z['day_pct'])} | {_f(z['week_pct'])} | {_f(z['month_pct'])} |")
    L += ["", "## Market at a glance", "",
          f"| Nifty | Day | Week | Month | Up / down | Above 50-day avg | Above 200-day avg | 52w highs / lows |",
          "|---|---|---|---|---|---|---|---|",
          f"| {n['close']:,} | {_f(n['day_pct'])} | {_f(n['week_pct'])} | {_f(n['month_pct'])} | {b['up']} / {b['down']} "
          f"| {b['above_50d_avg_pct']}% | {b['above_200d_avg_pct']}% | {b['new_52w_highs']} / {b['new_52w_lows']} |"]
    L += ["", "## Industries", "", "| Industry | Shares | Day (middle share) | Week | Beyond market | Up |", "|---|---|---|---|---|---|"]
    for s in x["sectors"]["all"]:
        L.append(f"| {s['industry']} | {s['shares']} | {_f(s['day_pct'])} | {_f(s['week_pct'])} | {_f(s['beyond_market_pct'])} | {s['up']} |")
    L += ["", "## Biggest gainers", ""] + table(x["gainers"]) + ["", "## Biggest losers", ""] + table(x["losers"])
    L += ["", "## Gaps at the open", "", "Gap kept = how much of the opening gap was still there at the close.", ""]
    L += ["**Gap up (1% or more)**", ""] + table(x["gap_up"], (("Gap kept %", "gap_kept_pct"),))
    L += ["", "**Gap down (1% or more)**", ""] + table(x["gap_down"], (("Gap kept %", "gap_kept_pct"),))
    L += ["", f"## Unusual volume (at least {VOL_SPIKE:.0f}x the 20-day median)", ""] + table(x["volume_spikes"])
    m = x["momentum_leaders"]
    vs = "n/a" if m.get("vs_all_points") is None else f"{m['vs_all_points']:+.2f}"
    L += ["", "## Momentum leaders today", "",
          f"The current top {m['top20_count']} by 12-1 momentum: middle share {_f(m['top20_median_pct'])}, "
          f"{m['top20_up']} up ({vs} points vs all shares)."]
    if x.get("books"):
        L += ["", "Paper books (since 1 Dec 2026): " + "; ".join(
            f"{k} {_f(v['since_start_pct'])}" for k, v in x["books"]["books"].items())]
    w = x.get("watch")
    if w:
        L += ["", f"## Watch 10 for the session after {w['for_session_after']} (untested rule, graded live)", "",
              w["rule"], "", f"*{w['not_tested']}*", ""]
        L += [f"{i}. {g['symbol']}: {g['why_listed']}" for i, g in enumerate(w["rows"], 1)] or ["(no share met the rule today)"]
        gy = w.get("graded_yesterday")
        if gy:
            L += ["", f"Yesterday's list ({gy['list_day']}) on {gy['graded_on']}: average {_f(gy['avg_pct'])} vs the median "
                  f"share {_f(gy['median_share_pct'])} ({gy['edge_pts']:+.2f} points); {gy['beat_median']} of {gy['shares']} beat the median."]
        sc = w.get("score")
        if sc:
            L += ["", f"Running score: {sc['verdict']}"]
    wk = x.get("week_watch")
    if wk:
        L += ["", f"## Week watch 10, for the 5 sessions after {wk['for_week_after']} (untested rule, graded live)", "",
              wk["rule"], ""]
        L += [f"{i}. {g['symbol']}: {g['why_listed']}" for i, g in enumerate(wk["rows"], 1)] or ["(no share met the rule)"]
        gw = wk.get("graded_last_week")
        if gw:
            L += ["", f"The list from {gw['list_day']}, 5 sessions later: average {_f(gw['avg_pct'])} vs the median share "
                  f"{_f(gw['median_share_pct'])} ({gw['edge_pts']:+.2f} points); {gw['beat_median']} of {gw['shares']} beat the median."]
        if wk.get("score"):
            L += ["", f"Running score: {wk['score']['verdict']}"]
    nw = x.get("news")
    if nw:
        L += ["", "## Filings and headlines near the moves", ""] + nw["lines"] + [""]
        for m in nw["movers_with_news"]:
            L.append(f"**{m['symbol']}** ({_f(m['day_pct'])}, {m['label']})")
            L += [f"- [{h['source']}] {h['title']} ({h['published'][11:16] if h['published'] else ''}) {h['link']}"
                  for h in m["headlines"]]
        if nw.get("top"):
            L += ["", "*Filings and headlines naming a share on our list (exchange filings first):*", ""]
            L += [f"- {', '.join(h['symbols'])} [{h['source']}, {h['catalyst']}] {h['title']}"
                  + (f": {h['summary'][:140]}" if h.get('summary') else "") for h in nw["top"]]
        for cat, xs in nw["catalysts"].items():
            L += ["", f"*{cat}*: " + "; ".join(f"{', '.join(h['symbols'])}: {h['title']}" for h in xs[:8])]
    L += ["", "## Risk notes", ""] + [f"- {t}" for t in x["risk_notes"]]
    L += ["", "---", "How 'why' is measured: market part = beta x Nifty move; industry part = median move of "
          "industry peers beyond the market; own part = the rest. A label measures, it does not prove a cause. "
          "Paper trading project; not investment advice."]
    return "\n".join(L)


def save(x: dict, folder=REPORTS_DIR) -> dict:
    """Write the day's insights. A rebuild of the same day never throws away a watch list it did not make
    (Day 24: on 8 Dec an older copy of the code rebuilt the day without lists, so the 9 Dec grade was lost)."""
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"insights_{x['day']}"
    old_f = folder / f"{stem}.json"
    if old_f.exists():
        try:
            old = json.loads(old_f.read_text(encoding="utf-8"))
            for k in ("watch", "week_watch", "themes", "news"):
                if not (x.get(k) or {}) and (old.get(k) or {}):
                    x[k] = old[k]
                    x.setdefault("kept_from_earlier_build", []).append(k)
        except Exception:
            pass
    (folder / f"{stem}.json").write_text(json.dumps(x, indent=1, default=str), encoding="utf-8")
    (folder / f"{stem}.md").write_text(to_markdown(x), encoding="utf-8")
    return {"json": str(folder / f"{stem}.json"), "md": str(folder / f"{stem}.md")}


def latest(folder=REPORTS_DIR) -> dict | None:
    files = sorted(folder.glob("insights_*.json")) if folder.exists() else []
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def history(folder=REPORTS_DIR, n: int = 30) -> list[str]:
    files = sorted(folder.glob("insights_*.json")) if folder.exists() else []
    return [f.stem.replace("insights_", "") for f in files[-n:]][::-1]


def load_day(day: str, folder=REPORTS_DIR) -> dict | None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or ""):
        return None
    f = folder / f"insights_{day}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
