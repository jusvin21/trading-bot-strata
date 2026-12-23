"""step25_calendars.py - how much of a result was the lucky choice of month-end? Every rule on 4 calendars, practice data."""
import json
from multiprocessing import Pool

import numpy as np
import pandas as pd

import step25_loop as L
from kit.engine import backtest
from kit.risk import Momentum, upgraded
from kit.risk2 import version2
from kit.strategies import BuyAndHold

RULES = {"version 2": (version2, "WM"), "version 1": (upgraded, "WM"), "plain momentum": (Momentum, "M"),
         "buy and hold": (lambda top: BuyAndHold(), "M")}


def one(job):
    s, n, k = job
    ps, _, kw = L.W[s]
    e = backtest(ps[k], RULES[n][0](L.size(s, 1.0)), freq=RULES[n][1], **kw).equity
    x = e.pct_change().iloc[1:]
    return dict(market=s, rule=n, calendar=k, cagr=(e.iloc[-1] / e.iloc[0]) ** (252 / len(e)) - 1, fall=(e / e.cummax() - 1).min(),
                sharpe=x.mean() / x.std() * np.sqrt(252))


if __name__ == "__main__":
    L.load()
    with Pool(4) as pool:
        t = pd.DataFrame(pool.map(one, [(s, n, k) for s in L.SETS for n in RULES for k in L.SHIFTS], chunksize=1))
    print(t.pivot(index=["market", "rule"], columns="calendar", values="cagr").round(3).to_string())
    print(t.groupby(["market", "rule"], sort=False)[["cagr", "fall", "sharpe"]].mean().round(3).to_string())
    (L.OUT / "calendars.json").write_text(json.dumps(json.loads(t.to_json(orient="records")), indent=1))
