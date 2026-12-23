"""
step25_exam.py - one look at two markets this project never used: the US and China.

  python step25_exam.py --register           # windows, costs and pass marks + hash, before any result
  python step25_exam.py --run us|china       # each market can be opened once
  python step25_exam.py --recheck us         # same test after removing shares whose prices are impossible (see broken())
  python step25_exam.py --verdict

Question A: does the loop's winner beat version 1?   Question B: does version 1 still beat plain momentum?
Every number is the average of 4 calendars (month-end, and 6, 11, 17 trading days later).
"""
import json
import os
import sys
import warnings
from datetime import datetime, timezone
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

warnings.simplefilter("ignore")
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import step25_loop as L  # noqa: E402
import step25_loop2 as L2  # noqa: E402
from kit.data import Panel, top_liquid  # noqa: E402
from kit.engine import Costs, backtest  # noqa: E402
from kit.exam import stationary_bootstrap_index  # noqa: E402
from kit.risk import Momentum, upgraded  # noqa: E402
from kit.risk2 import build  # noqa: E402
from kit.strategies import BuyAndHold, EqualWeight  # noqa: E402

PREREG, OUT = L.OUT / "preregistered_exam25.json", L.OUT / "exam25.json"
MARKETS = {
    "us": dict(window=["2001-03-01", "2020-10-31"], costs=dict(commission=0.0005, slippage=0.0005)),
    "china": dict(window=["2001-06-01", "2026-11-30"], costs=dict(commission=0.0003, slippage=0.0010, sell_tax=0.0010)),
}
PLAN = {
    "markets": MARKETS, "universe": "top 500 by money traded over 63 days, re-ranked monthly", "top": 20,
    "capital": 1_000_000, "volume_cap": 0.05, "calendars": list(L.SHIFTS),
    "A_winner_vs_version_1": ["average Sharpe at least version 1's in BOTH markets",
                              "average worst fall not deeper by more than 2 points in either"],
    "B_version_1_vs_plain": ["average worst fall at least one fifth smaller in both", "average Sharpe not below in both"],
    "verdict": "A passes in both = the winner becomes version 2. Otherwise version 1 stays. If the loop accepted "
               "nothing, only B is asked.",
    "warning": "The US file holds mostly companies alive in 2020, so its level of return is too high. Only comparisons count.",
}


def broken(d):
    """Shares with 3 or more one-day moves beyond 80% while among the 500 most traded: the file is wrong, not the
    market. Found after the first US run because buy-and-hold showed a -99.9% fall (Chesapeake's price multiplied
    by 763 million). The rule looks at prices only, never at any strategy's result."""
    val = (d["close"] * d["volume"]).rolling(63, min_periods=31).mean()
    big = (d["close"].ffill().pct_change().abs() > 0.8) & (val.rank(axis=1, ascending=False) <= 500)
    n = big.sum()
    return sorted(n[n >= 3].index)


def setup(m, fix=False):
    d = pd.read_pickle(ROOT / f"data/exam25/{m}.pkl")
    if fix:
        bad = broken(d)
        print("removed, impossible prices:", bad)
        d = {k: v.drop(columns=bad) for k, v in d.items()}
    p = L.trim(top_liquid(Panel(d["close"], d["open"], None, None, d["volume"]), 500), MARKETS[m]["window"][1])
    a, b = MARKETS[m]["window"]
    return p, dict(capital=PLAN["capital"], start=a, end=b, warmup=275, costs=Costs(**MARKETS[m]["costs"]),
                   max_volume=PLAN["volume_cap"])


W = {}


def one(job):
    name, k = job
    opt = W["winner"]
    mk, f = {"winner": (lambda: build(int(round(20 * opt.get("names", 1.0))), **{a: b for a, b in opt.items() if a != "names"}), "WM"),
             "version 1": (lambda: upgraded(20), "WM"), "plain momentum": (lambda: Momentum(20), "M"),
             "equal weight": (EqualWeight, "M"), "buy and hold": (BuyAndHold, "M")}[name]
    r = backtest(W["p"][k], mk(), freq=f, **W["kw"])
    x, e = r.returns.iloc[1:], r.equity.to_numpy()
    return name, k, dict(sharpe=x.mean() / x.std() * np.sqrt(252), cagr=(e[-1] / e[0]) ** (252 / len(e)) - 1,
                         fall=(e / np.maximum.accumulate(e) - 1).min(), invested=float(r.exposure.mean()),
                         turnover=r.traded.sum() / e.mean() / (len(e) / 252)), r.equity


def check():
    reg = json.loads(PREREG.read_text())
    if reg["hash"] != L.h(PLAN):
        raise SystemExit("PLAN CHANGED after registering. Refusing to run.")
    return reg["hash"]


def paired(a, b, n=1000, seed=11):
    x = np.column_stack([a, b])
    rng, S = np.random.default_rng(seed), []
    for _ in range(0, n, 100):
        s = x[stationary_bootstrap_index(len(x), 100, 21, rng)]
        sh = s.mean(1) / s.std(1) * np.sqrt(252)
        S.append(sh[:, 0] - sh[:, 1])
    S = np.concatenate(S)
    return {"sharpe_diff_90": [round(float(q), 3) for q in np.quantile(S, [.05, .5, .95])], "sharpe_better": round(float((S > 0).mean()), 3)}


def run(m, fix=False):
    hh, key = check(), m + (" corrected" if fix else "")
    out = json.loads(OUT.read_text()) if OUT.exists() else {"plan_hash": hh}
    if key in out:
        raise SystemExit(f"{m} was already opened once: see final/exam25.json")
    one_change = json.loads(L.LOG.read_text())["winner"]["options"]          # loop 1's winner (empty = none)
    vote = json.loads(L2.LOG.read_text())["accepted"]                        # loop 2's winner
    W["winner"] = L2.names_of(L2.IDEAS[vote], 20) if vote else {k: tuple(v) if isinstance(v, list) else v for k, v in one_change.items()}
    p, W["kw"] = setup(m, fix)
    W["p"] = {k: L.moved(p, k) for k in L.SHIFTS}
    names = (["winner"] if W["winner"] else []) + ["version 1", "plain momentum", "equal weight", "buy and hold"]
    with Pool(4) as pool:
        res = pool.map(one, [(n, k) for n in names for k in L.SHIFTS], chunksize=1)
    t = pd.DataFrame([{"rule": n, "calendar": k, **s} for n, k, s, _ in res])
    avg = t.groupby("rule", sort=False).mean().drop(columns="calendar")
    print(m, p, "\n", avg.round(3).to_string(), "\n", t.pivot(index="rule", columns="calendar", values="sharpe").round(2).to_string())
    row = {k: int(W["p"][k].days.searchsorted(pd.Timestamp(MARKETS[m]["window"][0]))) for k in L.SHIFTS}     # same real day, 4 labels
    at = lambda e, k: pd.Series(e.pct_change().to_numpy()[1:], range(row[k] + 1, row[k] + len(e)))  # noqa: E731
    ret = {n: pd.concat([at(e, k) for a, k, _, e in res if a == n], axis=1).dropna().mean(axis=1).to_numpy() for n in names}
    out[key] = {"average": json.loads(avg.to_json(orient="index")), "runs": json.loads(t.to_json(orient="records")),
              "version 1 vs plain": paired(ret["version 1"], ret["plain momentum"])}
    if "winner" in names:
        out[key]["winner vs version 1"] = paired(ret["winner"], ret["version 1"])
    print({k: v for k, v in out[key].items() if " vs " in k})
    OUT.write_text(json.dumps(out, indent=2))
    pd.DataFrame({f"{n} | {k}": e.reset_index(drop=True) for n, k, _, e in res}).round(0).to_csv(L.OUT / f"exam25_{key.replace(' ', '_')}_equity.csv", index=False)


def verdict():
    check()
    out = json.loads(OUT.read_text())
    A, B = {}, {}
    for m in [k for k in out if k.split()[0] in MARKETS]:
        a = out[m]["average"]
        v, b, w = a["version 1"], a["plain momentum"], a.get("winner")
        B[m] = v["fall"] >= 0.8 * b["fall"] and v["sharpe"] >= b["sharpe"]
        if w:
            A[m] = w["sharpe"] >= v["sharpe"] and w["fall"] >= v["fall"] - 0.02
    out["A"], out["B"] = A, B
    out["verdict"] = "the winner becomes version 2" if A and all(A.values()) and set(MARKETS) <= set(A) else "version 1 stays"
    print(json.dumps({k: out[k] for k in ("A", "B", "verdict")}, indent=1))
    OUT.write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    if sys.argv[1] == "--register":
        if PREREG.exists():
            raise SystemExit("already registered")
        PREREG.write_text(json.dumps({"hash": L.h(PLAN), "plan": PLAN, "loop_finished": L.LOG.exists(),
                                      "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=2))
        print("registered", L.h(PLAN))
    elif sys.argv[1] in ("--run", "--recheck"):
        run(sys.argv[2], sys.argv[1] == "--recheck")
    else:
        verdict()
