# Day 18: the competition kit (Beat the Market, Techkriti)

## Why a kit, not more strategies
The organisers send their own historical data 15 days before the event. They grade four things:
performance, risk control, code quality and presentation. They ban ready-made backtest libraries.
Our NSE bot is built around NSE files, so it cannot read their data as it is. The kit can read any
price CSV and runs the whole exam in one notebook. On the day, only `DATA_PATH` changes.

## What is in `kit/`
| File | Job | Ideas to learn |
|---|---|---|
| `data.py` | `load()` reads a folder of CSVs, a long CSV, a wide CSV or a single asset, with loose column names. `check()` lists gaps, big jumps ("looks like a 2:1 split"), stale prices, late starts and early stops. `fix_split()` undoes a split we have verified. `without()` drops columns such as an index. | adjusted vs raw prices, survivorship, never "fix" data silently |
| `engine.py` | Our own backtester. It decides at a close and fills at the next open, charging commission + slippage + a fixed fee per order. It leaves room for fees so cash never goes negative. A rule returning `None` means "hold, don't trade". | lookahead bias, costs, turnover, marking to market |
| `strategies.py` | Textbook rules with fixed settings: buy and hold, equal weight, 200-day trend, time-series momentum, cross-sectional momentum, inverse volatility, and a risk-sizing wrapper. | momentum, trend following, risk parity, volatility targeting |
| `exam.py` | The scorecard (CAGR, volatility, Sharpe, Sortino, max drawdown, Calmar, turnover, cost drag, exposure, beta, alpha, months beating the benchmark). It also has White's reality check and the locked holdout. | data snooping, block bootstrap, pre-registration |
| `plots.py` | Growth (log scale), drawdown, and rolling one-year Sharpe. | log scale, underwater chart |
| `make_notebook.py` | Generates `competition.ipynb` and can run it. | notebooks as generated, version-controlled output |

## Two bugs found while building it
1. **Late first trade.** With monthly signals, the first trade waited for the first month-end, so every rule sat in cash for up to a month. Fix: the first day of the window is always a signal day.
2. **Fees overdrawing cash.** Buying 100% of equity and then paying fees left cash slightly negative, so exposure was 100.15%. Fix: shrink the buy so the fees fit. This takes 4 passes, each cutting the error by about 650 times.

## The three locks against fooling ourselves
1. **Plan first.** `Exam.register(plan)` hashes the rules, costs, windows and the picking rule, and logs a timestamp. If the plan changes after results exist, the log marks it `after_results: true`.
2. **Luck test.** The best of K rules always looks good. White's reality check resamples days in blocks, assumes no rule has an edge, and asks how often luck alone produces a best rule this far ahead. It is charged for every rule we tried.
3. **Holdout lock.** The last 30% of dates opens for ONE rule. A second rule gets `PermissionError`, even after restarting the notebook, because the log is a file named after the data's fingerprint.

## Demo run on our Nifty 50 files (not competition data)
50 stocks, Dec 2022 to Nov 2026. Development ran to 15 Sep 2025, and the holdout runs from 16 Sep 2025.
| | Development, a year | Worst fall | Holdout, a year | Worst fall |
|---|---|---|---|---|
| Buy and hold | 28.4% | -16.0% | 2.9% | -12.1% |
| Chosen: cross-sectional momentum + risk sizing | 31.6% | -14.9% | -3.4% | -15.6% |
The luck test gave p = 0.092 for the best rule: **we cannot rule out luck.** The holdout then lost to buy-and-hold.
The demo data has survivorship bias (today's index members only), and four years is short.
In this demo the kit did its job: it stopped us from presenting a lucky backtest as skill.

## Tests (`tests/test_kit.py`, 12 tests)
- Lookahead: cutting off the future leaves every past decision unchanged (5 rules).
- Exact cost arithmetic.
- Buy-and-hold equals the price move.
- All 4 file layouts load.
- 20 noise rules are not called skilful, but a real edge is.
- The holdout lock survives a restart and refuses another dataset's log.
- `None` means hold.
- The split fix removes a flagged jump.

## Word of the day: data snooping
Data snooping means reusing the same data to choose a rule and then to prove it. Each new idea tested on the same history is another lottery ticket. White's reality check prices in all the tickets.

---

# Day 18b: engine upgrades (2 Dec 2026, afternoon)

| Upgrade | What it does | Idea |
|---|---|---|
| `Costs.india_delivery()` | Itemised NSE delivery costs: STT 0.1% each side, stamp duty 0.015% on buys, NSE + SEBI fees with 18% GST, ₹15.93 DP charge per stock sold, plus slippage. These are the same rates as `config.py`. | costs are taxes plus fees plus slippage |
| `whole_shares=True` | Buys and sells whole shares only; the leftover stays as cash. | small accounts cannot copy fractional backtests |
| `max_volume=0.05` | Each order fills at most 5% of the stock's 20-day average volume; the rest is recorded as `shortfall`. | capacity: an edge that only works with small money |
| `Costs(impact=k)` | Square-root market impact: extra cost = k × daily volatility × √(shares ÷ average volume) × value. | market impact grows with order size |
| `Exam.walk_forward()` | Replays the whole process (try all rules, pick, trade) on 3 rolling blocks inside development. | one holdout is one draw; several are evidence |
| `Exam.sensitivity()` + `plots.heatmap()` | Shows the result across a grid of settings, and picks nothing. | a broad hill is real, one spike is luck |

The volume and volatility used for the cap and impact are measured up to the **signal** close, so the engine never sees the fill day.

## Demo results after the upgrades (Indian costs, whole shares, 5% volume cap)
- The picked rule is unchanged (momentum plus risk sizing), with a development Sharpe of 1.87 against 1.77.
- Luck test: p = 0.070, so luck still cannot be ruled out.
- **Rolling holdouts:** the pick-then-trade process beat buy-and-hold in **1 of 3** blocks; joined together, 54.0% against 58.9%.
- **Locked holdout:** −3.5% a year against +2.8%. The costs came to 1.17% of the account a year.
- **Settings grid:** Sharpe ranges from 1.18 to 2.14, and the best cell is a 315-day lookback. Switching to it **would be snooping**: we chose 252 before looking. The grid's job is to show that 252 is not an isolated spike.
- The exam log recorded that the plan changed after results existed (costs were added). The notebook prints this, and we say it out loud.

## Speed (500 synthetic stocks × 20 years)
- Monthly rebalancing: 0.3 s.
- With every upgrade switched on: 0.6 s.
- Daily rebalancing: 4.3 s.

## Tests: `tests/test_kit.py` now has 19
The 7 new tests check:
- itemised Indian costs;
- whole shares;
- the volume cap and shortfall;
- that impact grows with order size;
- no lookahead with every upgrade switched on;
- that walk-forward only uses the past;
- that the sensitivity check is not logged as a new rule.

---

# Day 18c: the demo without survivorship bias

## New in the kit
- `Panel.universe`: a True/False table saying which assets may be **bought** on each day. Strategies see it through `view.eligible`, and an asset that leaves the list can still be sold.
- `top_liquid(p, n=500)`: at each month-end, it ranks assets by average money traded over the last 63 days, using only data up to that close. The top 500 are buyable until the next month-end. This is how an index provider sees the market.
- `load_nse_pit()`: reads our own NSE point-in-time panel (`data/pit/panel.pkl`). That is 3,152 shares, including 553 that stopped trading, after removing 454 ETFs and index funds.
- 2 new tests check that the universe never uses future data and that no rule buys outside the universe. The kit now has 21 tests and the full suite 63.

## Result on the point-in-time data (Indian costs, whole shares, 5% volume cap, ₹10 lakh)
| | Nifty 50 survivors | Point-in-time top 500 |
|---|---|---|
| Buy and hold, development | 27.6% a year | 17.8% a year |
| Best development CAGR | 36.4% (momentum) | 23.9% (momentum) |
| Rule picked (best Sharpe) | momentum + risk sizing | **inverse volatility** |
| Luck test p | 0.070 | 0.141 |
| Rolling holdouts beat buy-and-hold | 1 of 3 | 1 of 3 (25.4% vs 32.1%) |
| Locked holdout | −3.5% vs +2.8% | 1.2% vs 1.7% |

## What this teaches
1. **Survivorship bias was worth about 10 points a year** in buy-and-hold here (27.6% vs 17.8%). The survivor list only contains the winners.
2. **The "best" rule changed when the bias was removed.** A conclusion that flips with the data cleaning was never a strong conclusion.
3. **Small account, many names.** ₹10 lakh spread over 500 stocks is about ₹2,000 each. With whole shares, buy-and-hold was only 79% invested, and DP charges cost 1.3–2.3% a year. Sharpe barely changes with idle cash, so the picking rule stays fair, but the yearly returns of wide rules are understated. If the competition gives more capital or fewer assets, this disappears.
4. **61 one-day moves are still unexplained** (for example, ABFRL −67% on 22 May 2025, [Likely] a demerger). They are listed in the notebook, not hidden.

**Stopping rule respected:** these runs are a demo of the kit and cannot change which strategies the live bot uses.
