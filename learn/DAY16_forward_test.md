# Day 16: the forward test (paper money) and two small add-ons

## Why we did not build the 5-layer engine
A pasted plan proposed 5 layers: a regime switch, 4 blended factors, correlation pruning,
risk-parity sizing and a cost shield. We decided against it for three reasons.
- **Hindsight.** It names the Sep 2024 to Mar 2025 fall as the reason for its regime layer, and
  that fall sits inside our test window. A rule designed around a crash you have already seen
  will always dodge that crash.
- **Too many numbers.** It has more than 20 thresholds and weights, but our history is only 46
  months long. Only 15 month-ends had the Nifty below its 200-day average.
- **Part of it was already tested.** The 200-day switch (mom_switch) failed on Day 15 with 25%
  luck. The "stability" factor is a cousin of low-vol, which failed with 94% luck.
This is the **garden of forking paths**: every choice made after seeing the data adds a chance of
fooling yourself.

## What we built instead
1. **Pre-registration first** (`data/lab/preregistered_day16.json`, hash `73725771ad1d`). It
   fixes the two add-ons, the rule for adopting them, and every check of the forward test. All of
   it was written before anything ran.
2. **Two add-ons.** They control cost and risk; neither one predicts returns.
   - `mom_buf35`: a stock already held is sold only when it falls below rank 35, not rank 20.
     This is a rank buffer, also called hysteresis: fewer swaps means fewer charges.
   - `mom_cap10`: after each rebalance, any stock above 10% of the account is trimmed back to 10%.
   - **Adopt rule:** the add-on's return must be within 2 points of plain momentum's, its worst
     fall within 2 points, and it must do its job (25% fewer swaps, or no stock above 10%).
3. **A paper account** (`bot/forward.py`, `step16_forward.py`). Three books of Rs 1,00,000 each
   start on 1 Dec 2026: mom (the official one), mom_buf35 and mom_cap10.
   - It buys whole shares at the real NSE open, plus slippage and every charge.
   - **Splits.** The account stores "adjusted units": units = shares / f, where f = adjusted
     price / raw price. When a share splits, f doubles, so the share count doubles and the
     value stays the same.
4. **A grader.** Each month it re-runs the backtest engine on the same month and checks:
   - same picks;
   - return gap of 1 point or less;
   - costs within 30% of the model;
   - an alarm if the account falls more than 34.6% below its peak.
   **It never judges the return against the Nifty**, because 3 months cannot show an edge.

## What the tests showed
- The paper account matches the engine: same picks every month, with return gaps of 0.15 points
  or less at Rs 10 lakh.
- It never looks into the future, and a split leaves the value unchanged.
- A demo at Rs 1 lakh on the Nifty 50 list FAILED the plumbing checks. MARUTI (Rs 15,867 a share)
  and ULTRACEMCO cost more than their Rs 10,000 slot, so the paper account could not hold what
  the engine held. **Small accounts cannot follow a backtest built on fractional shares.** The
  forward test will find out whether this also happens with point-in-time momentum picks.

## Ideas
- **Coding:** dependency injection (the raw-price reader is a parameter, so tests can pass in
  fake prices); idempotent daily runs; replaying an engine to grade live results.
- **Stocks:** forward testing; tracking error; whole-share rounding; rank buffers; position caps.
