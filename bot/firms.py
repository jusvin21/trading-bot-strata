"""
bot/firms.py - day 17: three ideas borrowed from how big firms invest, PRE-REGISTERED, one honest exam.

The bot only has daily prices (no balance sheets), so each firm's principle is turned into the
closest rule that prices alone can test. Every rule below was written down (and hashed) on
2 Dec 2026 BEFORE any result was seen. They are judged against plain momentum (`mom`, day 14),
which is the strategy in the forward test.

  1. mom_ra    MOTILAL OSWAL / NSE Nifty200 Momentum 30 (the index Motilal's momentum funds track):
               risk-adjusted momentum. For each stock, 6-month return / 1-year volatility and
               12-month return / 1-year volatility, each turned into a z-score among eligible stocks,
               averaged 50/50. Hold the top 20, monthly. (The index itself rebalances twice a year.)
  2. mom_volt  JANE STREET / BLACKROCK (Aladdin): size the bet by its forecast risk. Pick exactly
               mom's 20 stocks, but invest only min(1, 20% / forecast volatility) of the money,
               where the forecast is the past 126 trading days' volatility of those 20 stocks held
               equally (known at the signal close). The rest earns the 6.5% safe rate.
               Changing the invested share costs the real one-way charges plus slippage.
  3. mom_fip   BERKSHIRE / MOTILAL QGLP "quality, longevity": steady winners over lottery tickets.
               Among stocks, rank by momentum 12-1 and by "frog in the pan" smoothness (share of up
               days minus share of down days over the same 252-21 window); hold the 20 with the best
               average rank. (Real Berkshire quality needs fundamentals we do not have; this is the
               nearest price-only idea from published research: Da, Gurun & Warachka 2014.)

PASS BAR (stricter than day 14): 4 strategies were already tested from this family of data, so the
luck bar counts all 7: 5% / 7 = 0.71%. A rule is ADOPTED for the forward test only if ALL hold:
  (a) luck test p < 0.71%,  (b) beats the Nifty's Sharpe in both halves and its return,
  (c) Sharpe higher than mom's on the same months,  (d) worst fall no deeper than mom's.
Adopted = added as an extra paper book next to mom. Nothing replaces mom without forward evidence.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

import numpy as np
import pandas as pd

import config
from bot import lowvol
from bot.factors import score_table

REGISTERED_ON = "2026-12-02"
REGISTRY = {
    "mom_ra": "Motilal/NSE Momentum 30: average z-score of (6m return / 1y vol) and (12m return / 1y vol); top 20 monthly.",
    "mom_volt": "Jane Street/BlackRock risk sizing: mom's 20 stocks, invest min(1, 0.20 / forecast vol), forecast = 126-day vol of those 20 held equally; rest at the safe rate; changing exposure pays one-way costs.",
    "mom_fip": "Berkshire/QGLP steadiness: best average of momentum-12-1 rank and frog-in-the-pan rank (share up days minus share down days, days 252..21 ago); top 20 monthly.",
}
PRIOR_TESTS = 4
ALPHA = 0.05
BAR = ALPHA / (PRIOR_TESTS + len(REGISTRY))
TARGET_VOL = 0.20
VOL_WINDOW = 126
ADOPT_RULE = ("Adopt only if: luck p < bar, beats Nifty Sharpe in both halves and its return, "
              "Sharpe above mom's on the same months, worst fall no deeper than mom's. "
              "Adopted = extra forward paper book, mom is not replaced.")
PREREG = config.DATA_DIR / "lab" / "preregistered_day17.json"
CACHE = config.DATA_DIR / "cache" / "firms.json"


def _rules():
    return {"rules": REGISTRY, "prior_tests": PRIOR_TESTS, "alpha": ALPHA, "bar": BAR,
            "target_vol": TARGET_VOL, "vol_window": VOL_WINDOW, "adopt_rule": ADOPT_RULE}


def _rules_hash():
    return hashlib.sha1(json.dumps(_rules(), sort_keys=True).encode()).hexdigest()[:12]


def preregistration() -> dict:
    PREREG.parent.mkdir(parents=True, exist_ok=True)
    if not PREREG.exists():
        PREREG.write_text(json.dumps({"registered_on": REGISTERED_ON, "written_at": datetime.now().isoformat(timespec="seconds"),
                                      "hash": _rules_hash(), **_rules()}, indent=1), encoding="utf-8")
    d = json.loads(PREREG.read_text(encoding="utf-8"))
    d["unchanged"] = d.get("hash") == _rules_hash()
    return d


# ---------------------------------------------------------------- scores (known at the signal close)
def _z(x, ok):
    x = np.where(ok & np.isfinite(x), x, np.nan)
    mu, sd = np.nanmean(x), np.nanstd(x)
    z = (x - mu) / sd if sd > 0 else x * 0
    return np.where(np.isfinite(z), z, -np.inf)


def firm_scores(pn):
    c = pn.close.ffill().to_numpy()
    vol, _ = lowvol.scores(pn)
    vol = vol.to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        dr = np.vstack([np.full((1, c.shape[1]), np.nan), c[1:] / c[:-1] - 1])
    up = np.nan_to_num(np.sign(dr), nan=0.0)
    cum_up = np.vstack([np.zeros((1, c.shape[1])), np.cumsum(up, axis=0)])   # cum_up[i] = sum of up[0:i]
    fn, _ = score_table(pn)
    mom = fn["mom"]

    def mom_ra(m):
        i = m["si"]
        if i < 252:
            return np.full(c.shape[1], -np.inf)
        with np.errstate(invalid="ignore", divide="ignore"):
            r6 = c[i] / c[i - 126] - 1
            r12 = c[i] / c[i - 252] - 1
            v = vol[i] * np.sqrt(252)
            a, b = r6 / v, r12 / v
        ok = m["elig"] & np.isfinite(a) & np.isfinite(b) & (v > 0)
        s = 0.5 * _z(a, ok) + 0.5 * _z(b, ok)
        return np.where(ok, s, -np.inf)

    def fip(m):
        i = m["si"]
        if i < 252:
            return np.full(c.shape[1], -np.inf)
        # share of up days minus share of down days over days (i-251 .. i-21]: the 12-1 window
        net = (cum_up[i - 20] - cum_up[i - 251]) / 231.0
        return net

    def mom_fip(m):
        from bot.factors import _rank
        mm = mom(m)
        ok = m["elig"] & np.isfinite(mm)
        f = np.where(ok, fip(m), -np.inf)
        return np.where(ok, _rank(np.where(ok, mm, -np.inf)) + _rank(f), -np.inf)

    def forecast_vol(m, cols):
        i = m["si"]
        seg = dr[i - VOL_WINDOW + 1:i + 1][:, cols]
        p = np.nanmean(seg, axis=1)
        p = p[np.isfinite(p)]
        return float(np.std(p, ddof=1) * np.sqrt(252)) if len(p) > 20 else np.nan

    return {"mom": mom, "mom_ra": mom_ra, "mom_fip": mom_fip}, forecast_vol


def _scale(R, f, months, H_by_month, sell_rate, buy_rate, capital=lowvol.CAPITAL, costs_out=None):
    """Hold share f[k] of the portfolio in stocks and the rest in cash at the safe rate.
    Moving the share costs one-way charges + the held stocks' average slippage on the amount moved.
    Cutting the share means selling part of every stock held, so the flat DP charge (Rs 15.93 per
    stock sold) is paid for each of them too (day 17 fix: the first run left this out).
    R: (sims x months) fully-invested net returns. H_by_month: per month (sims x n) stocks held."""
    rf_m = config.RISK_FREE / 12
    dp = config.COSTS["CNC"]["dp_per_sell"]
    out = np.zeros_like(R)
    prev = np.zeros(R.shape[0])              # invested share carried in (drifted)
    value = np.full(R.shape[0], float(capital))
    for k in range(R.shape[1]):
        slip = months[k]["slip_full"][H_by_month[k]].mean(1)
        move = f[k] - prev
        n_held = H_by_month[k].shape[1]
        cost = np.where(move > 0, move * (buy_rate + slip), -move * (sell_rate + slip) + n_held * dp / value)
        if k == 0:
            cost = np.zeros(R.shape[0])     # the first buy is already charged inside R
        if costs_out is not None:
            costs_out.append(cost.copy())
        out[:, k] = f[k] * R[:, k] + (1 - f[k]) * rf_m - cost
        value = value * (1 + out[:, k])
        grow_s, grow_c = f[k] * (1 + R[:, k]), (1 - f[k]) * (1 + rf_m)
        prev = grow_s / (grow_s + grow_c)
    return out


# ---------------------------------------------------------------- the exam
def run(source: str = "pit", sims: int = 1000, seed: int = 17) -> dict:
    pre = preregistration()
    pn = lowvol.make_panel(source, exam=False)
    months, _ = lowvol.build(pn)
    months = [m for m in months if m["si"] >= 252]
    n = pn.top
    fn, forecast_vol = firm_scores(pn)
    cc = config.COSTS["CNC"]
    fees = (config.EXCHANGE_TXN + config.SEBI_FEE) * (1 + config.GST)
    sell_rate, buy_rate = cc["stt_sell"] + fees, cc["stt_buy"] + cc["stamp_buy"] + fees
    nifty = np.array([m["nifty"] for m in months])
    s_nifty = lowvol.stats(nifty)
    h = len(months) // 2
    nh = [lowvol.stats(nifty[:h]), lowvol.stats(nifty[h:])]

    def one(score):
        tr = []
        R, swaps = lowvol.simulate_slots(months, lowvol.chooser_top(lambda k, m: score(m), n), 1, n, trace=tr)
        return R, swaps, tr

    R_mom, sw_mom, tr_mom = one(fn["mom"])
    base = lowvol.stats(R_mom[0], nifty)
    f = np.array([min(1.0, TARGET_VOL / v) if np.isfinite(v) and v > 0 else 1.0
                  for v in (forecast_vol(m, t["H"][0]) for m, t in zip(months, tr_mom))])

    results, curves = [], {"time": [str(months[0]["entry"].date())] + [str(m["exit"].date()) for m in months]}
    for name, rule in REGISTRY.items():
        rng = np.random.default_rng(seed)
        if name == "mom_volt":
            r = _scale(R_mom, f, months, [t["H"] for t in tr_mom], sell_rate, buy_rate)[0]
            swaps = sw_mom
            trr = []
            rnd, _ = lowvol.simulate_slots(months, lowvol.chooser_random(n, swaps, sims, rng), sims, n, trace=trr)
            rnd = _scale(rnd, f, months, [t["H"] for t in trr], sell_rate, buy_rate)
        else:
            R, swaps, _ = one(fn[name])
            r = R[0]
            rnd, _ = lowvol.simulate_slots(months, lowvol.chooser_random(n, swaps, sims, rng), sims, n)
        rs, _ = lowvol.fast_sharpe_cagr(rnd)
        st = lowvol.stats(r, nifty)
        p = float((rs >= st["sharpe"]).mean())
        halves = [lowvol.stats(r[:h], nifty[:h]), lowvol.stats(r[h:], nifty[h:])]
        checks = {"luck": p < BAR,
                  "nifty_both_halves_and_return": all(a["sharpe"] > b["sharpe"] for a, b in zip(halves, nh)) and st["cagr_pct"] > s_nifty["cagr_pct"],
                  "sharpe_above_mom": st["sharpe"] > base["sharpe"],
                  "fall_no_deeper_than_mom": st["max_dd_pct"] >= base["max_dd_pct"]}
        adopt = all(checks.values())
        curve = [lowvol.CAPITAL]
        for x in r:
            curve.append(round(curve[-1] * (1 + x)))
        curves[name] = curve
        results.append({"key": name, "rule": rule, **st, "p_luck": round(p, 4),
                        "half1_sharpe": halves[0]["sharpe"], "half2_sharpe": halves[1]["sharpe"],
                        "avg_swaps": round(float(np.mean(swaps[1:])), 1),
                        "avg_invested_pct": round(float(f.mean() * 100), 1) if name == "mom_volt" else 100.0,
                        "checks": checks, "adopt": adopt})
    c0 = [lowvol.CAPITAL]
    for x in R_mom[0]:
        c0.append(round(c0[-1] * (1 + x)))
    curves["mom"] = c0
    return {"ready": True, "source": source, "universe": pn.universe, "top": n, "sims": sims,
            "period": {"from": str(months[0]["entry"].date()), "to": str(months[-1]["exit"].date()), "months": len(months)},
            "nifty": s_nifty, "mom": {**base, "half1_sharpe": lowvol.stats(R_mom[0][:h])["sharpe"],
                                      "half2_sharpe": lowvol.stats(R_mom[0][h:])["sharpe"]},
            "bar": BAR, "strategies": results, "curves": curves,
            "exposure": {"min_pct": round(float(f.min() * 100), 1), "max_pct": round(float(f.max() * 100), 1)},
            "prereg": {"registered_on": pre["registered_on"], "written_at": pre["written_at"],
                       "unchanged": pre["unchanged"], "hash": pre["hash"]},
            "_made": datetime.now().isoformat(timespec="seconds")}


def load_or_run(refresh: bool = False, source: str = "pit") -> dict:
    if CACHE.exists() and not refresh:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    res = run(source)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(res, default=str), encoding="utf-8")
    return res
