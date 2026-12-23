"""
step26_many.py - many strategies, fresh US data, one honest exam.

  python step26_many.py --register       # all rules, settings and pass marks + hash, before any result
  python step26_many.py --practice       # the loop: 19 strategies, up to 2 rounds of changes, on 2001 - Oct 2020 only
  python step26_many.py --amend          # one change to the finalist rule, written down before the exam was opened
  python step26_many.py --exam           # opens 1973-2000 and Nov 2020 - Dec 2026 ONCE, for the finalists only
  python step26_many.py --extras         # costs, next-open fills, short windows. Cannot change a verdict.

Data: step26_us_data.py (all S&P 500 members on each day, dead companies included). Rules: kit/library.py.
Cash earns the US Treasury-bill rate of that month. Sharpe = return above that rate / swing.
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

from kit.data import Panel  # noqa: E402
from kit.engine import Costs, backtest  # noqa: E402
from kit.exam import stationary_bootstrap_index  # noqa: E402
from kit.library import DAILY, make  # noqa: E402

OUT = ROOT / "final"
PREREG, LOG, EXAM, EXTRA = (OUT / f"{n}26.json" for n in ("preregistered_many", "practice", "exam", "extras"))
WINDOW = {"old": ("1973-03-01", "2000-12-31"), "practice": ("2001-03-01", "2020-10-31"), "recent": ("2020-11-01", "2026-12-31")}
SHIFTS = (0, 6, 11, 17)
COST = dict(commission=0.0005, slippage=0.0005)

SLOW = {"20 shares": dict(top=20), "100 shares": dict(top=100), "sell later": dict(keep=1.75),
        "calmer shares get more": dict(calm_sizes=True), "brakes": dict(brakes=True)}
# kind: (settings to start from, changes to try, neighbours of its own main number)
FIELD = {
    "momentum": ({}, SLOW, [dict(look=189), dict(look=315)]),
    "near its high": ({}, SLOW, [dict(look=189), dict(look=315)]),
    "calm": ({}, SLOW, [dict(look=126), dict(look=504)]),
    "low beta": ({}, SLOW, [dict(look=126), dict(look=504)]),
    "calm winners": ({}, SLOW, [dict(look=189), dict(look=315)]),
    "old losers": ({}, SLOW, [dict(look=756), dict(look=1008)]),
    "same month": ({}, SLOW, [dict(look=3), dict(look=4)]),
    "no lottery": ({}, SLOW, [dict(look=10), dict(look=42)]),
    "month losers": ({}, SLOW, [dict(look=15), dict(look=30)]),
    "week losers": ({}, SLOW, [dict(look=3), dict(look=10)]),
    "learner": ({}, SLOW, [dict(months=60), dict(penalty=0.5)]),
    "version 2": ({}, {}, [dict(top=15), dict(top=30)]),
    "dips": ({}, {"10 places": dict(slots=10), "40 places": dict(slots=40), "deeper dip": dict(below=5.0), "wait longer": dict(leave=10)},
             [dict(below=7.0), dict(below=15.0), dict(trend=150)]),
    "breakout": ({}, {"20 places": dict(slots=20), "100 places": dict(slots=100), "one-year high": dict(high=252), "slower exit": dict(low=100)},
                 [dict(high=70), dict(high=150)]),
    "trend switch": ({}, {}, [dict(days=150), dict(days=250)]),
    "share trend": ({}, {"brakes": dict(brakes=True)}, [dict(look=189), dict(look=315)]),
    "calm market": ({}, {"lower limit": dict(target=0.10)}, [dict(target=0.12), dict(target=0.18)]),
    "turn of month": ({}, {}, [dict(after=2), dict(after=4)]),
    "sell in May": ({}, {}, []),
}
PLAN = {
    "question": "Which different ways to run money work on US shares, on years this project never looked at?",
    "data": "S&P 500 members of each day, dead companies included (github.com/Johnbrick123/sp500-data). Fill = next day's close.",
    "windows": WINDOW, "calendars": list(SHIFTS), "daily_rules_run_once": list(DAILY), "costs_each_side": COST, "cash": "US T-bill rate",
    "yardstick": "all members, equal money, topped up monthly, same costs",
    "field": {k: [a, {n: c for n, c in b.items()}, nb] for k, (a, b, nb) in FIELD.items()},
    "loop": "practice years only. Each strategy starts from its textbook numbers. Up to 2 rounds; per round the change with the highest "
            "Sharpe gain is kept if: gain at least +0.03, better on 3 of 4 calendars, yearly return not lower by more than 2 points, "
            "worst fall not deeper by more than 2 points.",
    "finalists": "in practice: Sharpe at least 0.05 above the yardstick, above it on 3 of 4 calendars, in 2 of 3 equal parts of the "
                 "years, and with every neighbouring number. Ordered by Sharpe. A strategy whose daily lead over the yardstick moves "
                 "more than 0.8 together with a higher-ranked one is skipped. At most 8.",
    "exam_marks": "in each exam window: Sharpe above the yardstick; above it on 3 of 4 calendars; and a higher yearly return OR a worst "
                  "fall at least one quarter smaller.",
    "verdict": "both windows = held up; one = half; none = failed. The report shows five: first 'held up', then 'half', each in "
               "practice order. Failures are named too.",
    "luck": "block bootstrap of the Sharpe lead over both exam windows together, corrected for the number of finalists (Holm)",
    "team": "equal money in the finalists that enter the exam, reported as one extra line",
    "known_weakness": "Most of these ideas were discovered on US data from 1926-2000, so 1973-2000 is new to this project but not to the "
                      "authors. Nov 2020 - Dec 2026 is after every paper used here. It is only 6 years long.",
    "never": "No India data is used to choose anything. Nov 2021 - Nov 2026 India is not run. The live paper test is not changed.",
}

AMENDMENT = {
    "when": "after the practice loop, before any exam year was loaded",
    "why": "The twin rule compared daily leads over the yardstick. Every strategy with brakes holds less in shares, so all their leads "
           "move together whatever shares they pick. The rule left 2 finalists out of 6 qualifiers.",
    "change": "All 6 qualifiers enter the exam, in practice order. The luck test is corrected for 6. Four of them (calm, low beta, no "
              "lottery, calm winners) are relatives, and the report must say so.",
    "for_information_only": "The other 13 strategies, and the yardstick with the same brakes, also run on the exam years as reference. "
                            "They have no verdict and cannot enter the five.",
    "unchanged": "windows, costs, settings, exam marks, verdict rule",
}


def h(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:12]


def moved(p, k):
    if k == 0:
        return p
    d = p.days
    new = pd.DatetimeIndex(list(d[k:]) + list(pd.bdate_range(d[-1] + pd.Timedelta(days=1), periods=k)), name=d.name)
    return Panel(p.close.set_axis(new), p.open.set_axis(new), universe=p.universe.set_axis(new))


def bills(days):
    """Daily T-bill rate for each day, from Kenneth French's monthly table (last known month carried forward)."""
    t = pd.read_csv(ROOT / "data/us26/us-market-returns-monthly.csv")
    m = pd.Series(t.risk_free_rate.to_numpy() / 100, pd.PeriodIndex(t.month, freq="M"))
    x = m.reindex(pd.PeriodIndex(days, freq="M"), method="ffill").to_numpy()
    return (1 + x) ** (1 / 21) - 1


W = {}


def load(s, fill="fill"):
    d = pd.read_pickle(ROOT / f"data/us26/{s}.pkl")
    p = Panel(d["close"], d[fill], universe=d["universe"])
    a, b = WINDOW[s]
    lo = int(p.days.searchsorted(pd.Timestamp(a)))
    W[s] = dict(panels={k: moved(p, k) for k in SHIFTS}, lo=lo, bills=bills(p.days))


def one(job):
    """One strategy on one calendar -> daily returns with interest on idle cash, and the facts of the run."""
    s, k, spec, cost = job
    p = W[s]["panels"][k]
    st, freq = make(spec, p)
    r = backtest(p, st, freq=freq, start=p.days[W[s]["lo"]], costs=Costs(**cost))      # the same real first day on every calendar
    rf = W[s]["bills"][W[s]["lo"]:][1:]
    ex = r.exposure.to_numpy()
    x = r.returns.to_numpy()[1:] + np.clip(1 - ex[:-1], 0, 1) * rf
    y = len(x) / 252
    return x.astype("float32"), dict(turnover=float(r.traded.sum() / r.equity.mean() / y), invested=float(ex.mean()),
                                     cost=float((r.costs_paid / r.equity).sum() / y),
                                     names=float((r.weights > 0).sum(axis=1).mean()))


def facts(x, rf):
    e = np.cumprod(1 + x.astype(float))
    z = x - rf
    return dict(sharpe=z.mean() / z.std() * np.sqrt(252), cagr=e[-1] ** (252 / len(e)) - 1,
                fall=float((e / np.maximum.accumulate(np.r_[1.0, e])[1:] - 1).min()), swing=x.std() * np.sqrt(252))


class Bench:
    """Runs specs, remembers them, and averages the calendars."""

    def __init__(self, s, pool, cost=COST):
        self.s, self.pool, self.cost, self.memo = s, pool, cost, {}
        self.rf = W[s]["bills"][W[s]["lo"]:][1:]

    def run(self, specs):
        todo = [x for x in {h(x): x for x in specs}.values() if h(x) not in self.memo]
        jobs = [(self.s, k, x, self.cost) for x in todo for k in (SHIFTS if x["kind"] not in DAILY else (0,))]
        res = self.pool.map(one, jobs, chunksize=1)
        for x in todo:
            got = [r for j, r in zip(jobs, res) if j[2] is x]
            t = pd.DataFrame([{**facts(a, self.rf), **b} for a, b in got])
            self.memo[h(x)] = (t, np.column_stack([a for a, _ in got]))

    def __call__(self, spec):
        if h(spec) not in self.memo:
            self.run([spec])
        return self.memo[h(spec)]


def against(t, m):
    """Sharpe lead over the yardstick, calendar by calendar (daily rules meet all four yardsticks)."""
    a = t.sharpe.to_numpy()
    return (a if len(a) == 4 else np.repeat(a, 4)) - m.sharpe.to_numpy()


def short(t):
    return {k: round(float(v), 4) for k, v in t.mean().items()}


def thirds(b, x, m):
    n = len(x)
    out = []
    for i in range(3):
        c = slice(i * n // 3, (i + 1) * n // 3)
        s = [np.mean([facts(q[c, j], b.rf[c])["sharpe"] for j in range(q.shape[1])]) for q in (x, m)]
        out.append(round(float(s[0] - s[1]), 3))
    return out


def practice():
    check()
    load("practice")
    with Pool(4) as pool:
        b = Bench("practice", pool)
        mk = {"kind": "market"}
        start = {k: {"kind": k, **a} for k, (a, _, _) in FIELD.items()}
        b.run([mk] + list(start.values()))
        M, Mx = b(mk)
        log = {"plan_hash": h(PLAN), "yardstick": short(M), "round 0": {k: short(b(x)[0]) for k, x in start.items()}, "changes": []}
        print("market", log["yardstick"], flush=True)
        for k, v in sorted(log["round 0"].items(), key=lambda q: -q[1]["sharpe"]):
            print(f"  {k:15s} sharpe {v['sharpe']:.3f} return {v['cagr']:+.2%} fall {v['fall']:.1%} turnover {v['turnover']:.1f} cost {v['cost']:.2%} invested {v['invested']:.0%}", flush=True)
        cur, took = dict(start), {k: [] for k in FIELD}
        for rnd in (1, 2):
            tries = {k: {n: {**cur[k], **c} for n, c in FIELD[k][1].items() if h({**cur[k], **c}) != h(cur[k])}
                     for k in FIELD if len(took[k]) == rnd - 1}
            b.run([x for t in tries.values() for x in t.values()])
            for k, t in tries.items():
                T, good = b(cur[k])[0], {}
                for n, x in t.items():
                    N = b(x)[0]
                    g = N.sharpe.to_numpy() - T.sharpe.to_numpy()
                    ok = g.mean() >= 0.03 and (g > 0).sum() >= (3 if len(g) == 4 else 1) and N.cagr.mean() >= T.cagr.mean() - 0.02 \
                        and N.fall.mean() >= T.fall.mean() - 0.02
                    log["changes"].append({"round": rnd, "kind": k, "change": n, "gain": round(float(g.mean()), 3), "ok": bool(ok), **short(N)})
                    if ok:
                        good[n] = g.mean()
                if good:
                    n = max(good, key=good.get)
                    cur[k] = t[n]
                    took[k].append(n)
                    print(f"round {rnd} {k:15s} keep '{n}' gain {good[n]:+.3f}", flush=True)
        near = {k: [{**cur[k], **c} for c in FIELD[k][2]] for k in FIELD}
        b.run([x for v in near.values() for x in v])
        rows = {}
        for k in FIELD:
            T, X = b(cur[k])
            lead = against(T, M)
            nb = [float(against(b(x)[0], M).mean()) for x in near[k]]
            th = thirds(b, X, Mx)
            marks = {"lead": lead.mean() >= 0.05, "calendars": int((lead > 0).sum()) >= 3, "thirds": sum(v > 0 for v in th) >= 2,
                     "neighbours": all(v > 0 for v in nb)}
            rows[k] = {"spec": cur[k], "changes": took[k], **short(T), "lead": round(float(lead.mean()), 3), "calendars_won": int((lead > 0).sum()),
                       "thirds": th, "neighbours": [round(v, 3) for v in nb], "marks": {a: bool(v) for a, v in marks.items()}, "qualifies": bool(all(marks.values()))}
        order = sorted((k for k in rows if rows[k]["qualifies"]), key=lambda k: -rows[k]["sharpe"])
        gap = {k: b(cur[k])[1].mean(1) - Mx.mean(1) for k in order}
        final, skipped = [], {}
        for k in order:
            twin = next((j for j in final if np.corrcoef(gap[k], gap[j])[0, 1] > 0.8), None)
            if twin:
                skipped[k] = twin
            elif len(final) < 8:
                final.append(k)
            else:
                skipped[k] = "place 9 or lower"
        log |= {"final_settings": rows, "finalists": final, "skipped": skipped, "settings_tried": len(b.memo) - 1}
        for k, v in sorted(rows.items(), key=lambda q: -q[1]["sharpe"]):
            print(f"  {k:15s} sharpe {v['sharpe']:.3f} lead {v['lead']:+.3f} cal {v['calendars_won']}/4 thirds {v['thirds']} near {v['neighbours']} "
                  f"return {v['cagr']:+.2%} fall {v['fall']:.1%} {'QUALIFIES' if v['qualifies'] else '-'} {v['changes']}")
        print("FINALISTS", final, "| skipped", skipped, "| settings tried", log["settings_tried"])
        LOG.write_text(json.dumps(log, indent=1))
        pd.to_pickle({k: b(cur[k])[1] for k in FIELD} | {"market": Mx}, ROOT / "data/us26/practice_returns.pkl")


def library():
    return hashlib.sha256((ROOT / "kit/library.py").read_bytes()).hexdigest()[:12]


def check():
    reg = json.loads(PREREG.read_text())
    a = reg.get("amendment", {})
    if reg["hash"] != h(PLAN) or library() not in (reg["library"], a.get("library")) or a and a["hash"] != h(AMENDMENT):
        raise SystemExit("PLAN OR RULES CHANGED after registering. Refusing to run.")
    return a


def amend():
    reg = json.loads(PREREG.read_text())
    if "amendment" in reg or EXAM.exists():
        raise SystemExit("too late to amend")
    reg["amendment"] = {"hash": h(AMENDMENT), "library": library(), "text": AMENDMENT, "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    PREREG.write_text(json.dumps(reg, indent=1))
    print("amended", h(AMENDMENT))


def register():
    if PREREG.exists():
        raise SystemExit("already registered")
    PREREG.write_text(json.dumps({"hash": h(PLAN), "library": library(),
                                  "plan": PLAN, "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=1))
    print("registered", h(PLAN))


def luck(xs, ms, rfs, n=4000, seed=26):
    """Chance that the Sharpe lead over both windows together is above zero, resampling days in blocks (21 on average)."""
    rng, z = np.random.default_rng(seed), np.concatenate([np.column_stack([x - f, m - f]) for x, m, f in zip(xs, ms, rfs)])
    sh = lambda q: q.mean(-2) / q.std(-2) * np.sqrt(252)  # noqa: E731
    real, out = sh(z), []
    for _ in range(0, n, 200):
        s = sh(z[stationary_bootstrap_index(len(z), 200, 21, rng)])
        out.append(s[:, 0] - s[:, 1])
    d = np.concatenate(out)
    return float(real[0] - real[1]), [round(float(q), 3) for q in np.quantile(d, [.05, .95])], float((d <= 0).mean())


def exam():
    if not check():
        raise SystemExit("register the amendment first")
    if EXAM.exists():
        raise SystemExit("the exam was already opened once: see final/exam26.json")
    log = json.loads(LOG.read_text())
    rows = log["final_settings"]
    final = sorted((k for k in rows if rows[k]["qualifies"]), key=lambda k: -rows[k]["sharpe"])
    spec = {k: rows[k]["spec"] for k in final}
    other = {k: v["spec"] for k, v in rows.items() if k not in final} | {"market with brakes": {"kind": "market", "brakes": True}}
    out, keep = {"plan_hash": h(PLAN), "amendment_hash": h(AMENDMENT), "finalists": final, "windows": {}, "reference": {}}, {}
    for s in ("old", "recent"):
        load(s)
        with Pool(4) as pool:
            b = Bench(s, pool)
            b.run([{"kind": "market"}] + list(spec.values()) + list(other.values()))
            M, Mx = b({"kind": "market"})
            res = {"market": short(M)}
            out["reference"][s] = {k: {**short(b(x)[0]), "lead": round(float(against(b(x)[0], M).mean()), 3)} for k, x in other.items()}
            for k in final:
                T, X = b(spec[k])
                lead, t, m = against(T, M), short(T), short(M)
                marks = {"sharpe": t["sharpe"] > m["sharpe"], "calendars": int((lead > 0).sum()) >= 3,
                         "useful": t["cagr"] > m["cagr"] or t["fall"] >= 0.75 * m["fall"]}
                res[k] = {**t, "lead": round(float(lead.mean()), 3), "calendars_won": int((lead > 0).sum()), "thirds": thirds(b, X, Mx),
                          "marks": {a: bool(v) for a, v in marks.items()}, "pass": bool(all(marks.values()))}
            team = np.mean([b(spec[k])[1].mean(1) for k in final], axis=0)
            res["team"] = {a: round(float(v), 4) for a, v in facts(team, b.rf).items()}
            keep[s] = {"rf": b.rf, "market": Mx, "team": team, **{k: b(x)[1] for k, x in (spec | other).items()}}
            out["windows"][s] = res
            print(s, "market", res["market"])
            for k in final + ["team"]:
                v = res[k]
                print(f"  {k:15s} sharpe {v['sharpe']:.3f} return {v['cagr']:+.2%} fall {v['fall']:.1%}", v.get("lead"), v.get("calendars_won"), v.get("thirds"), v.get("pass"), flush=True)
            for k, v in sorted(out["reference"][s].items(), key=lambda q: -q[1]["sharpe"]):
                print(f"    ({k}: sharpe {v['sharpe']:.3f} lead {v['lead']:+.3f} return {v['cagr']:+.2%} fall {v['fall']:.1%})")
    p = {}
    for k in final + ["team"]:
        flat = lambda s: keep[s][k] if keep[s][k].ndim == 1 else keep[s][k].mean(1)  # noqa: E731
        lead, band, pv = luck([flat(s) for s in keep], [keep[s]["market"].mean(1) for s in keep], [keep[s]["rf"] for s in keep])
        p[k] = {"lead_both": round(lead, 3), "range_90": band, "p": pv}
    run, top = sorted(final, key=lambda k: p[k]["p"]), 0.0
    for i, k in enumerate(run):
        top = max(top, min(1.0, p[k]["p"] * (len(run) - i)))
        p[k]["p_corrected"] = round(top, 4)
    out["luck"] = p
    n = {k: sum(out["windows"][s][k]["pass"] for s in ("old", "recent")) for k in final}
    out["verdict"] = {k: ("failed", "half", "held up")[n[k]] for k in final}
    out["report_five"] = sorted(final, key=lambda k: (-n[k], final.index(k)))[:5]
    print(json.dumps({k: out[k] for k in ("luck", "verdict", "report_five")}, indent=1))
    EXAM.write_text(json.dumps(out, indent=1))
    pd.to_pickle(keep, ROOT / "data/us26/exam_returns.pkl")


if __name__ == "__main__":
    {"--register": register, "--practice": practice, "--amend": amend, "--exam": exam}[sys.argv[1]]()
