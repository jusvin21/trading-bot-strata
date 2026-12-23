"""
bot/pipeline.py - "How it runs": the nightly pipeline as a list of steps, each with its live status.

Nothing here runs a step. It only LOOKS at the files each step writes and says, for the newest NSE close:
    done     the step's output for that close exists
    old      only an older output exists (the step did not run for the newest close, or failed)
    missing  the step has never written anything
It also reads the tail of each log in data/live and flags a Python traceback, so a failed night shows red.

The steps, in the order run_daily.bat (7 PM, Mon-Fri) and news_morning.bat (9 AM) run them:
    NSE closing prices -> paper books -> 500-stock screen + risk -> order sheets -> themes -> daily insights
    + watch lists -> grading of the earlier watch lists -> filings and headlines -> monthly letter -> books report
CODING IDEAS: status from artefacts (no extra bookkeeping to forget), one record per step, plain JSON out.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta
from pathlib import Path

import config

DATA = config.DATA_DIR
SCHEDULE = [
    {"task": "TradingBotNews", "time": "09:00", "days": "Mon-Fri", "runs": "news_morning.bat",
     "does": "Reads the night's NSE filings and business headlines before the open."},
    {"task": "TradingBotDaily", "time": "19:00", "days": "Mon-Fri", "runs": "run_daily.bat",
     "does": "Downloads the day's NSE close, updates the paper books and writes every report."},
]
LOGS = {"daily": "run_log.txt", "forward": "forward_log.txt", "reports": "reports_log.txt", "news": "news_log.txt"}


def _mtime(p: Path) -> str | None:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes")
    except OSError:
        return None


def _newest(folder: Path, pattern: str) -> Path | None:
    files = sorted(folder.glob(pattern)) if folder.exists() else []
    return files[-1] if files else None


def _day_of(stem: str, prefix: str) -> str | None:
    x = stem[len(prefix):len(prefix) + 10]
    if len(x) >= 8 and x[:8].isdigit():
        return f"{x[:4]}-{x[4:6]}-{x[6:8]}"
    return x if len(x) == 10 and x[4] == "-" else None


def _log_tail(name: str, n: int = 40) -> dict:
    f = DATA / "live" / name
    if not f.exists():
        return {"file": f"data/live/{name}", "exists": False, "error": False, "last": None, "updated": None}
    try:
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    except OSError:
        lines = []
    err = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].startswith("Traceback")), None)
    # an error counts only if no later line says the run finished
    ok_after = err is not None and any(("Done" in x or "PASS" in x) for x in lines[err:])
    last = next((x.strip() for x in reversed(lines) if x.strip()), None)
    return {"file": f"data/live/{name}", "exists": True, "error": err is not None and not ok_after,
            "last": (last or "")[:200], "updated": _mtime(f)}


def _step(sid, title, what, script, source, out_glob, folder, prefix, ref, view=None, page=None, extra=None):
    f = _newest(folder, out_glob)
    day = _day_of(f.stem, prefix) if f else None
    if f is None:
        status = "missing"
    elif ref is None or day is None or day >= ref:
        status = "done"
    else:
        status = "old"
    rel = str(f.relative_to(DATA)).replace("\\", "/") if f else None
    return {"id": sid, "title": title, "what": what, "script": script, "source": source,
            "status": status, "output": rel, "output_day": day, "updated": _mtime(f) if f else None,
            "view": view if f else None, "page": page, **(extra or {})}


def status() -> dict:
    nse, rep, orders, news = DATA / "nse", DATA / "reports", DATA / "orders", DATA / "news"
    bh = _newest(nse, "bhav_*.bin")
    ref = _day_of(bh.stem, "bhav_") if bh else None
    ymd = ref.replace("-", "") if ref else ""

    steps = [_step("prices", "Get the NSE close", "Downloads NSE's own end-of-day file for every share (the bhavcopy) and the "
                   "close of every NSE index. Kept on disk so nothing is downloaded twice.",
                   "step16_forward.py --daily", "nsearchives.nseindia.com", "bhav_*.bin", nse, "bhav_", ref)]
    ix = nse / f"index_{ymd}.csv"
    steps[0]["extra_files"] = [{"name": "Index closes", "ok": ix.exists()}]

    # paper books: state.json's own last_day
    st = DATA / "forward" / "state.json"
    last = None
    try:
        last = json.loads(st.read_text(encoding="utf-8")).get("last_day") if st.exists() else None
    except Exception:
        pass
    steps.append({"id": "books", "title": "Update the 4 paper books",
                  "what": "Marks every paper position to the new close; on a month's last close, rebalances to the "
                          "frozen momentum rule. Paper money only, nothing goes to a broker.",
                  "script": "step16_forward.py --daily", "source": "the NSE close",
                  "status": "missing" if not last else "done" if (ref is None or last >= ref) else "old",
                  "output": "forward/state.json" if st.exists() else None, "output_day": last,
                  "updated": _mtime(st) if st.exists() else None, "view": None, "page": "/books"})

    steps.append(_step("screen", "Rank the 500 + risk levels",
                       "Ranks the 500 most-traded shares by 12-1 momentum, explains every share left out, and puts each "
                       "in Low, Medium or High risk from its past year.",
                       "step20_reports.py", "the NSE close", "screen500_*.json", rep, "screen500_", ref,
                       view="reports/screen500_{d}.md", page="/stocks500"))
    sheets = sorted(orders.glob(f"order_sheet_{ref}_*.md")) if ref and orders.exists() else []
    s = _step("orders", "Write the 4 order sheets",
              "What each paper book would buy and sell at the next rebalance. A preview on most days; acted on only "
              "after a month's last close.", "step20_reports.py", "the 500 ranking", "order_sheet_*.md", orders,
              "order_sheet_", ref, view="orders/{f}", page="/reports")
    s["extra_files"] = [{"name": p.stem.split("_")[-1] if "_" in p.stem else p.stem, "ok": True} for p in sheets]
    steps.append(s)

    ins = _newest(rep, "insights_*.json")
    themes_ok = watch_n = week_n = None
    if ins:
        try:
            x = json.loads(ins.read_text(encoding="utf-8"))
            themes_ok = bool((x.get("themes") or {}).get("lines"))
            watch_n = len((x.get("watch") or {}).get("rows") or [])
            week_n = len((x.get("week_watch") or {}).get("rows") or [])
        except Exception:
            pass
    t = _step("themes", "Sectors, PSU, banks, gold and silver",
              "Moves of every NSE index (sector, PSU, bank, VIX) and the most-traded gold and silver ETFs over a day, "
              "5 sessions and a month.", "step20_reports.py", "NSE index closes + ETF prices", "insights_*.json", rep,
              "insights_", ref, page="/")
    if themes_ok is False:
        t["status"] = "old" if t["status"] == "done" else t["status"]
        t["note"] = "The newest insights have no themes section (index file missing that day?)."
    steps.append(t)
    i = _step("insights", "Daily insights + watch lists",
              "Breadth, industries, biggest movers and why they moved (market, industry or own news), gaps, unusual "
              "volume, Watch 10 and Week watch 10.", "step20_reports.py", "the NSE close + the 500 ranking",
              "insights_*.json", rep, "insights_", ref, view="reports/insights_{d}.md", page="/")
    i["counts"] = {"watch": watch_n, "week_watch": week_n}
    steps.append(i)

    g = {"id": "grading", "title": "Grade the earlier watch lists",
         "what": "Scores yesterday's Watch 10 (and last week's Week watch) against the middle share. Untested rules: "
                 "the score means nothing until 60 days / 12 weeks.", "script": "step20_reports.py",
         "source": "the earlier lists + today's close", "view": None, "page": "/"}
    rows = []
    for name in ("watch10_log.csv", "week10_log.csv"):
        f = rep / name
        if f.exists():
            try:
                with f.open(encoding="utf-8") as h:
                    rows.append((name, sum(1 for _ in csv.DictReader(h)), _mtime(f)))
            except Exception:
                rows.append((name, 0, _mtime(f)))
    g.update({"status": "done" if rows else "waiting", "output": "reports/watch10_log.csv" if rows else None,
              "output_day": None, "updated": max((r[2] for r in rows if r[2]), default=None),
              "graded": {r[0]: r[1] for r in rows}})
    if not rows:
        g["note"] = "Nothing graded yet: the first lists are graded the evening after they are written."
    steps.append(g)

    steps.append(_step("news", "Filings and headlines",
                       "NSE announcements, results, board meetings, corporate actions and insider trades, plus Economic "
                       "Times and Business Standard headlines (headline + link only), tied to the shares that moved.",
                       "step23_news.py (9 AM) and step20_reports.py (7 PM)", "NSE + ET + BS RSS feeds", "news_*.json",
                       news, "news_", ref, page="/"))
    steps.append(_step("letter", "Monthly letter",
                       "The letter to partners: returns, what changed, mistakes, what the bot will not do. A draft until "
                       "the month's last close.", "step20_reports.py", "the paper books", "letter_*.json", rep, "letter_",
                       ref[:7] if ref else None, view="reports/letter_{d}.md", page="/"))
    steps.append(_step("bookrep", "Paper books report",
                       "Each book's value against the alarm line (-34.6%) and against the engine's own replay.",
                       "step20_reports.py", "the paper books", "books_*.md", rep, "books_", ref,
                       view="reports/books_{d}.md", page="/books"))

    for s in steps:                       # fill the file to open from the template
        if s.get("view") and s.get("output"):
            s["view"] = s["view"].format(d=s.get("output_day") or "", f=Path(s["output"]).name)

    logs = {k: _log_tail(v) for k, v in LOGS.items()}
    now = datetime.now()
    nxt = now.replace(hour=19, minute=0, second=0, microsecond=0)
    while nxt <= now or nxt.weekday() >= 5:   # next weekday 7 PM
        nxt = (nxt + timedelta(days=1)).replace(hour=19, minute=0)
    return {"newest_close": ref, "steps": steps, "schedule": SCHEDULE, "logs": logs,
            "next_daily_run": nxt.isoformat(timespec="minutes"),
            "done": sum(s["status"] == "done" for s in steps), "total": len(steps),
            "waiting": sum(s["status"] == "waiting" for s in steps),
            "to_fix": sum(s["status"] in ("old", "missing") for s in steps),
            "any_error": any(x["error"] for x in logs.values()),
            "note": "Status is read from the files each step writes; this page never runs a step. The scheduled tasks "
                    "run only while the laptop is on and you are signed in."}
