"""
config.py - one place for every setting the bot uses.

CODING IDEA: constants. Values written in CAPITALS are settings we never
change while the program runs. Keeping them in one file means you change a
setting once instead of hunting through every script.
"""
import sys
from pathlib import Path

# Folder this file lives in. Path() works on Windows and Mac/Linux alike.
# When running as TradingBot.exe, use the folder the .exe sits in, so it finds data/.
if getattr(sys, "frozen", False):
    PROJECT_DIR = Path(sys.executable).resolve().parent
else:
    PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"
DAILY_DIR = DATA_DIR / "daily"        # one CSV per stock, daily candles
INTRADAY_DIR = DATA_DIR / "intraday"  # one CSV per stock, 15-minute candles
UNIVERSE_FILE = DATA_DIR / "nifty50.csv"

# Official Nifty 50 constituent list published by NSE Indices.
# The index changes a few times a year, so we download it instead of typing it.
NIFTY50_URLS = [
    "https://archives.nseindia.com/content/indices/ind_nifty50list.csv",
    "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv",
]

# Used only if the download above fails: large, liquid stocks that have been
# in the Nifty 50 for many years. Enough to keep building.
FALLBACK_SYMBOLS = [
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY",
    "ITC", "SBIN", "BHARTIARTL", "LT", "HINDUNILVR",
]

# Benchmark: the Nifty 50 index itself. ^NSEI is its Yahoo Finance code.
BENCHMARK = "^NSEI"

# How much history to download.
DAILY_PERIOD = "5y"        # 5 years of daily candles
INTRADAY_PERIOD = "60d"    # Yahoo only keeps about 60 days of 15-minute data
INTRADAY_INTERVAL = "15m"

# Data quality rules (used by the checker).
MAX_DAILY_MOVE = 0.20      # flag any close-to-close move bigger than 20%

# ---------------------------------------------------------------- day 2: paper broker
STARTING_CAPITAL = 100_000.0   # Rs 1,00,000 of simulated money

# Trading costs as fractions of trade value. These are APPROXIMATE, modelled on a
# typical discount broker for NSE equity. Check your broker's "charges" page and
# edit the numbers here; the rest of the code reads them from this one place.
#   CNC = delivery (hold overnight or longer)   MIS = intraday (closed same day)
COSTS = {
    "CNC": {
        "brokerage_pct": 0.0,        # many discount brokers charge zero on delivery
        "brokerage_max": 0.0,
        "stt_buy": 0.001,            # Securities Transaction Tax 0.1% on buy
        "stt_sell": 0.001,           # and 0.1% on sell
        "stamp_buy": 0.00015,        # stamp duty 0.015%, buy side only
        "dp_per_sell": 15.93,        # depository charge per stock per day you sell (incl. GST)
    },
    "MIS": {
        "brokerage_pct": 0.0003,     # 0.03% ...
        "brokerage_max": 20.0,       # ... or Rs 20 per order, whichever is lower
        "stt_buy": 0.0,
        "stt_sell": 0.00025,         # 0.025% on sell side only
        "stamp_buy": 0.00003,        # 0.003%, buy side only
        "dp_per_sell": 0.0,
    },
}
EXCHANGE_TXN = 0.0000297   # NSE transaction charge 0.00297%
SEBI_FEE = 0.000001        # Rs 10 per crore = 0.0001%
GST = 0.18                 # 18% GST on brokerage + exchange + SEBI charges

# Slippage: how much worse than the quoted price we assume each fill is.
# 0.05% is a reasonable guess for liquid Nifty 50 stocks with small orders.
SLIPPAGE = 0.0005

# ---------------------------------------------------------------- days 3-4: backtesting
# Stocks left out of backtests until their data is checked.
# TRENT: unexplained 33% drop on 1 Jan 2026 in Yahoo data (see day 1 warnings).
EXCLUDE = ["TRENT"]

MAX_POSITIONS = 10          # hold at most 10 stocks at once, equal money in each
RISK_FREE = 0.065           # approx. Indian 1-year T-bill yield, used in the Sharpe ratio
TRADING_DAYS = 252          # trading days in a year (for annualising)

# HOLDOUT: the final exam. No backtest may use data on or after this date unless
# you deliberately unlock it, and every unlock is logged (data/holdout_log.csv).
HOLDOUT_START = "2025-12-01"

# ---------------------------------------------------------------- days 5-7: the full bot
# Settings for live paper trading, from the day 5 walk-forward (step6_compare.py, 29 Nov 2026):
#   kept:    confirmed trend exits, market breadth filter (out-of-sample Sharpe 0.62 vs Nifty 0.57)
#   dropped: relative-strength filter, RSI filter, ATR sizing, trailing stop, circuit breaker
#   fast/slow = what the most recent walk-forward window picked (20/200).
# Relative strength still helps RANK candidates (panel score); it just isn't a filter.
LIVE_STRATEGY = {"fast": 20, "slow": 200, "use_rs": False, "use_rsi": False, "use_breadth": True}
LIVE_RISK = {"sizing": "equal", "atr_stop": None, "max_drawdown_halt": None}
LIVE_DIR = DATA_DIR / "live"           # the live paper account lives here
FUNDAMENTALS_FILE = DATA_DIR / "fundamentals.csv"

# Founder's note (bot/briefing.py): the name it is signed with.
FOUNDER_NAME = "Jusvin"
