"""
bot/letter.py - the monthly letter to partners, in the style of an annual shareholder letter:
plain words, the scorecard first, what we own and why, what we changed, our mistakes, the risks,
what we will not do, and where the test stands.

THE RULES
  * Every number comes from the paper books' own files (data/forward/state.json and grade.json),
    the Nifty series, and the saved 500-stock screen. Nothing is invented, nothing is forecast.
  * Mistakes are written down even when they are small. A month with none says so.
  * Outputs Markdown and a print-ready HTML page (File > Print > Save as PDF in the browser).
Paper trading project. Not investment advice.
"""
from __future__ import annotations

import html
import json
from datetime import datetime

import numpy as np
import pandas as pd

from bot import forward, screen500

REPORTS_DIR = screen500.REPORTS_DIR
BOOK_NAMES = {"mom": "Momentum (top 20)", "mom_buf35": "Rank buffer 35", "mom_cap10": "Cap 10%",
              "mom_volt": "Risk-sized"}
SECTIONS = ("To our partners", "Scorecard", "What we own and why", "What we changed",
            "Mistakes and surprises", "Risks", "What we will not do", "Where the test stands")
WILL_NOT = [
    "Change the rules in the middle of the test. They were written down and fingerprinted on 1 Dec 2026; "
    "a rule changed after seeing results is a rule fitted to luck.",
    "Test new strategies on the 2014-2026 history. We already used that history to choose this one; "
    "every extra try there makes the 'p = 0.046' weaker.",
    "Use borrowed money, options or intraday leverage in these books.",
    "Call the rule proven before 12 forward months, however good the first ones look.",
    "Put real money behind it before the forward test is complete.",
]


def _f(x, nd=2):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:+.{nd}f}%"


def _rs(x):
    return "n/a" if x is None else f"Rs {x:,.0f}"


def _month_bounds(month: str):
    p = pd.Period(month, "M")
    return p.start_time, p.end_time


def _value_at(marks, book, day_max, capital):
    """The book's last marked value on or before day_max (capital if none yet)."""
    vs = [m for m in marks if m["book"] == book and pd.Timestamp(m["day"]) <= day_max]
    return (vs[-1]["value"], vs[-1]["day"]) if vs else (capital, None)


def _nifty_ret(nifty: pd.Series | None, a: pd.Timestamp | None, b: pd.Timestamp):
    if nifty is None or nifty.empty:
        return None
    s = nifty.dropna().sort_index()
    end = s.loc[:b]
    start = s.loc[:a] if a is not None else s.iloc[:0]
    if end.empty or start.empty:
        return None
    return float(end.iloc[-1] / start.iloc[-1] - 1) * 100


def build(state: dict, grade: dict | None = None, nifty: pd.Series | None = None,
          month: str | None = None, screen: dict | None = None) -> dict:
    """The letter for `month` ('YYYY-MM'; default: the month of the books' last marked day)."""
    marks = state.get("marks", [])
    if not marks:
        raise ValueError("The paper books have no marked days yet; there is nothing to write about.")
    last_day = pd.Timestamp(max(m["day"] for m in marks))
    month = month or f"{last_day:%Y-%m}"
    m0, m1 = _month_bounds(month)
    if m0 > last_day:
        raise ValueError(f"{month} has no marked days yet (last day {last_day.date()}).")
    cap = float(forward.FORWARD["capital"])
    start = pd.Timestamp(state.get("start", forward.FORWARD["start"]))
    books = [b for b in forward.BOOKS if any(m["book"] == b for m in marks)]
    complete = m1 <= last_day or (last_day.month != (last_day + pd.offsets.BDay(1)).month and last_day >= m0)

    # ---- scorecard
    rows = []
    for b in books:
        v0, d0 = _value_at(marks, b, m0 - pd.Timedelta(days=1), cap)
        v1, d1 = _value_at(marks, b, m1, cap)
        dd = [m["drawdown"] for m in marks if m["book"] == b and pd.Timestamp(m["day"]) <= m1]
        rows.append({"book": b, "name": BOOK_NAMES.get(b, b), "value": round(v1, 2), "through": d1,
                     "month_pct": round((v1 / v0 - 1) * 100, 2), "since_start_pct": round((v1 / cap - 1) * 100, 2),
                     "worst_fall_pct": round(min(dd, default=0.0) * 100, 2)})
    first_mark = min(pd.Timestamp(m["day"]) for m in marks)
    nifty_from = (m0 - pd.Timedelta(days=1)) if m0 > first_mark else start - pd.Timedelta(days=1)
    nifty_month = _nifty_ret(nifty, nifty_from, m1)
    nifty_since = _nifty_ret(nifty, start - pd.Timedelta(days=1), m1)
    main = next((r for r in rows if r["book"] == "mom"), rows[0])
    alarm = forward.ALARM_DD * 100

    # ---- holdings at month end (the last rebalance on or before the month's end)
    rebs = [r for r in state.get("rebalances", []) if pd.Timestamp(r["entry"]) <= m1]
    month_rebs = [r for r in rebs if m0 <= pd.Timestamp(r["entry"]) <= m1]
    last_mom = next((r for r in reversed(rebs) if r["book"] == "mom"), None)
    held = last_mom["holdings"] if last_mom else []
    srows = {x["symbol"]: x for x in (screen or {}).get("rows", [])}
    own = [{"symbol": s, "rank": srows.get(s, {}).get("rank"), "mom_12_1_pct": srows.get(s, {}).get("mom_12_1_pct"),
            "industry": srows.get(s, {}).get("industry") or "Unknown"} for s in held]
    own.sort(key=lambda x: (x["rank"] is None, x["rank"] or 0))
    inds = pd.Series([x["industry"] for x in own]).value_counts() if own else pd.Series(dtype=int)
    known = inds.drop("Unknown", errors="ignore")

    # ---- changes this month
    changes = []
    for r in month_rebs:
        prev = next((x for x in reversed(rebs) if x["book"] == r["book"] and x["entry"] < r["entry"]), None)
        before = set(prev["holdings"]) if prev else set()
        after = set(r["holdings"])
        changes.append({"book": r["book"], "entry": r["entry"], "signal": r["signal"],
                        "sold": sorted(before - after), "bought": sorted(after - before),
                        "resized": sorted({x["symbol"] for x in r["sells"] + r["buys"]} & before & after),
                        "charges": r["charges"], "slippage": r["slippage"], "notes": r.get("notes", []),
                        "exposure": r.get("exposure")})

    # ---- mistakes and surprises (facts from the books' own records)
    mistakes = []
    for c in changes:
        for n in c["notes"]:
            mistakes.append(f"{BOOK_NAMES.get(c['book'], c['book'])}, {c['entry']}: {n}.")
    g = grade or {}
    gm = (g.get("books") or {}).get("mom", {})
    for x in gm.get("months", []):
        if m0 <= pd.Timestamp(x["entry"]) <= m1:
            if not x["same_picks"]:
                mistakes.append(f"The paper book and the backtest engine held different shares in the month from "
                                f"{x['entry']} (only paper: {', '.join(x['only_paper']) or '-'}; only engine: "
                                f"{', '.join(x['only_engine']) or '-'}).")
            if abs(x["gap_pct"]) > forward.TRACK_TOL * 100:
                mistakes.append(f"Paper return {x['paper_return_pct']}% vs engine {x['engine_return_pct']}% "
                                f"in the month from {x['entry']}: a gap of {x['gap_pct']} points, above the 1-point limit.")
    if not mistakes:
        mistakes.append("None recorded this month: no skipped orders, no missing prices, and no gap with the "
                        "backtest engine above its limit. We will keep looking.")
    best = max(rows, key=lambda r: r["month_pct"])
    worst = min(rows, key=lambda r: r["month_pct"])
    surprises = []
    if best["book"] != worst["book"]:
        surprises.append(f"The four books, which share one ranking, ended the month {best['month_pct'] - worst['month_pct']:.2f} "
                         f"points apart ({best['name']} {_f(best['month_pct'])}, {worst['name']} {_f(worst['month_pct'])}).")

    # ---- risks
    risks = [
        f"The main book's worst fall so far is {_f(main['worst_fall_pct'])}. The pre-registered alarm is {alarm:.1f}%; "
        f"the 8-year exam's worst fall was -45.5%. Momentum has fallen that far before and will be judged only on the "
        f"full 12 months.",
        "The exam's luck test gave p = 0.046, a narrow pass under the 0.05 bar. That is evidence, not proof.",
    ]
    if len(known):
        top_ind, top_n = known.index[0], int(known.iloc[0])
        risks.append(f"Concentration: {top_n} of the {len(own)} shares in the main book are in {top_ind}. "
                     f"The rule does not limit industries, so one industry's bad month hits the whole book.")
    risks.append("In published studies of past data, momentum's worst losses came when a falling market turned up "
                 "sharply and the previous year's losers led the rebound. The books have no protection against that "
                 "except the alarm line.")

    # ---- where the test stands
    done = len(gm.get("months", []))
    need = forward.FORWARD["months"]
    stand = [f"{g.get('verdict', 'Not graded yet.')}",
             f"Months graded: {done} of {need}. Books marked to {last_day.date()}.",
             "What would change our mind: the alarm line breaking, the paper books failing to match the engine, "
             "or 12 months that trail the top-500 basket after costs."]

    # ---- opening
    mp = main["month_pct"]
    words = f"rose {mp:.2f}%" if mp > 0 else f"fell {abs(mp):.2f}%" if mp < 0 else "was flat"
    vs = "" if nifty_month is None else f", against {_f(nifty_month)} for the Nifty 50"
    period = f"{m0:%B %Y}" + ("" if complete else f" (to {last_day.date()}, the month is not over)")
    opening = [
        f"Our main paper book {words} in {period}{vs}. Since the test began on "
        f"{start.date()} it is {_f(main['since_start_pct'])}" + ("" if nifty_since is None else f"; the Nifty 50 is {_f(nifty_since)}") + ".",
        "One month says almost nothing about a rule that trades once a month. "
        "We report it because we promised to report every month, good or bad.",
    ]
    sec = {
        "To our partners": {"paragraphs": opening},
        "Scorecard": {"paragraphs": [f"Each book started with {_rs(cap)} on {start.date()}. Paper money, real NSE prices, all charges."],
                      "table": {"head": ["Book", "Value", "This month", "Since start", "Worst fall"],
                                "rows": [[r["name"], _rs(r["value"]), _f(r["month_pct"]), _f(r["since_start_pct"]),
                                          _f(r["worst_fall_pct"])] for r in rows]
                                + ([["Nifty 50 (price)", "", _f(nifty_month), _f(nifty_since), ""]] if nifty_month is not None else [])}},
        "What we own and why": {
            "paragraphs": [f"The main book holds {len(own)} shares: the strongest 12-1 month returns among the 500 most traded "
                           f"NSE shares at the last rebalance. We own them because the rule says so, not because of a story about each company."
                           + (f" By industry: {', '.join(f'{k} {int(v)}' for k, v in known.items())}." if len(known) else "")],
            "table": ({"head": ["Share", f"Rank on {screen.get('day')}", "12-1 momentum", "Industry"],
                       "rows": [[x["symbol"], x["rank"] or "-", _f(x["mom_12_1_pct"], 1), x["industry"]] for x in own]}
                      if own and srows else
                      {"head": ["Share"], "rows": [[x["symbol"]] for x in own]} if own else None)},
        "What we changed": {
            "paragraphs": ([f"{BOOK_NAMES.get(c['book'], c['book'])}, {c['entry']} (signal {c['signal']}): sold "
                            f"{len(c['sold'])}{' (' + ', '.join(c['sold']) + ')' if c['sold'] else ''}, bought {len(c['bought'])}"
                            f"{' (' + ', '.join(c['bought']) + ')' if c['bought'] else ''}"
                            + (f", resized {len(c['resized'])} ({', '.join(c['resized'])})" if c['resized'] else "")
                            + f"; charges {_rs(c['charges'])}, "
                            f"slippage {_rs(c['slippage'])}"
                            + (f"; money in shares {c['exposure'] * 100:.0f}%" if c.get("exposure") is not None else "") + "."
                            for c in changes] or ["No rebalance this month."])},
        "Mistakes and surprises": {"paragraphs": mistakes + surprises},
        "Risks": {"paragraphs": risks},
        "What we will not do": {"paragraphs": WILL_NOT},
        "Where the test stands": {"paragraphs": stand},
    }
    return {"kind": "monthly_letter", "month": month, "complete": bool(complete), "last_day": str(last_day.date()),
            "made": datetime.now().isoformat(timespec="seconds"), "sections": [{"title": t, **sec[t]} for t in SECTIONS],
            "scorecard": rows, "nifty_month_pct": None if nifty_month is None else round(nifty_month, 2)}


def to_markdown(L: dict) -> str:
    out = [f"# Letter to partners: {pd.Period(L['month'], 'M').strftime('%B %Y')}", "",
           f"*Paper books marked to {L['last_day']}." + ("" if L["complete"] else " The month is not over; this is a draft.") + "*", ""]
    for i, s in enumerate(L["sections"], 1):
        out += [f"## {i}. {s['title']}", ""]
        for p in s["paragraphs"]:
            out += [p if s["title"] not in ("What we will not do", "Mistakes and surprises", "Risks") else f"- {p}", ""]
        t = s.get("table")
        if t:
            out += ["| " + " | ".join(t["head"]) + " |", "|" + "---|" * len(t["head"])]
            out += ["| " + " | ".join(str(c) for c in r) + " |" for r in t["rows"]] + [""]
    out += ["---", "Paper trading of frozen research rules. Not investment advice. Nothing here places an order."]
    return "\n".join(out)


CSS = """body{font-family:Georgia,'Times New Roman',serif;max-width:760px;margin:40px auto;padding:0 24px;color:#1a1a1a;line-height:1.6}
h1{font-size:28px;margin-bottom:4px}h2{font-size:19px;margin-top:32px;border-bottom:1px solid #ccc;padding-bottom:4px}
.sub{color:#666;font-style:italic}table{border-collapse:collapse;width:100%;font-size:14px;margin:12px 0}
th,td{border-bottom:1px solid #ddd;padding:6px 8px;text-align:left}th{background:#f4f4f4}
.foot{color:#666;font-size:12px;margin-top:40px;border-top:1px solid #ccc;padding-top:8px}
@media print{body{margin:0}h2{page-break-after:avoid}table{page-break-inside:avoid}}"""


def to_html(L: dict) -> str:
    e = html.escape
    title = f"Letter to partners: {pd.Period(L['month'], 'M').strftime('%B %Y')}"
    out = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{e(title)}</title><style>{CSS}</style></head><body>",
           f"<h1>{e(title)}</h1><p class='sub'>Paper books marked to {e(L['last_day'])}."
           + ("" if L["complete"] else " The month is not over; this is a draft.") + "</p>"]
    for i, s in enumerate(L["sections"], 1):
        out.append(f"<h2>{i}. {e(s['title'])}</h2>")
        lst = s["title"] in ("What we will not do", "Mistakes and surprises", "Risks")
        if lst:
            out.append("<ul>" + "".join(f"<li>{e(p)}</li>" for p in s["paragraphs"]) + "</ul>")
        else:
            out += [f"<p>{e(p)}</p>" for p in s["paragraphs"]]
        t = s.get("table")
        if t:
            out.append("<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in t["head"]) + "</tr>"
                       + "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in t["rows"]) + "</table>")
    out.append("<p class='foot'>Paper trading of frozen research rules. Not investment advice. Nothing here places an order.</p></body></html>")
    return "".join(out)


def save(L: dict, folder=REPORTS_DIR) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"letter_{L['month']}"
    (folder / f"{stem}.json").write_text(json.dumps(L, indent=1, default=str), encoding="utf-8")
    (folder / f"{stem}.md").write_text(to_markdown(L), encoding="utf-8")
    (folder / f"{stem}.html").write_text(to_html(L), encoding="utf-8")
    return {"md": str(folder / f"{stem}.md"), "html": str(folder / f"{stem}.html")}


def latest(folder=REPORTS_DIR) -> dict | None:
    files = sorted(folder.glob("letter_*.json")) if folder.exists() else []
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def months(folder=REPORTS_DIR) -> list[str]:
    files = sorted(folder.glob("letter_*.json")) if folder.exists() else []
    return [f.stem.replace("letter_", "") for f in files][::-1]
