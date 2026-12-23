"""
step26_extras.py - questions asked AFTER the exam verdict. Nothing here can change it.

  python step26_extras.py --costs        # 0.30% a side, and NSE delivery costs, in both exam windows; next-open fills (2020-2026)
  python step26_extras.py --short        # how often each strategy beat the yardstick over 1, 3 and 12 months; vs SPY
  python step26_extras.py --elsewhere    # the same frozen rules in India (2 periods, never after Oct 2021), London and China
"""
import json
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

import step26_many as S
from kit.data import Panel
from kit.engine import Costs, backtest
from kit.library import DAILY, make

E = json.loads(S.EXAM.read_text())
L = json.loads(S.LOG.read_text())
SPEC = {k: L["final_settings"][k]["spec"] for k in E["finalists"]}


def save(key, x):
    d = json.loads(S.EXTRA.read_text()) if S.EXTRA.exists() else {}
    d[key] = x
    S.EXTRA.write_text(json.dumps(d, indent=1))


def costs():
    dear = dict(commission=0.0025, slippage=0.0005)
    nse = Costs.india_delivery()
    nse = dict(commission=nse.commission, slippage=nse.slippage, buy_tax=nse.buy_tax, sell_tax=nse.sell_tax, fixed_sell=0.0)
    out = {}
    for s, fill, tests in (("old", "fill", {"0.30% a side": dear, "NSE delivery": nse}),
                           ("recent", "fill", {"0.30% a side": dear, "NSE delivery": nse}), ("recent", "open", {"next open": S.COST})):
        S.load(s, fill)
        with Pool(4) as pool:
            for n, c in tests.items():
                b = S.Bench(s, pool, c)
                b.run([{"kind": "market"}] + list(SPEC.values()))
                M = b({"kind": "market"})[0]
                out[f"{s}, {n}"] = {"market": S.short(M), **{k: {**S.short(b(x)[0]), "lead": round(float(S.against(b(x)[0], M).mean()), 3)}
                                                             for k, x in SPEC.items()}}
                print(s, n, {k: (v["sharpe"], v["cagr"], v.get("lead")) for k, v in out[f"{s}, {n}"].items()}, flush=True)
    save("costs", out)


def windows(x, m, n):
    """Share of all n-day stretches in which x earned more than m."""
    a = np.concatenate([[0], np.cumsum(np.log1p(x))])
    b = np.concatenate([[0], np.cumsum(np.log1p(m))])
    d = (a[n:] - a[:-n]) - (b[n:] - b[:-n])
    return round(float((d > 0).mean()), 3), round(float(np.quantile(np.expm1(a[n:] - a[:-n]), 0.05)), 3)


def short():
    keep = pd.read_pickle(S.ROOT / "data/us26/exam_returns.pkl")
    spy = pd.read_pickle(S.ROOT / "data/us26/spy.pkl").pct_change()
    out = {}
    for s, d in keep.items():
        S.load(s)
        days = S.W[s]["panels"][0].days[S.W[s]["lo"] + 1:]
        flat = lambda x: x.astype(float) if x.ndim == 1 else x.mean(1).astype(float)  # noqa: E731
        m = flat(d["market"])
        out[s] = {k: {f"{n} days": windows(flat(x), m, n) for n in (21, 63, 252)} for k, x in d.items() if k != "rf"}
        yrs = pd.DataFrame({k: pd.Series(flat(x), days) for k, x in d.items() if k != "rf"})
        yrs["SPY"] = spy.reindex(days)
        out[s]["by year"] = {str(y): {k: round(float(v), 3) for k, v in ((1 + g).prod() - 1).items()} for y, g in yrs.groupby(yrs.index.year)
                             if s == "recent" or y >= 1994 or y in (1973, 1974, 1987)}
        if s == "recent":
            out[s]["SPY"] = {k: round(float(v), 4) for k, v in S.facts(yrs["SPY"].to_numpy(), d["rf"]).items()}
        print(s, json.dumps(out[s], indent=0)[:6000])
    save("short windows", out)


P = {}


def far(job):
    m, k, name = job
    p, kw, scale = P[m]
    spec = dict({"kind": "market"} if name == "market" else SPEC[name])
    if name != "market":
        big = "slots" if spec["kind"] in ("dips", "breakout") else "top"
        base = spec.get(big, {"dips": 20, "breakout": 50, "version 2": 20}.get(spec["kind"], 50))
        if spec["kind"] in ("dips", "breakout", "version 2", "learner") or spec["kind"] in S.SLOW or spec["kind"] in __import__("kit.library", fromlist=["x"]).SCORES:
            spec[big] = max(10, int(round(base * scale)))
    q = p[k]
    if q.universe is None:
        q = Panel(q.close, q.open, q.high, q.low, q.volume, universe=q.close.notna())
    st, freq = make(spec, q)
    r = backtest(q, st, freq=freq, **kw)
    x, e = r.returns.iloc[1:], r.equity.to_numpy()
    return m, name, k, dict(sharpe=x.mean() / x.std() * np.sqrt(252), cagr=(e[-1] / e[0]) ** (252 / len(e)) - 1,
                            fall=(e / np.maximum.accumulate(e) - 1).min())


def elsewhere(which):
    import step24_risk_exam as s24
    import step25_exam as x25
    import step25_loop as L25
    for m in which:
        if m == "china":
            p, kw = x25.setup("china")
        else:
            p, _, kw = s24.setup(m)
            p = L25.trim(p, kw["end"])
        n = p.close.shape[1] if p.universe is None else int(p.universe.sum(axis=1).max())
        P[m] = ({k: L25.moved(p, k) for k in S.SHIFTS}, kw, {"london": 0.2 * n / 50}.get(m, n / 500))
        jobs = [(m, k, s) for s in ["market"] + list(SPEC) for k in (S.SHIFTS if s == "market" or SPEC[s]["kind"] not in DAILY else (0,))]
        with Pool(4) as pool:
            t = pd.DataFrame([{"rule": a, "calendar": k, **f} for _, a, k, f in pool.map(far, jobs, chunksize=1)])
        avg = t.groupby("rule", sort=False).mean().drop(columns="calendar").round(4)
        print(m, n, "shares\n", avg.to_string(), flush=True)
        d = json.loads(S.EXTRA.read_text()).get("elsewhere", {}) if S.EXTRA.exists() else {}
        d[m] = json.loads(avg.to_json(orient="index"))
        save("elsewhere", d)


if __name__ == "__main__":
    a = sys.argv[1]
    costs() if a == "--costs" else short() if a == "--short" else elsewhere(sys.argv[2:] or ["dev", "old_india", "london", "china"])
