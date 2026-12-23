"""
bot/reports.py - the REPORTS SYSTEM (app build, part 2).

WHAT IT DOES
  One call, build_all(), writes every report the app shows, each as CSV (for Excel) and Markdown
  (to read), into data/reports and data/orders:
    1. screen500_<day>   : the 500-stock momentum screen (bot/screen500.py)
    2. order_sheet_<day>_<book> : the order sheet for each of the 4 paper books (bot/orders.py)
    3. books_<day>       : the paper books: value, return, worst fall against the alarm line,
                           and whether live trading matched the backtest engine
  list_reports() lists them for the Reports page; path_for() checks a requested file name so a
  download can never read outside these two folders.

WHAT IT IS NOT
  Not advice. Nothing is sent to a broker. Run it after run_daily.bat has saved the day's NSE file,
  so the order sheets have raw prices (without them, share counts are left blank, never guessed).

CODING IDEAS: one builder for the button and the scheduled run (same output either way), a
  whitelist of folders and file types for downloads (no path tricks), a log callback for progress.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

import pandas as pd

import config
from bot import forward, lowvol, orders, screen500

REPORTS_DIR = screen500.REPORTS_DIR
FOLDERS = {"reports": REPORTS_DIR, "orders": orders.ORDERS_DIR}
SAFE_NAME = re.compile(r"^[A-Za-z0-9_\-]+\.(csv|md|json|html)$")
KINDS = (("screen500_", "500-stock screen"), ("order_sheet_", "Order sheet"), ("books_", "Paper books"),
         ("insights_", "Daily insights"), ("letter_", "Monthly letter"), ("dryrun_", "Month-end dry run"))


def books_report(fw: dict) -> tuple[pd.DataFrame, str]:
    """The paper books' state from data/forward/grade.json, as a table and as Markdown."""
    if not fw.get("ready"):
        return pd.DataFrame(), f"# Paper books\n\n{fw.get('reason', 'Not run yet.')}\n"
    cap = forward.FORWARD["capital"]
    alarm = forward.ALARM_DD * 100
    rows = []
    for b in forward.BOOKS:
        h = fw.get("holdings", {}).get(b, {})
        g = fw.get("books", {}).get(b, {})
        ch = g.get("checks", {})
        v = h.get("value")
        rows.append({"book": b, "rule": orders.BOOK_NOTES.get(b, ""), "value_rs": v, "cash_rs": h.get("cash"),
                     "return_pct": round((v / cap - 1) * 100, 2) if v else None,
                     "worst_fall_pct": g.get("worst_drawdown_pct"), "alarm_line_pct": round(alarm, 1),
                     "alarm_fired": ch.get("alarm"), "months_graded": len(g.get("months", [])),
                     "same_picks_as_engine": ch.get("same_picks"), "tracking_ok": ch.get("tracking"),
                     "costs_ok": ch.get("costs"), "holdings": len(h.get("stocks", []))})
    df = pd.DataFrame(rows)
    f = lambda x: "-" if x is None else f"{x:+.2f}%"   # noqa: E731
    yn = lambda x: "not yet" if x is None else ("yes" if x else "NO")   # noqa: E731
    lines = [f"# Paper books, close of {fw.get('last_day')}", "",
             f"Started {forward.FORWARD['start']} with Rs {cap:,.0f} each. Verdict: {fw.get('verdict')}.",
             f"Alarm line: a fall deeper than {alarm:.1f}% stops the test.", "",
             "| Book | Value (Rs) | Return | Worst fall | Alarm | Months graded | Same picks as engine | Tracking | Costs |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for x in rows:
        lines.append(f"| {x['book']} | {x['value_rs'] or 0:,.0f} | {f(x['return_pct'])} | {f(x['worst_fall_pct'])} "
                     f"| {'FIRED' if x['alarm_fired'] else 'ok'} | {x['months_graded']} | {yn(x['same_picks_as_engine'])} "
                     f"| {yn(x['tracking_ok'])} | {yn(x['costs_ok'])} |")
    for b in forward.BOOKS:
        st = fw.get("holdings", {}).get(b, {}).get("stocks", [])
        if st:
            lines += ["", f"## {b} holdings", "",
                      ", ".join(f"{s['symbol']} ({s['weight_pct']}%)" for s in st)]
    if fw.get("not_judged"):
        lines += ["", f"Not judged by this test: {fw['not_judged']}"]
    lines += ["", "Not counted in these books: dividends (the Nifty 50's are about 1.3% a year), interest on idle cash, and tax on gains. "
              "The Nifty 50 they are compared with is the price index, without its dividends either."]
    lines += ["", "Paper money only. Not advice."]
    return df, "\n".join(lines) + "\n"


CATCH_UP = 15        # look back at most this many sessions for evenings on which the reports were not made


def missed_days(pn, folder=REPORTS_DIR, look_back: int = CATCH_UP) -> list[int]:
    """Rows of the panel, oldest first, that have no daily insights although older insights exist (laptop off, no internet)."""
    have = sorted(f.stem.replace("insights_", "") for f in folder.glob("insights_*.json")) if folder.exists() else []
    if not have:
        return []
    n = len(pn.days)
    return [i for i in range(max(n - 1 - look_back, 0), n - 1) if have[0] < str(pn.days[i].date()) and str(pn.days[i].date()) not in have]


def day_insights(pn, si: int, r: dict, books=None, items: list | None = None, log=print, folder=REPORTS_DIR) -> dict:
    """The daily insights of row si, with themes, the grades of the earlier watch lists and the news of that day."""
    from bot import insights, news
    day, back = str(pn.days[si].date()), lambda k: insights.load_day(str(pn.days[si - k].date()), folder) or {}  # noqa: E731
    th = None
    try:
        from bot import themes
        th = themes.build(list(pn.days[max(si - themes.MONTH, 0):si + 1]), fetch=True)
    except Exception as e:
        log(f"Themes skipped: {type(e).__name__}: {e}")
    ins = insights.daily(pn, si, r=r, books=books, prev_watch=back(1).get("watch"), prev_week=back(5).get("week_watch"), themes=th)
    if items is not None:
        ins["news"] = news.for_day(items, day, ins)
    insights.watch_log(ins, folder)
    insights.watch_log(ins, folder, key="week_watch")
    return ins


def catch_up(pn, items: list | None = None, log=print, folder=REPORTS_DIR) -> list[str]:
    """Make the screen and the insights of missed evenings, each with the prices up to that evening only. A report that was
    made on time but could not grade the missing watch list gets that grade now."""
    from bot import insights
    made, late = [], missed_days(pn, folder)
    for si in late:
        day = pn.days[si]
        raw = forward.nse_raw(day)
        if raw is None:
            log(f"{day.date()}: no NSE file, its reports cannot be made")
            continue
        r = orders.ranks(pn, si)
        s = screen500.snapshot(pn, r=r, prices=raw["Close"])
        s["made_late"] = True
        made.append(screen500.save(s, folder)["md"])
        ins = day_insights(pn, si, r, items=items, log=log, folder=folder)
        ins["made_late"] = True
        made.append(insights.save(ins, folder)["md"])
        log(f"{day.date()}: missed evening, screen and insights made now")
    for si in sorted({s + k for s in late for k in (1, 5)} - set(late)):
        old = insights.load_day(str(pn.days[si].date()), folder) if si < len(pn.days) - 1 else None
        if not old:
            continue
        new, changed = day_insights(pn, si, orders.ranks(pn, si), log=log, folder=folder), False
        for key, grade in (("watch", "graded_yesterday"), ("week_watch", "graded_last_week")):
            if new[key].get(grade) and old.get(key) and not old[key].get(grade):
                old[key] |= {grade: new[key][grade], "score": new[key]["score"]}
                changed = True
        if changed:
            insights.save(old, folder)
            log(f"{pn.days[si].date()}: grade of the earlier watch list added")
    return made


def read_news(pn, log=print) -> list | None:
    """Tonight's filings and headlines (saved), plus the saved ones of the last weeks. None without internet and saved files."""
    from bot import news
    days = pd.date_range(pn.days[max(len(pn.days) - CATCH_UP - 2, 0)], pn.days[-1] + pd.Timedelta(days=1))
    try:
        log("Reading exchange filings and headlines...")
        news.save(news.tag(news.fetch_all(log=log), news.companies_from_list()), str(pn.days[-1].date()))
    except Exception as e:
        log(f"News skipped: {type(e).__name__}: {e}")
    return news.load([str(d.date()) for d in days]) or None


def build_all(log=print) -> dict:
    """Write the screen, the 4 order sheets and the books report for the latest close, and catch up on missed evenings."""
    log("Loading the point-in-time price panel...")
    pn = lowvol.make_panel("pit", exam=True)
    day = pn.days[-1]
    raw = forward.nse_raw(day)
    prices = raw["Close"] if raw is not None else None
    if raw is None:
        log(f"No raw NSE file for {day.date()}: order sheets will leave share counts blank.")
    state = json.loads(forward.STATE.read_text(encoding="utf-8")) if forward.STATE.exists() else None
    r = orders.ranks(pn)
    made = []

    log("Ranking the 500 stocks...")
    s = screen500.snapshot(pn, state=state, r=r, prices=prices)
    made.append(screen500.save(s)["md"])

    log("Writing the order sheets...")
    for book in forward.BOOKS:
        held, cash = {}, 0.0
        if state is not None and prices is not None:
            try:
                held = orders.held_from_state(state, book, pn, prices)
                cash = float(state["books"].get(book, {}).get("cash", 0.0))
            except ValueError as e:
                log(f"{book}: {e} Sheet made from cash instead.")
                held, cash = {}, 0.0
        sh = orders.sheet(pn, book, held=held, prices=prices, r=r, cash=cash)
        made.append(orders.save(sh)["md"])

    log("Writing the daily insights...")
    fw = forward.load()
    try:
        from bot import insights
        items = read_news(pn, log)
        made += catch_up(pn, items, log)          # first the missed evenings, so that their watch lists can be graded
        made.append(insights.save(day_insights(pn, len(pn.days) - 1, r, books=fw, items=items, log=log))["md"])
    except Exception as e:                       # the insights must never stop the other reports
        log(f"Daily insights skipped: {type(e).__name__}: {e}")

    if state is not None and state.get("marks"):
        log("Writing the monthly letter (a draft until the month ends)...")
        try:
            from bot import letter
            made.append(letter.save(letter.build(state, fw if fw.get("ready") else None, pn.nifty_close, screen=s))["md"])
        except Exception as e:
            log(f"Monthly letter skipped: {type(e).__name__}: {e}")

    log("Writing the paper books report...")
    df, md = books_report(fw)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"books_{fw.get('last_day') or str(day.date())}"
    if len(df):
        df.to_csv(REPORTS_DIR / f"{stem}.csv", index=False)
    (REPORTS_DIR / f"{stem}.md").write_text(md, encoding="utf-8")
    made.append(str(REPORTS_DIR / f"{stem}.md"))
    log(f"Done: {len(made)} reports for the close of {day.date()}.")
    return {"day": str(day.date()), "made": made}


def _kind(name: str) -> str:
    return next((label for p, label in KINDS if name.startswith(p)), "Other")


def list_reports() -> list[dict]:
    """Every report file, newest first, grouped by stem (one entry per report, with its formats)."""
    seen = {}
    for folder_key, folder in FOLDERS.items():
        if not folder.exists():
            continue
        for f in folder.iterdir():
            if not (f.is_file() and SAFE_NAME.match(f.name)) or f.suffix == ".json":
                continue
            key = (folder_key, f.stem)
            m = re.search(r"(\d{4}-\d{2}-\d{2})", f.stem)
            e = seen.setdefault(key, {"folder": folder_key, "stem": f.stem, "kind": _kind(f.stem),
                                      "day": m.group(1) if m else None, "formats": [], "modified": None})
            e["formats"].append(f.suffix[1:])
            mt = datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds")
            e["modified"] = max(e["modified"] or mt, mt)
    out = sorted(seen.values(), key=lambda x: (x["day"] or "", x["modified"] or ""), reverse=True)
    for e in out:
        e["formats"].sort()
        e["book"] = e["stem"][len("order_sheet_") + 11:] if e["stem"].startswith("order_sheet_") else None
    return out


def path_for(folder: str, name: str):
    """The file for a download, or None. Only known folders, plain names and csv/md/json."""
    base = FOLDERS.get(folder)
    if base is None or not SAFE_NAME.match(name):
        return None
    f = (base / name).resolve()
    if f.parent != base.resolve() or not f.is_file():
        return None
    return f
