# Day 1: setup and the data layer

**Why this comes first:** every decision the bot makes is calculated from prices.
Wrong or missing prices mean wrong trades, and you would never notice from the
results alone. So before any strategy, we build a data layer we can trust.

---

## Step 1: setup check (`step1_check_setup.py`)

**What it does:** checks your Python version, checks the libraries are installed,
and downloads 5 days of RELIANCE prices to prove the internet connection works.

**Coding fundamentals used**

| Concept | Where | What to understand |
| --- | --- | --- |
| Virtual environment (`venv`) | setup commands | A private copy of Python for this project, so its libraries don't clash with other projects |
| `pip install -r requirements.txt` | setup | Installs every library listed in the file |
| `import` and `ImportError` | the library check | Loading a library; catching the error when it isn't installed |
| `sys.exit(1)` | after a failure | Stops the program and signals "something went wrong" |
| f-strings | `print(f"...{x}...")` | Putting variable values inside text |

**Stock fundamentals used**

| Concept | Meaning |
| --- | --- |
| Ticker | A stock's short code. `RELIANCE.NS` = Reliance on NSE, `.BO` = BSE |
| OHLCV candle | One row of price data: Open, High, Low, Close, Volume for one day (or one 15-minute slot) |

---

## Step 2: data layer (`bot/data_layer.py`, `step2_get_data.py`)

**What it does:**
1. Downloads the official Nifty 50 stock list from NSE (falls back to 10 large stocks if NSE blocks the request).
2. Downloads 5 years of daily candles and about 60 days of 15-minute candles for each stock, plus the Nifty 50 index (`^NSEI`) as the benchmark.
3. Cleans the data into one standard shape and saves it as one CSV file per stock in `data/`.
4. On later runs, merges new candles into the saved file, so history keeps growing.
5. Runs quality checks and prints warnings.

**Coding fundamentals used** (you know dictionaries and files; these build on them)

| Concept | Where in the code | What to understand |
| --- | --- | --- |
| Functions with one job each | `download`, `clean`, `save`, `load`, `update`, `check` | Small functions are easier to test and reuse |
| Modules and packages | `bot/` folder, `import config` | Splitting code into files; `__init__.py` makes `bot` importable |
| Constants in a config file | `config.py` | Settings in one place |
| `pathlib.Path` | `config.DATA_DIR / "daily"` | File paths that work on Windows and Mac |
| `try / except` | `get_universe`, `update_all` | The internet fails sometimes; handle it instead of crashing |
| pandas DataFrame | everywhere | A table: rows = dates (the index), columns = Open/High/Low/Close/Volume |
| `pd.read_csv` / `df.to_csv` | `load`, `save` | Your file-handling knowledge, but for tables |
| `pd.concat` + remove duplicates | `update` | Merging old and new data safely |
| `pct_change()` | `check` | Percentage change from one row to the next |
| Boolean filtering | `df[df["Volume"] == 0]` | Selecting rows that match a condition |
| Type hints | `def load(symbol: str) -> pd.DataFrame` | Documents what goes in and comes out |

**Stock fundamentals used**

| Concept | Meaning | Why the bot cares |
| --- | --- | --- |
| Nifty 50 | The 50 largest, most traded NSE companies | High volume means our simulated fills are realistic |
| Benchmark | What we compare the bot against: just buying the Nifty 50 | If the bot can't beat it, buying the index is better |
| Adjusted prices | Old prices corrected for splits and bonus shares | Without this, a 1:1 bonus looks like a 50% crash |
| Trading holidays and weekends | No candles on those days | A gap longer than 7 days means missing data, not a holiday |
| Zero volume | No shares traded | Usually bad data, or the stock was suspended |
| Daily move above 20% | Rare for a large stock | Either real news or a data error; a human should look |
| Intraday data limit | Yahoo keeps only ~60 days of 15-minute data | That's why we save and merge: our own archive grows every day |

**Technicality we gain (what makes this more than a beginner script)**

- **Incremental updates:** re-running only adds new candles. This is how real data pipelines work.
- **Data quality checks:** most student bots skip this. Showing judges that the bot checks its own inputs is a strong point.
- **Time zone handling:** intraday times are converted to IST, so 9:15 means 9:15 AM market open.
- **Graceful failure:** one failed stock doesn't stop the other 50.

---

## What to try after it runs

1. Open `data/daily/RELIANCE.csv` in Excel. Find the highest close in the last year.
2. Read the warnings step 2 printed. Search one date on Google News and see if a split or big news explains it.
3. In Python, run:
   ```python
   from bot.data_layer import load
   df = load("TCS")
   print(df["Close"].pct_change().describe())
   ```
   The `std` value is TCS's typical daily move. You'll use this on day 2 for slippage and on day 6 for stop-losses.
