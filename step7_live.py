"""
STEP 7 (day 6) - run the live paper-trading bot for today.
Run after 3:30 PM IST on a trading day (or let setup_schedule.bat do it daily):
      python step7_live.py              (update prices, trade, write report)
      python step7_live.py --no-update  (use already-saved prices)
      python step7_live.py --reset      (start a fresh Rs 1,00,000 account; old one is backed up)

The account is saved in data/live/. Daily reports: data/live/reports/<date>.md
"""
import shutil
import sys
from datetime import datetime

import config
from bot import runlock
from bot.live import run_day

_lock = runlock.acquire(wait=runlock.SCHEDULED_WAIT)      # held until this script ends; see bot/runlock.py

if "--reset" in sys.argv and config.LIVE_DIR.exists():
    backup = config.DATA_DIR / f"live_backup_{datetime.now():%Y%m%d_%H%M%S}"
    shutil.move(str(config.LIVE_DIR), str(backup))
    print(f"Old account moved to {backup}")

res = run_day(update_data="--no-update" not in sys.argv)
if res.get("reports"):
    print("\n" + res["reports"][-1])
# The Founder's note: world markets, India corner and the 10 insights of the day.
try:
    from bot import briefing
    briefing.save()
    print("Founder's note updated (data/cache/briefing.json).")
except Exception as e:  # the note must never stop the trading run
    print(f"Founder's note skipped: {e}")
print("STEP 7 DONE. Open the dashboard's 'Live account' page to see it.")
