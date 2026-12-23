"""
make_notebook.py - build (and optionally run) the competition notebook.

    python make_notebook.py                       # writes competition.ipynb, pointing at data/daily (demo)
    python make_notebook.py --data PATH --run     # point it at the organisers' data and execute it

The notebook is GENERATED from this script so its structure is version-controlled and identical
every time; on competition day only DATA_PATH (and maybe COSTS) change.
"""
import argparse
from pathlib import Path

import nbformat as nbf

md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell


def cells(data_path, exclude, universe_top=None):
    return [
        md("""# Beat the Market: a momentum strategy, tested honestly

**What this notebook does, top to bottom**
1. Loads the price data and checks it for problems (gaps, splits, stale prices).
2. Writes down the plan *before* looking at results: which rules, what costs, how the winner is picked.
3. Tests every rule on the first 70% of the dates (**development**), against buy-and-hold.
4. Runs a **luck test** (White's reality check) that is charged for every rule we tried.
5. Opens the last 30% of the dates (**holdout**) once, for the one rule the plan picks.
6. Charts: growth, drawdown, rolling Sharpe.

Everything runs on our own engine (`kit/engine.py`): no backtesting libraries. Decisions are made at a
day's close and filled at the **next day's open**, after commission and slippage.

*Educational project. Not investment advice.*"""),
        code(f"""%matplotlib inline
import warnings; warnings.simplefilter("ignore")
import matplotlib.pyplot as plt
import pandas as pd, numpy as np
from IPython.display import display
from kit.data import load, check, fix_split, load_nse_pit, top_liquid
from kit.engine import Costs
from kit.exam import Exam, pretty
from kit.strategies import BuyAndHold, EqualWeight, Trend, TSMomentum, XSMomentum, InverseVol, VolTarget
from kit import plots
pd.set_option("display.width", 200); pd.set_option("display.max_columns", 30)

DATA_PATH = {data_path!r}        # <- the organisers' file or folder goes here
EXCLUDE   = {exclude!r}          # columns that are not tradable (e.g. an index)
UNIVERSE_TOP = {universe_top!r}  # e.g. 500: each month only the 500 most-traded assets may be bought
CAPITAL   = 1_000_000
COSTS     = Costs.india_delivery(slippage=0.0005)      # STT, stamp, NSE+SEBI fees with GST, DP charge
# COSTS   = Costs(commission=0.001, slippage=0.0005)   # use this if the organisers state a flat cost
ENGINE    = dict(whole_shares=True, max_volume=0.05)  # whole shares; at most 5% of a stock's daily volume
FREQ      = "M"                  # rebalance at each month end"""),
        md("""## 1. Load and check the data

`check()` changes nothing. It lists problems so that every fix is a decision we write down.
A *"looks like a split"* note is a hint, not a fact: fix it only after checking the corporate action."""),
        code("""p = load_nse_pit(DATA_PATH, "data/pit/etf_list.csv") if str(DATA_PATH).endswith(".pkl") else load(DATA_PATH)
if UNIVERSE_TOP:
    p = top_liquid(p, n=UNIVERSE_TOP)
if EXCLUDE:
    p = p.without(EXCLUDE)
FIXES = [
    # ("ASSET", "YYYY-MM-DD", 2),   # example: a verified 2:1 split that the data did not adjust
]
for asset, day, ratio in FIXES:
    p = fix_split(p, asset, day, ratio)
print(p)
for n in p.notes: print("note:", n)
issues = check(p)
if len(issues) > 30:                      # big universes: show counts first, then the price jumps
    display(issues["issue"].str.replace(r" of [-+]?\\d+%", "", regex=True).value_counts().to_frame("assets"))
    display(issues[issues["issue"].str.startswith("one-day move")].head(30))
else:
    display(issues if len(issues) else "no issues found")"""),
        md("""## 2. The plan, written before any result

Rules use **textbook settings** (nothing tuned on this data). The winner is picked by a rule fixed here:
*the highest development Sharpe ratio; if no rule beats buy-and-hold's Sharpe, we pick buy-and-hold.*
The plan is hashed and logged with a timestamp, so a changed plan after peeking would show."""),
        code("""RULES = {
    "Equal weight, rebalanced":                lambda: EqualWeight(),
    "Trend (above 200-day average)":           lambda: Trend(200),
    "Time-series momentum 12-1":               lambda: TSMomentum(252, 21),
    "Cross-sectional momentum 12-1 (top 20%)": lambda: XSMomentum(None, 252, 21),
    "Inverse volatility":                      lambda: InverseVol(63),
    "Cross-sectional momentum 12-1 (top 20%) + risk sizing (15% target)":
                                               lambda: VolTarget(XSMomentum(None, 252, 21), 0.15, 126),
}
ex = Exam(p, COSTS, capital=CAPITAL, freq=FREQ, engine=ENGINE)
plan = {"rules": list(RULES), "costs": COSTS.describe(), "engine": ENGINE, "freq": FREQ, "capital": CAPITAL,
        "development": [str(ex.start.date()), str(ex.dev_end.date())],
        "holdout": [str(ex.hold_start.date()), str(ex.end.date())],
        "pick": "highest development Sharpe; buy-and-hold if none beats it", "fixes": FIXES}
print("plan hash:", ex.register(plan), "| data fingerprint:", ex.fingerprint, "| log:", ex.log_path)
print(f"development {plan['development'][0]} to {plan['development'][1]}, holdout {plan['holdout'][0]} to {plan['holdout'][1]}")
print("costs:", COSTS.describe(), "| engine:", ENGINE)
regs = ex.log.get("registrations", [])
if any(r["after_results"] for r in regs):
    print(f"NOTE: the plan was changed after results existed ({len(regs)} versions in the log). Say so in the presentation.")"""),
        md("""## 3. Development: every rule vs buy-and-hold (first 70%)

How to read it: **CAGR** is yearly growth; **Sharpe** is return per unit of total risk; **Sortino** only counts
downside risk; **max drawdown** is the worst fall from a peak; **Calmar** = CAGR / worst fall;
**turnover** = times the portfolio was traded over per year; **cost drag** = yearly return lost to fees."""),
        code("""dev = ex.develop([make() for make in RULES.values()])
display(pretty(dev).T)"""),
        md("""## 4. Luck test (White's reality check)

We tried several rules, so the best of them looks good partly by luck. The test resamples the days in
blocks (keeping calm and stormy spells together), assumes **no** rule has an edge, and asks how often
luck alone makes the best one lead buy-and-hold by this much. A p-value under 0.05 means luck is an
unlikely explanation, *after* paying for every rule we tried."""),
        code("""luck = ex.luck_test(n_boot=2000)
display(pd.Series(luck).to_frame("luck test"))"""),
        md("""## 4b. Rolling holdouts inside development

One holdout is one draw of history. Here the **whole process** (try every rule, pick by the plan, trade the pick)
is replayed 3 times inside the development window: each time it may only use the dates before the block it trades.
This never touches the locked holdout."""),
        code("""folds, process, bh = ex.walk_forward(RULES, folds=3)
display(folds.style.format({"return": "{:.1%}", "buy_and_hold": "{:.1%}", "worst_fall": "{:.1%}", "bh_worst_fall": "{:.1%}"}))
won = int((folds["return"] > folds["buy_and_hold"]).sum())
print(f"the process beat buy-and-hold in {won} of {len(folds)} folds; "
      f"glued together: {process.equity.iloc[-1] / process.equity.iloc[0] - 1:.1%} vs {bh.equity.iloc[-1] / bh.equity.iloc[0] - 1:.1%}")"""),
        md("""## 4c. Settings stability (development only, picks nothing)

The momentum rule uses a 12-month lookback and skips the last month. If those textbook settings are a real
effect, nearby settings should work almost as well (a broad hill). One bright cell in a dark grid means luck."""),
        code("""grid = ex.sensitivity(lambda lookback, skip: XSMomentum(None, lookback, skip),
                     {"lookback": [126, 189, 252, 315], "skip": [0, 21, 42]})
fig = plots.heatmap(grid, "Cross-sectional momentum: development Sharpe by setting")
display(fig); plt.close(fig)"""),
        md("""## 5. Pick the rule (the rule written in section 2), then open the holdout once"""),
        code("""bench_sharpe = dev.loc["Buy and hold", "sharpe"]
cands = dev.drop(index="Buy and hold")
best = cands["sharpe"].idxmax()
CHOSEN = best if cands.loc[best, "sharpe"] > bench_sharpe else "Buy and hold"
print(f"chosen: {CHOSEN}  (development Sharpe {dev.loc[CHOSEN, 'sharpe']:.2f} vs buy-and-hold {bench_sharpe:.2f})")
make_chosen = RULES.get(CHOSEN, BuyAndHold)
hold = ex.holdout(make_chosen())
display(pretty(hold).T)"""),
        md("""## 6. Charts: the chosen rule over the whole period

The dashed line in each chart is where development ends and the holdout begins."""),
        code("""full, bench_full = ex.full(make_chosen())
for fig in (plots.equity([full, bench_full]), plots.drawdowns([full, bench_full]),
            plots.rolling_sharpe([full, bench_full])):
    fig.axes[0].axvline(ex.hold_start, color="black", ls="--", lw=0.8)
    display(fig); plt.close(fig)"""),
        md("""## 7. What the numbers say

The cell below states the results in plain words, straight from the tables above (no hand-typed numbers)."""),
        code("""d, h = dev.loc[CHOSEN], hold.loc[CHOSEN] if CHOSEN in hold.index else hold.iloc[-1]
b_d, b_h = dev.loc["Buy and hold"], hold.loc["Buy and hold"]
lines = [
    f"Rules tried: {luck['rules_tried']}. Chosen by the pre-written rule: {CHOSEN}.",
    f"Development: {d.cagr:.1%} a year vs buy-and-hold {b_d.cagr:.1%}; worst fall {d.max_drawdown:.1%} vs {b_d.max_drawdown:.1%}.",
    f"Luck test: the best development rule ({luck['best']}) has p = {luck['p_value']:.3f} "
    + ("-> unlikely to be luck." if luck['p_value'] < 0.05 else "-> we cannot rule out luck."),
    f"Holdout (opened once): {h.cagr:.1%} a year vs buy-and-hold {b_h.cagr:.1%}; worst fall {h.max_drawdown:.1%} vs {b_h.max_drawdown:.1%}.",
    f"Costs: {h.cost_drag_per_year:.2%} of the account per year at turnover {h.turnover_per_year:.1f}x.",
]
print("\\n".join(lines))"""),
        md("""## 8. Limits we know about

- **Survivorship**: if the data only has today's index members, every backtest is too kind (dead stocks are missing).
- **Costs** are a model: Indian delivery charges are itemised, but slippage is a flat guess; the optional
  square-root impact (`Costs(impact=...)`) charges big orders in thin stocks more.
- **One holdout** is one draw of history: a single period can flatter or punish any rule.
- **No shorting, no leverage**: long-only, at most 100% invested.

*Engine, data checks, rules and tests: `kit/` and `tests/test_kit.py` (lookahead, costs, loader, luck test, holdout lock).*"""),
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/daily")
    ap.add_argument("--exclude", nargs="*", default=None, help="columns to drop (default: IDX_NSEI for the demo)")
    ap.add_argument("--out", default="competition.ipynb")
    ap.add_argument("--run", action="store_true", help="execute the notebook after writing it")
    ap.add_argument("--universe-top", type=int, default=None, help="point-in-time top-N universe by money traded")
    a = ap.parse_args()
    exclude = a.exclude if a.exclude is not None else (["IDX_NSEI"] if a.data == "data/daily" else [])
    nb = nbf.v4.new_notebook()
    nb.cells = cells(a.data, exclude, a.universe_top)
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    if a.run:
        from nbclient import NotebookClient
        NotebookClient(nb, timeout=600, kernel_name="python3",
                       resources={"metadata": {"path": str(Path.cwd())}}).execute()
    nbf.write(nb, a.out)
    print(f"wrote {a.out}" + (" (executed)" if a.run else ""))


if __name__ == "__main__":
    main()
