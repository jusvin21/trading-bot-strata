"""
step20_reports.py - write every report the app shows (app build, part 2).

Run it on the laptop after run_daily.bat has saved the day's NSE file (run_daily.bat now calls it):

    venv\\Scripts\\python step20_reports.py

Writes, for the latest close:
  data/reports/screen500_<day>.csv/.md   the 500-stock momentum screen
  data/orders/order_sheet_<day>_<book>   the order sheet of each of the 4 paper books
  data/reports/books_<day>.csv/.md       the paper books against the alarm line and the engine
The app's Reports page lists them and has the same "Build reports" button.
Paper-trading output of frozen research rules. Not investment advice. Nothing is sent to a broker.
"""
from bot import reports, runlock

if __name__ == "__main__":
    with runlock.run_lock(wait=runlock.SCHEDULED_WAIT):
        res = reports.build_all()
    print("\n".join(res["made"]))
