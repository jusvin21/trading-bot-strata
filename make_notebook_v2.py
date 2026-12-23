"""
make_notebook_v2.py - the Beat the Market notebook: RESEARCH -> DECISION -> EXPLANATION, on any price data.

    python make_notebook_v2.py --data PATH --run           # organisers' file or folder
    python make_notebook_v2.py --data PATH --top 20 --universe-top 200 --run

On the day only the first code cell changes (DATA_PATH, COSTS, maybe TOP).
"""
import argparse
from pathlib import Path

import nbformat as nbf

md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell


def cells(a):
    costs = {"india": "Costs.india_delivery(slippage=%g)" % a.slippage,
             "flat": "Costs(commission=0.001, slippage=%g)" % a.slippage}[a.costs]
    return [
        md("""# Beat the Market: momentum with brakes

**The idea in one line:** own what has been rising steadily, and own less of it when danger signs appear.

| Step | Question it answers |
|---|---|
| **1. Research** | Is the data clean? Which of a short, fixed list of rules works, and is it luck? |
| **2. Decision** | What do we own, how much of each, and how much stays in cash? |
| **3. Explanation** | Why, in plain words, for every single trade? |

The engine is our own code (`kit/engine.py`), with no backtesting library. It decides at a day's close, trades
at the **next day's open**, and pays every fee. *Educational project, not investment advice.*"""),
        code(f"""%matplotlib inline
import warnings; warnings.simplefilter("ignore")
import matplotlib.pyplot as plt, numpy as np, pandas as pd
from IPython.display import display
from kit.data import load, check, fix_split, load_nse_pit, top_liquid
from kit.engine import Costs
from kit.exam import Exam, pretty
from kit.risk import Momentum, Monthly, RiskManaged, today
from kit.risk2 import version2, votes
from kit.strategies import BuyAndHold, EqualWeight, Trend, TSMomentum
from kit import plots
pd.set_option("display.width", 200); pd.set_option("display.max_colwidth", 120)

DATA_PATH    = {a.data!r}      # <- the organisers' file or folder
EXCLUDE      = {a.exclude!r}   # columns that cannot be traded, e.g. an index
TOP          = {a.top!r}       # how many to hold; None = the strongest 20%
UNIVERSE_TOP = {a.universe_top!r}   # only the N most-traded assets each month (needs volume); None = all
CAPITAL      = {a.capital!r}
COSTS        = {costs}
ENGINE       = dict(whole_shares={a.volume_cap is not None}, max_volume={a.volume_cap!r})"""),
        md("""# 1. Research
## 1a. Is the data clean?
`check()` changes nothing. It lists problems, so every fix is a decision we write down."""),
        code("""p = load_nse_pit(DATA_PATH) if str(DATA_PATH).endswith(".pkl") else load(DATA_PATH)
if EXCLUDE: p = p.without(EXCLUDE)
FIXES = []            # verified splits only, e.g. ("ASSET", "2020-05-04", 2)
for asset, day, ratio in FIXES: p = fix_split(p, asset, day, ratio)
if UNIVERSE_TOP: p = top_liquid(p, UNIVERSE_TOP)
print(p)
for n in p.notes: print("note:", n)
issues = check(p)
if len(issues):
    display(issues["issue"].str.replace(r" of [-+]?\\d+%", "", regex=True).value_counts().to_frame("times found"))
    display(issues[issues["issue"].str.startswith("one-day move")].head(10))
else: print("no issues found")"""),
        md("""## 1b. The plan, written before any result
Five rules with fixed settings. Nothing is tuned on this data. The plan is saved with a time and a code, so a change
after peeking would show.

**How the winner is picked:** of the rules that beat buy-and-hold on both yearly return and Sharpe in the first 70% of
the dates, take the best return per unit of worst fall. If none does, take the highest Sharpe, which may be buy-and-hold."""),
        code("""RULES = {
    "Upgraded momentum":        lambda: version2(TOP),
    "Plain momentum":           lambda: Momentum(TOP),
    "Own-trend momentum + brakes": lambda: RiskManaged(TSMomentum(252, 21), name="Own-trend momentum + brakes"),
    "Trend":                    lambda: Monthly(Trend(200)),
    "Equal weight":             lambda: Monthly(EqualWeight()),
}
def make(name):
    s = RULES[name]() if name in RULES else BuyAndHold(); s.name = name; return s
ex = Exam(p, COSTS, capital=CAPITAL, freq="WM", engine=ENGINE, warmup=280)
plan = {"rules": list(RULES), "top": TOP, "costs": COSTS.describe(), "engine": ENGINE, "capital": CAPITAL,
        "development": [str(ex.start.date()), str(ex.dev_end.date())], "holdout": [str(ex.hold_start.date()), str(ex.end.date())],
        "pick": "beats buy-and-hold on return and Sharpe -> best return / worst fall; else highest Sharpe", "fixes": FIXES}
print("plan code:", ex.register(plan), "| data code:", ex.fingerprint)
print("development", *plan["development"], "| holdout", *plan["holdout"], "| costs:", COSTS.describe())"""),
        md("""## 1c. First 70% of the dates: every rule against buy-and-hold
**Sharpe** is return per unit of risk. **Max drawdown** is the worst fall from a peak. **Calmar** is yearly return
divided by that fall."""),
        code("""dev = ex.develop([make(n) for n in RULES])
display(pretty(dev[["cagr", "sharpe", "max_drawdown", "calmar", "avg_exposure", "turnover_per_year", "cost_drag_per_year"]]))
luck = ex.luck_test(n_boot=2000)
print(f"Luck test, charged for all {luck['rules_tried']} rules: p = {luck['p_value']:.3f} for {luck['best']}",
      "(unlikely to be luck)" if luck["p_value"] < 0.05 else "(luck is NOT ruled out)")"""),
        md("""## 1d. Last 30% of the dates: opened once, for one rule"""),
        code("""bh = dev.loc["Buy and hold"]
good = dev.drop(index="Buy and hold").query("cagr > @bh.cagr and sharpe > @bh.sharpe")
CHOSEN = good["calmar"].idxmax() if len(good) else dev["sharpe"].idxmax()
print("chosen:", CHOSEN)
hold = ex.holdout(make(CHOSEN))
display(pretty(hold[["cagr", "sharpe", "max_drawdown", "calmar", "avg_exposure", "cost_drag_per_year"]]))"""),
        md("""# 2. Decision
**Which shares?** Four ways of measuring momentum each pick their own list with a quarter of the money, so no single
formula decides: a steady rise, own strength (the market's part removed), nearness to the one-year high, and four look-backs
(3, 6, 9 and 12 months). A share chosen by all four gets the most.

**How much?** Three brakes watch the market every week and **the strictest one decides**:

| Brake | Fires when |
|---|---|
| **Swing** | the shares we picked swing more than 20% a year |
| **Steps** | they are 10% (cut to two thirds) or 20% (cut to one third) below their one-year high |
| **Trend** | the average share is below its 200-day average (cut to half) |

Calmer shares get more money, and no share gets more than 10% (or an equal part, if we hold fewer than 10)."""),
        code("""strategy = make(CHOSEN)
full, bench = ex.run(strategy, ex.start, ex.end), ex.run(BuyAndHold(), ex.start, ex.end)
plain = ex.run(make("Plain momentum"), ex.start, ex.end)
shown = [full, bench] if CHOSEN in ("Plain momentum", "Buy and hold") else [full, bench, plain]
for fig in (plots.equity(shown), plots.drawdowns(shown), plots.invested(strategy, full)):
    fig.axes[0].axvline(ex.hold_start, color="#191919", ls="--", lw=0.8)      # dashed line: holdout begins
    display(fig); plt.close(fig)"""),
        md("""# 3. Explanation
## 3a. Why did we change the amount invested?"""),
        code("""if hasattr(strategy, "decisions"):
    log = strategy.decisions()
    names = {"vol": "swing", "steps": "steps", "trend": "trend", "none": "no brake"}
    display(log["deciding_rule"].map(names).value_counts().to_frame("decisions"))
    dd = full.equity / full.equity.cummax() - 1
    worst = dd.idxmin(); peak = full.equity[:worst].idxmax()
    print(f"Every decision during our worst fall ({peak.date()} to {worst.date()}, {dd.min():.1%}):")
    display(log.loc[peak:worst, ["action", "invested", "reason"]].head(15).style.format({"invested": "{:.0%}"}))"""),
        md("## 3b. What do we hold after the last decision, and why?"),
        code("""table, score = votes(p, full, strategy) if CHOSEN == "Upgraded momentum" else today(p, full, TOP)
rank = today(p, full, TOP)[1]
display(table.head(20).style.format({"weight": "{:.1%}", "rank": "{:.0f}", "return_6m": "{:+.0%}", "return_12m": "{:+.0%}", "swing": "{:.0%}"}))
fig = plots.best_worst(p.close.loc[:full.weights.index[-1]], rank); display(fig); plt.close(fig)"""),
        md("## 3c. The answer in five lines (written by the code, not by hand)"),
        code("""d, hh, bd, bhh = dev.loc[CHOSEN], hold.loc[CHOSEN], dev.loc["Buy and hold"], hold.loc["Buy and hold"]
print(f"1. Chosen by the written rule: {CHOSEN}, out of {len(RULES)}.")
print(f"2. First 70%: {d.cagr:.1%} a year vs {bd.cagr:.1%} for buy-and-hold; worst fall {d.max_drawdown:.1%} vs {bd.max_drawdown:.1%}.")
print(f"3. Last 30%, opened once: {hh.cagr:.1%} a year vs {bhh.cagr:.1%}; worst fall {hh.max_drawdown:.1%} vs {bhh.max_drawdown:.1%}.")
print(f"4. Luck test p = {luck['p_value']:.3f}: " + ("unlikely to be luck." if luck["p_value"] < 0.05 else "luck is not ruled out."))
print(f"5. Average {full.exposure.mean():.0%} invested; fees cost {hh.cost_drag_per_year:.1%} a year.")
print("Beat buy-and-hold on return in the holdout:", "YES" if hh.cagr > bhh.cagr else "NO", "| smaller worst fall:", "YES" if hh.max_drawdown > bhh.max_drawdown else "NO")"""),
        md("""## Limits we state ourselves
- If the data lists only companies that still exist, every result on it is too kind, including buy-and-hold's.
- The brakes save the most in long falls. In a sudden crash they react within about a week, not the same day.
- Being partly in cash means trailing the market in strong, calm rises.
- One holdout is one draw of history.

*Evidence on data the rules had never seen: `final/risk_exam.json` (brakes) and `final/exam25.json` (four rankings).
Tests: `tests/test_risk.py`, `tests/test_risk2.py`, `tests/test_kit.py`.*"""),
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--top", type=int, default=None)
    ap.add_argument("--universe-top", type=int, default=None)
    ap.add_argument("--capital", type=float, default=1_000_000)
    ap.add_argument("--costs", choices=["india", "flat"], default="flat")
    ap.add_argument("--slippage", type=float, default=0.0005)
    ap.add_argument("--volume-cap", type=float, default=None, help="e.g. 0.05: at most 5%% of a day's volume, whole shares")
    ap.add_argument("--out", default="beat_the_market.ipynb")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    nb = nbf.v4.new_notebook()
    nb.cells = cells(a)
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    if a.run:
        from nbclient import NotebookClient
        NotebookClient(nb, timeout=600, kernel_name="python3", resources={"metadata": {"path": str(Path.cwd())}}).execute()
    nbf.write(nb, a.out)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
