# Day 7: the dashboard and TradingBot.exe

**Why:** this is what the Techkriti judges see. The best demo shows not just
profits, but *why* each trade happened and *how honestly* it was tested.

## Dashboard pages (in demo order)

| Page | What it shows | What to say to judges |
| --- | --- | --- |
| Live account | Equity vs Nifty, holdings, next orders, daily reports | "It trades every day on its own and explains itself" |
| Analysts today | Every stock's score from each analyst, with reasons | "Five analysts, each with a written reason; the ranking is transparent" |
| Bot comparison | Every idea's out-of-sample Sharpe, kept or dropped | "We tested each idea on data it never saw, and dropped what didn't help" |
| Walk-forward | Tuning vs unseen performance | "Our first backtest looked great; this is why we didn't trust it" |
| Backtest | Equity, drawdown, trades for the final bot or the baseline | "Here's the full history, with every charge included" |
| Market data, Demo trade, Cost calculator | Data quality, one trade, NSE costs | "Real NSE charges on every trade: about 0.33% per round trip on small trades" |

## How the .exe works

`TradingBot.exe` is built by PyInstaller from `launcher.py`. It packs Python,
pandas, Streamlit, Plotly and our `bot/` code into one file. When you double-click it:
1. It unpacks itself to a temporary folder (that's why it takes ~10–20 seconds to start).
2. It starts the Streamlit server on your laptop.
3. Your browser opens the dashboard at localhost:8501.

It must sit in the `trading-bot` folder, because it reads `data/` next to it
(`config.py` checks `sys.frozen` to find that folder).

**Honest status:** I can't build or test a Windows .exe from my Linux sandbox.
Streamlit inside PyInstaller is known to be fiddly. If `build_exe.bat` fails, send
me the error, and use `run_dashboard.bat` for the demo meanwhile: it opens the
identical dashboard.

| Coding concept | What to understand |
| --- | --- |
| PyInstaller | Bundles a Python program and its libraries into one .exe |
| `--collect-all`, `--add-data` | Tell PyInstaller about files it can't find by reading imports |
| `sys._MEIPASS` | The temporary folder where a running .exe unpacked itself |
| `sys.frozen` | True only when running as an .exe |
