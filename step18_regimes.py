"""
step18_regimes.py - day 18: "which strategy works in which case", and can the bot switch between them?

THE PLAN (frozen below, hashed into final/preregistered_regimes.json on 2 Dec 2026 ~6:45 PM IST,
while the 2014-2021 data was still downloading and before any result on it existed):
  Market     : equal-weight average daily return of the point-in-time top 500 (survivorship-free)
  Cases      : decided at each month-end with data up to that close only
                 trend  = market index above / below its 200-day average
                 storm  = 63-day market volatility above / below its own median so far (expanding)
               -> Up-Calm, Up-Stormy, Down-Calm, Down-Stormy
  Strategies : equal weight, trend 200, time-series momentum 12-1, momentum top 20 (12-1),
               inverse volatility, risk-sized momentum (20% target), cash
  Bot        : each month-end, take today's case; among the 7 strategies pick the one with the highest
               average next-month return in the SAME case over earlier months only (needs >= 6 earlier
               months in that case, otherwise equal weight). Trades through the real engine, so every
               switch pays real costs.
  Compared   : 2016-01-01 to 2026-11-30 side by side: equal weight (benchmark), fixed momentum top 20,
               the bot. Return, Sharpe, worst fall, months beating the benchmark, ACCURACY (bot's pick
               was the month's best of 7; a blind guess gets 1/7).
  ADOPT the bot only if: Sharpe above BOTH equal weight and fixed momentum, AND White's reality check
               (bot vs equal weight, charged for the 7 strategies + the bot = 8 tries) gives p < 0.05.
  Costs etc. : Indian delivery costs, 0.05% slippage, whole shares, 5% volume cap, Rs 10 lakh, monthly.

  python step18_regimes.py --register   # once, before results
  python step18_regimes.py              # run (refuses if the plan changed)
  python step18_regimes.py --smoke      # plumbing check on the 5-year panel (prints, saves nothing)
"""
import hashlib
import warnings
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from kit.data import load_nse_pit, top_liquid  # noqa: E402
from kit.engine import Costs, backtest, signal_days  # noqa: E402
from kit.exam import reality_check, scorecard  # noqa: E402
from kit.strategies import EqualWeight, InverseVol, Trend, TSMomentum, VolTarget, XSMomentum  # noqa: E402

OUT = ROOT / "final"
PREREG = OUT / "preregistered_regimes.json"
ETFS = ROOT / "data" / "pit" / "etf_list.csv"

PLAN = {
    "name": "Regime study: which strategy works in which case, and a bot that switches",
    "cases": {"trend": "equal-weight top-500 market index vs its 200-day average",
              "storm": "63-day market volatility vs its expanding median", "decided": "month-end, data to that close"},
    "strategies": ["equal", "trend200", "tsmom", "mom20", "invvol", "mom20_volt20", "cash"],
    "bot": "pick best average next-month return in the same case over earlier months; >= 6 earlier months else equal",
    "compare_window": ["2016-01-01", "2026-11-30"],
    "run_from": "2015-01-01",
    "compared": ["equal (benchmark)", "mom20 fixed", "bot"],
    "accuracy": "share of months the bot's pick had the highest next-month return of the 7; blind guess 1/7",
    "adopt": ["bot Sharpe > equal and > mom20", "reality check bot vs equal, 8 tries, p < 0.05"],
    "engine": "Costs.india_delivery(slippage=0.0005), whole_shares, max_volume=0.05, capital 1e6, monthly, warmup 252",
    "universe": 500,
}


class Cash:
    name = "cash"

    def weights(self, v):
        return np.zeros(v.n)


def strategies():
    return {"equal": EqualWeight, "trend200": lambda: Trend(200), "tsmom": lambda: TSMomentum(252, 21),
            "mom20": lambda: XSMomentum(20, 252, 21), "invvol": lambda: InverseVol(63),
            "mom20_volt20": lambda: VolTarget(XSMomentum(20, 252, 21), 0.20, 126), "cash": Cash}


def market_cases(p) -> pd.Series:
    """Case label on every day, using data up to that day's close only."""
    r = p.close.pct_change(fill_method=None)
    if p.universe is not None:
        r = r.where(p.universe.shift(1, fill_value=False))   # yesterday's list: known before today's move
    m = r.mean(axis=1).fillna(0)
    idx = (1 + m).cumprod()
    up = idx > idx.rolling(200, min_periods=200).mean()
    vol = m.rolling(63, min_periods=63).std()
    storm = vol > vol.expanding(min_periods=126).median()
    lab = np.where(up, "Up", "Down").astype(object) + "-" + np.where(storm, "Stormy", "Calm").astype(object)
    lab = pd.Series(lab, p.days)
    lab[vol.isna() | idx.rolling(200).mean().isna()] = None
    return lab


class RegimeBot:
    """Each signal day: today's case -> best strategy in that case over EARLIER months -> its weights."""
    name = "bot (case-based switch)"

    def __init__(self, strats: dict, monthly: pd.DataFrame, cases: pd.Series, min_months=6):
        self.strats = {k: mk() for k, mk in strats.items()}
        self.monthly, self.cases, self.min = monthly, cases, min_months
        self.log = []

    def weights(self, v):
        d = v.date
        case = self.cases.get(d)
        # past decision months whose NEXT-month return is already complete at today's close
        past = self.monthly[self.monthly["end"] <= d]
        same = past[past["case"] == case]
        if case is None or len(same) < self.min:
            pick = "equal"
        else:
            pick = same[list(self.strats)].mean().idxmax()
        self.log.append({"date": d, "case": case, "pick": pick, "n_same": len(same)})
        return self.strats[pick].weights(v)


def monthly_table(results: dict, cases: pd.Series, days) -> pd.DataFrame:
    """One row per decision month-end t: case at t, each strategy's return from t to the next month-end."""
    sig = days[signal_days(days, "M")]
    rows = []
    for t0, t1 in zip(sig[:-1], sig[1:]):
        row = {"start": t0, "end": t1, "case": cases.get(t0)}
        for k, r in results.items():
            e = r.equity
            if t0 in e.index and t1 in e.index:
                row[k] = e.loc[t1] / e.loc[t0] - 1
        rows.append(row)
    return pd.DataFrame(rows)


def plan_hash():
    return hashlib.sha256(json.dumps(PLAN, sort_keys=True).encode()).hexdigest()[:12]


def register():
    OUT.mkdir(exist_ok=True)
    if PREREG.exists():
        raise SystemExit(f"already registered: {json.loads(PREREG.read_text())['hash']}")
    PREREG.write_text(json.dumps({"hash": plan_hash(), "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                  "plan": PLAN}, indent=2))
    print("registered", plan_hash())


def main(smoke=False, clean=False):
    reg = json.loads(PREREG.read_text())
    if reg["hash"] != plan_hash():
        raise SystemExit(f"PLAN CHANGED after registering ({reg['hash']} -> {plan_hash()}). Refusing.")
    panel = ROOT / "data" / "pit" / ("panel.pkl" if smoke else ("panel_long_clean.pkl" if clean else "panel_long.pkl"))
    sfx = "_clean" if clean else ""
    p = top_liquid(load_nse_pit(panel, ETFS), PLAN["universe"])
    run_from, (c0, c1) = PLAN["run_from"], PLAN["compare_window"]
    if smoke:
        run_from, c0, c1 = "2022-11-01", "2024-01-01", "2026-11-30"
    kw = dict(capital=1e6, costs=Costs.india_delivery(slippage=0.0005), freq="M", warmup=252,
              whole_shares=True, max_volume=0.05)
    S = strategies()
    full = {k: backtest(p, mk(), start=run_from, name=k, **kw) for k, mk in S.items()}
    cases = market_cases(p)
    mt = monthly_table(full, cases, p.days[(p.days >= pd.Timestamp(run_from))])
    # ---- 1. which strategy works in which case (descriptive, whole period)
    desc = mt.dropna(subset=["case"]).groupby("case")[list(S)].agg(["mean", "count"])
    avg = mt.dropna(subset=["case"]).groupby("case")[list(S)].mean() * 100
    n_case = mt.dropna(subset=["case"]).groupby("case").size()
    print("average next-month return (%) by case, whole period (DESCRIPTIVE, uses hindsight):")
    print(avg.round(2).assign(months=n_case).to_string())
    print("best per case:", avg.idxmax(axis=1).to_dict())
    # ---- 2. the bot, and the side-by-side comparison
    bot = RegimeBot(S, mt, cases)
    side = {"equal (benchmark)": backtest(p, S["equal"](), start=c0, end=c1, name="equal (benchmark)", **kw),
            "mom20 fixed": backtest(p, S["mom20"](), start=c0, end=c1, name="mom20 fixed", **kw),
            "bot": backtest(p, bot, start=c0, end=c1, name="bot", **kw)}
    bench = side["equal (benchmark)"]
    tab = pd.DataFrame([scorecard(r, bench) for r in side.values()]).set_index("strategy")
    cols = ["cagr", "volatility", "sharpe", "max_drawdown", "turnover_per_year", "cost_drag_per_year", "months_beating_benchmark"]
    print("\nSIDE BY SIDE", c0, "to", c1)
    print(tab[cols].round(3).to_string())
    picks = pd.DataFrame(bot.log)
    picks = picks[(picks["date"] >= pd.Timestamp(c0)) & (picks["date"] <= pd.Timestamp(c1))]
    m = mt.set_index("start")
    best_actual = m[list(S)].idxmax(axis=1)
    hit = [best_actual.get(d) == k for d, k in zip(picks["date"], picks["pick"]) if d in best_actual.index]
    acc = float(np.mean(hit)) if hit else float("nan")
    print(f"\naccuracy: bot's pick was the month's best of {len(S)} in {acc:.1%} of {len(hit)} months "
          f"(blind guess {1 / len(S):.1%})")
    print("bot's picks:", picks["pick"].value_counts().to_dict())
    # 8 tries: the 7 fixed strategies + the bot, over the comparison window, vs equal weight
    tries = [backtest(p, mk(), start=c0, end=c1, name=k, **kw) for k, mk in S.items() if k != "equal"] + [side["bot"]]
    luck = reality_check(tries + [bench], bench, n_boot=5000)
    luck_bot = reality_check([side["bot"]], bench, n_boot=5000)
    print("reality check (best of 8 tries vs equal):", luck)
    print("bot alone vs equal (NOT the adopt test):", luck_bot["p_value"])
    sb = tab.loc["bot", "sharpe"]
    adopt = bool(sb > tab.loc["equal (benchmark)", "sharpe"] and sb > tab.loc["mom20 fixed", "sharpe"]
                 and luck["best"] == "bot" and luck["p_value"] < 0.05)
    print("ADOPT BOT:", adopt)
    if smoke:
        print("\nSMOKE TEST ONLY (5-year panel). Nothing saved.")
        return
    report = {"hash": reg["hash"], "panel": panel.name, "avg_next_month_pct_by_case": json.loads(avg.round(3).to_json(orient="index")),
              "months_per_case": n_case.to_dict(), "best_per_case": avg.idxmax(axis=1).to_dict(),
              "side_by_side": json.loads(tab[cols].to_json(orient="index")), "accuracy": acc,
              "accuracy_months": len(hit), "blind_guess": 1 / len(S),
              "bot_picks": picks["pick"].value_counts().to_dict(), "reality_check_8": luck,
              "bot_alone_p": luck_bot["p_value"], "adopt": adopt}
    (OUT / f"regime_results{sfx}.json").write_text(json.dumps(report, indent=2, default=str))
    picks.to_csv(OUT / f"regime_bot_picks{sfx}.csv", index=False)
    mt.to_csv(OUT / f"regime_monthly_returns{sfx}.csv", index=False)
    pd.DataFrame({k: r.equity for k, r in side.items()}).to_csv(OUT / f"regime_side_by_side_equity{sfx}.csv")
    print("saved final/regime_*.{json,csv}")


if __name__ == "__main__":
    if "--register" in sys.argv:
        register()
    else:
        main(smoke="--smoke" in sys.argv, clean="--clean" in sys.argv)
