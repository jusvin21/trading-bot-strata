# Day 5: the analyst panel, and which ideas survived

**Result (real data, walk-forward, Dec 2023 to Nov 2025, never seen while tuning):**

| Change | Return | Sharpe | Max DD | Trades | Kept? |
| --- | --- | --- | --- | --- | --- |
| Day 3 baseline: SMA trend | +26.7% | 0.41 | −15.4% | 108 | start |
| Trend with confirmed exits | +33.5% | 0.57 | −16.2% | 57 | **yes** |
| + Relative-strength filter | +33.4% | 0.57 | −15.7% | 70 | no (no gain) |
| + RSI filter | +32.5% | 0.55 | −16.2% | 74 | no |
| + Market breadth filter | **+35.3%** | **0.62** | −17.4% | 62 | **yes** |
| + ATR position sizing | +21.3% | 0.29 | −21.0% | 97 | no |
| + Trailing stop 3 ATR | +21.6% | 0.30 | −16.6% | 166 | no |
| + Circuit breaker | +28.5% | 0.47 | −17.4% | 64 | no |
| **Nifty 50 buy and hold** | +29.3% | 0.57 | −15.8% | | |

**The final bot:** trend with confirmed exits + market breadth filter, ranked by the
full panel score. It beat the Nifty on unseen data by about 6 points of return and
0.05 of Sharpe. **That edge is small** and could be luck: 4 test windows, 62 trades,
and we tried 8 ideas. The holdout year and the month of live paper trading are what
will tell us if it's real.

**What surprised us:** every *risk* rule (ATR sizing, trailing stop, circuit breaker)
made results worse. The trailing stop tripled trades (166) and their charges: it sold
good stocks on normal wobbles and bought them back. Trend strategies need room to
breathe. A rule that "sounds safe" isn't safe until the data says so.

---

## How it works (`bot/indicators.py`, `bot/analysts.py`, `bot/strategies.py`)

Each analyst gives every stock, every day, a **score** from −1 to +1 and a **reason**:

| Analyst | Looks at | Score +1 when | Example reason |
| --- | --- | --- | --- |
| Trend | 20-day vs slow average, price vs slow average | Both above | "20-day avg Rs 360 is above 200-day avg Rs 339..." |
| Relative strength | 6-month return minus Nifty's | Beating Nifty by 20+ points | "+45% over ~6 months vs Nifty +7%" |
| RSI | 14-day RSI | 50–70 (healthy); −0.5 above 75 | "RSI 57 (healthy momentum)" |
| Market breadth | % of Nifty stocks above their 50-day avg | Most stocks rising | "84% of Nifty stocks are above their 50-day average" |
| Fundamentals | P/E, ROE, debt/equity, earnings growth | ROE ≥ 15%, low debt, growing | "P/E 25, ROE 45%, debt/equity 10%..." |

The **trend** decides when a stock may be held. **Filters** (only breadth survived)
must agree before entering. The **panel score** (weighted sum) ranks which stocks
get the 10 slots.

**Why fundamentals are never backtested:** free data only gives *today's* P/E and ROE.
Using today's numbers to judge a 2023 trade is lookahead bias: in 2023 you couldn't
know them. So the fundamental analyst is shown in reports and the dashboard, but
scores 0 in backtests. Fetch it with `python step2_get_data.py fundamentals`.

**Coding fundamentals**

| Concept | Where | What to understand |
| --- | --- | --- |
| Common interface | every `Analyst` has `scores()` and `explain()` | The panel doesn't care which analysts it holds |
| State machine | `_hold_state` | "In" or "out", changed only by entry/exit events, one day at a time |
| `np.clip` / `.clip(-1, 1)` | analyst scores | Squash any number into a range |
| `ewm` | RSI, ATR | Exponential average: recent days count more |
| Lambdas as factories | `step6_compare.py` | `lambda p: AnalystPanel(**p, ...)` builds a fresh strategy for each test |
| Greedy forward selection | `step6_compare.py` | Add one idea at a time, keep it only if it helps |

**Stock fundamentals**

| Concept | Meaning |
| --- | --- |
| Market breadth | How many stocks join a rally. Narrow rallies (few stocks) break more easily |
| Relative strength | Performance compared with the index, not in absolute terms |
| RSI | 0–100 momentum gauge; very high = stretched |
| ROE | Profit ÷ shareholders' money. Above 15% is strong |
| Debt-to-equity | Borrowed money ÷ shareholders' money. Yahoo reports it as a % |
| Multiple testing | Try enough ideas and one wins by luck. Every extra idea tested weakens the proof |

## What to try

1. Dashboard → **Bot comparison**: the chart of all 8 ideas.
2. Dashboard → **Analysts today**: pick a stock and read all five reasons.
3. `python step2_get_data.py fundamentals`, then reopen Analysts today: the fundamentals column fills in.
