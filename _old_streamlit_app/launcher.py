"""
launcher.py - starts the dashboard. This is what TradingBot.exe runs.

Build the .exe on Windows with build_exe.bat. The .exe must sit in the trading-bot
folder, next to data/, because it reads and writes the same files as the scripts.
"""
import os
import sys

# These imports look unused, but they tell PyInstaller to pack these libraries into the .exe.
import numpy  # noqa: F401
import pandas  # noqa: F401
import plotly  # noqa: F401
import requests  # noqa: F401
import yfinance  # noqa: F401
from streamlit.web import cli as stcli

import bot.analysts, bot.backtest, bot.broker, bot.costs, bot.data_layer  # noqa: F401,E401
import bot.demo, bot.indicators, bot.live, bot.metrics, bot.risk, bot.strategies  # noqa: F401,E401
import bot.walkforward  # noqa: F401
import config  # noqa: F401

if __name__ == "__main__":
    bundle = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    app_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else bundle
    os.chdir(app_dir)
    sys.path.insert(0, bundle)
    sys.argv = ["streamlit", "run", os.path.join(bundle, "dashboard.py"),
                "--global.developmentMode=false", "--server.headless=false",
                "--browser.gatherUsageStats=false"]
    sys.exit(stcli.main())
