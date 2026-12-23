"""
kit/risk2.py - the improvement loop: more ways to CALCULATE the same momentum strategy.
Version 1 (kit/risk.py, upgraded()) stays frozen. Everything here starts from it and changes one thing.
RESULT: only the vote of four rankings was accepted. Use version2(). The other options are kept so that the loop
(step25_loop.py) can be repeated; they were tested and did NOT help enough.

RANKING (Momentum2)
  looks=(126, 252)   which past windows are scored; each return is divided by the share's own swing
  residual=True      take the market's part out of every share's moves first (Blitz, Huij, Martens 2011)
  smooth=True        add a score for a steady climb: many small gains beat one jump (Da, Gurun, Warachka 2014)
  near_high=True     add a score for being close to the one-year high (George, Hwang 2004)
  no_jumps=0.10      leave out the tenth of shares with the biggest one-day jump last month (Bali et al. 2011)
  weeks=4            average the score over the last 4 week-ends instead of trusting one day
SIZING AND EXITS (RiskManaged2)
  size_days=63       window for "calmer shares get more"
  spread=True        also give less to shares that move together with the rest of the picks
  exit_days=100      between month-ends, sell a holding that closes below its own 100-day average
  sleeves=4          split the money in 4 parts; each week one part is re-picked, so no single day decides
  committee=[...]    split the money between several rankings that each pick their own shares (one vote each)
BRAKES (RiskManaged2)
  combine="mean"     average the three brakes instead of obeying the strictest
  back_days=100      the steps brake loosens one step when the picks' record is above its own 100-day average
  high_days=252      how far back the high is that the steps brake measures from
  breadth=True       trend brake by the share of stocks above their 200-day average, not by one index
  votes=True         every brake is asked with three memories (half, normal, one and a half) and the answers averaged

CODING IDEAS: subclassing (change one method, keep the rest), state per sleeve.
STOCK IDEAS: residual momentum, path quality, timing luck, risk contribution, market breadth.
"""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from kit.risk import Momentum, RiskManaged, _mean, _zscore, cap_weights
from kit.strategies import _alive, _daily

STEPS = (1 / 3, 2 / 3, 1.0)


class Momentum2(Momentum):
    def __init__(self, top=20, keep=1.75, looks=(126, 252), skip=21, residual=False, smooth=False,
                 near_high=False, no_jumps=0.0, weeks=1):
        super().__init__(top, score="nse", keep=keep, lookback=max(looks), skip=skip)
        self.looks, self.residual, self.smooth, self.near_high = tuple(looks), residual, smooth, near_high
        self.no_jumps, self.weeks = no_jumps, weeks
        self.name = "Momentum v2"

    def scores(self, v):
        if self.weeks == 1:
            return self._score(v.close, v.eligible)
        rows = [self._score(v.close[: v.close.shape[0] - 5 * k], v.eligible) for k in range(self.weeks)]
        rows = [r for r in rows if np.isfinite(r).any()]
        if not rows:
            return np.full(v.n, np.nan)
        rows = np.array(rows)
        return np.where(np.isfinite(rows).all(0), rows.mean(0), np.nan)

    def _score(self, c, elig):
        lb, sk, n = max(self.looks), self.skip, c.shape[1]
        if c.shape[0] <= lb + sk:
            return np.full(n, np.nan)
        r = _daily(c, lb + sk)
        past = r[: lb]                                                       # the last month is skipped
        with np.errstate(invalid="ignore", divide="ignore"):
            if self.residual:
                m = _mean(np.where(elig, past, np.nan))
                x = past - m[:, None]                                        # beta from the same window
                mm = m - m.mean()
                beta = np.nansum((np.nan_to_num(past)) * mm[:, None], 0) / (mm ** 2).sum()
                x = np.log1p(np.clip(past - beta * m[:, None], -0.95, None))
                sd = np.nanstd(x, axis=0)
                full_year = np.isfinite(c[-1 - sk]) & np.isfinite(c[-1 - sk - lb])      # no recent listings
                parts = [np.where(full_year, np.nansum(x[-k:], 0) / sd, np.nan) for k in self.looks]
            else:
                sd = np.nanstd(np.log1p(r[-lb:]), axis=0) * np.sqrt(252)
                end = c[-1 - sk]
                parts = [(end / c[-1 - sk - k] - 1) / sd for k in self.looks]
            if self.smooth:
                parts.append(np.sign(np.nansum(past, 0)) * ((past > 0).mean(0) - (past < 0).mean(0)))
            if self.near_high:
                parts.append(c[-1 - sk] / np.nanmax(c[-lb - sk: len(c) - sk], axis=0))
        ok = elig & np.isfinite(c[-1]) & np.all([np.isfinite(p) for p in parts], axis=0)
        if self.no_jumps:
            j = np.nanmax(np.where(np.isfinite(r[-21:]), r[-21:], -1), axis=0)
            if ok.sum() > 10:
                ok &= j <= np.quantile(j[ok], 1 - self.no_jumps)
        if ok.sum() < 2:
            return np.full(n, np.nan)
        return np.where(ok, np.mean([_zscore(np.where(ok, p, 0.0), ok) for p in parts], axis=0), np.nan)


class RiskManaged2(RiskManaged):
    def __init__(self, inner, size_days=63, spread=False, exit_days=0, sleeves=1, combine="min", back_days=0,
                 breadth=False, committee=None, votes=False, name="Momentum v2", **kw):
        super().__init__(inner, sizing="invvol", name=name, **kw)
        self.size_days, self.spread, self.exit_days, self.sleeves = size_days, spread, exit_days, sleeves
        self.combine, self.back_days, self.breadth = combine, back_days, breadth
        self.part = [copy.deepcopy(inner) for _ in range(sleeves)] if sleeves > 1 else None
        if committee:                                        # every ranking gets its own part of the money
            self.part = [copy.deepcopy(m) for m in committee]
        self.stagger, self.votes = sleeves > 1, votes
        self.pw, self.week, self.waiting = None, 0, False

    def _size(self, v, w):
        if w.sum() == 0:
            return w
        r = _daily(v.close, self.size_days)
        vol = np.nanstd(r, axis=0)
        good = (w > 0) & np.isfinite(vol) & (vol > 0)
        if not good.any():
            return w
        x = np.where(w > 0, 1 / np.where(good, vol, np.nanmax(vol[good])), 0.0)
        idx = np.flatnonzero(good)
        if self.spread and len(idx) > 2:
            q = np.nan_to_num(_daily(v.close, 126)[:, idx])
            cor = np.corrcoef(q.T)
            x[idx] /= np.sqrt(np.clip((np.nansum(cor, 1) - 1) / (len(idx) - 1), 0.05, None))
        return cap_weights(x / x.sum() * w.sum(), self.cap)

    def _levels(self, v, full):
        out, facts = super()._levels(v, full)
        if self.votes:
            out = self._vote(v, full, out)
        if self.back_days and out.get("steps", 1.0) < 1 and len(self.nav) > self.back_days:
            if self.nav[-1] > np.mean(self.nav[-self.back_days:]):
                out["steps"] = STEPS[min(2, int(round(out["steps"] * 3)))]
        if self.breadth and "trend" in out:
            c = v.close[-self.trend_days:]
            ok = v.eligible & np.isfinite(c[-1]) & (np.isfinite(c).sum(0) > self.trend_days // 2)
            above = float((c[-1, ok] > np.nanmean(c[:, ok], axis=0)).mean()) if ok.any() else 1.0
            facts["shares_above_200d"] = above
            out["trend"] = float(np.clip(above / 0.5, 0.5, 1.0))
        if self.combine == "mean":
            e = float(np.mean(list(out.values())))
            out = {min(out, key=out.get): e}
        return out, facts

    def _vote(self, v, full, out):
        """The strictest-brake answer for memories of half, one and one and a half times the normal length."""
        ans = []
        for m in (0.5, 1.0, 1.5):
            e = [1.0]
            if full.sum() > 0:
                r = np.nan_to_num(_daily(v.close, min(int(126 * m), v.close.shape[0] - 1))) @ (full / full.sum())
                f = max(r[-int(21 * m):].std(ddof=1), r.std(ddof=1)) * np.sqrt(252)
                e.append(min(1.0, self.target / f) if f > 0 else 1.0)
            h = self.nav[-int(self.high_days * m):]
            d = h[-1] / max(h) - 1
            e.append(1.0 if d > -0.10 else (2 / 3 if d > -0.20 else 1 / 3))
            k = np.asarray(self.mkt[-int(self.trend_days * m):])
            e.append(1.0 if k[-1] >= k.mean() else 0.5)
            ans.append(min(e))
        return {min(out, key=out.get): float(np.mean(ans))}

    # ---- picks: one book, or several parts re-picked in turn
    def _pick(self, v):
        if self.part is None:
            return self._size(v, self.inner.weights(v))
        if self.pw is None or not self.stagger:
            self.pw = [self._size(v, p.weights(v)) for p in self.part]
        else:
            k = self.week % len(self.part)
            self.pw[k] = self._size(v, self.part[k].weights(v))
        self.week += 1
        return np.mean(self.pw, axis=0)

    def weights(self, v):
        last = self.at
        self._roll(v)
        if self.stagger:
            if self.pw is not None and last is not None:
                g = np.prod(1 + np.nan_to_num(_daily(v.close, v.i - last)), axis=0) if v.i > last else 1.0
                self.pw = [w * g / max((w * g).sum() + 1 - w.sum(), 1e-9) for w in self.pw]
            v = copy.copy(v)
            v.rebalance = True                               # every week-end one part is due
        new_pick = v.rebalance or self.full is None or (self.full.sum() == 0 and not self.waiting)
        if new_pick:
            self.full, self.waiting = self._pick(v), False
        out = np.zeros(v.n, bool)
        if self.exit_days and not new_pick:
            c = v.close[-self.exit_days:]
            held = self.full > 0
            with np.errstate(invalid="ignore"):
                out[held] = c[-1, held] < np.nanmean(c[:, held], axis=0)
            if out.any():
                self.full = np.where(out, 0.0, self.full)     # the money waits in cash until the next pick
                self.waiting = True
        lv, facts = self._levels(v, self.full)
        e = min(lv.values()) if lv else 1.0
        if not (new_pick or out.any() or abs(e - self.expo) > self.band):
            return None
        why = min(lv, key=lv.get) if lv and e < 1 else "none"
        act = "new picks" if new_pick else ("weak holding sold" if out.any() else ("cut risk" if e < self.expo else "add back"))
        self.log.append({"date": v.date, "action": act, "invested": e * self.full.sum(), "deciding_rule": why, **facts,
                         "names": int((self.full > 0).sum()), "reason": self._say(why, e, facts)})
        self.expo = e
        return self.full * e


def build(top=20, **o):
    """Version 1 plus the named changes. build() with no changes gives exactly version 1's account."""
    rank = {k: o.pop(k) for k in ("keep", "looks", "residual", "smooth", "near_high", "no_jumps", "weeks") if k in o}
    return RiskManaged2(Momentum2(o.pop("names", top), **rank), **o)


RANKINGS = {"steady rise": dict(), "own strength": dict(residual=True), "near its high": dict(near_high=True),
            "four look-backs": dict(looks=(63, 126, 189, 252))}


def version2(top=20):
    """The version adopted on 23 Dec 2026 (final/exam25.json): four rankings, each picks `top` shares with a quarter
    of the money, under version 1's sizing and brakes. Every number is frozen."""
    return build(top, committee=[Momentum2(top, **r) for r in RANKINGS.values()], name="Upgraded momentum")


def votes(panel, result, strategy):
    """What version 2 holds after its last decision and which rankings chose each share. Returns (table, votes)."""
    day = result.weights.index[-1]
    c = panel.close.to_numpy(float)[: panel.days.get_loc(day) + 1]
    n = np.sum([p.held for p in strategy.part], axis=0)
    w = result.weights.loc[day].to_numpy()
    r6, r12 = (c[-22] / c[-22 - k] - 1 if len(c) > 22 + k else np.full(c.shape[1], np.nan) for k in (126, 252))
    sd = np.nanstd(_daily(c, 252), axis=0) * np.sqrt(252)
    rows = []
    for a in sorted(np.flatnonzero(w > 0), key=lambda a: -w[a]):
        who = [k for k, p in zip(RANKINGS, strategy.part) if p.held[a]]
        rows.append({"asset": panel.assets[a], "weight": w[a], "votes": int(n[a]), "return_6m": r6[a], "return_12m": r12[a], "swing": sd[a],
                     "why": f"{n[a]} of {len(strategy.part)} rankings chose it ({', '.join(who)}): {r12[a]:+.0%} in 12 months, "
                            f"swings {sd[a]:.0%} a year."})
    return pd.DataFrame(rows).set_index("asset"), pd.Series(n, panel.assets)
