# NSE paper-trading bot (Techkriti 2027)

Simulated money, real NSE prices, real costs. Nothing here places real orders. An educational project, not advice.

## What it does

- **Every evening** it reads the day's prices, updates the paper accounts and writes the reports: the 500-share screen, the
  daily insights, the order sheets, the paper books and the monthly letter.
- **A web app on your own computer** shows all of it. Double-click `run_app.bat`, then open http://localhost:8000. The app answers
  only pages opened on this computer. Every endpoint is listed at http://localhost:8000/docs.
- **A competition kit** (`kit/`) tests a trading strategy on any price file and writes a notebook that explains the result.

## Set-up on Windows

Install Python 3.12 or newer from python.org and tick "Add Python to PATH". Then open Command Prompt:

```
cd %USERPROFILE%\Downloads\trading-bot
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python step1_check_setup.py
python step2_get_data.py
```

Double-click `setup_schedule.bat` once. Windows then runs `run_daily.bat` at 7:00 PM and `news_morning.bat` at 9:00 AM, Monday to
Friday. The laptop must be on and logged in. After a missed evening the next run catches up, reports included.

## The event notebook

Drag the organisers' file or folder onto `make_competition_notebook.bat`. It builds `beat_the_market.ipynb`, runs it and opens it.

- It reads `.csv`, `.xlsx`, `.zip` or a folder of them: one file or sheet per share, one long table, one wide table of closes,
  NSE's and Yahoo's own layouts.
- Dates may be written day first or month first. The whole column decides, and the notebook prints how it read them. If more than
  one date in twenty cannot be read, it stops with an error instead of dropping days.
- Our engine decides at a day's close, trades at the next day's open and pays every fee. No backtesting library is used.

## Where things are

| Folder or file | What is in it |
| --- | --- |
| `bot/` | the paper accounts, prices, reports, news, safety checks |
| `api/`, `web/` | the app: FastAPI and React (`web/dist` is the built version, so Node.js is needed only to change it) |
| `kit/` | the competition kit: file reader, engine, strategies, risk rules, statistics |
| `step*.py` | one script per day of the project; `BUILD_LOG.md` tells what each one found |
| `final/` | the rules written down before each test, and the results |
| `learn/` | what each step teaches, in coding and in stock-market terms |
| `tests/` | `python -m pytest -q`; tests that need our price files are skipped when `data/` is missing |
| `data/` | prices, accounts and reports. It stays on the laptop and is not in this repository |

`_old_streamlit_app/` is the first dashboard, kept for the record and not used.

## Rules this project keeps

1. Every rule and pass mark is written down before the test it is judged by.
2. Prices that were used once for choosing are never used again as proof.
3. The paper books' rules stay frozen during the forward test from 1 December 2026. Bugs are fixed, rules are not changed.

Industry names of shares outside NSE's own list come from [FinanceDatabase](https://github.com/JerBouma/FinanceDatabase) (MIT licence).
