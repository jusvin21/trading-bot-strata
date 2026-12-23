# NSE Paper-Trading Bot: full context and build log
*Techkriti 2027 project · Days 1–18 · as of Wed 2 Dec 2026, 1:45 PM IST*

> **One-line status (7 Dec 2026):** the bot trades simulated money on real NSE prices, with every real cost, and every idea must pass a strict exam. **The headline numbers are from the 8-year exam on unseen 2015–2021 data:** momentum 12-1 made **18.6% a year against 8.5%** for the top-500 basket (Sharpe 0.84 vs 0.54), with a **worst fall of −45.5%** and a luck test of **p = 0.046, a borderline pass**. (The earlier Day 15 exam on 2021–2026 data said +33.4% a year with a worst fall of −34.6%. Those figures are kept below as history; the forward-test alarm at −34.6% was set from them before the 8-year data existed.) Four paper books have followed the rule since 1 Dec 2026. No real money until the forward test has run.

---

## 1. What the bot is (and is not)

| It is | It is not |
|---|---|
| A **paper-trading** system: simulated ₹1,00,000, real prices, real costs | A system that places real orders (no broker connection exists) |
| A **research lab** that tests trading ideas honestly (costs, luck, unseen data) | A proven money-maker. Nothing has passed the full exam yet |
| A **daily app** on your laptop (founder's note, picks, risk, live paper account) | Financial advice (educational only; not SEBI-registered advice) |
| Built to **explain itself**: every number has a source, every rule a reason | A black box |

---

## 2. Tech stack

| Layer | What | Where |
|---|---|---|
| Language | Python 3.12 in a private `venv` | `C:\Users\jusvi\Downloads\trading-bot` |
| Data maths | pandas (tables), numpy (fast arrays) | everywhere in `bot/` |
| Prices, history | Yahoo Finance via `yfinance` (5 years daily, adjusted) | `bot/data_layer.py` |
| Prices, official | NSE daily **bhavcopy** files (raw, every listed share) and index closes | `bot/nse_data.py`, `bot/pit.py` |
| Outside forces | Brent oil, USD/INR, Nasdaq, S&P 500, gold, aluminium, copper, Accenture, India VIX (Yahoo) | `bot/lab.py`, `bot/macro.py` |
| Web server | FastAPI + uvicorn at `127.0.0.1:8000` | `api/main.py` |
| App screens | React 19 + Vite + Tailwind v4, lightweight-charts, lucide icons | `web/src` (built into `web/dist`) |
| Launch | `NSE Paper Bot.vbs` / `run_app.bat`; daily job `run_daily.bat`; scheduler `setup_schedule.bat` | project root |
| Older dashboard | Streamlit (`dashboard.py`), PyInstaller `.exe` attempt | Day 7 |
| Tests | plain Python test files, run as `python -m tests.<name>` | `tests/` |

---

## 3. Architecture: a pipeline

```
 DATA ──► CLEAN & CHECK ──► COSTS ──► STRATEGY ──► EXAM ──► PAPER ACCOUNT ──► APP
 Yahoo     adjust splits     STT,      rules,       costs,     live daily      React pages,
 NSE       NSE cross-check   stamp,    model,       luck test, run, journal,   founder's note,
 macro     holiday check     DP, GST,  factor       halves,    reports         Strategy Lab
           point-in-time     slippage  portfolios   holdout
```

A mistake early in the pipeline flows into everything after it. That is why so much of the work is on data.

---

## 4. Real trading costs used everywhere (`config.py`, `bot/costs.py`)

| Charge (delivery, CNC) | Rate |
|---|---|
| Brokerage | ₹0 (discount broker) |
| STT | 0.1% buy + 0.1% sell |
| Stamp duty | 0.015% (buy only) |
| Exchange charge | 0.00297% |
| SEBI fee | ₹10 per crore |
| GST | 18% on brokerage + exchange + SEBI |
| DP charge | ₹15.93 per stock per sell day |
| Slippage | 0.05% per fill (Days 12–14: 0.05% / 0.10% / 0.20% by liquidity) |

**Round trip on a ₹10,000 trade: 0.482%** (₹50k: 0.354%, ₹1L: 0.338%). The flat DP charge makes small trades expensive.

---

## 5. Build log, day by day

### Day 1: setup and data layer
- Downloaded the Nifty 50 list from NSE, 5 years of daily candles and about 60 days of 15-minute candles (Yahoo).
- Cleaning, incremental updates and quality checks: gaps, zero volume, moves over 20%.
- **Excluded:** TRENT, after an unexplained 33% drop on 1 Jan 2026 in Yahoo's data.

### Day 2: paper broker
- `PaperBroker` class with market, limit and stop orders, realistic fills, and gap-down stops that fill at the open rather than at the stop price.
- No short selling in delivery; rejected orders are logged with a reason.
- 9 tests with hand-checked numbers.

### Days 3–4: backtest engine and honest testing
- The engine fills orders at the next day's open, so the bot can never trade on the price that triggered the signal (no lookahead bias).
- A deliberately cheating strategy proves the lookahead test catches cheating.
- **Baseline (SMA 20/50 trend):** in-sample +80.6% vs Nifty +58.6%, but out-of-sample (walk-forward) +26.7% vs Nifty +29.3%. *Lesson: the first backtest lied.*
- **Holdout:** data from 1 Dec 2025 was locked for one final exam.

### Day 5: the analyst panel
Five analysts score every stock: trend, relative strength, RSI, market breadth and fundamentals. Fundamentals are never backtested, because only today's values exist.

| Change | Out-of-sample Sharpe | Kept? |
|---|---|---|
| Baseline | 0.41 | start |
| Confirmed exits | 0.57 | yes |
| + market breadth filter | **0.62** (Nifty 0.57) | yes |
| ATR sizing / trailing stop / circuit breaker | 0.29–0.47 | no: every "safety" rule hurt |

### Day 6: risk manager and live paper trading
- Daily run after 3:45 PM IST. It uses the same engine as the backtest, can safely run twice on the same day without double-trading, and catches up on missed days.
- The account is saved in `data/live/state.json`, with daily reports.
- **Live settings:** fast/slow averages 20/200, breadth filter on, equal sizing, no stops.

### Day 7: dashboard and .exe
- Streamlit dashboard for judges.
- PyInstaller `.exe` (fiddly; `run_dashboard.bat` is the backup).

### Day 8: React + FastAPI app, and risk groups
- A real web app on top of the bot: 17+ endpoints, a SPA, and caches that refresh by themselves when new prices arrive.
- Risk score 0–100 with Low, Medium and High groups, checked so that Low < Medium < High in forward volatility every year.

### Day 8b/9: patterns, screens and the founder's note
- **Macro sensitivity** (`bot/macro.py`): a weekly regression of each stock on the Nifty plus oil, rupee, Nasdaq and gold, with t-stats.
- **Pattern screen** (`step9_screen.py`): 14 outside forces plus calendar and behaviour patterns, each needing |t| > 2 and the same sign in both halves.
- **Founder's note** (`bot/briefing.py`): daily markets, India corner, 10 insights, and "why did it move?" (market part vs sector part vs own part). Headlines are clues, not causes.
- App polish: hover-expand cards, a Run-bot button, a status strip.

### The holdout exam (run before Day 10)
The Day 5–6 bot **lost 2.8%** on the locked year (Dec 2025 – Nov 2026) **while the Nifty was flat**. It failed. That failure is why Day 10 exists.

### Day 10: Strategy Lab
- **Your own rules:** "IF oil falls 5% in 5 days THEN buy ASIANPAINT, hold 10 days".
- **The exam:**
  - real costs;
  - comparison with the Nifty over the same days;
  - a luck test against 2,000 random-day versions;
  - both halves of the years;
  - rising/falling and calm/wild scenarios;
  - a log of every rule tested;
  - a fresh exam on data from 1 Dec 2026.
- **Trained model:** logistic regression on 13–18 clues, purged walk-forward by year.
- **Results** (laptop run, 1 Dec 2026):

| Rule | Trades | vs Nifty per trade | Luck | Verdict |
|---|---|---|---|---|
| Oil crash → paint makers | 44 | −0.60% | 35% | No edge |
| Oil jump → ONGC | 58 | −0.95% | 90% | No edge |
| Weak rupee → IT | 84 | −0.92% | 54% | No edge |
| US tech rally → Indian IT | 284 | −0.64% | 65% | No edge |
| Buy the fear (5 stocks) | 45 | −0.48% | 33% | No edge |
| Buy the fear (Nifty itself) | 9 | +2.21% vs cash | 6% | Too few trades |
| Dip in an uptrend | 579 | −0.04% | 79% | No edge |
| Aluminium up → HINDALCO | 63 | +0.16% | 39% | Could be luck |
| **Accenture up → Indian IT** | 208 | **+0.42%** | **0%** | **Mixed** (one half negative) |
| Model (top 5 every 10 days) | 3 test years | −0.06% | | No edge (AUC 0.49–0.51, a coin flip) |

### Day 11: NSE's own data as a check
- After every update, the last 10 days are cross-checked against NSE's bhavcopy.
- Missing days are filled only when NSE's previous close matches the saved one, so a split is never mistaken for a crash.
- A status chip in the app shows whether NSE and the saved data agree.

### Day 12: low-volatility portfolio + two data bugs fixed
- **Strategy:** each month, hold the 20 calmest liquid stocks (at least ₹10 cr traded a day), rebalanced monthly. Only stocks that drop out are swapped.
- **Results on today's Nifty 500 list (499 stocks):** calmest +9.5% a year vs Nifty +5.4%. **But 97% of random portfolios did as well, so no edge.**
- **Bug found:** NSE answered a request for the 24 Nov holiday with the 23 Nov file. The code now reads the date *inside* each file. The 4 fake candles were removed, with backups kept.
- **TECHM:** its 30 Nov split/bonus is now recognised as an adjusted history, not an error.
- **Correction:** the Day 9 screen's "−2.19%/month" meant calm stocks **lost** to wild ones; it had been misread.

### Day 13: point-in-time data (removes survivorship bias)
- **The problem:** today's index lists contain only the survivors, which flatters every backtest, and flatters "wild" winners most.
- **The fix:** each month, rank **every share that traded then** (from 5 years of NSE bhavcopies, including later failures) and take the top 500 by money traded.
- **Clean prices from NSE:** close ÷ NSE's adjusted previous close gives split- and bonus-proof returns.
- **Left out:** ETFs, gold funds, REITs and anything that moves with the Nifty at a correlation above 0.95.
- **Status:** code is on the laptop and its tests pass. The 5-year download was running.

### Day 14: four pre-registered strategies + speed
- **Rules written down on 1 Dec 2026 before any result** (`data/lab/preregistered.json`, hash-checked).
- **Pass bar:** luck under **1.25%** (5% ÷ 4, the Bonferroni correction), beating the Nifty's Sharpe in both halves, and beating its return.
- **Speed:** the luck test now runs all 1,000 random portfolios at once in numpy. It is about 45× faster (0.09 s vs ~4 s) and identical to the old loop to 1e-12.
- **First results on the *biased* Nifty 50 list (practice only):**

| Strategy | A year | Sharpe | Worst fall | Luck | Verdict |
|---|---|---|---|---|---|
| Nifty 50 | +6.7% | 0.06 | −14.4% | | |
| Calmest stocks | +6.3% | 0.04 | −17.5% | 99.4% | No edge |
| Momentum 12-1 | +24.1% | 0.90 | −13.3% | 15.0% | Could be luck |
| Momentum + calm | +10.0% | 0.29 | −18.3% | 91.9% | No edge |
| **Momentum + market switch** | **+25.3%** | **1.22** | **−10.5%** | **6.8%** | Could be luck |

- **Status:** built and tested in the cloud. **Not yet copied to the laptop** (the folder connection dropped).

### Day 15: fake crashes repaired; momentum passes its pre-registered exam
- **The bug:** Day 13 assumed NSE's previous close was adjusted for splits and bonuses. **It is not** (TECHM: 1813.90 → 950.50). Bonus days looked like −50% crashes.
- **The fix:** 1,386 big daily moves were checked.

| How each big move was handled | Count |
|---|---|
| Replaced by Yahoo's adjusted move | 508 |
| Kept, Yahoo agrees it is real | 117 |
| Kept, no check possible | 515 |
| Matched a bonus/split ratio | 126 |
| Impossible, set to 0 | 120 |

  Every decision is in `data/pit/corp_actions.csv`.
- **Re-run with the same pre-registered rules** (point-in-time top 500, Jan 2023 – Nov 2026):

| Strategy | A year | Sharpe | Halves | Worst fall | Luck | Verdict |
|---|---|---|---|---|---|---|
| Nifty 50 | +6.7% | 0.06 | 0.85 / −0.61 | −14.4% | | |
| **Momentum 12-1** | **+33.4%** | **0.88** | **1.36 / 0.46** | **−34.6%** | **0.8%** | **Pass** |
| Momentum + calm | +14.8% | 0.54 | 1.66 / −0.33 | −23.6% | 22.7% | No edge |
| Momentum + switch | +22.1% | 0.72 | 1.13 / −0.04 | −18.9% | 25.3% | No edge |
| Calmest 20 | +7.8% | 0.14 | 0.94 / −0.66 | −16.6% | 94.3% | No edge |

- **Caveats:**
  - The data fix was made *after* seeing momentum's first result. The rules did not change, but how the data was cleaned did.
  - Counting every idea tested since Day 10 (about 15), a 0.8% luck score is good evidence, not proof.
  - The test covers only 46 months, mostly one small-cap boom.
  - The worst fall was 2.4× the Nifty's.
  - **Next:** a 3-month forward test (Dec 2026 – Feb 2027).

### Day 16: forward test built; 5-layer plan rejected
- **5-layer plan reviewed and rejected.** It proposed a regime switch, 4 factors, correlation pruning, risk-parity sizing and a cost shield. It has more than 20 hand-set numbers and was designed around the Sep 2024 to Mar 2025 fall, which lies inside our test window. Its regime layer repeats mom_switch, which has already failed. Only 15 month-ends in the window had the Nifty below its 200-day average.
- **Pre-registered first** (`data/lab/preregistered_day16.json`, hash `73725771ad1d`):
  - Add-ons: `mom_buf35` (sell only below rank 35) and `mom_cap10` (no stock above 10% after a rebalance).
  - Adopt rule: return within 2 points of momentum's, worst fall within 2 points, and the add-on does its job.
  - Forward checks: same picks, return gap of 1 point or less a month, costs within 30% of the model, and an alarm at a fall of −34.6%. The return against the Nifty is not judged.
- **Paper account** (`bot/forward.py`, `step16_forward.py`, added to `run_daily.bat`). Three books of Rs 1 lakh each, from the first trading day of December 2026. Whole shares at the real NSE open, every charge, and holdings that survive splits.
- **Tests** (`tests/test_forward.py`): the paper account matches the engine (gap 0.15 points or less at Rs 10 lakh), never looks into the future, and a split leaves the value unchanged.
- **Warning found:** at Rs 1 lakh on the Nifty 50 list, a share costing more than its slot (MARUTI at Rs 15,867) breaks the match with the engine. Small accounts cannot follow a fractional-share backtest exactly.

### Day 17: honest benchmarks and risk-sized momentum
- **Firms studied:** Jane Street, BlackRock, Berkshire Hathaway, Motilal Oswal. Only benchmarking and risk discipline can be copied on a laptop; the stock-picking styles need company financials we don't have point-in-time.
- **Benchmark:** our momentum made 33.4% a year against 10.9% for the MOMOMENTUM ETF (Nifty200 Momentum 30). The lead is +1.78% a month, t-stat 1.79, so it is **not proven**.
- **Attribution:** after adding mid-cap exposure, alpha is +0.99% a month, t-stat 0.99. Much of the return came from owning mid-caps in a boom.
- **3 firm rules, pre-registered (hash `c8adda4717e8`), luck bar 0.71%:**
  - **mom_volt (risk-sized momentum) passed:** 28.0% a year, Sharpe 0.89, worst fall −23.9%, luck 0.30%. This is after one DP-cost fix that made it look worse.
  - mom_ra and mom_fip were rejected.
- **mom_volt is now the 4th paper book**, from the 1 Dec 2026 open.
- **Stopping rule:** no more strategies will be tested on these 46 months. New evidence can come only from forward months.

### Day 18: competition kit for Beat the Market
- **Why:** Techkriti sends its own data 15 days before the event and bans ready-made backtest libraries. Our NSE bot cannot read arbitrary CSVs, so `kit/` can.
- **kit/**:
  - `data.py`: loader for 4 layouts, `check()`, `fix_split()`, `without()`.
  - `engine.py`: our own engine. It decides at the close and fills at the next open, charging commission, slippage and a fixed fee. Fees fit inside the cash.
  - `strategies.py`: 7 textbook rules.
  - `exam.py`: scorecard, White's reality check, locked holdout and a plan register.
  - `plots.py`: 3 charts.
- **Notebook:** `make_notebook.py` generates and runs `competition.ipynb`. On the day only `DATA_PATH` changes.
- **2 engine bugs fixed before any use:**
  - The first trade waited for the first month-end; it now happens on day 1.
  - Fees overdrew cash by 0.15%.
- **Demo on our Nifty 50 files:**
  - The chosen rule beat buy-and-hold in development (31.6% vs 28.4% a year).
  - The luck test gave p = 0.092, so luck is not ruled out.
  - The holdout lost (-3.4% vs +2.9%). The kit works as an honesty filter.
- **Tests:** `tests/test_kit.py` has 12 tests. The full suite has 54, and all pass.
- **Day 18b engine upgrades:**
  - Itemised Indian costs.
  - Whole shares.
  - A 5% volume cap with a shortfall record.
  - Square-root market impact.
  - Rolling holdouts (walk-forward of the whole pick-then-trade process).
  - A settings-stability heatmap.
  - With Indian costs, the process beat buy-and-hold in only 1 of 3 rolling blocks (54.0% vs 58.9%), and the locked holdout gave -3.5% vs +2.8%. Speed: 500 stocks × 20 years in 0.3–0.6 s monthly. The kit has 19 tests; the full suite has 61, and all pass.
- **Day 18c, a demo without survivorship bias:**
  - New: point-in-time universe (`top_liquid`, top 500 by money traded, re-ranked monthly) and `load_nse_pit`, which covers 3,152 NSE shares including 553 that stopped trading.
  - Buy-and-hold fell from 27.6% to 17.8% a year once the survivorship bias was removed. The picked rule flipped from momentum + risk sizing to inverse volatility.
  - Luck test: p = 0.141. Rolling holdouts beat buy-and-hold in 1 of 3. Locked holdout: 1.2% vs 1.7%.
  - This was a demo only; the live bot is unchanged (stopping rule).
  - Tests: 21 in the kit, 63 in the full suite, all passing.
- **Day 18 evening, the final backtest (8 unseen years).** NSE history for Jan 2014 to Oct 2021 was downloaded. The panel covers 2014–2026 with 4,227 shares. The plan was hashed (`4f7012c8aba4`) before the data existed.
  - **Data bug found and fixed:** penny-stock price ticks ratcheted up because the split repair erased down moves and kept up moves. The rule was written before the re-run (`final/data_fix_rule.json`, `step18_clean.py`). Shares above 1,000×: 17 → 1.
  - **Exam on unseen 2015–2021, clean data:**
    - mom: 18.6% a year, Sharpe 0.84.
    - mom_volt: 16.6% a year, Sharpe 0.91.
    - Equal weight: 8.5% a year, Sharpe 0.54.
    - Luck test: p = 0.046 → **passed narrowly**. On the raw data p was 0.056, a fail. We present it as borderline, not proven.
  - **Regime study** (plan `ba9c43470585`): momentum wins in 3 of 4 cases; cash wins when the market is down and calm. The case-switching bot had Sharpe 0.84 against 0.80 for fixed momentum, a worst fall of −40.8% against −47.4%, and accuracy of 21.5% against a 14.3% blind guess. The luck test gave p = 0.22, so it is **not adopted**.

### Day 19: monthly order sheet (Monthly Momentum Assistant, part 1)
- **What:** `bot/orders.py` + `step19_order_sheet.py` list what each paper book's frozen rules say to sell, keep and buy after a month's last close, with whole-share quantities, estimated charges and cash left. Outputs go to `data/orders/`.
- **Same code as the paper account:** it reuses `factors.score_table` and `lowvol.eligible`, and the same "buy 1 share if one share is above the slot but the cash allows" rule. A test proves the sheet's buys equal the paper account's first rebalance.
- **Bug avoided:** the point-in-time panel's repaired closes are chained from 2021, so they are not today's traded price after a split (CUPID: panel 34,219 vs real open 422.25 on 1 Dec). The sheet therefore needs the raw NSE file for share counts and leaves them blank without it.
- **Tests:** `tests/test_orders.py`, 5 tests (same picks as the paper account, whole shares inside the cash, rank buffer, no lookahead, no guessing without raw prices). All pass in the cloud; run them once on the laptop.
- **Run:** after the 31 Dec close and `run_daily.bat`: `venv\Scripts\python step19_order_sheet.py`. Not advice; nothing is sent to a broker.

### Day 20: app build: the 500-stock screen and the reports system
- **500 stocks page** (`bot/screen500.py`, `web/src/pages/Screen500.jsx`): every share in the point-in-time top 500, ranked by 12-1 momentum with `orders.ranks` (the same ranking as the order sheet and the paper books). It shows 1, 3 and 6 month returns, volatility, money traded, the raw NSE price, which books hold each share, and a zone: Top 20, Watch 21-35, Eligible or Left out. It also lists the 100 busiest shares just outside the 500, each with the reason it is left out. You can filter, search, sort and download a CSV.
- **Reports page** (`bot/reports.py`, `web/src/pages/Reports.jsx`): the 500-stock screen, the order sheet of each of the 4 books and a paper books report (value, worst fall against the alarm line, and whether trading matched the engine). Each report can be viewed in the app or downloaded as CSV or text.
- **Buttons:** *Build reports* rebuilds every report from the data on disk. *Update data + build* first fetches today's NSE files and updates the paper books, which is what `step16_forward.py --daily` does, then builds. Downloads are limited to csv/md files in `data/reports` and `data/orders`.
- **Daily:** `run_daily.bat` now runs `step20_reports.py`, which also writes the order sheets, in place of `step19_order_sheet.py`.
- **Tests:** `tests/test_reports.py` has 6 tests: same ranks as the order sheet, every exclusion explained, no lookahead, held-by and no guessed price, a safe download path, and a plain message when the books have not run. All 12 suites pass in the cloud.

### Day 21: Phase 1 housekeeping
- **Status strip** now shows the momentum books' last day (amber when more than 1 trading day behind, counting the 7 PM run), the 4 books on the top-500 universe, and the old SMA bot labelled as a control. Its button is now *Update data*, the same job as on the Reports page. The old bot can still be run from its own Live page.
- **One set of headline numbers:** the log's status line now leads with the 8-year exam (18.6% a year, worst fall −45.5%, p = 0.046). The Day 15 figures (33.4%, −34.6%) stay as dated history.
- **The 58 changed repairs in the 5-year panel:** `step18_clean.py --check-short` re-checks 79 ratio repairs and would undo 58, on 38 shares. All 38 are penny shares (median price Rs 0.38). None ever reached Rs 10 crore a day; the most any reached was Rs 3.97 crore. So none can be ranked. Re-ranking every month-end with and without the fix changes **0 of 49** top-20 lists. Decision: leave the forward test's panel as it is. Details are in `final/repairs_58_check.csv`.
- **Old app retired (7 Dec):** the Streamlit dashboard (`dashboard.py`, `run_dashboard.bat`, port 8501) and its `TradingBot.exe` were moved to `_old_streamlit_app/` and are no longer used. The app is now `run_app.bat`, or the "NSE Paper Bot" icon made by `make_shortcut.vbs` (React + FastAPI, http://localhost:8000).

---

## 6. The strategies, explained

| Strategy | Rule | Why it might work | Status |
|---|---|---|---|
| **SMA trend + breadth** (live bot) | Hold when the 20-day average is above the 200-day and most Nifty stocks are rising; rank by the analyst panel | Trends persist; wide rallies last longer | Failed the holdout (−2.8% vs Nifty flat) |
| **Your IF/THEN rules** (Lab) | e.g. "Accenture up → buy Indian IT" | Outside events reach Indian stocks with a delay | Accenture → IT is the best single rule, but only "Mixed" |
| **Trained model** | Logistic regression on 18 clues, top 5 every 10 days | Many weak clues combined | No edge (a coin flip) |
| **Low volatility** | Hold the 20 calmest stocks monthly | Calm stocks may give similar return with less risk | No edge on the Nifty 500 |
| **Momentum 12-1** | Hold the 20 biggest risers from 12 months ago to 1 month ago | Winners keep winning for months; the last month tends to reverse | **Passed the point-in-time exam (Day 15); forward test next** |
| **Momentum + calm** | Strong but not wild | Avoid momentum crashes | No edge |
| Momentum + market switch | Momentum, but cash when the Nifty is below its 200-day average | Avoid big bear markets | No edge on point-in-time data (switch cost more than it saved) |

---

## 7. The exam every idea must pass

1. **Real costs:** every rupee of STT, stamp duty, DP, GST and slippage.
2. **No lookahead:** decide at the close, trade at the next open. Tests prove that adding future data changes nothing.
3. **Beat the Nifty** over the same dates.
4. **Luck test:** beat at least 95% of random portfolios that trade just as often. With 4 strategies, the bar is 98.75%.
5. **Both halves** of the years must agree.
6. **Point-in-time universe:** no survivorship bias.
7. **Pre-registration:** rules fixed before results are seen.
8. **Forward test:** 3+ months of paper trading on data nobody has seen. Picks are logged monthly in `data/lab/*_picks.csv`.

**Only after all 8** would small real trades, placed by hand, be worth considering.

---

## 8. Key files

| Area | Files |
|---|---|
| Settings | `config.py` |
| Data | `bot/data_layer.py`, `bot/nse_data.py`, `bot/pit.py` |
| Costs and broker | `bot/costs.py`, `bot/broker.py` |
| Strategies and backtests | `bot/strategies.py`, `bot/backtest.py`, `bot/walkforward.py`, `bot/analysts.py`, `bot/indicators.py`, `bot/risk.py` |
| Live trading | `bot/live.py`, `step7_live.py`, `run_daily.bat` |
| Research | `bot/lab.py`, `bot/lab_model.py`, `bot/lowvol.py`, `bot/factors.py`, `bot/macro.py`, `step8`–`step14` scripts |
| App | `api/main.py`, `web/src/App.jsx`, `web/src/pages/*.jsx` |
| Forward test | `bot/forward.py`, `step16_forward.py`, `data/forward/` |
| Competition kit | `kit/` (data, engine, strategies, exam, plots), `make_notebook.py`, `competition.ipynb` |
| Tests | `tests/test_broker.py`, `test_lookahead.py`, `test_lab.py`, `test_nse_data.py`, `test_lowvol.py`, `test_pit.py`, `test_factors.py`, `test_forward.py`, `test_firms.py`, `test_kit.py` |
| Learning notes | `learn/DAY1…DAY18_*.md` |

---

## 9. Next steps (in order)

1. Run `step16_forward.py` on the laptop once. It runs the add-on exam and opens the paper account at the 1 Dec 2026 open.
2. Double-click `setup_schedule.bat` once, so `run_daily.bat` (live bot + forward test) runs every evening.
3. Grade after the March 2027 entry. A "plumbing pass" means the live code matches the backtest. It says nothing about edge.
4. Keep the forward test running for 12 months before calling momentum proven.
5. Before any real money: learn SEBI's rules for retail algo trading via broker APIs. API keys go only in a local `.env`, never in chat.

---

## 10. Honest limits

- Yahoo data is unofficial. NSE is the official check, but it is only reachable from the laptop.
- Point-in-time data has no ISIN, so a company that changes its symbol looks like two companies. A delisted share is sold at its last traded price, which can be kinder than reality.
- Dividends are not added back (the Nifty price index is the same, so the comparison stays fair).
- Five years of history is short: one bull run, one sideways stretch, no full crash.
- Many ideas have now been tested. Every extra test raises the chance that one passes by luck.

## Day 22 (8 Dec 2026): daily insights, monthly letter, dry run, read-only intraday (built in the cloud, laptop not connected)

- **Daily insights** (`bot/insights.py`, page *Daily insights*): breadth across the 500, Nifty vs its 20/50/200-day averages, industries, top 10 gainers/losers with the market / industry / own split, gaps (and how much of each gap was kept), volume spikes (3x the 20-day median), 52-week highs/lows, how the momentum top 20 did, rule-based risk notes. Facts only: a test fails on buy/sell/target/forecast words. Built by `step20_reports.py` / *Update data*.
- **Monthly letter** (`bot/letter.py`, *Monthly letter* tab): 8 sections (To our partners, Scorecard, What we own and why, What we changed, Mistakes and surprises, Risks, What we will not do, Where the test stands). Markdown + print-ready HTML (Print / PDF). A draft until the month ends.
- **Month-end dry run** (`bot/dryrun.py`, `step21_dryrun.py`): rebuilds each month's order sheet and checks it names exactly what the paper books traded. 92 of 92 test book-months match; a planted wrong buy is caught.
- **Total-return benchmark** (`bot/benchmark_tr.py`, `step22_benchmark_tr.py`): mom vs Nifty TRI files from niftyindices.com. Reproduces the frozen exam exactly (18.63% a year, Sharpe 0.84, worst fall -45.47%). Reported only; changes no rule.
- **Intraday connector** (`bot/intraday.py`): Upstox v3, GET only, market-data paths only, no order code (tested), token from local .env only, sample feed until the token exists.
- Momentum page: alarm note (how to read a fire between -34.6% and -45.5%), last rebalance date, links to 500 stocks / Reports / note.
- Tests: all 18 test files pass (5 new: dryrun, benchmark_tr, insights, letter, intraday).

## Day 24 (23 Dec 2026): better calculations for Beat the Market (built in the cloud)

- **Why the old fall was -45.5%:** Jan 2018 to Mar 2020 was a slow slide with calm prices. The 126-day volatility brake (mom_volt) stayed 72-100% invested, so it could not help.
- **`kit/risk.py`** keeps the momentum strategy and changes the calculations: NSE's index score for ranking (6- and 12-month return / volatility), a rank buffer (sell below rank 35), calmer shares get more money (max 10% each), and three weekly brakes (swing, steps, trend) where the strictest one decides. Every trade logs a plain reason.
- **`kit/engine.py`:** new frequency "WM" (pick monthly, check risk weekly). Old frequencies give identical results.
- **Pre-registered** (`final/preregistered_risk.json`, hash `7a294a7c59f8`): 8 changes tried on 2015 - Oct 2021 only; the written rule picked "all". One code fix after the first development run is recorded in the same file. The 2021-2026 stopping rule was respected.
- **Exam on unseen prices, opened once** (`final/risk_exam.json`): India 1998-2013 worst fall -79.1% -> -33.5%, return 19.3% -> 19.9% a year. London 2001-2023 worst fall -46.0% -> -24.0%, return 9.0% -> 7.5%. Verdict: adopt.
- **Not proven:** beating buy-and-hold on RETURN. The lead has p = 0.45 in India, and in London the upgrade lost (7.5% vs 10.5%). In the India demo notebook's holdout (Nov 2008 - 2013) it made 8.2% vs 14.8%.
- **Bias:** both exam sets miss most dead companies. NSE designed its score with data from 2005 on, so only 1998-2004 is fully outside that.
- **`make_notebook_v2.py`** builds the event notebook (research -> decision -> explanation) for any price file.
- **Tests:** `tests/test_risk.py` has 15 tests; with `tests/test_kit.py`, 36 pass. The live paper books are unchanged.

## Day 25 (23 Dec 2026): the improvement loop, version 2 (built in the cloud)

- **Correction to Day 24:** the 24.3% a year for 2015 - Oct 2021 was partly a lucky calendar. Moving "month-end" by 6, 11 or 17 trading days gives 20.4%, 13.1% and 16.1% (average 18.5%, plain momentum 17.9%). The smaller worst fall holds on every calendar (`final/calendars.json`). From now on every result is the average of 4 calendars.
- **Loop 1** (`step25_loop.py`, plan `3cf533c90972`): 15 single changes to brakes, ranking, timing, sizing and exits, each in 3 markets x 4 calendars, 32 settings in all. Marks: Sharpe +0.03, better in 9 of 12 runs, no deeper fall, neighbours also help. **None passed.** Worst idea: selling weak holdings every week (Sharpe -0.20).
- **Loop 2** (`step25_loop2.py`, plan `12b8bf1f0780`): let calculations vote. "Four rankings vote" passed narrowly (Sharpe +0.033, 9 of 12). Three other votes did not.
- **Exam, new markets** (`step25_exam.py`, plan `1250dbdf1893`, registered before loop 1 ended): US 2001-2020 Sharpe 0.60 -> 0.65, worst fall -32% -> -30%, return 8.6% -> 9.1%. China 2001-2026 Sharpe 0.27 -> 0.29, worst fall -47.6% -> -48.3%, return 2.9% -> 3.3%. Better on 8 of 8 calendars. Verdict by the written rule: it becomes **version 2** (`kit/risk2.py`, `version2()`).
- **US data error, disclosed:** the first US run used a file with impossible prices for CHK, HNZ and SGP. The verdict on version 2 was the same, but on that file version 1's Sharpe was below plain momentum's. Both runs are kept in `final/exam25.json`; "us corrected" is the one quoted.
- **Bug found after the exam, disclosed:** one ranking accepted shares listed less than a year ago. Fixed and tested; every market was re-run and moved by 0.014 Sharpe or less (`final/fixcheck_*.json`).
- **Not proven:** more profit than buy-and-hold. Version 2 trails it in the US (9.1% vs 11.0%), China (3.3% vs 4.9%) and London (8.1% vs 10.8%), and leads only in India.
- **Locked shares** (`step25_locked.py`): treating limit-locked days as no fill changes the worst fall by 0.3 points or less.
- **NSE surveillance** (`final/asm_long_term_2026-12-23.csv`): 16 of version 2's 28 current picks, about half its money, are on NSE's long-term ASM list; STLTECH, MOREPENLAB, TBZ and RAYMOND are in stage IV (100% margin, gross settlement, 5% band). No past lists are saved, so a rule for this cannot be tested yet.
- **Stop:** US and China are now used up as well. No further tuning on any of the five data sets. The live paper books and the Nov 2021 - Nov 2026 rule are unchanged; for today's picks only holdings and brakes were read, not returns.
- **Tests:** `tests/test_risk2.py`, 18 pass. `make_notebook_v2.py` and both demo notebooks now use version 2.

## Day 26 (23 Dec 2026): 19 strategies on fresh US data (built in the cloud)

- **New data** (`step26_us_data.py`): every S&P 500 member on every day since 1968, dead companies included (github.com/Johnbrick123/sp500-data). Practice: 2001 - Oct 2020. Sealed exams: 1973-2000 and Nov 2020 - 21 Dec 2026. Fills at the NEXT day's close, 0.10% a side, idle cash earns the US T-bill rate.
- **Engine check:** our equal-money yardstick made 13.46% a year in Nov 2020 - Dec 2026; the real equal-weight fund RSP made 13.45% (daily correlation 0.996).
- **`kit/library.py`:** 19 strategies from published research behind one switch, `make({"kind": ...}, panel)`.
- **Practice loop** (`step26_many.py`, plan `46f7c68a83f0`, `final/practice26.json`): 161 settings, 2 rounds of changes. 6 of 19 qualified: calm, low beta, no lottery, calm winners, sell in May, share trend.
- **Rule change, disclosed:** the registered "no twins" rule left only 2 finalists, because strategies with brakes all look alike. It was dropped before any exam year was loaded (amendment `70963930d91f`), and all 6 went in.
- **Exam, opened once** (`final/exam26.json`): **nothing passed both windows.** 1973-2000: calm, low beta, calm winners and sell in May passed; no lottery and share trend failed. Nov 2020 - Dec 2026: all six had a lower Sharpe than the yardstick, on every calendar.
- **Luck:** over both windows together the best lead is sell in May, p = 0.14, and 0.84 after correcting for six tries.
- **The loop does not predict:** rank in practice against rank in the exams, over all 19: correlation -0.30 (1973-2000) and -0.04 (after 2020).
- **What does hold:** all six had a smaller worst fall than the yardstick in both windows.
- **Version 2 on the same data, for reference only:** 1973-2000 16.2% a year against 15.2%, Sharpe +0.11. Nov 2020 - Dec 2026 9.8% against 13.5%, Sharpe -0.21.
- **Elsewhere, no choice made on it** (`final/extras26.json`): calm winners made 16.3% a year, worst fall -19.4%, in India 2015 - Oct 2021 (yardstick 8.8%, -56.5%) and 17.9%, -32.9%, in India 1998-2013 (13.5%, -71.7%). London 7.9%, -22.2% (10.4%, -49.0%). China 7.3%, -39.0% (-1.1%, -78.6%). Warning: the brakes were designed on those Indian years, and a different "momentum + calm" recipe found no edge on Jan 2023 - Nov 2026 (Day 15).
- **Stop:** the US years 1973-2026 are used up. No further tuning on them. The live paper books and the Nov 2021 - Nov 2026 India rule are unchanged.
- **Tests:** `tests/test_library.py`, 59 pass. The US tables (`data/us26/`, 480 MB) stay out of the project folder; `step26_us_data.py` rebuilds them.

## Bug fixes (23 Dec 2026, built in the cloud)

- **The event kit lost days, the most serious one.** `kit/data.py` guessed the date format from the first line. A file with Indian dates (31-12-2015) kept 39% of its days, some of them on wrong dates, and nothing warned about it. YYYYMMDD dates all landed on 1 January 1970, prices written as 1,234.50 became blanks, and Excel files crashed. The reader now decides day-first or month-first from the whole column, prints how it read the dates, and stops when more than one date in twenty cannot be read. It also reads `.xlsx`, `.zip`, title lines above the table, NSE's, Yahoo's and Investing.com's layouts (`tests/test_kit_files.py`).
- **Buy-and-hold could stay in cash for years.** It orders once; a share without a price on that day (a holiday row, a halt) was never bought, so every strategy looked better than it was. It now buys such a share at the next chance, and rows on which nothing was traded are left out when a file is read.
- **`make_competition_notebook.bat`** still built the version 1 notebook, with whatever Python came first and without checking that Jupyter was there (it is missing in the laptop's environment). It now takes the organisers' file, uses the project's environment, installs what is missing and builds version 2.
- **A third of the news was not news:** 5,672 of 16,273 stored items in December were daily fund prices, and 2,315 of them were pinned to shares such as BSE or HDFCAMC. They are dropped when news is fetched, saved and loaded.
- **Missed evenings:** 7 and 15 December had no insights because the laptop was off. The evening run now makes the missing ones, each from that day's prices only, marks them as made late and grades the watch lists that were waiting.
- **One length for a month:** themes used 20 sessions and insights 21. Both use 21 now.
- **Industries:** 181 of the 598 screened shares had none. They now fall back on FinanceDatabase, translated to NSE's names only where at least 85% of the known shares agree. It describes shares; no rule picks by it.
- **The web app answers this computer only.** Any website open in the same browser could send requests to localhost:8000; those now get an error (`tests/test_api_local.py`).
- **Checked, nothing to fix:** Yahoo's Nifty 50 equals NSE's own file on all 31 days we hold, and days missing at Yahoo were already filled from NSE. A day that is still missing is now reported instead of dropped silently.
- **Books report** says what is not counted: dividends, interest on idle cash, tax.
- **Set-up:** `requirements.txt` holds the versions the laptop runs and no longer asks for Streamlit. README rewritten. Tests that need our price files are left out with a message when `data/` is missing.
- The rules of the paper books are unchanged. 222 tests pass.
