"""
step25_loop.py - the improvement loop. Change ONE calculation at a time, keep it only if it is better AND stable.

  python step25_loop.py --register   # write the rules of the loop and their hash, before any result
  python step25_loop.py --loop       # rounds on prices that were already used (no new evidence is claimed here)
  (the one-time exam of the winner on unused markets is step25_exam.py)

Every candidate runs in 3 markets x 4 start days (month-end, and 6, 11 and 17 trading days later), so a
calculation that only works on one lucky calendar cannot win. Nothing runs on Nov 2021 - Nov 2026 India.
"""
import hashlib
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

import step24_risk_exam as s24  # noqa: E402
from kit.data import Panel  # noqa: E402
from kit.engine import backtest  # noqa: E402
from kit.risk2 import build  # noqa: E402

OUT = ROOT / "final"
PREREG, LOG = OUT / "preregistered_loop.json", OUT / "loop_log.json"
SETS, SHIFTS = ("dev", "old_india", "london"), (0, 6, 11, 17)

# name: (change, neighbours that must also help)
ROUNDS = {
    "brakes": {
        "average of the brakes": (dict(combine="mean"), []),
        "way back in": (dict(back_days=100), [dict(back_days=50), dict(back_days=150)]),
        "half-year high": (dict(high_days=126), [dict(high_days=84), dict(high_days=189)]),
        "breadth trend": (dict(breadth=True), []),
    },
    "ranking": {
        "market removed": (dict(residual=True), []),
        "four looks": (dict(looks=(63, 126, 189, 252)), []),
        "smooth climb": (dict(smooth=True), []),
        "near the high": (dict(near_high=True), []),
        "no jumpers": (dict(no_jumps=0.10), [dict(no_jumps=0.05), dict(no_jumps=0.20)]),
    },
    "timing": {
        "four parts": (dict(sleeves=4), [dict(sleeves=3), dict(sleeves=6)]),
        "score over 4 weeks": (dict(weeks=4), [dict(weeks=3), dict(weeks=6)]),
        "30 shares": (dict(names=1.5), [dict(names=1.25), dict(names=2.0)]),
    },
    "sizing and exits": {
        "half-year swing sizing": (dict(size_days=126), [dict(size_days=84), dict(size_days=189)]),
        "spread out": (dict(spread=True), []),
        "sell weak holdings": (dict(exit_days=100), [dict(exit_days=75), dict(exit_days=150)]),
    },
}
PLAN = {
    "question": "Can better calculations beat version 1 (kit/risk.py, frozen 23 Dec 2026) and stay stable?",
    "start_from": "version 1; an accepted change becomes the new starting point",
    "rounds": {r: {k: [repr(c), [repr(x) for x in nb]] for k, (c, nb) in v.items()} for r, v in ROUNDS.items()},
    "practice_data": "India 2015 - Oct 2021, India 1998-2013, London 2001-2023. All seen before, so results here are "
                     "NOT evidence. Each run is repeated with the calendar moved by 0, 6, 11 and 17 trading days.",
    "better": "average gain in Sharpe over the 12 runs at least +0.03, and the average yearly return not lower",
    "stable": "Sharpe higher in at least 9 of the 12 runs; the average worst fall of no market deeper by more than "
              "2 points; every neighbouring setting also has a positive average gain",
    "choice": "one change per round at most: the qualifier with the highest average Sharpe gain",
    "stop": "stop when a full pass over the four rounds accepts nothing, or after 3 passes",
    "exam": "the winner meets version 1 once on two markets no rule of this project has touched: the US (top 500 by money "
            "traded, Yahoo data via Microsoft Qlib) and China A-shares (top 500, investment_data, includes dead companies). "
            "Windows, costs and pass marks are registered in step25_exam.py before any result there exists.",
    "never": "Nov 2021 - Nov 2026 India is not run. The live paper test is not changed.",
}


def h(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:12]


def moved(p, k):
    """The same prices with the calendar moved by k trading days, so 'month-end' falls on another day."""
    if k == 0:
        return p
    d = p.days
    new = pd.DatetimeIndex(list(d[k:]) + list(pd.bdate_range(d[-1] + pd.Timedelta(days=1), periods=k)), name=d.name)
    m = lambda x: None if x is None else x.set_axis(new, axis=0)  # noqa: E731
    return Panel(m(p.close), m(p.open), m(p.high), m(p.low), m(p.volume), list(p.notes), m(p.universe))


W = {}


def trim(p, end):
    """Drop days after the window and shares that never enter the universe. Same results, faster, nothing later loaded."""
    keep = p.days <= pd.Timestamp(end)
    cols = p.close.columns if p.universe is None else p.universe.columns[p.universe[keep].any()]
    c = lambda x: None if x is None else x.loc[keep, cols]  # noqa: E731
    return Panel(c(p.close), c(p.open), c(p.high), c(p.low), c(p.volume), list(p.notes), c(p.universe))


def load(sets=SETS):
    for s in sets:
        p, top, kw = s24.setup(s)
        p = trim(p, kw["end"])
        W[s] = ({k: moved(p, k) for k in SHIFTS}, top, kw)


def size(s, names):
    """top 20, or the strongest 20% in the small London market; `names` scales it."""
    if W[s][1] is None and names == 1:
        return None
    return int(round((W[s][1] or 0.2 * W[s][0][0].close.shape[1]) * names))


def one(job):
    s, k, opt = job
    ps, _, kw = W[s]
    o = dict(opt)
    st = build(size(s, o.pop("names", 1.0)), **o)
    r = backtest(ps[k], st, freq="WM", **kw)
    x = r.returns.iloc[1:].to_numpy()
    e = r.equity.to_numpy()
    return dict(sharpe=x.mean() / x.std(ddof=1) * np.sqrt(252), cagr=(e[-1] / e[0]) ** (252 / len(e)) - 1,
                fall=(e / np.maximum.accumulate(e) - 1).min(), turnover=r.traded.sum() / e.mean() / (len(e) / 252),
                invested=float(r.exposure.mean())), x.astype("float32")


MEMO = {}


def score(pool, opts):
    """All 12 runs for each option set -> table (rows = market x shift)."""
    todo = [o for o in opts if h(repr(sorted(o.items()))) not in MEMO]
    jobs = [(s, k, o) for o in todo for s in SETS for k in SHIFTS]
    res = pool.map(one, jobs, chunksize=1)
    for i, o in enumerate(todo):
        part = res[12 * i: 12 * i + 12]
        t = pd.DataFrame([a for a, _ in part], index=pd.MultiIndex.from_product([SETS, SHIFTS]))
        MEMO[h(repr(sorted(o.items())))] = (t, {(s, k): part[4 * a + b][1] for a, s in enumerate(SETS) for b, k in enumerate(SHIFTS)})
    return [MEMO[h(repr(sorted(o.items())))][0] for o in opts]


def summary(t):
    g = t.groupby(level=0, sort=False).mean()
    return {"sharpe": round(t.sharpe.mean(), 3), "return": round(t.cagr.mean(), 4), "worst_fall": round(t.fall.mean(), 4),
            "invested": round(t.invested.mean(), 3), "turnover": round(t.turnover.mean(), 2),
            "by_market": {s: {c: round(float(g.loc[s, c]), 4) for c in ("sharpe", "cagr", "fall")} for s in g.index}}


def judge(t, b, near):
    gain = t.sharpe - b.sharpe
    deeper = (t.fall - b.fall).groupby(level=0).mean().min()
    ng = [float((x.sharpe - b.sharpe).mean()) for x in near]
    ok = {"better": gain.mean() >= 0.03 and t.cagr.mean() >= b.cagr.mean(), "wins_9_of_12": int((gain > 0).sum()) >= 9,
          "no_deeper_fall": deeper >= -0.02, "neighbours_help": all(x > 0 for x in ng)}
    return dict(gain=round(float(gain.mean()), 3), wins=int((gain > 0).sum()), return_change=round(float((t.cagr - b.cagr).mean()), 4),
                worst_change=round(float(deeper), 4), neighbours=[round(x, 3) for x in ng], checks=ok, accept=all(ok.values()))


def loop():
    reg = json.loads(PREREG.read_text())
    if reg["hash"] != h(PLAN):
        raise SystemExit("PLAN CHANGED after registering. Refusing to run.")
    load()
    with Pool(4) as pool:
        cur, names = {}, []
        base = score(pool, [cur])[0]
        log = {"plan_hash": reg["hash"], "version_1": summary(base), "passes": []}
        print("version 1", json.dumps(log["version_1"]), flush=True)
        for n in range(1, 4):
            took = []
            for r, cands in ROUNDS.items():
                left = {k: v for k, v in cands.items() if k not in names}
                opts = {k: ({**cur, **c}, [{**cur, **x} for x in nb]) for k, (c, nb) in left.items()}
                flat = [o for o, nb in opts.values()] + [x for _, nb in opts.values() for x in nb]
                score(pool, flat)
                rows = {}
                for k, (o, nb) in opts.items():
                    t = score(pool, [o])[0]
                    rows[k] = {**judge(t, base, score(pool, nb)), **summary(t)}
                    x = rows[k]
                    print(f"pass {n} {r:17s} {k:24s} gain {x['gain']:+.3f} wins {x['wins']:2d}/12 return {x['return_change']:+.2%} "
                          f"fall {x['worst_change']:+.1%} near {x['neighbours']} {'ACCEPT?' if x['accept'] else '-'}", flush=True)
                good = {k: v["gain"] for k, v in rows.items() if v["accept"]}
                pick = max(good, key=good.get) if good else None
                if pick:
                    cur = opts[pick][0]
                    base = score(pool, [cur])[0]
                    names.append(pick)
                    took.append(pick)
                print(f"--- pass {n}, {r}: {'keep ' + pick if pick else 'nothing accepted'}", flush=True)
                log["passes"].append({"pass": n, "round": r, "accepted": pick, "results": rows})
            if not took:
                break
        log["winner"] = {"changes": names, "options": {k: list(v) if isinstance(v, tuple) else v for k, v in cur.items()},
                         **summary(base)}
        log["settings_tried"] = len(MEMO)
        print("WINNER", json.dumps(log["winner"]), "\nsettings tried:", len(MEMO))
    LOG.write_text(json.dumps(log, indent=2, default=str))
    pd.to_pickle({k: v[1] for k, v in MEMO.items()}, "/tmp/loop_returns.pkl")


def register():
    if PREREG.exists():
        raise SystemExit(f"already registered: {json.loads(PREREG.read_text())['hash']}")
    code = hashlib.sha256((ROOT / "kit/risk2.py").read_bytes()).hexdigest()[:12]
    PREREG.write_text(json.dumps({"hash": h(PLAN), "kit/risk2.py": code, "plan": PLAN,
                                  "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=2))
    print("registered", h(PLAN))


if __name__ == "__main__":
    {"--register": register, "--loop": loop}[sys.argv[1]]()
