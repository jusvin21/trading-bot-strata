# Day 2: the paper broker

**Why this matters:** a backtest that ignores costs lies. A strategy making 0.2%
per trade before costs can lose money after them. The paper broker makes the
simulated money behave like real money: it charges every fee, refuses illegal
trades, and fills orders the way an exchange would, including the bad fills.

Files: `bot/costs.py`, `bot/broker.py`, `tests/test_broker.py`, `step3_paper_broker.py`.

---

## Part 1: the cost calculator (`bot/costs.py`)

**Stock fundamentals: every charge on an NSE trade**

| Charge | Delivery (CNC) | Intraday (MIS) | Who gets it |
| --- | --- | --- | --- |
| Brokerage | Often Rs 0 | 0.03% or Rs 20, whichever is lower | Your broker |
| STT (Securities Transaction Tax) | 0.1% buy and sell | 0.025% sell only | Government |
| Exchange transaction charge | 0.00297% | 0.00297% | NSE |
| SEBI fee | Rs 10 per crore | Rs 10 per crore | SEBI (regulator) |
| GST | 18% of brokerage + exchange + SEBI | same | Government |
| Stamp duty | 0.015% buy only | 0.003% buy only | State government |
| DP charge | About Rs 16 per stock per sell day | None | Depository (CDSL/NSDL) |

These are approximate rates for a typical discount broker. They live in
`config.py` under `COSTS`, so you can check your broker's charges page and update
them in one place.

**Hand calculation (the test checks this exact trade):** buy 10 shares at
Rs 1,500 for delivery. Turnover = Rs 15,000.

- STT = 0.1% × 15,000 = Rs 15.00
- Stamp duty = 0.015% × 15,000 = Rs 2.25
- Exchange = 0.00297% × 15,000 = Rs 0.45
- SEBI = Rs 0.015 (rounds to Rs 0.01 or 0.02)
- GST = 18% × (0 + 0.4455 + 0.015) = Rs 0.08
- **Total ≈ Rs 17.79**, about 0.12% of the trade, on the buy side alone

**Key insight:** a delivery round trip (buy and sell) costs about 0.25% plus the DP
charge. So a delivery strategy has to make *more than 0.25% per trade on average*
just to break even. That is the bar every strategy we build must clear.

**Slippage:** we assume each market or stop fill is 0.05% worse than the quoted
price (you buy slightly higher, sell slightly lower). Limit orders get no slippage,
because they only fill at your price or better.

**Coding fundamentals**

| Concept | Where | What to understand |
| --- | --- | --- |
| Pure function | `charges()` | Same inputs always give the same output and nothing else changes. Easy to test |
| Dictionary as a return value | `charges()` returns `{"stt": 15.0, ...}` | Returns many named numbers at once (you know dicts: this is a real use) |
| Dict comprehension | `{k: round(v, 2) for k, v in out.items()}` | Build a new dict from an old one in one line |
| `raise ValueError` | bad side or product | Stop immediately on a programming mistake instead of producing wrong numbers |

---

## Part 2: the broker (`bot/broker.py`)

**Coding fundamentals (the big new one is classes)**

| Concept | Where | What to understand |
| --- | --- | --- |
| Class and object | `class PaperBroker` | A blueprint. `b = PaperBroker()` creates one account. It holds data (cash, positions) and actions (place order, fill) together |
| `__init__` and `self` | `def __init__(self, capital)` | Runs when the object is created. `self.cash` is *this* account's cash |
| Methods | `place_order`, `process_candle`, `equity` | Functions that belong to an object and can change its data |
| `@dataclass` | `Position`, `Order` | A quick way to make a class that is mostly data, without writing `__init__` |
| Private helpers | `_fill`, `_log` | A leading underscore means "used inside the class only" |
| List of dicts to DataFrame | `journal_df()` | Each fill is a dict; the list becomes a table for analysis |
| `itertools.count` | order ids | A counter that gives 1, 2, 3... |

**Stock fundamentals**

| Concept | Meaning | How the broker handles it |
| --- | --- | --- |
| Market order | Buy or sell now at whatever price | Fills at the next candle's open, plus slippage |
| Limit order | Only at my price or better | Buy fills only if the low touches the limit |
| Stop-loss order | Exit if price falls to X | Triggers when the low touches the stop |
| Gap down | Stock opens far below yesterday's close (bad overnight news) | Stop fills at the open price, *not* at your stop. Real losses can exceed your plan |
| Average buy price | Weighted average if you buy in parts | Used for P&L |
| Realised vs unrealised P&L | Profit on closed trades vs open ones | Both tracked separately |
| Equity | Cash + current value of holdings | Recorded each day: this becomes the equity curve |
| Intraday square-off | Brokers close MIS positions near 3:20 PM | `square_off_intraday()` |
| No short selling in delivery | You can't sell shares you don't hold overnight | Such orders are rejected |
| Margin / insufficient funds | You can't spend more than you have | Rejected, and logged with the reason |

**Technicality we gain**

- **Pessimistic fills:** stops fill at the gap price. Most beginner backtests assume you always exit exactly at your stop, which makes results look better than reality.
- **Every rejection is logged with a reason**, so you can see when the strategy tried something impossible.
- **One interface:** strategies only call `place_order` and read the account. On day 6 the same calls drive live paper trading.
- **Automated tests with hand-checked numbers:** 9 tests guard the money maths.

---

## What to try after it runs

1. Run `python -m tests.test_broker`. All 9 must say PASS.
2. Run `python step3_paper_broker.py` and `python step3_paper_broker.py TCS`. Look at the `charges` column: how much of the profit or loss went to costs?
3. Open `config.py`, change `SLIPPAGE = 0.0005` to `0.002`, rerun the demo, and see how much worse it gets. Then change it back.
4. Challenge: add a test where you buy 10 shares in two parts (5 at Rs 100, 5 at Rs 110) and check the average price is Rs 105.
