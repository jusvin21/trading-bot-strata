"""
bot/backtest.py - replay history day by day through the paper broker.

Timeline for every trading day d (this order is what prevents cheating):
  1. Orders placed yesterday fill at today's OPEN (sells first, so their cash funds buys).
  2. Account is valued at today's CLOSE (mark-to-market).
  3. Exits: stocks whose signal turned off get a sell order for tomorrow.
  4. Risk: trailing stop-losses are raised under every remaining position.
  5. Entries: if the circuit breaker allows, buy the best-ranked new signals.
A decision made with day d's close can never trade at day d's prices.

The same Engine runs backtests AND live paper trading (bot/live.py), so the live
bot behaves exactly like the tested one.

CODING IDEAS: a class that keeps state between days (Engine), precomputing then
looking up by date, dataclass results. STOCK IDEAS: portfolio of many stocks,
position sizing, max positions, trailing stops.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

import config
from bot.broker import PaperBroker
from bot.data_layer import get_universe, load
from bot.risk import RiskManager


@dataclass
class BacktestResult:
    strategy: str
    start: pd.Timestamp
    end: pd.Timestamp
    equity: pd.Series            # account value at each close
    round_trips: pd.DataFrame    # one row per closed trade
    journal: pd.DataFrame        # every fill
    broker: PaperBroker


def load_universe(include_holdout: bool = False) -> dict[str, pd.DataFrame]:
    """Load every saved stock (minus EXCLUDE). Cuts off the holdout unless unlocked."""
    data = {}
    for sym in get_universe():
        if sym in config.EXCLUDE:
            continue
        df = load(sym)
        if df.empty:
            continue
        if not include_holdout:
            df = df[df.index < config.HOLDOUT_START]
        data[sym] = df
    return data


def load_benchmark(include_holdout: bool = False) -> pd.Series:
    df = load(config.BENCHMARK)
    if not include_holdout:
        df = df[df.index < config.HOLDOUT_START]
    return df["Close"]


class Engine:
    def __init__(self, strategy, data, broker=None, risk=None,
                 max_positions: int = config.MAX_POSITIONS):
        self.strategy, self.data = strategy, data
        self.broker = broker or PaperBroker()
        self.risk = risk or RiskManager()
        self.max_positions = max_positions
        # Precompute once per stock; each value uses only past candles (lookahead tests).
        self.sig = {s: strategy.signals(df) for s, df in data.items()}
        self.scr = {s: strategy.score(df) for s, df in data.items()}
        self.atr = {s: strategy.atr(df) for s, df in data.items()}
        self.last_close: dict[str, float] = {}
        self.decisions: list[dict] = []      # what the bot decided, and why (for reports)

    def step(self, d) -> None:
        b, data = self.broker, self.data
        self.decisions = []

        # 1. fill yesterday's orders at today's open
        selling = {o.symbol for o in b.open_orders() if o.side == "SELL"}
        for s in sorted(data, key=lambda x: x not in selling):
            df = data[s]
            if d in df.index:
                c = df.loc[d]
                for f in b.process_candle(s, d, c["Open"], c["High"], c["Low"], c["Close"]):
                    self.decisions.append({"symbol": s, "action": f"FILLED {f['side']}",
                                           "detail": f"{f['qty']} @ Rs {f['price']:,.2f} ({f['reason']})"})
                self.last_close[s] = c["Close"]

        # 2. value the account at today's close
        equity = b.mark_to_market(d, self.last_close)
        today = {s: self.sig[s].get(d) for s in data if d in data[s].index}

        # 3. exits
        for s, pos in list(b.positions.items()):
            if today.get(s) == 0 and not any(o.kind == "MARKET" for o in b.open_orders(s)):
                for o in b.open_orders(s):
                    b.cancel(o.id)                      # drop the stop-loss, we're exiting anyway
                b.place_order(s, "SELL", pos.qty, reason="trend exit signal", time=d)
                self.decisions.append({"symbol": s, "action": "SELL tomorrow",
                                       "detail": "trend exit signal"})

        # 4. trailing stop-losses under every remaining position
        for s, pos in b.positions.items():
            if any(o.kind == "MARKET" for o in b.open_orders(s)) or s not in today:
                continue
            new = self.risk.stop_price(self.last_close[s], self.atr[s].get(d))
            if new is None:
                continue
            stops = [o for o in b.open_orders(s) if o.kind == "STOP"]
            if not stops or new > stops[0].price:
                for o in stops:
                    b.cancel(o.id)
                b.place_order(s, "SELL", pos.qty, kind="STOP", price=new,
                              reason=f"trailing stop {self.risk.atr_stop:g} ATR", time=d)

        # 5. entries
        if not self.risk.allow_entries(equity):
            self.decisions.append({"symbol": "-", "action": "NO NEW TRADES",
                                   "detail": "circuit breaker: account is too far below its peak"})
            return
        slots = self.max_positions - len(b.positions) - len(
            [o for o in b.open_orders() if o.side == "BUY"])
        if slots <= 0:
            return
        candidates = [s for s, v in today.items()
                      if v == 1 and s not in b.positions and not b.open_orders(s)]
        candidates.sort(key=lambda s: self.scr[s].get(d, float("-inf")), reverse=True)
        cash_left = b.cash * 0.98
        for s in candidates[:slots]:
            px = self.last_close[s]
            qty = self.risk.size(equity, cash_left, px, self.atr[s].get(d), self.max_positions)
            if qty >= 1:
                b.place_order(s, "BUY", qty, reason=f"{self.strategy.describe()} entry", time=d)
                cash_left -= qty * px
                self.decisions.append({"symbol": s, "action": "BUY tomorrow",
                                       "detail": f"{qty} shares, rank score "
                                                 f"{self.scr[s].get(d, 0):+.2f}"})


def run_backtest(strategy, data: dict[str, pd.DataFrame], start=None, end=None,
                 capital: float = config.STARTING_CAPITAL,
                 max_positions: int = config.MAX_POSITIONS,
                 risk: RiskManager | None = None) -> BacktestResult:
    eng = Engine(strategy, data, PaperBroker(capital), risk or RiskManager(), max_positions)
    dates = sorted(set().union(*[df.index for df in data.values()]))
    dates = [d for d in dates if (start is None or d >= pd.Timestamp(start))
             and (end is None or d < pd.Timestamp(end))]
    for d in dates:
        eng.step(d)
    b = eng.broker
    eq = pd.Series({r["time"]: r["equity"] for r in b.equity_curve}, name="equity")
    return BacktestResult(strategy.describe(), dates[0], dates[-1], eq,
                          pd.DataFrame(b.round_trips), b.journal_df(), b)
