"""
step18_final.py - day 18: the FINAL backtest, written down before any of its data existed on our machines.

THE PLAN (frozen below, hashed into final/preregistered_final.json on 2 Dec 2026, before the download):
  Exam period  : trades from 1 Jan 2015 to 31 Oct 2021, NSE history the bot has never seen.
  Rules        : the bot's two frozen momentum rules, rebuilt in the competition kit:
                   mom      = top 20 shares by 12-1 month return, equal money, monthly
                   mom_volt = mom, invested only min(1, 20% / 126-day forecast volatility)
  Universe     : each month, the 500 shares with the most money traded (63-day average), incl. later-delisted
  Benchmark    : equal weight across the same 500, rebalanced monthly (same costs)
  Costs        : NSE delivery charges itemised (STT, stamp, NSE+SEBI fees with GST, DP), 0.05% slippage,
                 whole shares, at most 5% of a share's 20-day average volume per order
  Capital      : Rs 10 lakh
  PASS needs all three, per rule, in the exam period:
    1. Sharpe ratio above the benchmark's
    2. White's reality check over both rules vs the benchmark: p < 0.05
    3. worst fall no deeper than 1.5 x the benchmark's worst fall
  Reported but NOT used for pass/fail: top-1000 universe, Rs 1 crore capital, the whole 2015-2026 period,
  each calendar year, buy-and-hold.

  python step18_final.py --register   # writes the plan + hash (done once, before the download)
  python step18_final.py              # runs the exam; refuses if the plan was changed after registering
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
from kit.engine import Costs, backtest  # noqa: E402
from kit.exam import reality_check, scorecard, drawdown  # noqa: E402
from kit.strategies import BuyAndHold, EqualWeight, VolTarget, XSMomentum  # noqa: E402

OUT = ROOT / "final"
PREREG = OUT / "preregistered_final.json"
PANEL = ROOT / "data" / "pit" / "panel_long.pkl"
ETFS = ROOT / "data" / "pit" / "etf_list.csv"

PLAN = {
    "name": "Final backtest: frozen momentum rules on unseen NSE history",
    "exam_window": ["2015-01-01", "2021-10-31"],
    "full_window_reported": ["2015-01-01", "2026-11-30"],
    "data": "NSE bhavcopy EQ+BE, Jan 2014 onwards, ETFs/index funds removed, corporate actions repaired by bot/pit.py",
    "universe": {"primary": 500, "robustness": 1000, "rank": "63-day average money traded, re-ranked monthly"},
    "rules": {"mom": "XSMomentum(top=20, lookback=252, skip=21), monthly",
              "mom_volt": "VolTarget(mom, target=0.20, days=126)"},
    "benchmark": "EqualWeight over the same universe, monthly",
    "also_reported": ["Buy and hold", "top 1000", "capital 1 crore", "full 2015-2026", "calendar years"],
    "costs": "Costs.india_delivery(slippage=0.0005); whole_shares=True; max_volume=0.05",
    "capital": {"primary": 1_000_000, "robustness": 10_000_000},
    "warmup_days": 252,
    "pass_rule": ["Sharpe above benchmark", "reality check over 2 rules vs benchmark p < 0.05",
                  "worst fall no deeper than 1.5 x benchmark worst fall"],
    "frozen": "No rule, setting, window or pass bar changes after registering. Gaps in the data are reported.",
}


def plan_hash() -> str:
    return hashlib.sha256(json.dumps(PLAN, sort_keys=True).encode()).hexdigest()[:12]


def register():
    OUT.mkdir(exist_ok=True)
    if PREREG.exists():
        raise SystemExit(f"already registered: {json.loads(PREREG.read_text())['hash']}")
    PREREG.write_text(json.dumps({"hash": plan_hash(), "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                  "panel_long_existed": PANEL.exists(), "plan": PLAN}, indent=2))
    print("registered", plan_hash())


def rules():
    mom = lambda: XSMomentum(top=20, lookback=252, skip=21)  # noqa: E731
    return {"mom": mom, "mom_volt": lambda: VolTarget(mom(), target=0.20, days=126)}


def run_all(p, window, capital):
    kw = dict(capital=capital, costs=Costs.india_delivery(slippage=0.0005), freq="M",
              start=window[0], end=window[1], warmup=PLAN["warmup_days"], whole_shares=True, max_volume=0.05)
    res = {nm: backtest(p, mk(), name=nm, **kw) for nm, mk in rules().items()}
    res["Equal weight (benchmark)"] = backtest(p, EqualWeight(), name="Equal weight (benchmark)", **kw)
    res["Buy and hold"] = backtest(p, BuyAndHold(), name="Buy and hold", **kw)
    return res


def verdict(res):
    b = res["Equal weight (benchmark)"]
    luck = reality_check([res["mom"], res["mom_volt"]], b, n_boot=5000)
    sb, out = scorecard(b), {}
    for nm in ("mom", "mom_volt"):
        s = scorecard(res[nm], b)
        checks = {"sharpe_above_benchmark": s["sharpe"] > sb["sharpe"],
                  "luck_p_below_0.05": luck["p_value"] < 0.05,
                  "fall_within_1.5x": s["max_drawdown"] >= 1.5 * sb["max_drawdown"]}
        out[nm] = {"pass": all(checks.values()), **checks}
    return luck, out


def table(res, bench):
    return pd.DataFrame([scorecard(r, res[bench]) for r in res.values()]).set_index("strategy")


def yearly(res):
    return pd.DataFrame({nm: (1 + r.returns).groupby(r.returns.index.year).prod() - 1 for nm, r in res.items()})


def main(smoke=False, clean=False):
    reg = json.loads(PREREG.read_text())
    if reg["hash"] != plan_hash():
        raise SystemExit(f"PLAN CHANGED after registering ({reg['hash']} -> {plan_hash()}). Refusing to run.")
    panel = ROOT / "data" / "pit" / ("panel.pkl" if smoke else ("panel_long_clean.pkl" if clean else "panel_long.pkl"))
    sfx = "_clean" if clean else ""
    base = load_nse_pit(panel, ETFS)
    exam = PLAN["exam_window"] if not smoke else ["2022-11-01", "2026-11-30"]
    first = base.days[0]
    print(base, "| first day", first.date())
    report = {"hash": reg["hash"], "smoke_test": smoke, "panel": panel.name, "first_day": str(first.date()),
              "notes": base.notes}
    p500 = top_liquid(base, 500)
    main_res = run_all(p500, exam, PLAN["capital"]["primary"])
    luck, ver = verdict(main_res)
    t = table(main_res, "Equal weight (benchmark)")
    report.update({"exam_window": exam, "luck_test": luck, "verdict": ver,
                   "exam_table": json.loads(t.to_json(orient="index", date_format="iso", default_handler=str))})
    print(t[["cagr", "volatility", "sharpe", "max_drawdown", "turnover_per_year", "cost_drag_per_year"]].round(3))
    print("luck test:", luck)
    print("VERDICT:", ver)
    extra = {}
    for label, p, cap, win in [("top 1000", top_liquid(base, 1000), PLAN["capital"]["primary"], exam),
                               ("capital 1 crore", p500, PLAN["capital"]["robustness"], exam),
                               ("full 2015-2026", p500, PLAN["capital"]["primary"], PLAN["full_window_reported"])]:
        if smoke and label == "full 2015-2026":
            continue
        r = run_all(p, win, cap)
        tt = table(r, "Equal weight (benchmark)")[["cagr", "sharpe", "max_drawdown"]]
        extra[label] = json.loads(tt.to_json(orient="index"))
        print(f"\n[{label}]\n", tt.round(3))
    report["robustness"] = extra
    y = yearly(main_res)
    report["calendar_years"] = json.loads(y.to_json(orient="index"))
    print("\ncalendar years\n", y.round(3))
    if smoke:
        print("\nSMOKE TEST ONLY (5-year panel, already-seen dates). Nothing saved.")
        return
    OUT.mkdir(exist_ok=True)
    (OUT / f"final_results{sfx}.json").write_text(json.dumps(report, indent=2, default=str))
    eq = pd.DataFrame({nm: r.equity for nm, r in main_res.items()})
    eq.to_csv(OUT / f"final_equity{sfx}.csv")
    try:
        from kit import plots
        rs = [main_res["mom"], main_res["mom_volt"], main_res["Equal weight (benchmark)"]]
        plots.equity(rs, "Exam period 2015-2021: growth of Rs 1 (log scale)").savefig(OUT / f"final_equity{sfx}.png", dpi=130)
        plots.drawdowns(rs).savefig(OUT / f"final_drawdown{sfx}.png", dpi=130)
    except Exception as e:                                  # charts are optional
        print("charts skipped:", e)
    print("saved final/final_results.json, final_equity.csv, charts")


if __name__ == "__main__":
    if "--register" in sys.argv:
        register()
    else:
        main(smoke="--smoke" in sys.argv, clean="--clean" in sys.argv)
