"""
step24_stress.py - AFTER the verdict: does the adopted version survive harder conditions?
Reported only. Nothing here can change the pick or any number in it.

  python step24_stress.py      -> final/risk_stress.json
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np
import pandas as pd

from kit.exam import scorecard
from kit.risk import Momentum, RiskManaged
from step24_risk_exam import OUT, changes, run, setup

THREE = ("vol", "steps", "trend")


class Late:
    """Uses decisions made one signal (about a week) earlier: a team that reacts slowly."""

    def __init__(self, inner):
        self.inner, self.old, self.name = inner, None, "late"

    def weights(self, v):
        now, self.old = self.old, self.inner.weights(v)
        return now


def variants(top):
    f = lambda **k: (lambda: RiskManaged(Momentum(k.pop("top", top), score="nse", keep=1.75), THREE, sizing="invvol", **k))
    base = changes(top)
    ab = {f"only {k}": base[k] for k in ("vol", "steps", "trend", "calm", "nse", "buffer", "brakes")}
    ab["nse+buffer+calm (no brakes)"] = lambda: RiskManaged(Momentum(top, score="nse", keep=1.75), (), sizing="invvol")
    near = {"target 15%": f(target=.15), "target 25%": f(target=.25), "band 5 pts": f(band=.05), "band 20 pts": f(band=.20),
            "trend 150 days": f(trend_days=150), "trend 250 days": f(trend_days=250), "cap 7%": f(cap=.07)}
    near.update({"10 shares": f(top=10), "30 shares": f(top=30)})
    return {"adopted": base["all"], "base": lambda: Momentum(top), **ab, **near, "one week late": lambda: Late(base["all"]())}


def job(which):
    p, top, kw = setup(which)
    out = {}
    def rec(nm, r):
        s = scorecard(r)
        out[nm] = {k: round(float(s[k]), 4) for k in ("cagr", "sharpe", "max_drawdown", "calmar", "avg_exposure")}
        return r
    for nm, mk in variants(top).items():
        r = rec(nm, run(p, mk, nm, kw))
        if nm in ("adopted", "base"):
            half = "2005-12-31" if which == "old_india" else "2011-12-31"
            for lab, e in (("first half", r.equity[:half]), ("second half", r.equity[half:])):
                x = e.pct_change().dropna()
                out[f"{nm}, {lab}"] = {"cagr": round(float((e.iloc[-1] / e.iloc[0]) ** (252 / len(x)) - 1), 4),
                                       "sharpe": round(float(x.mean() / x.std() * 252 ** .5), 4),
                                       "max_drawdown": round(float((e / e.cummax() - 1).min()), 4)}
            y = (1 + r.returns).groupby(r.returns.index.year).prod() - 1
            out[f"{nm}, years"] = {int(k): round(float(v), 3) for k, v in y.items()}
    c = kw["costs"]
    for nm, cc in {"slippage x2": replace(c, slippage=2 * c.slippage), "slippage 0.50%": replace(c, slippage=.005),
                   "idle cash earns 5%": replace(c, cash_rate=.05)}.items():
        for who in ("adopted", "base"):
            rec(f"{who}, {nm}", run(p, variants(top)[who], nm, {**kw, "costs": cc}))
    return which, out


if __name__ == "__main__":
    with ProcessPoolExecutor(2) as ex:
        res = dict(ex.map(job, ("old_india", "london")))
    (OUT / "risk_stress.json").write_text(json.dumps(res, indent=2))
    for w, o in res.items():
        t = pd.DataFrame({k: v for k, v in o.items() if "years" not in k}).T
        print("\n==", w, "\n", t.to_string())
        print(pd.DataFrame({k: v for k, v in o.items() if "years" in k}).T.to_string())
