# Days 3 and 4: backtesting, and testing honestly

**The result first (real data, your laptop's prices):**

| Test | Strategy | Nifty 50 | What it means |
| --- | --- | --- | --- |
| Backtest SMA 20/50, Jun 2022 to Nov 2025 (in-sample) | +80.6%, Sharpe 0.75 | +58.6%, Sharpe 0.62 | Looks like it beats the market... |
| Walk-forward, Dec 2023 to Nov 2025 (out-of-sample) | +26.7%, Sharpe 0.41 | +29.3%, Sharpe 0.57 | ...but on unseen data it loses to just buying the index |
| Average Sharpe: tuning vs unseen | 1.85 vs 0.51 | | The best-looking settings were mostly fitted to noise |

This is the most important lesson of the whole project, and it's why we built
day 4. Most student bots stop at the first row and claim they beat the market.
Ours proves, with its own numbers, that the baseline doesn't. That's the bar the
analysts on day 5 must clear: **beat the Nifty out-of-sample, after costs.**

Also notice: win rate was only **31%**, yet the in-sample backtest made money,
because the average win (Rs 1,614) was ~4x the average loss (Rs 413). Win rate
alone tells you almost nothing. That's why "99% accuracy" was never the goal.

---

## Day 3: the backtest engine (`bot/strategies.py`, `bot/backtest.py`)

**What it does:** replays 3.5 years day by day for 49 stocks. Each day:
1. Orders from yesterday fill at today's **open** (sells first, so their cash funds buys).
2. The account is valued at today's **close**.
3. The strategy reads today's signals and places orders for **tomorrow**.

Step 3 can never trade at the prices that triggered it. That ordering is the whole
defence against lookahead bias.

**The baseline strategy (SMA trend):** hold a stock when its 20-day average is above
its 50-day average *and* the price is above the 50-day average. Sell when that stops
being true. If more stocks qualify than free slots (max 10), prefer the ones that rose
most over the last 6 months (momentum).

**Coding fundamentals**

| Concept | Where | What to understand |
| --- | --- | --- |
| Inheritance | `class SMATrend(Strategy)` | Every strategy has the same shape (`signals`, `score`), so the engine can run any of them |
| `NotImplementedError` | `Strategy.signals` | The base class says "children must write this" |
| `rolling(n).mean()` | `SMATrend.signals` | Moving average over the last n rows, computed for every day at once |
| Boolean Series to 0/1 | `hold.astype(int)` | `True/False` per day becomes `1/0` |
| Dict of DataFrames | `data = {"TCS": df, ...}` | One table per stock, found by name |
| `sorted(..., key=...)` | ranking candidates | Sort by a calculated value, e.g. momentum |
| `@dataclass` result | `BacktestResult` | Bundles everything the backtest produced |
| A test that tests the tests | `Cheater` strategy | Proves the lookahead check actually catches cheating |

**Stock fundamentals**

| Concept | Meaning |
| --- | --- |
| Trend following | Buy what is already rising, exit when it stops. Wins rarely but big |
| SMA crossover | Fast average crossing above slow average = trend turning up |
| Momentum | Stocks that rose most recently tend to keep rising for a while |
| Equal weighting | Same rupees in every position, so one stock can't dominate |
| Cash drag | Money not invested earns nothing; fewer signals = more idle cash |

**The lookahead test (`tests/test_lookahead.py`):** a strategy's signal for day t
must be identical whether computed on all the data or on data cut off at day t. We
check every 7th day. While building it, the first version only checked 4 days, and
a deliberately cheating strategy *passed by luck* (each check is a coin flip for it).
Checking ~70 days makes luck impossible. Lesson: weak tests give false confidence.

---

## Day 4: metrics and walk-forward (`bot/metrics.py`, `bot/walkforward.py`)

**Metrics (the report card)**

| Metric | Formula in words | Good is |
| --- | --- | --- |
| CAGR | Yearly growth rate that would turn start into end | Higher than Nifty |
| Volatility | Standard deviation of daily returns × √252 | Lower |
| Sharpe ratio | (Return − risk-free 6.5%) ÷ volatility, yearly | Above 1 is good, above 2 is rare |
| Max drawdown | Biggest fall from any peak | Smaller |
| Calmar | CAGR ÷ max drawdown | Higher |
| Win rate | Share of trades that made money | Means little alone |
| Expectancy | Average net profit per trade, after all charges | Above 0 |
| Profit factor | Total wins ÷ total losses | Above 1.5 |

**Walk-forward:** 4 windows. In each, try 11 fast/slow combinations on 18 months,
pick the best Sharpe, then run only that pick on the next 6 months. Glue the 4 test
periods together: that curve is what you'd really have earned.

**The holdout:** everything from 1 Dec 2025 is locked. `load_universe()` cuts it off
by default. `python step5_walkforward.py holdout 20 50` unlocks it, asks you to type
YES, and logs every run to `data/holdout_log.csv`. Run it once, at the very end.

**Coding fundamentals**

| Concept | Where | What to understand |
| --- | --- | --- |
| `itertools.product` | `grid()` | Every combination of two lists |
| `pd.DateOffset(months=6)` | `windows()` | Calendar maths on dates |
| `cummax()` | drawdown | Running maximum: "highest value so far" |
| `(1 + r).cumprod()` | stitching | Chaining returns: +10% then −10% is −1%, not 0 |
| Generators (`yield`) | `grid()` | Produce values one at a time instead of building a list |
| Appending to a CSV log | `run_holdout` | `mode="a"` adds a row without erasing old ones |

**Stock fundamentals**

| Concept | Meaning |
| --- | --- |
| In-sample vs out-of-sample | Data you tuned on vs data you never touched |
| Overfitting | Settings that fit past noise; they look great and then fail |
| Parameter stability | Window 1 picked 30/150, window 2 picked 30/50: the "best" setting keeps changing, a warning sign |
| Risk-free rate | What a government T-bill pays with no risk (approx. 6.5% in India). A strategy must beat it to be worth the risk |
| Holdout set | Data saved for one final, unbiased exam |

**Limits we're honest about**

- **Survivorship bias:** we test on *today's* Nifty 50, which favours stocks that did well. Real results would be somewhat worse.
- **Only 4 test windows**, because we have 4 years before the holdout. More data = more confidence.
- **Window 1 and 4 have very few closed trades** (slow averages hold for months), so those Sharpe numbers rest on few decisions.

---

## What to try

1. `python step4_backtest.py 10 50` and `python step4_backtest.py 50 200`. Which in-sample result looks best? Would you trust it after today?
2. Open the dashboard, **Backtest** page: move the sliders and watch the drawdown chart.
3. **Walk-forward** page: look at the train vs test Sharpe bars. Explain to yourself why they differ.
4. Challenge: in `config.py` change `MAX_POSITIONS` to 5, rerun step 5. Does concentrating help out-of-sample?
