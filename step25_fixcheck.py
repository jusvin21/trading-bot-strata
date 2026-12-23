"""
step25_fixcheck.py - version 2 before and after one bug fix, on every market.
The bug: the "own strength" ranking accepted shares listed less than a year ago, although version 1's ranking (and the
plan's words "the same with the market's part removed") needs a full year. Found on 23 Dec 2026 by reading the holdings table AFTER the exam.
"""
import json
import sys
from multiprocessing import Pool

import pandas as pd

import step25_exam as E
import step25_loop as L
from kit.risk2 import RANKINGS

VOTE = dict(committee=list(RANKINGS.values()))


def practice(job):
    s, k = job
    o = dict(VOTE)
    from step25_loop2 import names_of
    return L.one((s, k, names_of(o, L.size(s, 1.0))))[0]


if __name__ == "__main__":
    f, which = L.OUT / f"fixcheck_{sys.argv[1]}.json", sys.argv[1]
    if which == "practice":
        L.load()
        with Pool(2) as pool:
            res = pool.map(practice, [(s, k) for s in L.SETS for k in L.SHIFTS], chunksize=1)
        t = pd.DataFrame(res, index=pd.MultiIndex.from_product([L.SETS, L.SHIFTS])).groupby(level=0, sort=False).mean()
    else:
        from kit.risk2 import version2
        E.build = lambda *a, **k: version2(20)
        E.W["winner"] = {}
        p, E.W["kw"] = E.setup(which, fix=True)
        E.W["p"] = {k: L.moved(p, k) for k in L.SHIFTS}
        with Pool(2) as pool:
            res = pool.map(E.one, [("winner", k) for k in L.SHIFTS], chunksize=1)
        t = pd.DataFrame([r[2] for r in res]).mean().to_frame(which).T
    print(t.round(4).to_string())
    f.write_text(t.to_json(orient="index", indent=2))
