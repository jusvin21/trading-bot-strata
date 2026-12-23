# Day 14: four pre-registered strategies, and a 45× faster luck test

## 1. Pre-registration: deciding the rules before seeing results
If you try 20 strategies, about one will pass a 5% luck test by pure chance. To stop that, the four rules (and the pass mark) were written down on **1 Dec 2026**, before any result was seen. They are saved in `data/lab/preregistered.json` with a fingerprint (hash), and a test fails if the code's rules ever drift from the written ones.

| Key | Rule |
|---|---|
| `lowvol` | Hold the 20 calmest liquid stocks (day 12, kept as the reference) |
| `mom` | **Momentum 12-1**: the 20 biggest risers from 12 months ago to 1 month ago |
| `mom_lowvol` | The best average of momentum rank and calmness rank: strong but not wild |
| `mom_switch` | Momentum, but hold cash (earning 6.5% a year) when the Nifty closes below its 200-day average |

**Why skip the last month?** Over about one month, stocks tend to reverse: last month's winners give a little back. Over 2 to 12 months, winners tend to keep winning. So momentum 12-1 measures the year but ignores the most recent month.

**Pass mark (the Bonferroni correction):** testing 4 strategies means each must clear 5% ÷ 4 = **1.25%** on the luck test. It must also beat the Nifty's Sharpe in both halves of the years, and beat the Nifty's return.

## 2. First result: today's Nifty 50 list (biased, so for practice only)

| Strategy | A year | Sharpe | Worst fall | Luck | Verdict |
|---|---|---|---|---|---|
| Nifty 50 | +6.7% | 0.06 | -14.4% | | |
| Calmest | +6.3% | 0.04 | -17.5% | 99.4% | No edge |
| Momentum 12-1 | +24.1% | 0.90 | -13.3% | 15.0% | Could be luck |
| Momentum + calm | +10.0% | 0.29 | -18.3% | 91.9% | No edge |
| Momentum + switch | +25.3% | 1.22 | -10.5% | 6.8% | Could be luck |

**None passed.** Momentum with the market switch came closest. On a list of survivors, momentum is the strategy most flattered by survivorship bias: today's members are exactly the stocks that rose. **Only the point-in-time run counts.**

## 3. Speed: the slot engine
The day 12 luck test ran 1,000 portfolios one at a time in a Python loop, about 4 seconds on 49 stocks and much longer on 500. The new engine in `bot/lowvol.py` (`simulate_slots`) runs **all 1,000 at once** with numpy:

- **Slots:** a portfolio is a row of 20 "slots", each holding one stock and its weight, so 1,000 portfolios are a 1,000 × 20 table.
- **Swaps:** swapping a stock means putting a new stock number into a slot. Costs, slippage, DP charges and weight drift are computed for every row in one operation.
- **Result:** about 0.09 s for 1,000 portfolios (**~45× faster**).
- **Checked:** a test proves it gives *exactly* the loop's answer (to 1e-12) for the same strategy, and that random portfolios swap exactly as many stocks as asked.

**Coding lesson: vectorisation.** Python is slow at loops but numpy is fast at whole tables. When the same small step repeats thousands of times, turn the loop into table maths.

**Honest note on speed:** for a strategy that trades once a month, speed only makes research faster. It does not make money. Speed earns money only in trading measured in milliseconds, where retail traders cannot compete.

## 4. What happens next
1. `step14_strategies.py` runs the same four strategies on the **point-in-time** top 500.
2. If one passes, it gets **3 months of paper trading** on data nobody has seen (picks are logged monthly to `data/lab/factor_picks.csv`) before anyone thinks about real money.
3. If none passes, that is a result too: it saves real money.

## Word: Bonferroni correction
When you run k tests, demand a luck level of 5% ÷ k from each. That keeps the chance of *any* false winner near 5%.
