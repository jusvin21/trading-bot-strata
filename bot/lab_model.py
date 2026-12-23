"""
bot/lab_model.py - the Strategy Lab's trained model (day 10).

Instead of YOU writing "IF oil falls 5% THEN buy paints", the model looks at many small
clues at once and learns how much weight each deserves. It answers one question:

    "Will this stock beat the Nifty over the next 10 trading days?"  (yes = 1, no = 0)

THE MODEL: logistic regression. It adds up the clues, each times a learned weight, and
squashes the total into a probability between 0 and 1:

    p = 1 / (1 + e^-(w0 + w1*clue1 + w2*clue2 + ...))

Why this and not a neural network: we have about 60 truly different months of data.
A model with millions of weights would memorise them (overfitting). Logistic regression has
~15 weights, and you can read every one of them.

THE CLUES (all known at today's close, nothing from the future):
  the stock's own trend and momentum, its volatility, unusual volume, how it did vs the Nifty,
  the market's trend and mood, and "outside force x this stock's sensitivity to it",
  e.g. (oil's 5-day change) x (how much this stock usually moves with oil).

THE EXAM (purged walk-forward):
  Train on every year BEFORE the test year, test on the test year, slide forward one year.
  "Purged": the last 10 days before each test year are removed from training, because their
  answers (the next 10 days) overlap the test year; keeping them would leak the future.
  Each test: every 10 days buy the model's top 5 stocks, pay real costs, compare with
  (a) the Nifty, (b) buying all 49 stocks, (c) 2,000 random sets of 5 stocks (the luck test).

CODING IDEAS: feature tables with pandas, standardising, logistic regression fitted with
Newton's method in numpy (no black-box library), walk-forward folds, AUC.
STOCK IDEAS: cross-sectional prediction, factor sensitivity (beta), purging, base rates.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

import config
from bot.lab import FACTORS, Market, measure, round_trip_cost

HOLD = 10        # predict the next 10 trading days
TOP = 5          # buy the model's 5 best stocks
CACHE = config.DATA_DIR / "cache" / "lab_model.json"

LABELS = {
    "mom_20": "Rose in the last month (20-day return)",
    "mom_120": "Rose in the last 6 months (120-day return)",
    "rev_5": "Rose in the last week (5-day return)",
    "vol_20": "Volatile lately (20-day volatility)",
    "vs_sma200": "Above its 200-day average",
    "rel_20": "Beat the Nifty in the last month",
    "volume": "Unusually heavy trading (5-day vs 60-day volume)",
    "mkt_trend": "Nifty above its 200-day average",
    "mkt_fear": "Market volatility high (1-year percentile)",
}


# ---------------------------------------------------------------- features
def features(mk: Market) -> pd.DataFrame:
    """One row per (day, stock): the clues known at that day's close + the answer (if known)."""
    nc, no = mk.nifty["Close"], mk.nifty["Open"]
    n_ret = nc.pct_change(fill_method=None)
    mkt_trend = (nc / nc.rolling(200).mean() - 1)
    mkt_fear = measure(nc, "vol_pctile", 20) / 100
    nifty_fwd = no.shift(-1 - HOLD) / no.shift(-1) - 1          # open tomorrow -> open 10 days later
    facs = {}
    for f in FACTORS:
        try:
            s = mk.factor(f)
        except Exception:
            continue                                            # not downloaded yet: skip that clue
        facs[f] = (s.pct_change(fill_method=None), s.pct_change(5, fill_method=None))
    rows = []
    for sym, df in mk.data.items():
        d = df.reindex(mk.days)
        c, o, v = d["Close"], d["Open"], d["Volume"]
        r = c.pct_change(fill_method=None)
        X = pd.DataFrame({
            "mom_20": c.pct_change(20, fill_method=None), "mom_120": c.pct_change(120, fill_method=None),
            "rev_5": c.pct_change(5, fill_method=None), "vol_20": r.rolling(20).std(),
            "vs_sma200": c / c.rolling(200).mean() - 1,
            "rel_20": c.pct_change(20, fill_method=None) - nc.pct_change(20, fill_method=None),
            "volume": np.log((v.rolling(5).mean() + 1) / (v.rolling(60).mean() + 1)),
            "mkt_trend": mkt_trend, "mkt_fear": mkt_fear,
        })
        for f, (daily, chg5) in facs.items():
            # this stock's sensitivity to the factor over the last year, known as of yesterday
            beta = (r.rolling(252, min_periods=150).cov(daily) / daily.rolling(252, min_periods=150).var()).shift(1)
            X[f"x_{f}"] = chg5 * beta
        fwd = o.shift(-1 - HOLD) / o.shift(-1) - 1
        X["fwd_excess"] = fwd - round_trip_cost() - nifty_fwd   # after costs, vs the Nifty
        X["symbol"] = sym
        X["date"] = mk.days
        rows.append(X)
    F = pd.concat(rows, ignore_index=True)
    clue_cols = [c for c in F.columns if c not in ("fwd_excess", "symbol", "date")]
    F = F.dropna(subset=clue_cols)
    return F


def clue_label(col):
    if col.startswith("x_"):
        f = col[2:]
        return f"{FACTORS[f][1]}: 5-day move x this stock's sensitivity to it"
    return LABELS.get(col, col)


# ---------------------------------------------------------------- logistic regression (Newton's method)
def fit_logistic(X: np.ndarray, y: np.ndarray, l2: float = 1.0, iters: int = 25) -> np.ndarray:
    Xb = np.c_[np.ones(len(X)), X]
    w = np.zeros(Xb.shape[1])
    reg = l2 * np.eye(Xb.shape[1])
    reg[0, 0] = 0                                   # don't shrink the intercept
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(Xb @ w, -30, 30)))
        g = Xb.T @ (p - y) + reg @ w
        H = (Xb * (p * (1 - p))[:, None]).T @ Xb + reg
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-6:
            break
    return w


def predict(w, X):
    return 1 / (1 + np.exp(-np.clip(np.c_[np.ones(len(X)), X] @ w, -30, 30)))


def auc(y, p):
    """Chance that a random winner gets a higher score than a random loser (0.5 = coin flip)."""
    order = np.argsort(p)
    ranks = np.empty(len(p))
    ranks[order] = np.arange(1, len(p) + 1)
    pos = y == 1
    n1, n0 = pos.sum(), (~pos).sum()
    return float((ranks[pos].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else None


# ---------------------------------------------------------------- the exam
def walk_forward(sims: int = 2000, seed: int = 11) -> dict:
    mk = Market()
    F = features(mk)
    cols = [c for c in F.columns if c not in ("fwd_excess", "symbol", "date")]
    known = F.dropna(subset=["fwd_excess"]).copy()
    known["y"] = (known["fwd_excess"] > 0).astype(float)
    years = sorted(known["date"].dt.year.unique())
    rng = np.random.default_rng(seed)
    folds, periods, all_sims = [], [], []
    days = mk.days
    for yr in years:
        test = known[known["date"].dt.year == yr]
        start = test["date"].min()
        purge_from = days[max(0, days.searchsorted(start) - HOLD - 1)]
        train = known[known["date"] < purge_from]
        if len(train) < 5000 or train["date"].dt.year.nunique() < 1 or (start - train["date"].min()).days < 300:
            continue                                   # need about a year of training data first
        mu, sd = train[cols].mean(), train[cols].std().replace(0, 1)
        w = fit_logistic(((train[cols] - mu) / sd).to_numpy(), train["y"].to_numpy())
        test = test.assign(p=predict(w, ((test[cols] - mu) / sd).to_numpy()))
        # trade every HOLD days: top 5 by probability
        tdays = sorted(test["date"].unique())[::HOLD]
        pick, allm, rand = [], [], []
        for d in tdays:
            day = test[test["date"] == d]
            if len(day) < 20:
                continue
            ex = day["fwd_excess"].to_numpy()
            top = day.nlargest(TOP, "p")
            pick.append(top["fwd_excess"].mean())
            allm.append(ex.mean())
            rand.append(ex[rng.integers(0, len(ex), size=(sims, TOP))].mean(axis=1))
            periods.append({"time": str(pd.Timestamp(d).date()), "model": float(top["fwd_excess"].mean()),
                            "all": float(ex.mean()), "picks": top["symbol"].tolist()})
        if not pick:
            continue
        rand = np.array(rand)                          # periods x sims
        all_sims.append(rand)
        m = float(np.mean(pick))
        folds.append({"year": int(yr), "train_from": str(train["date"].min().date()), "train_to": str(train["date"].max().date()),
                      "test_rows": int(len(test)), "periods": len(pick),
                      "model_excess_pct": round(m * 100, 2), "all_stocks_excess_pct": round(float(np.mean(allm)) * 100, 2),
                      "hit_rate": round(float(np.mean(np.array(pick) > 0)) * 100, 1),
                      "auc": round(auc(test["y"].to_numpy(), test["p"].to_numpy()) or 0, 3),
                      "p_luck": round(float((rand.mean(axis=0) >= m).mean()), 3)})
    if not folds:
        return {"ready": False, "reason": "Not enough history for a walk-forward yet."}
    model = np.array([p["model"] for p in periods])
    allst = np.array([p["all"] for p in periods])
    sims_all = np.concatenate(all_sims, axis=0).mean(axis=0)
    obs = float(model.mean())
    p_luck = float((sims_all >= obs).mean())
    t = float(model.mean() / (model.std(ddof=1) / np.sqrt(len(model)))) if len(model) > 1 else None
    # final model on everything known, for the "what it learned" chart and today's picks
    mu, sd = known[cols].mean(), known[cols].std().replace(0, 1)
    w = fit_logistic(((known[cols] - mu) / sd).to_numpy(), known["y"].to_numpy())
    weights = sorted(({"clue": c, "label": clue_label(c), "weight": round(float(wi), 3)} for c, wi in zip(cols, w[1:])),
                     key=lambda x: -abs(x["weight"]))
    last = F[F["date"] == F["date"].max()].copy()
    last["p"] = predict(w, ((last[cols] - mu) / sd).to_numpy())
    today = [{"symbol": r.symbol, "prob": round(float(r.p) * 100, 1)} for r in last.nlargest(10, "p").itertuples()]
    curve, cm, ca = [], 0.0, 0.0
    for p in periods:
        cm += p["model"]; ca += p["all"]
        curve.append({"time": p["time"], "model": round(cm * 10_000), "all": round(ca * 10_000)})
    pos_folds = sum(f["model_excess_pct"] > 0 for f in folds)
    res = {"ready": True, "hold": HOLD, "top": TOP, "clues": len(cols), "rows": int(len(known)),
           "cost_pct": round(round_trip_cost() * 100, 3), "folds": folds,
           "overall": {"periods": len(model), "model_excess_pct": round(obs * 100, 2),
                       "all_stocks_excess_pct": round(float(allst.mean()) * 100, 2),
                       "t_stat": round(t, 2) if t is not None else None, "p_luck": round(p_luck, 3),
                       "positive_folds": f"{pos_folds} of {len(folds)}"},
           "weights": weights, "today": today, "today_date": str(F["date"].max().date()), "curve": curve,
           "factors_used": [c[2:] for c in cols if c.startswith("x_")],
           "factors_missing": [f for f in FACTORS if f"x_{f}" not in cols]}
    res["verdict"] = _verdict(res)
    return res


def _verdict(res):
    o = res["overall"]
    ex, p, n = o["model_excess_pct"], o["p_luck"], len(res["folds"])
    pos = sum(f["model_excess_pct"] > 0 for f in res["folds"])
    if ex <= 0:
        return {"word": "No edge", "tone": "bad",
                "text": f"The model's top {TOP} did {ex:+.2f}% per 10 days vs the Nifty after costs. Random picks were as good or better."}
    if p < 0.05 and pos == n:
        return {"word": "Promising", "tone": "good",
                "text": f"{ex:+.2f}% per 10 days vs the Nifty after costs, positive in every test year, and only {p:.0%} of random picks did as well."}
    if p < 0.05:
        return {"word": "Mixed", "tone": "warn",
                "text": f"Beat random picks overall but lost in {n - pos} of {n} test years."}
    return {"word": "Could be luck", "tone": "warn",
            "text": f"{ex:+.2f}% per 10 days, but {p:.0%} of random sets of {TOP} stocks did as well."}


def load_or_run(refresh: bool = False, version: float = 0.0) -> dict:
    if CACHE.exists() and not refresh:
        d = json.loads(CACHE.read_text(encoding="utf-8"))
        if d.get("_version") == version:
            return d
    res = walk_forward()
    res["_version"] = version
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(res, default=str), encoding="utf-8")
    return res
