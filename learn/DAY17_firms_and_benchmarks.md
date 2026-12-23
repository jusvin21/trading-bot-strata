# Day 17: what big firms do, an honest benchmark, and risk-sized momentum

## 1. What the firms do, and what a laptop can copy
| Firm | How it makes money | What we can copy |
|---|---|---|
| Jane Street | Market making and arbitrage. It needs speed, huge capital and exchange-grade systems. SEBI barred it from Indian markets in July 2025 over its Bank Nifty options trades. | Nothing from its trading. Only its risk discipline. |
| BlackRock | Mostly low-cost index funds (iShares) and risk systems (Aladdin). | Compare yourself with the cheap index you could buy instead. |
| Berkshire Hathaway | Buys durable businesses below their value and holds them for decades. Rule 1: avoid big permanent losses. | "Avoid ruin". Its stock picking needs company financials we don't have point-in-time. |
| Motilal Oswal | Its active funds pick stocks with QGLP: Quality, Growth, Longevity, Price. It also runs MOMOMENTUM, an ETF on NSE's Nifty200 Momentum 30 index. | That ETF is the rival our bot must beat. |

## 2. Benchmark (step17_benchmark.py)
Same 46 months, real NSE prices:
- Our momentum: 33.4% a year.
- MOMOMENTUM: 10.9% a year.
- Mid-cap ETF (MOM100): 18.2% a year.

Our lead over MOMOMENTUM is +1.78% a month with a t-stat of 1.79. A t-stat measures how far a result stands out from noise, and 2 is the usual bar, so this lead is not proven.

## 3. Attribution (step17b_attribution.py)
- Alpha is the return left after paying for market and style exposure.
- Against the Nifty alone, our alpha is +2.21% a month (t-stat 1.81).
- After adding the mid-cap ETF, alpha falls to +0.99% a month (t-stat 0.99).
- Beta to mid-caps is 1.29, and mid-caps explain 48% of our monthly moves.
- In plain words: much of our return came from owning mid-caps during a mid-cap boom.

## 4. Three rules borrowed from the firms (bot/firms.py)
The rules were written down on 2 Dec 2026 at 12:45 PM, before any run (hash `c8adda4717e8`).

Seven rules have now been tested in total, so the luck bar is 5% / 7 = 0.71%.

| Rule | A year | Sharpe | Worst fall | Luck | Result |
|---|---|---|---|---|---|
| Plain momentum | 33.4% | 0.88 | −34.6% | | baseline |
| **mom_volt: risk-sized** (invest min(1, 20% / forecast volatility)) | **28.0%** | **0.89** | **−23.9%** | **0.30%** | **Passed** |
| mom_ra: momentum ÷ volatility (Momentum 30 style) | 22.3% | 0.64 | −32.0% | 7.5% | Rejected |
| mom_fip: smooth winners ("frog in the pan") | 19.3% | 0.60 | −34.1% | 13.0% | Rejected |

**One bug fix after the first run.** Cutting the invested share sells part of every stock, so the ₹15.93 DP charge per stock now counts. The fix can only make mom_volt look worse:
- Return: from 29.6% to 28.0%.
- Sharpe: from 0.95 to 0.89.

**Be honest about what it buys.** Its Sharpe beats momentum's by only 0.01. Its real gain is a smaller worst fall, at a cost of about 5 points a year. Published research found the same effect for momentum (Barroso & Santa-Clara 2015), so this isn't something we only found by searching our own data.

## 5. Forward test
mom_volt is now the 4th paper book. It started at the 1 Dec 2026 open with 83% in stocks and ₹22,384 in cash.

## Stopping rule
With 7 rules already tested on these same 46 months, each new idea makes the bar stricter while the data stays the same. No new strategy will be tested on this history. From here, new evidence can come only from forward months.

## Words
alpha, beta, drawdown, tracking error, winner's curse, performance chasing, cash drag.
