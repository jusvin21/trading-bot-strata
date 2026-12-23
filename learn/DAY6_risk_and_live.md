# Day 6: the risk manager and live paper trading

**Why:** a backtest is a story about the past. Day 6 turns the tested bot into
something that trades every day on new prices, with money rules that limit damage,
and writes down why it did everything.

Files: `bot/risk.py`, `bot/live.py`, `step7_live.py`, `run_daily.bat`, `setup_schedule.bat`.

---

## Part 1: the risk manager (`bot/risk.py`)

| Rule | What it does | Setting |
| --- | --- | --- |
| Position size, "equal" | Same rupees in every stock (equity ÷ 10) | `sizing="equal"` |
| Position size, "atr" | Fewer shares of jumpy stocks: lose ~1% of equity if the stop is hit | `sizing="atr"`, `risk_per_trade=0.01` |
| Max in one stock | Never more than 15% of equity in a single stock | `max_position_pct=0.15` |
| Trailing stop | Stop sits 3 ATR below the close and only moves up | `atr_stop=3.0` |
| Circuit breaker | After a 15% fall from the peak, no new trades until half of it is recovered | `max_drawdown_halt=0.15` |

The live bot uses whichever of these passed the day 5 walk-forward (see
`config.py` → `LIVE_RISK`). A rule that sounds safe can still cost money: a
tight stop sells good stocks on normal wobbles. We only keep what the data supports.

**Stock fundamentals**

| Concept | Meaning |
| --- | --- |
| ATR (Average True Range) | The stock's typical daily move in rupees, including overnight gaps |
| Risk per trade | Rupees you lose if a trade hits its stop. Professionals often use 0.5–2% of the account |
| Trailing stop | A stop-loss that follows the price up, locking in profit |
| Drawdown | How far the account is below its best-ever value |
| Circuit breaker | A rule that stops trading after big losses, so a bad streak can't snowball |

**Coding fundamentals**

| Concept | Where | What to understand |
| --- | --- | --- |
| Dataclass with methods | `RiskManager` | Data (settings, peak, halted) plus behaviour (size, stops) in one object |
| State with hysteresis | `allow_entries` | Halt at −15%, resume only at −7.5%, so it doesn't flip on/off every day |
| `x != x` | `stop_price` | True only for NaN: a quick "is this missing?" check |

---

## Part 2: live paper trading (`bot/live.py`)

**One run, after the market closes:**
1. Download today's prices (and any days missed while the laptop was off).
2. Load the account from `data/live/state.json`.
3. For each new trading day, run **the exact same `Engine.step()` as the backtest**.
4. Save the account, add to the journal and equity files, write `reports/<date>.md`.

**Why the same engine matters:** if live trading used different code from the
backtest, the backtest would prove nothing about it. One engine, two uses.

**Safety details built in**
- **Idempotent:** running twice on one day does nothing the second time.
- **Catch-up:** if the laptop was off for 3 days, the next run processes all 3 in order.
- **No half-finished candles:** before 3:45 PM IST, today's candle is ignored.
- **Orders wait for the next open**, exactly as in the backtest.

**Coding fundamentals**

| Concept | Where | What to understand |
| --- | --- | --- |
| JSON | `state.json`, `to_dict` / `from_dict` | Saving an object as readable text and rebuilding it tomorrow. Open the file in Notepad |
| Appending to CSV | `_append_csv` | `mode="a"` adds rows without erasing history |
| Writing a Markdown file | `write_report` | Text with `#` headings and `|` tables, readable anywhere |
| `.bat` and Task Scheduler | `run_daily.bat`, `setup_schedule.bat` | Windows runs your script on a timetable, even when you forget |
| `pd.Timestamp.now(tz=...)` | live.py | Current time in India, whatever the laptop's clock zone |

**What the bot does NOT do (honest limits)**
- **Intraday trading is not included.** The bot trades once a day at the open (swing trading). Free 15-minute data only goes back ~60 days, too little to test an intraday strategy honestly. Possible later.
- It does not place real orders. Connecting a broker API would be a separate, careful step.

---

## What to try

1. After 3:45 PM on a trading day: `python step7_live.py`. Read the report it prints.
2. Open `data/live/state.json` in Notepad. Find your cash and your first position.
3. Run `python step7_live.py --no-update` again: it should say "No new trading day". That's idempotency.
4. Double-click `setup_schedule.bat`. Check it in the Windows "Task Scheduler" app under "TradingBotDaily".
