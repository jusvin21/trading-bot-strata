# Day 12: the low-volatility portfolio, and two data bugs found by checking

## 1. What we built
`bot/lowvol.py`, `step12_lowvol.py`, plus the **Strategy Lab → Low-vol portfolio** tab.

**The rule.** At each month's last close:
1. Take every stock in the universe that trades at least Rs 10 crore a day (median over 60 days) and has a year of history.
2. Rank them by **volatility**: the standard deviation of daily returns over 252 days.
3. Buy the 20 calmest (10 when only the Nifty 50 is available) at the next morning's open.

**Rebalancing.** Next month, sell only the stocks that dropped out of the calm list. Stocks that stay are not trimmed, because a Rs 150 trim would cost a Rs 15.93 DP charge.

**The exam.**
- **Costs:** every cost is paid, with slippage set by liquidity (0.05%, 0.10% or 0.20%).
- **Benchmarks:** compared with the Nifty, the wildest 20, and the average stock.
- **Luck test:** 1,000 random portfolios that swap exactly as many stocks each month as ours, so both sides pay the same costs.
- **Stability checks:** both halves of the years, each year, rising months vs falling months, beta and alpha.
- **Forward test:** each month's picks are logged to `data/lab/lowvol_picks.csv`, so the coming months can grade them on data nobody has seen.

## 2. Result on the Nifty 50 (Dec 2022 to Nov 2026, after costs)

| | Return a year | Sharpe | Worst fall |
|---|---|---|---|
| Calmest 10 | +4.9% | -0.06 | -17.5% |
| Nifty 50 | +5.4% | -0.04 | -14.4% |
| Wildest 10 | +43.5% | 1.46 | -14.3% |
| Average stock | +15.8% | 0.69 | -15.0% |

The luck test found that 99.7% of random portfolios did as well or better. **Verdict: No edge.**

**A correction.** The day 9 screen printed "-2.19% a month, t = -2.9" for "calmest minus wildest". The minus sign means the calm stocks LOST to the wild ones. Reading it as "calm beat wild" was a sign error. Always read the sign before the size.

## 3. Why "wildest +43% a year" is mostly an illusion: survivorship bias again
Our stock list is TODAY's Nifty 50. A wild stock that crashed got dropped from the index, so it is not in our list. A wild stock that soared got added, so it is. The list is therefore stacked with wild stocks that happened to win.

So this bias is not neutral: it flatters high-volatility stocks the most. That means the low-vol rule cannot be judged fairly on a list of survivors.

**The fix (next step): point-in-time data.** Rebuild the universe for each past month from NSE's daily bhavcopy files as they were on that date, including companies that later fell, merged or were delisted. Pick the top 500 by traded value each month. NSE's PREV_CLOSE column is adjusted for splits and bonuses on the ex-date, so close / prev_close gives clean daily returns without Yahoo.

## 4. Data bug 1: a holiday disguised as a trading day
When we asked NSE for 24 Nov 2026, NSE answered with the 23 Nov file. The two files are byte-for-byte identical and both are dated `23-Nov-2026` inside.

Our code trusted the file name, so:
- It saw 45 "previous close" differences, because the "previous" close in that file was really 20 Nov's.
- It wrote a fake 24 Nov candle into 4 stocks (ADANIPORTS, INFY, MARUTI, ONGC), whose 20 Nov and 23 Nov closes happened to be within 0.5% of each other.

**Fix:** `nse_data.fetch_day` now reads the date printed INSIDE each file (`DATE1`, `TradDt` or `Index Date`). If that date is not the day requested, the day is treated as a holiday: a marker file is written, and the wrong file is renamed and never read again. The 4 fake rows were removed, with backups kept as `.csv.bak`.

**Lesson:** trust the data's own label, not the name you gave the request.

## 5. Not a bug: TECHM's split/bonus
On 30 Nov 2026, NSE's previous close for TECHM was 1813.90 and its close was 950.50, so TECHM went ex-bonus or ex-split (about 1:1). Yahoo then halved all of TECHM's older prices so the chart doesn't show a fake crash. As a result, NSE's raw prices were exactly 2.00x the saved ones on every earlier day.

The check now recognises "the same ratio on every day, far from 1" as an adjusted history rather than an error.

## Word: point-in-time data
Point-in-time data is data exactly as it was known on each past date: no later corrections, no deleted companies, no index changes applied backwards. A backtest that uses today's version of the past is quietly cheating.
