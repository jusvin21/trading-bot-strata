"""
step25_loop2.py - loop 2. Loop 1 looked for ONE better calculation. Here nobody chooses: several calculations vote.

  python step25_loop2.py --register
  python step25_loop2.py --loop

Same practice data, same 12 runs, same marks as step25_loop.py. The number of settings tried is added up over both loops.
"""
import json
import sys
from datetime import datetime, timezone
from multiprocessing import Pool

import pandas as pd

import step25_loop as L
from kit.risk2 import Momentum2

PREREG, LOG = L.OUT / "preregistered_loop2.json", L.OUT / "loop2_log.json"
RANKS = [dict(), dict(residual=True), dict(near_high=True), dict(looks=(63, 126, 189, 252))]
IDEAS = {
    "four rankings vote": dict(committee=RANKS),
    "four rankings, one per week": dict(committee=RANKS, sleeves=4),
    "brakes with three memories": dict(votes=True),
    "both votes": dict(committee=RANKS, votes=True),
}
PLAN = {
    "why": "Loop 1's single changes were each too small or too unstable to keep. Averaging several reasonable answers "
           "needs no choice between them, so there is less luck to pick up.",
    "ideas": {k: repr(v) for k, v in IDEAS.items()},
    "rankings": ["version 1's NSE score", "the same with the market's part removed", "the same plus nearness to the one-year high",
                 "the same with looks of 3, 6, 9 and 12 months"],
    "marks": "exactly loop 1's: gain in Sharpe >= +0.03, return not lower, 9 of 12 runs better, no market's worst fall "
             "deeper by more than 2 points. Highest gain among those that qualify wins.",
    "stop": "one round. If nothing qualifies, version 1 stays and the search ends on this data.",
}


def names_of(opt, size):
    o = dict(opt)
    if "committee" in o:
        o["committee"] = [Momentum2(size, **r) for r in o["committee"]]
    return o


def one(job):
    s, k, opt = job
    return L.one((s, k, names_of(opt, L.size(s, 1.0))))


def loop():
    reg = json.loads(PREREG.read_text())
    if reg["hash"] != L.h(PLAN):
        raise SystemExit("PLAN CHANGED after registering. Refusing to run.")
    L.load()
    with Pool(4) as pool:
        jobs = [(s, k, o) for o in [{}] + list(IDEAS.values()) for s in L.SETS for k in L.SHIFTS]
        res = pool.map(one, jobs, chunksize=1)
    idx = pd.MultiIndex.from_product([L.SETS, L.SHIFTS])
    tabs = [pd.DataFrame([a for a, _ in res[12 * i: 12 * i + 12]], index=idx) for i in range(len(IDEAS) + 1)]
    rows = {k: {**L.judge(t, tabs[0], []), **L.summary(t)} for k, t in zip(IDEAS, tabs[1:])}
    for k, x in rows.items():
        print(f"{k:28s} gain {x['gain']:+.3f} wins {x['wins']:2d}/12 return {x['return_change']:+.2%} fall {x['worst_change']:+.1%} "
              f"turnover {x['turnover']} {'ACCEPT?' if x['accept'] else '-'}  {x['by_market']}")
    good = {k: v["gain"] for k, v in rows.items() if v["accept"]}
    pick = max(good, key=good.get) if good else None
    print("WINNER:", pick)
    LOG.write_text(json.dumps({"plan_hash": reg["hash"], "version_1": L.summary(tabs[0]), "results": rows, "accepted": pick}, indent=2, default=str))
    pd.to_pickle({k: {j[:2]: r[1] for j, r in zip(jobs[12 * i: 12 * i + 12], res[12 * i: 12 * i + 12])}
                  for i, k in enumerate(["version 1"] + list(IDEAS))}, "/tmp/loop2_returns.pkl")


if __name__ == "__main__":
    if sys.argv[1] == "--register":
        if PREREG.exists():
            raise SystemExit("already registered")
        PREREG.write_text(json.dumps({"hash": L.h(PLAN), "plan": PLAN, "after": "loop 1 (final/loop_log.json)",
                                      "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=2))
        print("registered", L.h(PLAN))
    else:
        loop()
