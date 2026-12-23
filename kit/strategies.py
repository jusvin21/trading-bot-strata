"""
kit/strategies.py - a small library of rules from published research, with settings FIXED in advance.

Every rule returns target weights from a View (prices up to the signal close only).
None of the numbers below were tuned on the competition data; they are the textbook values.
That is the point: on the day the data arrives we choose which rules to test BEFORE looking,
and the exam (exam.py) charges us for every rule we try.

  BuyAndHold     the benchmark: equal money in every asset on day one, never touched again
  EqualWeight    equal money in every asset, rebalanced each period
  Trend          hold an asset only while its close is above its 200-day average (Faber, 2007)
  TSMomentum     hold an asset only if its return from 12 months to 1 month ago is positive
                 (time-series momentum: Moskowitz, Ooi & Pedersen, 2012)
  XSMomentum     hold the top-k assets by 12-1 return (cross-sectional momentum: Jegadeesh & Titman, 1993)
  InverseVol     weights proportional to 1 / volatility, so calm and wild assets carry similar risk
  VolTarget      wraps any rule: invest only min(1, target / forecast volatility) of the money
                 (Moreira & Muir, 2017; Barroso & Santa-Clara, 2015; our day-17 mom_volt)

CODING IDEAS: classes with one method, composition (a wrapper strategy), numpy on views.
STOCK IDEAS: trend following, momentum (time-series vs cross-sectional), risk parity, volatility targeting.
"""
from __future__ import annotations

import numpy as np


def _ret(close, a, b):
    """Return from a trading days ago to b trading days ago, per asset (NaN if not enough history)."""
    if close.shape[0] <= a:
        return np.full(close.shape[1], np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        return close[-1 - b] / close[-1 - a] - 1


def _daily(close, days):
    seg = close[-days - 1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        return seg[1:] / seg[:-1] - 1


def _alive(v):
    """Assets that may be bought today: priced today and (if the panel has one) on the universe list."""
    return v.eligible


class BuyAndHold:
    """Buys every asset once, the same money in each, and never trades again. An asset that had no price on the first day (a holiday row, a halt)
    is bought at the next chance: otherwise the benchmark sits in cash for years and every strategy looks better than it is."""
    name = "Buy and hold"

    def __init__(self, tries=12):
        self.w, self.tries = None, tries

    def weights(self, v):
        if self.w is None:                         # decided once, on the first signal day
            a = _alive(v)
            self.w, self.at = a / max(a.sum(), 1), v.i
            self.paid = np.full(v.n, np.nan)
            return self.w
        if self.tries == 0:
            return None                            # never trade again (engine: None = no change)
        o = v.open[self.at + 1]                    # the open at which the last order was filled, or not
        new = (self.w > 0) & ~np.isfinite(self.paid) & np.isfinite(o) & (o > 0)
        self.paid[new] = o[new]
        have, now = np.isfinite(self.paid), np.isfinite(v.close[-1])
        late = (self.w > 0) & ~have
        self.tries = self.tries - 1 if late.any() else 0
        if self.tries == 0 or not (late & now).any() or not now[have].all():
            return None
        self.at = v.i
        worth = np.where(have, self.w * v.close[-1] / np.where(have, self.paid, 1), self.w)
        return worth / worth.sum()                 # what we hold stays as it is, the late ones get the cash that waits for them


class EqualWeight:
    name = "Equal weight, rebalanced"

    def weights(self, v):
        a = _alive(v)
        return a / max(a.sum(), 1)


class Trend:
    def __init__(self, days=200):
        self.days, self.name = days, f"Trend (above {days}-day average)"

    def weights(self, v):
        c = v.close
        if c.shape[0] < self.days:
            return np.zeros(v.n)
        sma = np.nanmean(c[-self.days:], axis=0)
        on = _alive(v) & (c[-1] > sma)
        return on / max(on.sum(), 1) if v.n > 1 else on.astype(float)


class TSMomentum:
    def __init__(self, lookback=252, skip=21):
        self.lb, self.skip, self.name = lookback, skip, "Time-series momentum 12-1"

    def weights(self, v):
        r = _ret(v.close, self.lb, self.skip)
        on = _alive(v) & np.isfinite(r) & (r > 0)
        return on / max(on.sum(), 1) if v.n > 1 else on.astype(float)


class XSMomentum:
    def __init__(self, top=None, lookback=252, skip=21):
        self.top, self.lb, self.skip = top, lookback, skip
        self.name = "Cross-sectional momentum 12-1" + (f" (top {top})" if top else " (top 20%)")

    def weights(self, v):
        r = _ret(v.close, self.lb, self.skip)
        ok = _alive(v) & np.isfinite(r)
        k = self.top or max(1, int(round(ok.sum() * 0.2)))
        if ok.sum() == 0:
            return np.zeros(v.n)
        best = np.argsort(-np.where(ok, r, -np.inf), kind="stable")[:k]
        w = np.zeros(v.n)
        w[best[ok[best]]] = 1.0
        return w / max(w.sum(), 1)


class InverseVol:
    def __init__(self, days=63):
        self.days, self.name = days, "Inverse volatility"

    def weights(self, v):
        if v.close.shape[0] <= self.days:
            return np.zeros(v.n)
        vol = np.nanstd(_daily(v.close, self.days), axis=0)
        ok = _alive(v) & np.isfinite(vol) & (vol > 0)
        w = np.where(ok, 1 / np.where(ok, vol, 1), 0)
        return w / max(w.sum(), 1e-12)


class VolTarget:
    """Wrap any rule: same picks, but only min(1, target / forecast vol) of the money is invested.
    Forecast = volatility of the proposed portfolio over the last `days` trading days."""

    def __init__(self, inner, target=0.15, days=126):
        self.inner, self.target, self.days = inner, target, days
        self.name = f"{inner.name} + risk sizing ({target:.0%} target)"

    def weights(self, v):
        w = self.inner.weights(v)
        if w is None or v.close.shape[0] <= self.days or w.sum() == 0:
            return w
        r = np.nan_to_num(_daily(v.close, self.days))
        port = r @ (w / w.sum())
        vol = float(np.std(port, ddof=1) * np.sqrt(252))
        scale = min(1.0, self.target / vol) if vol > 0 else 1.0
        return w * scale


LIBRARY = {
    "equal": EqualWeight,
    "trend": Trend,
    "tsmom": TSMomentum,
    "xsmom": XSMomentum,
    "invvol": InverseVol,
}
