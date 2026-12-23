"""
kit/library.py - nineteen different ways to run money, each from published research, all behind one switch:

    strategy, freq = make({"kind": "calm winners", "top": 50, "brakes": True}, calendar)

SLOW PICKERS (choose shares once a month)
  momentum       biggest rise from 12 months to 1 month ago                       Jegadeesh, Titman 1993
  near its high  price closest to its own one-year high                           George, Hwang 2004
  calm           smallest daily swings over a year                                Blitz, van Vliet 2007
  low beta       moves least with the average share                               Frazzini, Pedersen 2014
  calm winners   momentum, but only among the calmer half of the shares           Blitz, van Vliet 2018
  old losers     worst return from 5 years to 1 year ago                          De Bondt, Thaler 1985
  same month     did well in this calendar month in the last 5 years              Heston, Sadka 2008
  no lottery     smallest best-day of the last month                              Bali, Cakici, Whitelaw 2011
  month losers   worst return of the last month                                   Jegadeesh 1990
  learner        a small model (ridge) that learns each year from past years how to mix ten clues
                                                                                  after Gu, Kelly, Xiu 2020
  version 2      our bot (kit/risk2.py), frozen
FAST PICKERS
  week losers    worst return of the last 5 days, changed weekly                  Lehmann 1990
  dips           above the 200-day average but sharply down for 2 days; sold on the bounce
                                                                                  Connors, Alvarez 2008
  breakout       buy at a new 100-day high, sell at a new 50-day low              Donchian; the "Turtles"
TIMING (all shares or cash)
  trend switch   all shares while their average is above its 200-day average      Faber 2007
  share trend    each share only while its own 12-1 return is positive            Moskowitz, Ooi, Pedersen 2012
  calm market    less money in shares when the market swings more                 Moreira, Muir 2017
  turn of month  in shares only from the last day of a month to the third day of the next
                                                                                  Lakonishok, Smidt 1988
  sell in May    in shares only from November to April                            Bouman, Jacobsen 2002
  market         the yardstick: all shares, equal money, topped up monthly

Every score looks only at closes up to today. CODING IDEAS: one registry, small score functions, state for the daily
rules. STOCK IDEAS: factors, reversal, seasonality, trend following, market timing, learning to rank.
"""
from __future__ import annotations

import numpy as np

from kit.risk import Momentum, RiskManaged
from kit.risk2 import version2
from kit.strategies import EqualWeight, _daily


# ---------------------------------------------------------------- scores: closes in, one number per share out (high = buy)
def _r(c, a, b=0):
    if c.shape[0] <= a:
        return np.full(c.shape[1], np.nan)
    return c[-1 - b] / c[-1 - a] - 1


def _swing(c, days=252):
    r = _daily(c, min(days, c.shape[0] - 1))
    enough = np.isfinite(r).sum(0) >= 0.8 * days
    return np.where(enough, np.nanstd(r, axis=0), np.nan)


def _beta(c, elig, days=252):
    r = _daily(c, min(days, c.shape[0] - 1))
    m = np.nanmean(np.where(elig, r, np.nan), axis=1)
    m = np.nan_to_num(m - np.nanmean(m))
    enough = np.isfinite(r).sum(0) >= 0.8 * days
    return np.where(enough, np.nan_to_num(r).T @ m / (m ** 2).sum(), np.nan)


def _same_month(c, years=5):
    rows = [_r(c, 252 * k, 252 * k - 21) for k in range(1, years + 1) if c.shape[0] > 252 * k]
    if len(rows) < 3:
        return np.full(c.shape[1], np.nan)
    rows = np.array(rows)
    return np.where(np.isfinite(rows).sum(0) >= 3, np.nanmean(rows, axis=0), np.nan)


def _calm_winner(c, elig, share=0.5, look=252):
    v = np.where(elig, _swing(c), np.nan)
    if np.isfinite(v).sum() < 4:
        return np.full(c.shape[1], np.nan)
    return np.where(v <= np.nanquantile(v, share), _r(c, look, 21), np.nan)


SCORES = {
    "momentum": lambda c, e, look=252: _r(c, look, 21),
    "near its high": lambda c, e, look=252: c[-1] / np.nanmax(c[-look:], axis=0) if c.shape[0] >= look else np.full(c.shape[1], np.nan),
    "calm": lambda c, e, look=252: -_swing(c, look),
    "low beta": lambda c, e, look=252: -_beta(c, e, look),
    "calm winners": lambda c, e, look=252: _calm_winner(c, e, look=look),
    "old losers": lambda c, e, look=1260: -_r(c, look, 252),
    "same month": lambda c, e, look=5: _same_month(c, look),
    "no lottery": lambda c, e, look=21: -np.max(_daily(c, look), axis=0),
    "month losers": lambda c, e, look=21: -_r(c, look),
    "week losers": lambda c, e, look=5: -_r(c, look),
}


class Pick(Momentum):
    """The `top` shares by any score above, equal money each, with the rank buffer of kit/risk.py."""

    def __init__(self, kind, top=50, keep=1.0, look=None):
        super().__init__(top, keep=keep)
        self.name, self.fn, self.kw = kind, SCORES[kind], {} if look is None else {"look": look}

    def scores(self, v):
        with np.errstate(all="ignore"):
            return self.fn(v.close, v.eligible, **self.kw)


def _ranks(x, ok):
    """Position among the shares that count, from -0.5 (worst) to +0.5 (best); unknown = 0 (middle)."""
    out, ok = np.zeros(len(x)), ok & np.isfinite(x)
    n = ok.sum()
    if n > 1:
        out[ok] = np.argsort(np.argsort(x[ok], kind="stable"), kind="stable") / (n - 1) - 0.5
    return out


class Learner(Momentum):
    """Once a year, fit a straight-line model on past months: which clues ranked next month's winners? Then use it for a
    year. `universe` is the point-in-time list; only its rows up to today are read. Penalty and window are fixed."""
    CLUES = ("momentum", "near its high", "calm", "low beta", "old losers", "same month", "no lottery", "month losers", "week losers")

    def __init__(self, universe, top=50, keep=1.0, months=120, least=36, penalty=0.1):
        super().__init__(top, keep=keep)
        self.name, self.uni, self.months, self.least, self.penalty = "learner", universe, months, least, penalty
        self.memo, self.coef, self.age, self.history = {}, None, 0, []

    def _x(self, c, i):
        if i not in self.memo:
            c = c[: i + 1]
            elig = self.uni[i] & np.isfinite(c[-1])
            with np.errstate(all="ignore"):
                f = [SCORES[k](c, elig) for k in self.CLUES] + [_r(c, 126, 21)]
            self.memo[i] = np.column_stack([_ranks(x, elig) for x in f])
        return self.memo[i]

    def _fit(self, v):
        X, Y = [], []
        for j in range(1, self.months + 1):
            i = v.i - 21 * j
            if i < 252:
                break
            a, b = v.close[i], v.close[i + 21]
            ok = self.uni[i] & np.isfinite(a) & np.isfinite(b)
            if ok.sum() < 20:
                continue
            with np.errstate(all="ignore"):
                y = b / a - 1
            X.append(self._x(v.close, i)[ok])
            Y.append(_ranks(y, ok)[ok])
        if len(X) < self.least:
            return None
        X, Y = np.concatenate(X), np.concatenate(Y)
        return np.linalg.solve(X.T @ X + self.penalty * np.trace(X.T @ X) / X.shape[1] * np.eye(X.shape[1]), X.T @ Y)

    def scores(self, v):
        if self.coef is None or self.age >= 12:
            self.coef, self.age = self._fit(v), 0
            self.memo = {i: x for i, x in self.memo.items() if i > v.i - 21 * (self.months + 13)}
            if self.coef is not None:
                self.history.append((v.date, self.coef))
        self.age += 1
        if self.coef is None:
            return np.full(v.n, np.nan)
        return np.where(v.eligible, self._x(v.close, v.i) @ self.coef, np.nan)


# ---------------------------------------------------------------- rules that watch every day
class _Slots:
    """`slots` equal places. A holding keeps its place until its own exit; only entries and exits trade."""

    def __init__(self, slots):
        self.slots, self.w, self.at = slots, None, None

    def weights(self, v):
        c = v.close
        if self.w is None:
            self.w = np.zeros(v.n)
        elif self.w.any():
            with np.errstate(all="ignore"):
                g = np.nan_to_num(c[-1] / c[self.at], nan=1.0)
            self.w = self.w * g / (self.w @ g + 1 - self.w.sum())
        self.at = v.i
        sell = (self.w > 0) & (self.exits(v) | ~np.isfinite(c[-1]) | ~v.eligible)
        w = np.where(sell, 0.0, self.w)
        free = self.slots - int((w > 0).sum())
        s = np.where(v.eligible & (w == 0) & ~sell, self.entries(v), np.nan)
        order = np.argsort(-np.where(np.isfinite(s), s, -np.inf), kind="stable")[: min(max(free, 0), int(np.isfinite(s).sum()))]
        if not sell.any() and not len(order):
            return None
        if len(order):
            w[order] = min(1 / self.slots, max(1 - w.sum(), 0) / len(order))
        self.w = w
        return w


class Dips(_Slots):
    name = "dips"

    def __init__(self, slots=20, below=10.0, trend=200, leave=5):
        super().__init__(slots)
        self.below, self.trend, self.leave = below, trend, leave

    @staticmethod
    def rsi2(c):
        d = np.diff(c[-31:], axis=0)
        up = dn = np.zeros(c.shape[1])
        for x in d:                                         # Wilder's smoothing with a memory of 2 days
            up, dn = (up + np.clip(x, 0, None)) / 2, (dn + np.clip(-x, 0, None)) / 2
        with np.errstate(all="ignore"):
            return 100 * up / (up + dn)

    def exits(self, v):
        with np.errstate(all="ignore"):
            return v.close[-1] > v.close[-self.leave:].mean(0)

    def entries(self, v):
        c = v.close
        if c.shape[0] < self.trend:
            return np.full(v.n, np.nan)
        with np.errstate(all="ignore"):
            r = self.rsi2(c)
            return np.where((c[-1] > c[-self.trend:].mean(0)) & (r < self.below), -r, np.nan)


class Breakout(_Slots):
    name = "breakout"

    def __init__(self, slots=50, high=100, low=50):
        super().__init__(slots)
        self.high, self.low = high, low

    def exits(self, v):
        with np.errstate(all="ignore"):
            return v.close[-1] <= v.close[-self.low - 1:-1].min(0)

    def entries(self, v):
        c = v.close
        if c.shape[0] <= 252:
            return np.full(v.n, np.nan)
        with np.errstate(all="ignore"):
            return np.where(c[-1] >= c[-self.high - 1:-1].max(0), _r(c, 252, 21), np.nan)


# ---------------------------------------------------------------- timing rules
class Timed(RiskManaged):
    """All shares, equal money, but only as much as the rule allows."""

    def __init__(self, rule, days=200, target=0.15):
        super().__init__(EqualWeight(), (rule,), target=target, trend_days=days, band=0.0,
                         name={"trend": "trend switch", "vol": "calm market"}[rule])

    def _levels(self, v, full):
        out, facts = super()._levels(v, full)
        if "trend" in out:
            out["trend"] = 1.0 if out["trend"] == 1.0 else 0.0
        return out, facts


class ShareTrend:
    name = "share trend"

    def __init__(self, look=252):
        self.look = look

    def weights(self, v):
        with np.errstate(all="ignore"):
            on = v.eligible & (_r(v.close, self.look, 21) > 0)
        return on / max(v.eligible.sum(), 1)


class Calendar:
    """In shares only on chosen days. The list of trading DATES is known in advance (exchanges publish it); prices are not.
    An order given at one close is filled at the next close, so today's decision sets what we hold two days from now."""

    def __init__(self, kind, days, after=3):
        self.name = kind
        m = np.asarray(days.month)
        if kind == "sell in May":
            on = np.isin(m, (11, 12, 1, 2, 3, 4))
        else:
            k = np.asarray(days.to_period("M").astype(str))
            last = np.r_[k[:-1] != k[1:], False]            # last trading day of a month
            on = last.copy()
            for j in range(1, after + 1):
                on[j:] |= last[:-j]
        self.plan = np.r_[on[2:], [False, False]]
        k = np.asarray(days.to_period("M").astype(str))
        self.month_end = np.r_[k[:-1] != k[1:], False]
        self.now = None

    def weights(self, v):
        x = bool(self.plan[v.i])
        if x == self.now and not (x and self.name == "sell in May" and self.month_end[v.i]):
            return None
        self.now = x
        return v.eligible / max(v.eligible.sum(), 1) if x else np.zeros(v.n)


KINDS = list(SCORES) + ["learner", "version 2", "dips", "breakout", "trend switch", "share trend", "calm market",
                        "turn of month", "sell in May", "market"]
DAILY = ("dips", "breakout", "turn of month", "sell in May")      # no month-end luck: these run on the real calendar only


def make(spec, panel):
    """spec: {"kind": ..., and optional "top", "keep", "look", "brakes", "calm_sizes", other numbers of that rule}."""
    s = dict(spec)
    kind, brakes, calm = s.pop("kind"), s.pop("brakes", False), s.pop("calm_sizes", False)
    if kind == "version 2":
        return version2(s.pop("top", 20)), "WM"
    if kind == "market" and not brakes:
        return EqualWeight(), "M"
    if kind == "dips":
        return Dips(**s), "D"
    if kind == "breakout":
        return Breakout(**s), "D"
    if kind in ("turn of month", "sell in May"):
        return Calendar(kind, panel.days, **s), "D"
    if kind == "trend switch":
        return Timed("trend", **s), "M"
    if kind == "calm market":
        return Timed("vol", **s), "M"
    if kind == "market":
        inner = EqualWeight()                               # all shares with the brakes: what do the brakes do alone?
    elif kind == "share trend":
        inner = ShareTrend(**s)
    elif kind == "learner":
        inner = Learner(panel.universe.to_numpy(bool), **s)
    else:
        inner = Pick(kind, **s)
    freq = "W" if kind == "week losers" else "M"
    if brakes or calm:
        inner = RiskManaged(inner, ("vol", "steps", "trend") if brakes else (), sizing="invvol" if calm else "equal", name=kind)
        freq = "W" if kind == "week losers" else "WM"
    return inner, freq
