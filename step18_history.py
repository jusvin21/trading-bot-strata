"""
step18_history.py - day 18: fetch 8 more years of NSE history (Jan 2014 - Oct 2021) for the final backtest.

WHY MORE YEARS, NOT MORE STOCKS:
  Our 5 years (Nov 2021 - Nov 2026) were used to build and choose the momentum rules, so they
  cannot also prove them. Jan 2014 - Oct 2021 was never looked at. It has the 2015-16 fall, the
  2018 mid-cap crash and the 2020 COVID crash, which our 5 years do not. That makes it the honest exam.

WHAT IT DOES (safe to stop and restart: saved days are skipped):
  python step18_history.py download   # ~2,040 weekdays into data/nse_hist (about 30-90 min)
  python step18_history.py build      # data/nse_hist + data/nse -> data/pit/panel_long.pkl
The daily bot keeps using data/nse and data/pit/panel.pkl, which this script never changes.

CODING IDEAS: monkey-patching a module setting for one run, resumable downloads, separate output files.
STOCK IDEAS: out-of-sample in TIME, market regimes, survivorship-free history.
"""
import sys
from datetime import date

import config
from bot import nse_data, pit

HIST = config.DATA_DIR / "nse_hist"
START, END = date(2014, 1, 1), date(2021, 10, 31)
OLD_FORMAT_FIRST = [u for u in nse_data.BHAV_URLS if "historical/EQUITIES" in u] + \
                   [u for u in nse_data.BHAV_URLS if "historical/EQUITIES" not in u]


def download():
    main_dir = nse_data.RAW_DIR
    nse_data.RAW_DIR = HIST                      # fetch_day saves here instead of data/nse
    nse_data.BHAV_URLS = OLD_FORMAT_FIRST        # the "cm...bhav.csv.zip" archive covers these years
    try:
        out = pit.download(START, END, pause=0.3)
    finally:
        nse_data.RAW_DIR = main_dir
    print(f"DONE download: {out['trading_days']} trading days saved, {len(out['missing'])} weekdays not found")
    if out["missing"]:
        print("first missing:", out["missing"][:10])


def build():
    p = pit.build_panel(refresh=True, raw_dirs=[HIST, nse_data.RAW_DIR],
                        panel_path=pit.PIT_DIR / "panel_long.pkl",
                        actions_path=pit.PIT_DIR / "corp_actions_long.csv")
    c = p["close"]
    print(f"DONE build: {c.shape[0]} days x {c.shape[1]} shares, {c.index[0].date()} to {c.index[-1].date()}")


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    if step in ("download", "all"):
        download()
    if step in ("build", "all"):
        build()
