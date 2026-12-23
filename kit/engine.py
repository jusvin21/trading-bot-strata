"""
kit/engine.py - our own backtesting engine (the rules ban ready-made backtest libraries).

THE ONE RULE THAT KEEPS A BACKTEST HONEST: decide at a close, trade at the NEXT open.
On a signal day the strategy sees only prices up to and including that day's close (it gets a
"view" that physically cannot reach later rows). Its target weights are filled at the next day's
open, after paying:
    commission  a fraction of every rupee/dollar traded (each side)
    slippage    a fraction for trading a little worse than the open
    fixed       a flat fee per order (like India's DP charge)
Cash can earn interest. Long-only: weights are >= 0 and add up to at most 1 (the rest is cash).

CODING IDEAS: a dataclass for settings, a read-only view object, one loop over days with numpy
arrays inside (fast enough for 500 assets x 20 years), returning a result object.
STOCK IDEAS: lookahead bias, transaction costs, turnover, marking to market, delisted assets.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from kit.data import Panel


@dataclass
class Costs:
    """Everything a trade costs. Fractions are of the rupee value traded.
    Simple model: commission + slippage on both sides. Indian delivery model: Costs.india_delivery().
    impact: square-root market impact. Extra cost per order = impact x daily volatility x
            sqrt(shares traded / average daily volume) x value. Big orders in thin stocks pay much more.
            ~0.5-1.0 is typical in studies; 0 switches it off."""
    commission: float = 0.001      # 0.10% of traded value, each side
    slippage: float = 0.0005       # 0.05% worse than the open
    fixed: float = 0.0             # flat fee per order
    cash_rate: float = 0.0         # yearly interest on idle cash
    buy_tax: float = 0.0           # extra fraction on buys only (stamp duty, STT on buys)
    sell_tax: float = 0.0          # extra fraction on sells only (STT on sells)
    fixed_sell: float = 0.0        # flat fee per stock sold (India: the DP charge)
    impact: float = 0.0            # square-root market impact coefficient

    @classmethod
    def india_delivery(cls, slippage=0.0005, impact=0.0):
        """NSE delivery (CNC) trades at a zero-brokerage broker. Rates as in our config.py (Dec 2026):
        STT 0.1% each side, stamp duty 0.015% on buys, NSE charge 0.00297% and SEBI fee 0.0001%
        each side (both plus 18% GST), DP charge Rs 15.93 per stock per sell day."""
        exch = (0.0000297 + 0.000001) * 1.18
        return cls(commission=exch, slippage=slippage, buy_tax=0.001 + 0.00015, sell_tax=0.001,
                   fixed_sell=15.93, impact=impact)

    def fees(self, delta: np.ndarray, d_shares: np.ndarray | None = None, adv=None, sigma=None) -> np.ndarray:
        """Cost of each order (array), given rupee deltas (+ buy, - sell)."""
        buy, sell = np.clip(delta, 0, None), np.clip(-delta, 0, None)
        traded = buy + sell
        f = (traded * (self.commission + self.slippage) + buy * self.buy_tax + sell * self.sell_tax
             + self.fixed * (traded > 0) + self.fixed_sell * (sell > 0))
        if self.impact and d_shares is not None and adv is not None and sigma is not None:
            with np.errstate(invalid="ignore", divide="ignore"):
                part = np.sqrt(np.abs(d_shares) / adv)
            f = f + np.nan_to_num(self.impact * sigma * part * traded)
        return f

    def describe(self):
        out = f"commission {self.commission:.4%} + slippage {self.slippage:.3%} per side"
        if self.buy_tax or self.sell_tax:
            out += f", taxes {self.buy_tax:.3%} on buys / {self.sell_tax:.3%} on sells"
        if self.fixed:
            out += f", {self.fixed:g} per order"
        if self.fixed_sell:
            out += f", {self.fixed_sell:g} per stock sold"
        if self.impact:
            out += f", square-root impact x{self.impact:g}"
        if self.cash_rate:
            out += f", cash earns {self.cash_rate:.1%}"
        return out


class View:
    """What a strategy may see on a signal day: rows 0..i only (numpy views, no copies)."""

    def __init__(self, p: Panel, i: int, arrays: dict, rebalance: bool = True):
        self.i = i
        self.rebalance = rebalance       # False on in-between checks (freq "WM"): adjust risk, do not re-pick
        self.date = p.days[i]
        self.assets = p.assets
        self.close = arrays["close"][: i + 1]
        self.open = arrays["open"][: i + 1]
        self.volume = None if arrays["volume"] is None else arrays["volume"][: i + 1]
        self.n = self.close.shape[1]
        alive = np.isfinite(self.close[-1])
        self.eligible = alive if arrays.get("universe") is None else alive & arrays["universe"][i]


def signal_days(days: pd.DatetimeIndex, freq: str) -> np.ndarray:
    """True on the last trading day of each period: 'D' daily, 'W' weekly, 'M' monthly, 'Q' quarterly.
    'WM' = every week-end AND every month-end: pick monthly, check the risk weekly (see kit/risk.py)."""
    if freq == "WM":
        return signal_days(days, "W") | signal_days(days, "M")
    if freq == "D":
        return np.ones(len(days), bool)
    key = {"W": days.to_period("W"), "M": days.to_period("M"), "Q": days.to_period("Q")}[freq]
    k = np.asarray(key.astype(str))
    out = np.zeros(len(days), bool)
    out[:-1] = k[:-1] != k[1:]
    out[-1] = True
    return out


@dataclass
class Result:
    name: str
    equity: pd.Series
    weights: pd.DataFrame                 # target weights decided on each signal day
    costs_paid: pd.Series                 # per day
    traded: pd.Series                     # value traded per day
    exposure: pd.Series                   # share of equity in assets at each close
    notes: list = field(default_factory=list)
    shortfall: pd.Series | None = None    # value we wanted to trade but could not (volume cap)

    @property
    def returns(self) -> pd.Series:
        return self.equity.pct_change().fillna(0.0)


def backtest(p: Panel, strategy, capital: float = 1_000_000.0, costs: Costs = Costs(), freq: str = "M",
             start=None, end=None, warmup: int = 0, name: str | None = None,
             whole_shares: bool = False, max_volume: float | None = None, adv_days: int = 20) -> Result:
    """Run `strategy` (an object with .weights(view) -> array of n weights) over the panel.
    start/end limit the trading window; data before `start` is still visible as history.
    warmup: first signal only once this many rows of history exist.
    whole_shares: buy/sell whole shares only (a small account cannot buy 0.3 of a share).
    max_volume: trade at most this fraction of a stock's average daily volume per order
                (e.g. 0.05 = 5%); the rest of the order is simply not filled.
    Average volume and volatility come from the `adv_days` days up to the SIGNAL close (no lookahead)."""
    days = p.days
    close = p.close.to_numpy(float)
    opn = p.open.to_numpy(float)
    arrays = {"close": close, "open": opn, "volume": None if p.volume is None else p.volume.to_numpy(float),
              "universe": None if p.universe is None else p.universe.to_numpy(bool)}
    last_close = pd.DataFrame(close).ffill().to_numpy()
    need_vol = bool(max_volume) or bool(costs.impact)
    if need_vol and p.volume is None:
        raise ValueError("max_volume / impact need volume data, and this panel has none")
    if need_vol:
        adv_all = p.volume.rolling(adv_days, min_periods=5).mean().to_numpy(float)
        sig_all = p.close.pct_change(fill_method=None).rolling(adv_days, min_periods=5).std().to_numpy(float)
    lo = 0 if start is None else int(days.searchsorted(pd.Timestamp(start)))
    hi = len(days) if end is None else int(days.searchsorted(pd.Timestamp(end), side="right"))
    sig = signal_days(days, freq)
    major = signal_days(days, "M") if freq == "WM" else sig.copy()
    first = max(lo, warmup)
    if first < hi:
        sig[first] = major[first] = True      # enter on day one of the window, not at the first month-end
    n = close.shape[1]
    shares = np.zeros(n)
    cash = float(capital)
    pending = None
    eq, cst, trd, expo, wlog, sht = [], [], [], [], {}, []
    daily_rate = (1 + costs.cash_rate) ** (1 / 252) - 1
    for i in range(lo, hi):
        cost_today = traded_today = 0.0
        short_today = 0.0
        if pending is not None:
            prev = np.nan_to_num(last_close[i - 1]) if i > 0 else np.zeros(n)
            px = np.where(np.isfinite(opn[i]), opn[i], np.nan)
            ok = np.isfinite(px) & (px > 0)                               # tradable at this open
            spx = np.where(ok, px, 1.0)
            hold_val = shares * np.where(ok, px, prev)                      # untradable: last close
            equity_open = cash + hold_val.sum()
            adv = sigma = None
            if need_vol:
                adv, sigma = pend_adv, pend_sig
            lim = None
            if max_volume:
                lim = np.where(np.isfinite(adv) & (adv > 0), max_volume * adv, 0.0)   # unknown volume: no trade

            def plan(budget, buy_scale=1.0):
                want = np.where(ok, (pending * budget - hold_val) / spx, 0.0)      # shares to trade
                want = np.where(want > 0, want * buy_scale, want)
                if whole_shares:
                    want = np.where(want > 0, np.floor(want + 1e-9), -np.floor(-want + 1e-9))
                d = want if lim is None else np.clip(want, -lim, lim)
                if whole_shares and lim is not None:
                    d = np.where(d > 0, np.floor(d), -np.floor(-d))
                d[np.abs(d * spx) < 1e-9 * max(equity_open, 1)] = 0.0
                dv = d * spx
                fee = costs.fees(dv, d, adv, sigma)
                return d, dv, fee, float(np.abs((want - d) * spx).sum())

            budget = equity_open
            for _ in range(4):            # leave room for the fees, so cash never goes below zero
                d_sh, delta, fee, short_today = plan(budget)
                budget = equity_open - fee.sum() * float(pending.sum())
            scale = 1.0
            for _ in range(20):           # a capped sell can leave too little cash for the buys: shrink buys
                left = cash - delta.sum() - fee.sum()
                buys = delta[delta > 0].sum()
                if left >= -1e-6 * max(equity_open, 1) or buys <= 0:
                    break
                scale *= max(0.0, 1 - (-left) * 1.01 / buys)
                d_sh, delta, fee, short_today = plan(budget, scale)
            traded_today = float(np.abs(delta).sum())
            cost_today = float(fee.sum())
            shares = shares + d_sh
            cash -= delta.sum() + cost_today
            pending = None
        mark = np.where(np.isfinite(close[i]), close[i], last_close[i])
        held = np.nansum(shares * np.nan_to_num(mark))
        cash *= 1 + daily_rate
        e = cash + held
        eq.append(e)
        cst.append(cost_today)
        trd.append(traded_today)
        sht.append(short_today)
        expo.append(held / e if e else 0.0)
        if sig[i] and i >= warmup and i < hi - 1:
            raw = strategy.weights(View(p, i, arrays, bool(major[i])))
            if raw is None:                                   # None = "keep what I hold, no trade"
                continue
            w = np.asarray(raw, float)
            if w.shape != (n,):
                raise ValueError(f"{name or strategy}: weights must have {n} entries, got {w.shape}")
            w = np.where(np.isfinite(w) & np.isfinite(close[i]), np.clip(w, 0, None), 0.0)
            s = w.sum()
            if s > 1:
                w = w / s
            pending = w
            if need_vol:
                pend_adv, pend_sig = adv_all[i], sig_all[i]
            wlog[days[i]] = w
    idx = days[lo:hi]
    return Result(name or getattr(strategy, "name", type(strategy).__name__),
                  pd.Series(eq, idx), pd.DataFrame.from_dict(wlog, orient="index", columns=p.assets),
                  pd.Series(cst, idx), pd.Series(trd, idx), pd.Series(expo, idx), list(p.notes), pd.Series(sht, idx))
