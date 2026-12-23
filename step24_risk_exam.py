"""
step24_risk_exam.py - can better CALCULATIONS cut momentum's worst fall without killing its return?

ORDER OF WORK (each step refuses to run before the one above it)
  python step24_risk_exam.py --register   # write the plan and its hash. No result exists yet.
  python step24_risk_exam.py --dev        # try the 8 changes on 2015 - Oct 2021 (already seen) and pick ONE by rule
  python step24_risk_exam.py --exam       # test only that pick on two sets of prices never used before

The stopping rule is respected: nothing here runs on Nov 2021 - Nov 2026.
"""
import hashlib
import json
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from kit.data import Panel, load_nse_pit, top_liquid  # noqa: E402
from kit.engine import Costs, backtest  # noqa: E402
from kit.exam import reality_check, scorecard, stationary_bootstrap_index  # noqa: E402
from kit.risk import Fixed, Momentum, RiskManaged  # noqa: E402
from kit.strategies import BuyAndHold, EqualWeight, VolTarget, XSMomentum  # noqa: E402

OUT = ROOT / "final"
PREREG, DEV, EXAM = OUT / "preregistered_risk.json", OUT / "risk_dev.json", OUT / "risk_exam.json"

PLAN = {
    "question": "Same momentum strategy, better calculations: can the worst fall shrink without losing the edge?",
    "known_before": "The -45.5% fall (Jan 2018 - Mar 2020) was a slow slide with calm prices, so the 126-day "
                    "volatility brake (mom_volt) stayed 85-100% invested. All of 2015-2026 was seen before.",
    "base": "Momentum(top=20, 12-1), equal money, monthly",
    "changes": {
        "vol": "invest min(1, 20% / higher of 21- and 126-day volatility), checked weekly",
        "steps": "picks 10-20% below their 252-day high: 2/3 invested; more than 20% below: 1/3; checked weekly",
        "trend": "half invested when the average share is below its 200-day average; checked weekly",
        "calm": "calmer picks get more money (1 / 63-day volatility), no holding above 10%",
        "nse": "rank by NSE's index score: 6- and 12-month return / volatility, z-scored, equal parts",
        "buffer": "sell only below rank 35 (1.75 x 20)",
        "brakes": "vol + steps + trend, the strictest one decides",
        "all": "nse + buffer + calm + brakes",
    },
    "other_fixed_numbers": "act between month-ends only if the invested share moves by more than 10 points",
    "development": {"data": "panel_long_clean.pkl, top 500 by money traded", "window": ["2015-01-01", "2021-10-31"],
                    "capital": 1_000_000, "costs": "NSE delivery itemised, slippage 0.05%"},
    "pick_rule": "of the changes with Sharpe >= base and yearly return >= base - 3 points, the highest "
                 "return / worst fall. If none qualifies, keep the base.",
    "exam_1_old_india": {"data": "panel_old_india.pkl (NSE shares 1996-2013), top 200 by money traded",
                         "window": ["1998-01-01", "2013-12-31"], "capital": 200_000,
                         "costs": "NSE delivery itemised, slippage 0.25% (older, thinner market)"},
    "exam_2_london": {"data": "64 FTSE 100 shares, adjusted closes 2000-2023 (skfolio-datasets), top 20%",
                      "window": ["2001-02-01", "2023-05-31"], "capital": 1_000_000,
                      "costs": "0.10% commission + 0.05% slippage each side + 0.5% UK stamp duty on buys"},
    "control": "the base with a constant share invested, equal to the pick's average in that exam",
    "pass_rule": ["worst fall at least one fifth smaller than the base's", "Sharpe not below the base's",
                  "return / worst fall above the control's (so timing helped, not just holding cash)"],
    "verdict": "pass both exams = adopt; pass old India only = adopt for Indian-style data with a warning; "
               "fail old India = not adopted",
    "warnings": "Both exam sets miss most dead companies, so only the comparison counts, not the level of return.",
    "frozen": "One pick, one look. No rule, number, window or bar changes after registering.",
}


def h(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:12]


def changes(top=20):
    M = Momentum
    three = ("vol", "steps", "trend")
    return {
        "vol": lambda: RiskManaged(M(top), ("vol",)),
        "steps": lambda: RiskManaged(M(top), ("steps",)),
        "trend": lambda: RiskManaged(M(top), ("trend",)),
        "calm": lambda: RiskManaged(M(top), (), sizing="invvol"),
        "nse": lambda: M(top, score="nse"),
        "buffer": lambda: M(top, keep=1.75),
        "brakes": lambda: RiskManaged(M(top), three),
        "all": lambda: RiskManaged(M(top, score="nse", keep=1.75), three, sizing="invvol"),
    }


def setup(which):
    if which == "dev":
        p = top_liquid(load_nse_pit(ROOT / "data/pit/panel_long_clean.pkl", ROOT / "data/pit/etf_list.csv"), 500)
        s, top = PLAN["development"], 20
        kw = dict(costs=Costs.india_delivery(slippage=0.0005), whole_shares=True, max_volume=0.05)
    elif which == "old_india":
        p = top_liquid(load_nse_pit(ROOT / "data/pit/panel_old_india.pkl"), 200)
        s, top = PLAN["exam_1_old_india"], 20
        kw = dict(costs=Costs.india_delivery(slippage=0.0025), whole_shares=True, max_volume=0.05)
    else:
        c = pd.read_csv(ROOT / "data/ftse100_dataset.csv.gz", index_col=0, parse_dates=True)
        p, s, top = Panel(c, c.shift(1).fillna(c)), PLAN["exam_2_london"], None
        kw = dict(costs=Costs(commission=0.001, slippage=0.0005, buy_tax=0.005))
    return p, top, dict(capital=s["capital"], start=s["window"][0], end=s["window"][1], warmup=252, **kw)


def run(p, mk, name, kw, freq="WM"):
    st = mk()
    r = backtest(p, st, freq=freq, name=name, **kw)
    r.strategy = st
    return r


def show(rows):
    cols = ["cagr", "volatility", "sharpe", "sortino", "max_drawdown", "calmar", "avg_exposure",
            "turnover_per_year", "cost_drag_per_year"]
    t = pd.DataFrame(rows).set_index("strategy")
    print(t[cols].astype(float).round(3).to_string())
    return json.loads(t.to_json(orient="index", default_handler=str))


def register():
    if PREREG.exists():
        raise SystemExit(f"already registered: {json.loads(PREREG.read_text())['hash']}")
    code = hashlib.sha256((ROOT / "kit/risk.py").read_bytes()).hexdigest()[:12]
    PREREG.write_text(json.dumps({"hash": h(PLAN), "kit/risk.py": code, "plan": PLAN,
                                  "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=2))
    print("registered", h(PLAN))


def check_plan():
    reg = json.loads(PREREG.read_text())
    if reg["hash"] != h(PLAN):
        raise SystemExit("PLAN CHANGED after registering. Refusing to run.")
    return reg["hash"]


def dev():
    hh = check_plan()
    p, top, kw = setup("dev")
    res = {"base": run(p, lambda: XSMomentum(20), "base", kw, "M"),
           "mom_volt (old)": run(p, lambda: VolTarget(XSMomentum(20), 0.20, 126), "mom_volt (old)", kw, "M")}
    for nm, mk in changes(top).items():
        res[nm] = run(p, mk, nm, kw)
    bench = {"Equal weight": run(p, EqualWeight, "Equal weight", kw, "M"), "Buy and hold": run(p, BuyAndHold, "Buy and hold", kw, "M")}
    t = show([scorecard(r) for r in {**res, **bench}.values()])
    b = t["base"]
    ok = {k: t[k]["calmar"] for k in changes() if t[k]["sharpe"] >= b["sharpe"] and t[k]["cagr"] >= b["cagr"] - 0.03}
    pick = max(ok, key=ok.get) if ok else "base"
    luck = reality_check(list(res.values()), bench["Equal weight"], n_boot=5000)
    print("qualify:", {k: round(v, 3) for k, v in ok.items()}, "-> PICK:", pick, "\nluck test vs equal weight:", luck)
    DEV.write_text(json.dumps({"plan_hash": hh, "pick": pick, "qualified": ok, "luck_test": luck, "table": t}, indent=2, default=str))


def paired_boot(a, b, n=2000, seed=11):
    """90% ranges for (Sharpe difference, worst-fall difference), resampling the same days for both."""
    x = np.column_stack([a.returns.iloc[1:], b.returns.iloc[1:]])
    rng = np.random.default_rng(seed)
    S, D = [], []
    for k in range(0, n, 250):
        s = x[stationary_bootstrap_index(len(x), 250, 21, rng)]              # (250, T, 2)
        sh = s.mean(1) / s.std(1) * np.sqrt(252)
        e = np.cumprod(1 + s, axis=1)
        dd = (e / np.maximum.accumulate(e, axis=1) - 1).min(1)
        S.append(sh[:, 0] - sh[:, 1])
        D.append(dd[:, 0] - dd[:, 1])
    S, D = np.concatenate(S), np.concatenate(D)
    return {"sharpe_diff_90": [float(q) for q in np.quantile(S, [.05, .5, .95])], "sharpe_better": float((S > 0).mean()),
            "fall_diff_90": [float(q) for q in np.quantile(D, [.05, .5, .95])], "fall_smaller": float((D > 0).mean())}


def exam():
    hh = check_plan()
    pick = json.loads(DEV.read_text())["pick"]
    if EXAM.exists():
        raise SystemExit("exam already opened once: see final/risk_exam.json")
    out = {"plan_hash": hh, "pick": pick}
    for which in ("old_india", "london"):
        p, top, kw = setup(which)
        print(f"\n=== {which}: {p}")
        base = run(p, lambda: Momentum(top), "base", kw, "M")
        r = run(p, changes(top)[pick], f"pick: {pick}", kw)
        share = float(r.exposure.mean())
        ctl = run(p, lambda: Fixed(Momentum(top), share), "control (constant)", kw, "M")
        volt = run(p, lambda: VolTarget(Momentum(top), 0.20, 126), "mom_volt (old)", kw, "M")
        eq, bh = run(p, EqualWeight, "Equal weight", kw, "M"), run(p, BuyAndHold, "Buy and hold", kw, "M")
        t = show([scorecard(x, eq) for x in (r, base, ctl, volt, eq, bh)])
        P, B, C = t[f"pick: {pick}"], t["base"], t["control (constant)"]
        checks = {"fall_one_fifth_smaller": P["max_drawdown"] >= 0.8 * B["max_drawdown"],
                  "sharpe_not_below": P["sharpe"] >= B["sharpe"], "beats_constant_control": P["calmar"] > C["calmar"]}
        out[which] = {"checks": checks, "pass": all(checks.values()), "table": t, "bootstrap_vs_base": paired_boot(r, base)}
        eqs = pd.DataFrame({x.name: x.equity for x in (r, base, ctl, volt, eq, bh)})
        eqs.to_csv(OUT / f"risk_exam_{which}_equity.csv")
        r.strategy.decisions().to_csv(OUT / f"risk_exam_{which}_decisions.csv") if hasattr(r.strategy, "decisions") else None
        print(checks, "PASS" if out[which]["pass"] else "FAIL", "\n", out[which]["bootstrap_vs_base"])
    a, b = out["old_india"]["pass"], out["london"]["pass"]
    out["verdict"] = "adopt" if a and b else ("adopt for Indian-style data, with a warning" if a else "not adopted")
    print("\nVERDICT:", out["verdict"])
    EXAM.write_text(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    {"--register": register, "--dev": dev, "--exam": exam}[sys.argv[1]]()
