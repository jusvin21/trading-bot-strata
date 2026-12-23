"""
bot/factors.py - day 14: monthly FACTOR portfolios, written down before they were tested.

A "factor" is one measurable trait used to rank every stock, e.g. "how much did it rise over the
last year". Each month we hold the 20 best-ranked stocks. Four strategies were PRE-REGISTERED on
1 Dec 2026 (rules and pass mark fixed before any result was seen; see REGISTRY below):

  1. lowvol      the 20 calmest stocks (day 12, kept as the reference)
  2. mom         MOMENTUM 12-1: the 20 biggest risers over the last 12 months, skipping the latest
                 month (the latest month tends to reverse, the year before it tends to continue)
  3. mom_lowvol  momentum AND calm: average of the two ranks, so a stock must be strong but not wild
  4. mom_switch  momentum, but hold cash (earning the 6.5% safe rate) in any month the Nifty
                 closes below its 200-day average

THE PASS MARK (multiple testing): testing 4 strategies at the usual 5% luck level gives roughly a
1-in-5 chance that one passes by pure luck. So each must beat the luck test at 5% / 4 = 1.25%
(the Bonferroni correction), AND beat the Nifty on Sharpe in both halves, AND beat it on return.

THE SPEED: every exam uses the slot engine in bot/lowvol.py (all 1,000 random portfolios at once
in numpy). The day 12 loop took ~4 s per 1,000 portfolios on 49 stocks; the engine takes ~0.1 s.

CODING IDEAS: a registry (a dict of strategies), functions passed as arguments, ranks,
vectorised simulation, Bonferroni correction, hashing a rule set to prove it was not changed.
STOCK IDEAS: momentum, the 12-1 skip month, low volatility, trend filters, multiple testing.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

import numpy as np
import pandas as pd

import config
from bot import lowvol

REGISTERED_ON = "2026-12-01"
REGISTRY = {
    "lowvol": "Hold the 20 calmest liquid stocks (252-day volatility). Reference from day 12.",
    "mom": "Hold the 20 stocks with the highest return from 252 to 21 trading days ago (momentum 12-1).",
    "mom_lowvol": "Hold the 20 stocks with the best average of momentum-12-1 rank and calmness rank.",
    "mom_switch": "Momentum 12-1, but hold cash at the 6.5% safe rate in months when the Nifty closes below its 200-day average.",
}
ALPHA = 0.05
PREREG = config.DATA_DIR / "lab" / "preregistered.json"
PICKS = config.DATA_DIR / "lab" / "factor_picks.csv"
CACHE = config.DATA_DIR / "cache"


def _rules_hash():
    return hashlib.sha1(json.dumps(REGISTRY, sort_keys=True).encode()).hexdigest()[:12]


def preregistration() -> dict:
    """Write the rules down once. If the code's rules ever differ from the written ones, say so."""
    PREREG.parent.mkdir(parents=True, exist_ok=True)
    if not PREREG.exists():
        PREREG.write_text(json.dumps({"registered_on": REGISTERED_ON, "written_at": datetime.now().isoformat(timespec="seconds"),
                                      "hash": _rules_hash(), "rules": REGISTRY, "alpha": ALPHA,
                                      "bar": ALPHA / len(REGISTRY)}, indent=1), encoding="utf-8")
    d = json.loads(PREREG.read_text(encoding="utf-8"))
    d["unchanged"] = d.get("hash") == _rules_hash()
    return d


# ---------------------------------------------------------------- scores (known at the signal close)
def _rank(x):
    """0..1 percentile among finite values; -inf/NaN stay at the bottom."""
    s = pd.Series(x)
    return s.where(np.isfinite(s)).rank(pct=True).fillna(-1).to_numpy()


def score_table(pn):
    c = pn.close.ffill().to_numpy()
    vol, _ = lowvol.scores(pn)
    vol = vol.to_numpy()
    nifty = pn.nifty_close.to_numpy()
    sma200 = pd.Series(nifty).rolling(200).mean().to_numpy()

    def calm(m):
        return -vol[m["si"]]

    def mom(m):
        i = m["si"]
        if i < 252:
            return np.full(c.shape[1], -np.inf)
        with np.errstate(invalid="ignore", divide="ignore"):
            r = c[i - 21] / c[i - 252] - 1
        return np.where(np.isfinite(r), r, -np.inf)

    def mom_calm(m):
        return _rank(mom(m)) + _rank(calm(m))

    def risk_on(m):
        i = m["si"]
        return bool(np.isfinite(sma200[i]) and nifty[i] > sma200[i])

    return {"lowvol": calm, "mom": mom, "mom_lowvol": mom_calm, "mom_switch": mom}, risk_on


# ---------------------------------------------------------------- the exam
def run(source: str = "list", sims: int = 1000, seed: int = 14, exam: bool = False, revise: str | None = None) -> dict:
    pre = preregistration()
    pn = lowvol.make_panel(source, exam)
    months, syms = lowvol.build(pn)
    if len(months) < 12:
        return {"ready": False, "reason": f"Only {len(months)} months with enough data."}
    # momentum needs 13 months of history: start every strategy on the same first month
    months = [m for m in months if m["si"] >= 252]
    n = pn.top
    fn, risk_on = score_table(pn)
    nifty = np.array([m["nifty"] for m in months])
    s_nifty = lowvol.stats(nifty)
    bar = ALPHA / len(REGISTRY)
    h = len(months) // 2
    results, curves = [], {"time": [str(months[0]["entry"].date())] + [str(m["exit"].date()) for m in months]}
    for name, rule in REGISTRY.items():
        f = fn[name]
        invested = [risk_on(m) for m in months] if name == "mom_switch" else None
        R, swaps = lowvol.simulate_slots(months, lowvol.chooser_top(lambda k, m, f=f: f(m), n), 1, n, invested=invested)
        r = R[0]
        rng = np.random.default_rng(seed)
        rnd, _ = lowvol.simulate_slots(months, lowvol.chooser_random(n, swaps, sims, rng), sims, n, invested=invested)
        rs, _ = lowvol.fast_sharpe_cagr(rnd)
        st = lowvol.stats(r, nifty)
        p = float((rs >= st["sharpe"]).mean())
        halves = [lowvol.stats(r[:h], nifty[:h]), lowvol.stats(r[h:], nifty[h:])]
        nh = [lowvol.stats(nifty[:h]), lowvol.stats(nifty[h:])]
        both = all(a["sharpe"] > b["sharpe"] for a, b in zip(halves, nh))
        beats = st["cagr_pct"] > s_nifty["cagr_pct"]
        if p < bar and both and beats:
            word, tone, why = "Pass", "good", f"Beat {round((1 - p) * 100)}% of random portfolios (bar: {bar:.2%}), and the Nifty in both halves."
        elif p < ALPHA and both:
            word, tone, why = "Promising, not proven", "warn", f"Luck test {p:.1%}: under 5% but above the {bar:.2%} bar needed when 4 strategies are tested."
        elif p < 0.2:
            word, tone, why = "Could be luck", "warn", f"{p:.0%} of random portfolios did as well."
        else:
            word, tone, why = "No edge", "bad", f"{p:.0%} of random portfolios trading just as often did as well."
        curve = [lowvol.CAPITAL]
        for x in r:
            curve.append(round(curve[-1] * (1 + x)))
        curves[name] = curve
        results.append({"key": name, "rule": rule, **st, "p_luck": round(p, 4),
                        "random_sharpe_median": round(float(np.nanmedian(rs)), 2),
                        "half1_sharpe": halves[0]["sharpe"], "half2_sharpe": halves[1]["sharpe"],
                        "avg_swaps": round(float(np.mean(swaps[1:])), 1),
                        "cash_months": int(sum(1 for x in (invested or []) if not x)),
                        "verdict": {"word": word, "tone": tone, "why": why}})
    nc = [lowvol.CAPITAL]
    for x in nifty:
        nc.append(round(nc[-1] * (1 + x)))
    curves["nifty"] = nc
    now = current_picks(source, n, revise)
    return {"ready": True, "source": source, "universe": pn.universe, "top": n, "sims": sims,
            "period": {"from": str(months[0]["entry"].date()), "to": str(months[-1]["exit"].date()), "months": len(months)},
            "nifty": s_nifty, "nifty_halves": [lowvol.stats(nifty[:h])["sharpe"], lowvol.stats(nifty[h:])["sharpe"]],
            "bar": bar, "alpha": ALPHA, "strategies": results, "curves": curves, "now": now,
            "prereg": {"registered_on": pre["registered_on"], "unchanged": pre["unchanged"], "hash": pre["hash"]}}


def current_picks(source: str, n: int, revise: str | None = None) -> dict:
    """What each strategy would hold from the latest close. Logged once a month (forward test)."""
    pn = lowvol.make_panel(source, exam=True)
    vol, traded = lowvol.scores(pn)
    i = len(pn.days) - 1
    t = traded.iloc[i].to_numpy()
    ok = np.isfinite(vol.iloc[i].to_numpy()) & np.isfinite(t) & (t >= lowvol.MIN_TRADED)
    if hasattr(pn, "extra_ok"):
        ok &= pn.extra_ok(i)
    if getattr(pn, "rank_limit", None):
        top = np.zeros_like(ok)
        top[np.argsort(-np.where(ok, t, -np.inf))[:pn.rank_limit]] = True
        ok &= top
    fn, risk_on = score_table(pn)
    m = {"si": i}
    syms = np.array(pn.close.columns)
    as_of = str(pn.days[i].date())
    out = {"as_of": as_of, "risk_on": risk_on(m), "picks": {}}
    rows = []
    for name, f in fn.items():
        sc = np.where(ok, f(m), -np.inf)
        best = [str(syms[j]) for j in np.argsort(-sc, kind="stable")[:n] if np.isfinite(sc[j])]
        if name == "mom_switch" and not out["risk_on"]:
            best = []                                            # the switch says: cash
        out["picks"][name] = best
        rows += [{"as_of": as_of, "universe": pn.universe, "strategy": name, "symbol": s} for s in best]
    try:
        PICKS.parent.mkdir(parents=True, exist_ok=True)
        old = pd.read_csv(PICKS) if PICKS.exists() else pd.DataFrame(columns=["as_of", "universe", "strategy", "symbol"])
        seen = old[(old["as_of"].astype(str).str[:7] == as_of[:7]) & (old["universe"] == pn.universe)]
        if "logged_at" in seen and seen["logged_at"].notna().any():
            seen = seen[seen["logged_at"] == seen["logged_at"].max()]           # compare with the latest set
        changed = seen.empty or set(zip(seen["strategy"], seen["symbol"])) != {(r["strategy"], r["symbol"]) for r in rows}
        if rows and (seen.empty or (revise and changed)):
            note = "" if seen.empty else f"revised: {revise}"
            new = pd.DataFrame([{**r, "logged_at": datetime.now().isoformat(timespec="seconds"), "note": note} for r in rows])
            pd.concat([old, new], ignore_index=True).to_csv(PICKS, index=False)   # old rows are never removed
    except Exception as e:
        print(f"Could not log picks: {e}")
    return out


def load_or_run(refresh: bool = False, source: str = "list", revise: str | None = None) -> dict:
    if source == "pit":
        from bot.pit import available
        if not available():
            return {"ready": False, "source": "pit",
                    "reason": "Point-in-time data is not downloaded yet. On the laptop run: venv\\Scripts\\python step13_pit.py"}
    version = lowvol.data_version(source)
    f = CACHE / f"factors_{source}.json"
    if f.exists() and not refresh:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("_version") == version:
            return d
    res = run(source, revise=revise)
    res["_version"] = version
    res["_made"] = datetime.now().isoformat(timespec="seconds")
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(res, default=str), encoding="utf-8")
    return res
