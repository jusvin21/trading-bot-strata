# Day 10: the Strategy Lab (your rules + a trained model, one exam)

## Why this day exists
The bot failed its final exam: on the locked year (Dec 2025 to Nov 2026) it lost 2.8% while the
Nifty was flat. More tuning on the same 5 years would make the backtest prettier and the live
results worse (overfitting). So instead of "train harder", day 10 builds a **lab with exam rules**:
any idea, yours or a model's, has to pass the same tests before it is allowed near the live account.

```
Your rule  ("IF oil falls 5% in 5 days THEN buy ASIANPAINT, hold 10")  ─┐
Trained model (logistic regression on 13 clues)                        ├─> same exam ─> verdict
                                                                        ┘
Exam = real costs + vs Nifty + luck test + both halves + scenarios (+ fresh data, once)
```

Run it: `python step10_lab.py` (downloads the outside series, runs every example and the model),
then the app: **Prove -> Strategy Lab**. Tests: `python -m tests.test_lab`.

## Files
| File | What it does |
|---|---|
| `bot/lab.py` | The rule language, the trade simulator, the exam, the luck test, the log of every rule tested |
| `bot/lab_model.py` | The 13 clues, logistic regression (Newton's method in numpy), purged walk-forward, AUC |
| `step10_lab.py` | Downloads 9 outside series, prints every example's result and the model's year-by-year result |
| `tests/test_lab.py` | Proves rules and model clues never see the future (cut-off test, like day 3) |
| `api/main.py` | `/api/lab/meta`, `POST /api/lab/run`, `/api/lab/model`, `/api/lab/history` |
| `web/src/pages/Lab.jsx` | Rule builder, examples, results, model tab, rules-tested log |
| `data/lab/tests.csv` | Every rule you ever tested (you cannot hide your failed attempts from yourself) |
| `data/lab/exam_log.csv` | Every time you unlocked the fresh exam data |

## How a rule is judged (read this twice)
1. **Timing.** The rule looks at today's close and buys at **tomorrow's open**. Foreign markets
   (oil, Nasdaq, gold) close after India, so the rule only sees their **previous** close.
   That is the difference between a real strategy and a lookahead-bias fantasy.
2. **Costs.** Every trade pays brokerage, STT (0.1% each side on delivery), exchange fee, SEBI fee,
   GST, stamp duty, the DP charge on selling, and 0.05% slippage each way. On a ₹10,000 trade that
   is **0.48% per round trip**. Note: the DP charge is a flat ~₹16 per sell, so small trades pay a
   bigger percentage. At ₹1,00,000 per trade the same round trip is about 0.34%.
3. **Excess return.** Each trade is compared with the Nifty over **the same days**. If your trade
   made +2% while the Nifty made +3%, your rule cost you 1%: you would have done better buying the index.
4. **Luck test (Monte Carlo).** The lab makes 2,000 fake rules that buy the **same stocks, the same
   number of times, on random days**, with the same hold. If 30% of them did as well as yours, there
   is a 30% chance your result is luck. Under 5% is the usual bar.
5. **Base rate.** What a random entry earns on average (the middle of those 2,000 fakes). A rule
   only adds value if it beats its base rate. For most stocks the base rate vs the Nifty is
   **negative** after costs (about -0.1% to -0.9% per trade), so a rule starts in a hole.
6. **Both halves.** The years are split in two. A real edge should show up in both; an edge that
   only lived in 2022-2023 is history.
7. **Scenarios.** Results split by the market on the day the rule fired: rising (Nifty above its
   200-day average) vs falling, and calm vs wild (Nifty's 20-day volatility vs its past year).
8. **Multiple testing.** The lab counts every different rule you test. Test 20 rules and about one
   will pass a 5% luck test by pure chance. The more you try, the stronger the evidence must be.
9. **Fresh exam.** Data from 1 Dec 2026 on is locked. When ONE rule looks promising, unlock it once.
   Every unlock is logged. If you keep unlocking and tweaking, the fresh data stops being fresh.

## Tonight's results on your real prices (29 Nov 2021 to 27 Nov 2026)
| Example rule | Trades | After costs | vs Nifty | Luck | Verdict |
|---|---:|---:|---:|---:|---|
| Oil crash, buy paint makers (ASIANPAINT) | 44 | +0.16% | -0.60% | 35% | No edge |
| Oil jump, buy ONGC | 58 | -0.76% | -1.01% | 92% | No edge |
| Weak rupee, buy IT exporters | 84 | -0.15% | -0.96% | 52% | No edge |
| US tech rally, buy Indian IT | 284 | -0.51% | -0.83% | 81% | No edge |
| Buy the fear (5 heavyweights) | 45 | +2.22% | -0.48% | 33% | No edge |
| Buy the fear (the Nifty itself, vs cash) | 9 | +2.21% | +2.21% | 6% | Too few trades |
| Dip in an uptrend (all stocks, 7% stop) | 578 | +0.64% | -0.03% | 77% | No edge |
| Aluminium up, buy HINDALCO | - | - | - | - | needs the morning download |
| Accenture up, buy Indian IT | - | - | - | - | needs the morning download |

**Trained model** (top 5 of 49 every 10 days, after costs, vs the Nifty):
| Test year | Trained up to | Top 5 vs Nifty | All stocks | AUC | Luck |
|---|---|---:|---:|---:|---:|
| 2024 | Dec 2023 | +0.48% | -0.10% | 0.498 | 9% |
| 2025 | Dec 2024 | -0.30% | -0.31% | 0.512 | 52% |
| 2026 | Dec 2025 | -1.56% | -0.28% | 0.492 | 100% |
| **Overall (72 rounds)** | | **-0.41%** | -0.23% | | 77% |

### What these numbers teach
- **None of the stories survived.** "Cheap oil helps paint makers" and "a weak rupee helps IT" are
  true about *profits*, but the market already knows them. By the time oil has fallen 5% in a week,
  the price has moved. A well-known story is usually already in the price.
- **"Buy the fear" works for the index, not for 5 heavyweights.** After volatility spikes the Nifty
  itself rose +2.21% on average over 20 days (vs +0.20% on random days), and only 6% of random
  versions did as well. But there were only 9 such moments in 5 years. Interesting, not proven.
  The 5 heavyweights rose too (+2.22%) but less than the Nifty, so as a stock-picking rule it failed.
- **"Dip in an uptrend" made money and still failed.** +0.64% per trade after costs sounds good,
  until you see the Nifty made +0.68% over the same days. Making money in a rising market is not skill.
  It worked in the first half (+0.86% vs Nifty) and failed in the second (-0.67%).
- **The model is a coin flip.** AUC ≈ 0.50 in every year means it cannot rank winners above losers
  at all. Its one good year (2024, luck 9%) is exactly what overfitting-to-noise looks like:
  one lucky year, then -1.56% in 2026.
- **The real enemy is cost.** At 0.48% per round trip and trades every 5-20 days, a rule must beat
  the Nifty by roughly 0.5% per trade just to break even. Most edges people find are smaller than that.

## Coding fundamentals
- **A tiny language in JSON.** A rule is data, not code:
  `{"when": [{"series": "oil", "measure": "change", "days": 5, "op": "<", "value": -5}], "then": {"stocks": ["ASIANPAINT"], "hold": 10}}`.
  Data can be saved, logged, sent from the browser, and hashed (`rule_id`) so the same rule is
  counted once. Never `eval()` text typed by a user; parse it into known pieces like this.
- **Vectorised conditions.** `s.pct_change(5) * 100 < -5` checks 1,250 days in one line. Several
  conditions combine with `&` (AND).
- **Dictionaries of functions.** `OPS = {"<": np.less, ">": np.greater, ...}` turns the text "<"
  into the operation, safely.
- **A simulation loop.** `simulate()` walks each signal: enter at the next open, check the stop and
  target each day, exit at the open after `hold` days, and refuse a new trade while one is open.
- **Monte Carlo.** `rng.integers(0, n, size=(2000, k))` draws 2,000 sets of random entry days at
  once; numpy indexing turns them into 2,000 average returns without a Python loop.
- **Logistic regression from scratch.** p = 1 / (1 + e^-(w·x)). Fitted with **Newton's method**:
  repeat `w -= H⁻¹ g` (g = gradient, H = Hessian) about 10 times. L2 regularisation adds λ·w to the
  gradient so no weight grows huge from noise.
- **Standardising.** Each clue is rescaled to mean 0, spread 1 using **training** data only
  (using test data here would be a small leak). Then weights can be compared with each other.
- **The cut-off test.** `tests/test_lab.py` runs the lab twice, once with data after 1 Jun 2025
  deleted. Every trade and every clue before that date must be identical. 2,082 trades and
  32,254 clue rows passed.

## Stock and statistics fundamentals
- **Event study.** "What happens after X?" Line up every time X happened and average what came next.
- **Excess return.** Your return minus the benchmark's over the same period. The only number that
  says whether your decision added anything.
- **Beta to a factor.** How much a stock usually moves when oil (or the rupee...) moves 1%.
  The model uses *oil's 5-day move × this stock's oil beta*, so oil news counts more for ONGC than for TCS.
- **Purged walk-forward.** Train on years before the test year, test on the test year, slide on.
  "Purged" = the last 10 days before each test year are dropped from training, because their
  answers (the next 10 days) fall inside the test year.
- **AUC.** Pick a random winner and a random loser: AUC is how often the model scored the winner
  higher. 0.5 = coin flip, 0.55 = weak but maybe useful, 0.6+ = rare in stock picking.
- **Regimes.** Markets behave differently when rising vs falling, calm vs wild. A rule that only
  works in one regime needs a switch, and the switch itself must be tested.

## What to try next (in the lab, not in the code)
1. Download the missing series (morning) and run *Aluminium → HINDALCO* and *Accenture → IT*.
   These came from your pattern screen, so they have the best chance, and the best chance of being
   already priced in.
2. Make "buy the fear" index-only rules looser (volatility percentile > 80) to get more than 9 trades.
3. Try longer holds (20-60 days). Fewer trades means less cost.
4. Keep a written list of every idea BEFORE you test it. If an idea only "works" after five tweaks,
   count that as five tests.

Educational only. Nothing here is investment advice, and nothing places real orders.
