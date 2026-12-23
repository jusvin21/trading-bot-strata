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
    lines += ["", "Paper money only. Not advice."]
    return df, "\n".join(lines) + "\n"


def build_all(log=print) -> dict:
    """Write the screen, the 4 order sheets and the books report for the latest close."""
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
        from bot import insights, news
        prev5 = str(pn.days[-6].date()) if len(pn.days) > 6 else None
        th = None
        try:
            from bot import themes
            th = themes.build(list(pn.days[-21:]), fetch=True)
        except Exception as e:
            log(f"Themes skipped: {type(e).__name__}: {e}")
        ins = insights.daily(pn, r=r, books=fw, prev_watch=(insights.latest() or {}).get("watch"),
                             prev_week=(insights.load_day(prev5) or {}).get("week_watch") if prev5 else None, themes=th)
        try:                                      # news needs the internet; the report works without it
            log("Reading exchange filings and headlines...")
            items = news.tag(news.fetch_all(log=log), news.companies_from_list())
            news.save(items, ins["day"])
            prev = str((pd.Timestamp(ins["day"]) - pd.offsets.BDay(1)).date())
            ins["news"] = news.for_day(news.load([prev, ins["day"]]), ins["day"], ins)
        except Exception as e:
            log(f"News skipped: {type(e).__name__}: {e}")
        insights.watch_log(ins)
        insights.watch_log(ins, key="week_watch")
        made.append(insights.save(ins)["md"])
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
