# Day 13: point-in-time data, or testing on the market as it really was

## The problem in one example
Day 12 tested on today's Nifty 500 list. Imagine a company that was large in 2022 and then collapsed: it is not on today's list, so our backtest never owned it and never felt the loss. Now imagine a small company that soared: it is on the list, so our backtest "owned" it from 2022, although nobody in 2022 would have called it a top-500 stock.

So **every test on today's list flatters the past**. It flatters wild stocks most of all, because wild stocks are the ones that either soar (and join the list) or crash (and leave it).

## The fix
NSE publishes a **bhavcopy** every evening listing every share that traded that day, including companies that later fell, merged or were delisted.

`bot/pit.py`:
1. **Downloads** every daily file since Nov 2021, about 1,270 trading days. NSE has used three formats over the years (`sec_bhavdata_full`, the old `cm...bhav.csv.zip` until July 2024, and the new UDiFF zip), and all three are read. Saved days are skipped, so a stopped download carries on where it left off.
2. **Builds one big table** (days × shares) and caches it in `data/pit/panel.pkl`.
3. **Ranks the universe each month** by money traded over the last 60 days, using data up to that month only, and keeps the top 500. That is the universe a person really had in front of them at the time.

## Prices and corporate actions (CORRECTED on day 15)
~~Day 13 said NSE's previous close is adjusted on the ex-date.~~ **That was wrong.** NSE's previous-close column (`PREV_CLOSE`) is raw. TECHM's 30 Nov 2026 file shows a previous close of 1813.90 and a close of 950.50: a 1:1 split, printed as is. Because of this, every bonus, split and demerger looked like a crash (ELECON −50%, COCHINSHIP −40%, RAYMOND −37%), and the day 13/14 results were built on those fake crashes.

**The fix (day 15, `pit.repair_returns`)** checks every daily move of −20% or worse, or +25% or more:
1. **Yahoo check:** if Yahoo has the share, use Yahoo's *adjusted* move for that day whenever the two disagree by more than 10 points.
2. **Ratio check:** otherwise, if the move matches a standard bonus or split ratio (½, ⅓, ⅔, ¼, ¾, ⅕, 1/10, or 2×, 5×, 10×), divide the ratio out.
3. **Otherwise:** a move beyond ±50% is set to 0, because no circuit allows it, and anything else is kept as a real move (for example Adani's −28% in Feb 2023).

Every decision is listed in `data/pit/corp_actions.csv`. The tests use a fake bonus, a fake demerger and a real −28% crash, and check that each one is handled correctly.

**Lesson:** I had the counter-example (TECHM) in front of me and still wrote the wrong rule. Check every claim about data against the data itself.

## What is left out, and why
- **ETFs and index funds.** An index fund is the calmest "share" of all, so it would win the low-volatility contest by definition. They are removed three ways: NSE's ETF list, a name filter (BEES, ETF, GOLD, NIFTY…), and a check that drops anything whose daily moves track the Nifty with a correlation above 0.95 (an index fund with an innocent name).
- **REITs and InvITs.** They trade in their own series (RR, IV), not EQ or BE, so they never enter.
- **BE-series shares are kept.** BE means "trade for trade": the exchange watches these closely, and they are often companies in trouble. Dropping them would hide exactly the losers.

## Known limits (said out loud)
- `sec_bhavdata_full` has no ISIN (the share's permanent ID number), so a company that changes its trading symbol looks like one company ending and another starting.
- A delisted share is sold at its last traded price. In reality the exit can be worse.

## How to read the result
`step13_pit.py` runs the day 12 exam twice, once on the survivors list and once on the point-in-time list, and prints both side by side. **The gap in "average stock, a year" is the size of the survivorship bias.**

## Word: point-in-time universe
A point-in-time universe is the list of things you could actually have chosen from on a given past date. Pick from it, not from today's list.
