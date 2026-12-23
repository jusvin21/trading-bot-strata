# NSE paper-trading bot (Techkriti 2027)

Simulated money, real NSE prices, real costs. Nothing here places real orders.

## Week plan (build), then 1 month of paper trading

| Day | Build | Exit check |
| --- | --- | --- |
| 1 (Sat 28 Nov) | Setup + data layer | step1 and step2 pass on your laptop |
| 2 | Paper broker with real NSE costs | a hand-calculated trade matches to the paisa |
| 3 | Backtest engine + baseline strategy | engine cannot read future candles |
| 4 | Metrics + walk-forward testing | in-sample vs out-of-sample report |
| 5 | Analysts: technical, fundamental, market context | each beats the baseline or is cut |
| 6 | Risk manager + live paper-trading loop | runs a full market day unattended |
| 7 | Dashboard (Streamlit) | demo runs end to end |
| then 4 weeks | Live paper trading | daily journal, weekly review |
| 8 | React + FastAPI app, risk groups (predictor phase 1) | Low < Medium < High forward volatility every year |

## The app (React + FastAPI)

Double-click **run_app.bat**. It installs FastAPI the first time, starts the server and opens
http://localhost:8000. Pages: Today's picks, My profile (risk quiz), Risk groups, Live paper account,
Stock deep-dive, Analysts today, Backtest, Research & holdout, Cost calculator.
Every endpoint is listed at http://localhost:8000/docs. See `learn/DAY8_react_fastapi.md`.

The React source is in `web/src`; the built app is in `web/dist`, so you need Node.js only to edit it.

## First-time setup on Windows

Open **Command Prompt** (Start menu, type `cmd`) and run, one line at a time:

```
cd %USERPROFILE%\Downloads\trading-bot
python --version
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

If `python --version` fails, install Python 3.11+ from python.org and tick
"Add Python to PATH" during install.

Every later session you only need:

```
cd %USERPROFILE%\Downloads\trading-bot
venv\Scripts\activate
```

## Run the steps

```
python step1_check_setup.py
python step2_get_data.py
python step2_get_data.py intraday
python -m tests.test_broker
python step3_paper_broker.py
python -m tests.test_lookahead
python step4_backtest.py
python step5_walkforward.py
python step6_compare.py          (day 5: ~10-15 min)
python step2_get_data.py fundamentals
python step7_live.py             (day 6: after 3:45 PM on a trading day)
```

Read `learn/` for what each step teaches, in coding and in stock-market terms.

## Dashboard (charts and demo)

Double-click **`run_dashboard.bat`**. The first time, it installs what it needs
(a few minutes). Then your browser opens at http://localhost:8501 with three pages:

- **Market data:** candlestick chart with 20/50-day moving averages and volume for any saved stock, key numbers, and data-quality warnings.
- **Demo trade:** pick a stock, amount, stop-loss and holding period; the paper broker runs the trade and shows buy/sell markers on the chart, the equity curve and the journal.
- **Cost calculator:** every NSE charge for any trade, and the round-trip break-even.

To stop it, close the black Command Prompt window.

It runs only on your laptop: nothing is sent anywhere, no real orders exist.
## Daily paper trading (day 6)

- Run once after 3:45 PM on a trading day: double-click `run_daily.bat` (or `python step7_live.py`).
- To make Windows do it every weekday at 4:15 PM: double-click `setup_schedule.bat` once.
  Your laptop must be on and logged in at that time. If it was off, the next run catches up on missed days.
- Everything is saved in `data/live/`: `state.json` (the account), `journal.csv`, `equity.csv`,
  `trades.csv`, and `reports/<date>.md` (why each trade happened).

## TradingBot.exe (day 7)

Double-click `build_exe.bat` once (3-8 minutes). It creates `TradingBot.exe` in this folder.
Keep the .exe in this folder (it reads `data/`). If the build fails, `run_dashboard.bat` does the same job.
