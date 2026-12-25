"""
bot/watchdog.py - tells you when the nightly run did NOT produce today's reports (Day 24).

Why: from 6 to 9 Dec the 7 PM task never ran, and nothing said so; the reports only existed when
"Update data" was pressed by hand. A pipeline that fails silently is worse than one that fails loudly.

What it does: reads bot/pipeline.status() (the same check as the app's "How it runs" page). If any step
is not done for the newest close, or a run log shows an error, it
    - writes one line to data/live/watchdog_log.txt, and
    - on Windows, shows a pop-up box that stays until you press OK (PowerShell, no extra installs).
It changes nothing and runs nothing else. run_daily.bat calls it as its last line.

    venv\\Scripts\\python -m bot.watchdog            check now
    venv\\Scripts\\python -m bot.watchdog --test     show a test pop-up
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime

import config
from bot import nse_data, pipeline

LOG = config.DATA_DIR / "live" / "watchdog_log.txt"


def problems(st: dict, today: str | None = None) -> list[str]:
    """Plain-English list of what is wrong; empty when everything for the newest close is done.
    today (YYYY-MM-DD): on a weekday after the evening run, the newest close itself should be today."""
    out = []
    ref = st.get("newest_close")
    if ref is None:
        out.append("No NSE daily file found at all.")
    elif today and ref < today:
        out.append(f"The newest NSE close on disk is {ref}, not {today}: today's data was not downloaded.")
    for s in st.get("steps", []):
        if s["status"] in ("old", "missing"):
            out.append(f"{s['title']}: {'not run for ' + ref if s['status'] == 'old' and ref else 'never ran'}.")
    for k, l in (st.get("logs") or {}).items():
        if l.get("error"):
            out.append(f"The {k} log ends with an error: {l.get('last') or ''}"[:160])
    return out


def notify(title: str, text: str) -> bool:
    """A Windows pop-up box that stays on screen until you press OK (Day 24b: the corner balloon was easy
    to miss and Windows 11 can silence it). Returns False (and does nothing) on other systems or on failure."""
    if not sys.platform.startswith("win"):
        return False
    t, h = text.replace("'", "''")[:400], title.replace("'", "''")
    ps = ("Add-Type -AssemblyName PresentationFramework; "
          f"[System.Windows.MessageBox]::Show('{t}', '{h}', 'OK', 'Warning') | Out-Null")
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except Exception:
        return False


def check(now: datetime | None = None, quiet: bool = False) -> dict:
    now = now or datetime.now()
    expect_today = now.weekday() < 5 and now.hour >= 19      # after the 7 PM run on a weekday
    closed = expect_today and nse_data.holiday_note(now.date()) is not None     # NSE had no new file today
    st = pipeline.status()
    bad = problems(st, now.date().isoformat() if expect_today and not closed else None)
    line = f"{now:%Y-%m-%d %H:%M}  " + ("OK: all steps done for " + str(st.get("newest_close"))
                                       + (" (NSE had no new file today, as on a holiday)" if closed else "") if not bad
                                       else "PROBLEM: " + " | ".join(bad))
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    shown = False
    if bad and not quiet:
        shown = notify("Trading bot: last run incomplete",
                       f"{len(bad)} problem(s). {bad[0]} Open the app's 'How it runs' page or press Update data.")
    print(line)
    return {"ok": not bad, "problems": bad, "notified": shown, "newest_close": st.get("newest_close")}


if __name__ == "__main__":
    if "--test" in sys.argv:
        print("Test notification shown." if notify("Trading bot: test", "The watchdog can reach you.") else
              "Notifications only work on Windows.")
    else:
        check()
