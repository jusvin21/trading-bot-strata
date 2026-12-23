"""
kit/risk.py - better CALCULATIONS around the same momentum strategy: how to rank, how to size each
holding, and how much of the money to risk at all. Every number is fixed in advance, none is tuned.

RESEARCH STEP (which shares)
  Momentum        top-k shares by 12-1 return. Options:
                    score="nse"    NSE's own index score: 6- and 12-month return divided by volatility
                    keep=1.75      rank buffer: a holding is sold only below rank 1.75 x k (saves costs)
DECISION STEP (how much)
  RiskManaged     wraps the picks. Options:
                    sizing="invvol"  calmer shares get more money, no share above `cap`
                    rules            any of these; the STRICTEST one sets how much is invested:
      "vol"    min(1, target / forecast volatility), forecast = the higher of the last 21 and 126 days
               (fast to cut, slow to add back). Barroso & Santa-Clara (2015), Harvey et al. (2018)
      "steps"  the picks' own record against its high of the last 252 days:
               within 10%: all in; 10-20% below: 2/3; more than 20% below: 1/3
      "trend"  half when the average share is below its 200-day average (Faber, 2007)
EXPLANATION STEP (why)
  RiskManaged.log  one row per decision with every input and a plain-English reason.

Run it with backtest(..., freq="WM"): shares are picked at month-ends, risk is checked every week.
Between month-ends it trades only if the invested share should move by more than `band` (10 points).

CODING IDEAS: composition, state carried between signals, an audit log, no access to future rows.
STOCK IDEAS: volatility targeting, drawdown control, trend filter, risk parity, rank buffers.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from kit.strategies import _alive, _daily, _ret


def _zscore(x, ok):
    m, s = x[ok].mean(), x[ok].std()
    return (x - m) / s if s > 0 else x * 0.0


class Momentum:
    """The k strongest assets, equal money each. top=None means the strongest 20%."""

    def __init__(self, top=20, score="12-1", keep=1.0, lookback=252, skip=21):
        self.top, self.score, self.keep, self.lb, self.skip = top, score, keep, lookback, skip
        self.held = None
        self.name = "Momentum" + (" (NSE score)" if score == "nse" else "") + (" + buffer" if keep > 1 else "")

    def scores(self, v):
        if self.score == "12-1":
            return _ret(v.close, self.lb, self.skip)
        if v.close.shape[0] <= self.lb + self.skip:
            return np.full(v.n, np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            sd = np.nanstd(np.log1p(_daily(v.close, self.lb)), axis=0) * np.sqrt(252)
            r6 = _ret(v.close, 126 + self.skip, self.skip) / sd
            r12 = _ret(v.close, self.lb + self.skip, self.skip) / sd
        ok = _alive(v) & np.isfinite(r6) & np.isfinite(r12)
        if ok.sum() < 2:
            return np.full(v.n, np.nan)
        return np.where(ok, 0.5 * _zscore(r6, ok) + 0.5 * _zscore(r12, ok), np.nan)

    def weights(self, v):
        if not v.rebalance and self.held is not None and self.held.any():
            return None                                    # new shares are picked at month-ends only
        s = self.scores(v)
        ok = _alive(v) & np.isfinite(s)
        k = self.top or max(1, int(round(ok.sum() * 0.2)))
        order = np.argsort(-np.where(ok, s, -np.inf), kind="stable")[: int(ok.sum())]
        if self.keep > 1 and self.held is not None:
            zone = order[: int(round(k * self.keep))]
            stay = [a for a in zone if self.held[a]][:k]
            new = [a for a in order if not self.held[a]][: k - len(stay)]
            pick = np.array(stay + new, int)
        else:
            pick = order[:k]
        w = np.zeros(v.n)
        w[pick] = 1.0
        self.held = w > 0
        return w / max(w.sum(), 1)


def cap_weights(w, cap):
    """No weight above `cap`; the excess goes to the others in proportion. The total never rises."""
    w, total = w.copy(), w.sum()
    n = int((w > 0).sum())
    if n == 0 or cap * n <= total:                         # cannot hold the cap with so few names: equal
        return np.where(w > 0, total / max(n, 1), 0.0)
    for _ in range(50):
        over = w > cap + 1e-12
        if not over.any():
            break
        extra = (w[over] - cap).sum()
        w[over] = cap
        room = (w > 0) & (w < cap - 1e-12)
        w[room] += extra * w[room] / w[room].sum()
    return w


class RiskManaged:
    def __init__(self, inner, rules=("vol", "steps", "trend"), sizing="equal", target=0.20, cap=0.10,
                 band=0.10, high_days=252, trend_days=200, name=None):
        self.inner, self.rules, self.sizing = inner, tuple(rules), sizing
        self.target, self.cap, self.band = target, cap, band
        self.high_days, self.trend_days = high_days, trend_days
        self.name = name or inner.name + " + " + "/".join(self.rules or ("no rule",)) + (
            f" + calm-weighted (max {cap:.0%})" if sizing == "invvol" else "")
        self.full = None                 # fully invested weights of the picks, drifting with prices
        self.at = None                   # row of the last look
        self.nav = [1.0]                 # record of the picks as if always fully invested
        self.mkt = None                  # index of the average share
        self.expo = None
        self.log = []

    # ---- bookkeeping between two looks (only rows up to today)
    def _roll(self, v):
        c = v.close
        if self.at is None:
            r = _daily(c, min(self.trend_days, c.shape[0] - 1))[:, v.eligible]
            self.mkt = list(np.cumprod(np.r_[1.0, 1 + _mean(r)]))
        else:
            step = _daily(c, v.i - self.at)
            self.mkt += list(self.mkt[-1] * np.cumprod(1 + _mean(step[:, self.elig])))
            g = np.cumprod(1 + np.nan_to_num(step), axis=0)          # a missing price = no move
            if self.full is not None and self.full.sum() > 0:
                path = g @ self.full + (1 - self.full.sum())
                self.nav += list(self.nav[-1] * path)
                self.full = self.full * g[-1] / path[-1]
            else:
                self.nav += [self.nav[-1]] * len(g)
        self.at, self.elig = v.i, v.eligible.copy()

    def _size(self, v, w):
        if self.sizing != "invvol" or w.sum() == 0:
            return w
        vol = np.nanstd(_daily(v.close, 63), axis=0)
        good = (w > 0) & np.isfinite(vol) & (vol > 0)
        if not good.any():
            return w
        x = np.where(w > 0, 1 / np.where(good, vol, np.nanmax(vol[good])), 0.0)
        return cap_weights(x / x.sum() * w.sum(), self.cap)

    # ---- the three brakes
    def _levels(self, v, full):
        out, facts = {}, {}
        if "vol" in self.rules and full.sum() > 0:
            r = np.nan_to_num(_daily(v.close, 126)) @ (full / full.sum())
            f = max(r[-21:].std(ddof=1), r.std(ddof=1)) * np.sqrt(252)
            facts["forecast_vol"] = f
            out["vol"] = min(1.0, self.target / f) if f > 0 else 1.0
        if "steps" in self.rules:
            h = self.nav[-self.high_days:]
            d = h[-1] / max(h) - 1
            facts["below_1y_high"] = d
            out["steps"] = 1.0 if d > -0.10 else (2 / 3 if d > -0.20 else 1 / 3)
        if "trend" in self.rules:
            m = np.asarray(self.mkt[-self.trend_days:])
            facts["market_vs_200d"] = m[-1] / m.mean() - 1
            out["trend"] = 1.0 if m[-1] >= m.mean() else 0.5
        return out, facts

    def weights(self, v):
        self._roll(v)
        new_pick = v.rebalance or self.full is None or self.full.sum() == 0
        if new_pick:
            self.full = self._size(v, self.inner.weights(v))
        lv, facts = self._levels(v, self.full)
        e = min(lv.values()) if lv else 1.0
        trade = new_pick or abs(e - self.expo) > self.band
        if not trade:
            return None
        why = min(lv, key=lv.get) if lv and e < 1 else "none"
        self.log.append({"date": v.date, "action": "new picks" if new_pick else ("cut risk" if e < self.expo else "add back"),
                         "invested": e * self.full.sum(), "deciding_rule": why, **facts,
                         "names": int((self.full > 0).sum()), "reason": self._say(why, e, facts)})
        self.expo = e
        return self.full * e

    def _say(self, why, e, f):
        if self.full.sum() == 0:
            return "Not enough price history yet, so stay in cash."
        if why == "vol":
            return f"Invest {e:.0%}: the picks swing {f['forecast_vol']:.0%} a year, above our {self.target:.0%} limit."
        if why == "steps":
            return f"Invest {e:.0%}: the picks are {-f['below_1y_high']:.0%} below their one-year high."
        if why == "trend":
            return f"Invest {e:.0%}: the average share is {-f['market_vs_200d']:.1%} below its 200-day average."
        return "Fully invested: no risk rule is triggered."

    def decisions(self) -> pd.DataFrame:
        return pd.DataFrame(self.log).set_index("date") if self.log else pd.DataFrame()


def _mean(r):
    """Average move of the shares that traded, day by day (0 when nothing traded)."""
    n = np.isfinite(r).sum(axis=1)
    return np.where(n > 0, np.nansum(r, axis=1) / np.maximum(n, 1), 0.0)


class Fixed:
    """The honest control: the same picks with a constant share of the money invested, no timing."""

    def __init__(self, inner, share):
        self.inner, self.share, self.name = inner, share, f"{inner.name}, always {share:.0%} invested"

    def weights(self, v):
        w = self.inner.weights(v)
        return None if w is None else w * self.share


class Monthly:
    """Any rule from kit/strategies.py, used with freq="WM": it trades at month-ends only."""

    def __init__(self, inner):
        self.inner, self.name = inner, inner.name

    def weights(self, v):
        return self.inner.weights(v) if v.rebalance else None


def upgraded(top=20):
    """The version adopted on 23 Dec 2026 (final/risk_exam.json). Every number is frozen."""
    return RiskManaged(Momentum(top, score="nse", keep=1.75), ("vol", "steps", "trend"), sizing="invvol",
                       name="Upgraded momentum")


def today(panel, result, top=None) -> tuple[pd.DataFrame, pd.Series]:
    """What the strategy holds after its last decision, and why each asset is there.
    Returns (table of holdings with a plain reason, momentum score of every asset)."""
    day = result.weights.index[-1]
    i = panel.days.get_loc(day)
    c = panel.close.to_numpy(float)[: i + 1]
    uni = np.isfinite(c[-1]) if panel.universe is None else panel.universe.to_numpy(bool)[i] & np.isfinite(c[-1])

    class _V:
        close, eligible, n = c, uni, c.shape[1]
    s = pd.Series(Momentum(top, score="nse").scores(_V), panel.assets)
    rank = s.rank(ascending=False)
    r6, r12 = (pd.Series(_ret(c, a + 21, 21), panel.assets) for a in (126, 252))
    vol = pd.Series(np.nanstd(_daily(c, 252), axis=0) * np.sqrt(252), panel.assets)
    w = result.weights.loc[day]
    held = w[w > 0].sort_values(ascending=False).index
    t = pd.DataFrame({"weight": w[held], "rank": rank[held], "return_6m": r6[held], "return_12m": r12[held], "swing": vol[held]})
    n = int(s.notna().sum())
    t["why"] = [f"Rank {x['rank']:.0f} of {n}: {x.return_12m:+.0%} in 12 months, {x.return_6m:+.0%} in 6, "
                f"swings {x.swing:.0%} a year." if np.isfinite(x["rank"]) else "Not ranked today."
                for _, x in t.iterrows()]
    return t, s
