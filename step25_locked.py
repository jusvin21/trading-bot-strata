"""
step25_locked.py - what if we cannot get out? NSE puts fast risers under surveillance (ASM); in stage IV the daily
price band is 5%. A share that opens at its limit and stays there has no buyers. Here such days have no fill at all:
opening 4.5% or more away from the last close and closing within 0.1% of the open = locked, no buy and no sell,
and the order is lost until the next weekly check. Version 1 with and without that, on the practice data.
"""
import json
import sys

import numpy as np
import pandas as pd

import step25_loop as L
from multiprocessing import Pool

if __name__ == "__main__":
    L.load(("dev", "old_india"))
    n = {}
    for s in ("dev", "old_india"):
        ps, top, kw = L.W[s]
        p = ps[0]
        last = p.close.ffill().shift(1)
        lock = ((p.open / last - 1).abs() >= 0.045) & ((p.close / p.open - 1).abs() <= 0.001)
        n[s] = round(float((lock & p.universe).to_numpy().sum() / p.universe.to_numpy().sum()), 5)
        L.W[s + " locked"] = ({k: L.moved(L.Panel(p.close, p.open.mask(lock), None, None, p.volume, p.notes, p.universe), k)
                               for k in L.SHIFTS}, top, kw)
    names = ["dev", "dev locked", "old_india", "old_india locked"]
    with Pool(4) as pool:
        res = pool.map(L.one, [(s, k, {}) for s in names for k in L.SHIFTS], chunksize=1)
    t = pd.DataFrame([a for a, _ in res], index=pd.MultiIndex.from_product([names, L.SHIFTS])).groupby(level=0, sort=False).mean()
    print("share of days locked:", n, "\n", t.round(4).to_string())
    (L.OUT / "locked_stress.json").write_text(json.dumps({"locked_share_days": n, "average_of_4_calendars": json.loads(t.to_json(orient="index"))}, indent=2))
