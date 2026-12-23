# Day 18 (evening): the final backtest on 8 unseen years, and "which strategy in which case"

## 1. Why more years, not more stocks
The 2021–2026 data built and chose our momentum rules, so it cannot also prove them. We downloaded NSE's daily files for **Jan 2014 to Oct 2021**:
- 1,929 trading days;
- 4,227 shares in the 2014–2026 panel, 3,750 of them tradable after removing ETFs;
- the 2015–16 fall, the 2018 mid-cap crash and the 2020 COVID crash.

The test was written down and hashed (`4f7012c8aba4`) at 6:25 PM IST, **before the data existed**.

## 2. A data bug the exam exposed (garbage in, garbage out)
The first run showed buy-and-hold making **4,924× a year**, which is impossible.
- **Cause:** penny shares tick by one price step, for example ₹0.20 → 0.25 → 0.20, which is +25% then −20%. Our split repair treated the *down* ticks as bonus issues and erased them, but kept the *up* ticks. Prices could only ratchet upward; KSERASERA reached 10²⁵.
- **Fix** (`step18_clean.py`, rule written in `final/data_fix_rule.json` before re-running): a move counts as a split/bonus only if the price was at least ₹10 **and** it does not reverse within 10 trading days.
  - 1,647 of 1,912 ratio repairs were undone.
  - Shares above 1,000×: 17 → 1.
- **The bot's own 5-year panel** has no share above 1,000× (0 before, 0 after). 58 of its 79 ratio repairs would change under the new rule; this is listed as a follow-up check.

## 3. Final exam: unseen 2015–2021, top 500, Indian costs, whole shares, ₹10 lakh
| | A year | Sharpe | Worst fall | Months beating benchmark |
|---|---|---|---|---|
| **mom** (top 20, 12-1) | **18.6%** | 0.84 | −45.5% | 62% |
| **mom_volt** (risk-sized) | **16.6%** | 0.91 | −45.3% | 59% |
| Equal weight (benchmark) | 8.5% | 0.54 | −56.3% | |
| Buy and hold | 10.2% | 0.71 | −47.5% | |

Luck test (both rules against the benchmark): **p = 0.046** on clean data, against **0.056** on the raw data. Both rules pass all three checks on the clean data and fail the luck check on the raw data.

**The honest reading:**
- The edge is real in direction. Momentum beat the benchmark in 5 of 7 years, through two crashes, on data it never saw. The top-1000 and ₹1-crore versions agree.
- The proof is borderline: p sits on the edge of 0.05. The data fix was made *after* we saw the raw result, even though the fix depends only on price mechanics. **We present it as "passed, narrowly, and only after a data fix", never as "proven".**
- Momentum hurts in some years: −26.7% in 2016 and −17.6% in 2018.

## 4. Which strategy works in which case (2015–2026, descriptive, uses hindsight)
Cases are decided at each month-end from data up to that day: the market above or below its 200-day average, and volatility calm or stormy.

| Case (months) | Best | What happened |
|---|---|---|
| Up-Calm (61) | risk-sized momentum, then momentum (~2.0%/month) | momentum's best case: about 3× equal weight |
| Up-Stormy (36) | momentum (1.2%) | all strategies similar |
| Down-Stormy (29) | momentum (3.3%) | after crashes the market bounces back hard (2020) |
| Down-Calm (16) | **cash** | every strategy lost ~1.6–2.2% a month |

## 5. Can the bot switch strategies by case? (plan `ba9c43470585`, locked before any result)
The bot learned "best strategy in this case" only from earlier months, then traded through the real engine with real costs. Window: 2016–2026.

| | A year | Sharpe | Worst fall |
|---|---|---|---|
| **Bot (case-based switch)** | 16.4% | **0.84** | **−40.8%** |
| Momentum fixed | 16.4% | 0.80 | −47.4% |
| Equal weight | 9.5% | 0.60 | −57.9% |

- **Accuracy:** the bot's pick was the month's best of 7 in **21.5%** of 130 months. A blind guess scores 14.3%.
- **Picks:** momentum 69 months, risk-sized momentum 28, equal weight 14, cash 14.
- **Luck test** (charged for all 8 tries): p = 0.22, so the bot is **not adopted**. It mostly re-discovered momentum, and its only gain is a smaller worst fall (−40.8% vs −47.4%), mainly from sitting in cash in Down-Calm months.

## 6. Word of the day: asymmetric error
An error that only pushes one way. Random errors cancel; one-way errors compound. One erased-down, kept-up rule turned ₹0.20 into 10²⁵.
