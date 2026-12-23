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
    name = "Buy and hold"

    def __init__(self):
        self.w = None

    def weights(self, v):
        if self.w is None:                         # decided once, on the first signal day
            a = _alive(v)
            self.w = a / max(a.sum(), 1)
            return self.w
        return None                                # never trade again (engine: None = no change)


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
