"""
bot/broker.py - a simulated broker account that behaves like a real one.

It holds cash and positions, accepts orders, fills them at realistic prices
(with slippage and gaps), charges real NSE costs, and writes every fill to a
journal. Strategies will only ever talk to this broker, so swapping it for a
real broker API later changes one file, not the whole bot.

CODING IDEAS: classes and objects (a broker *is* an object with data + actions),
dataclasses, methods, raising errors for illegal actions, lists of dicts -> DataFrame.
STOCK IDEAS: market / limit / stop-loss orders, gap-through fills, average buy price,
realised vs unrealised P&L, equity, intraday square-off, no short selling in delivery.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

import config
from bot.costs import charges, slipped_price


@dataclass
class Position:
    symbol: str
    qty: int = 0
    avg_price: float = 0.0          # average buy price including slippage
    product: str = "CNC"
    entry_time: object = None       # when the position was first opened
    buy_charges: float = 0.0        # charges paid on buys still held (for per-trade P&L)


@dataclass
class Order:
    id: int
    symbol: str
    side: str                        # BUY / SELL
    qty: int
    kind: str                        # MARKET / LIMIT / STOP
    price: float | None = None       # limit price or stop trigger price
    product: str = "CNC"
    reason: str = ""                 # why the bot placed it (shown in the journal)
    status: str = "OPEN"             # OPEN / FILLED / CANCELLED / REJECTED
    created: datetime | None = None


class PaperBroker:
    def __init__(self, capital: float = config.STARTING_CAPITAL):
        self.starting_capital = capital
        self.cash = capital
        self.positions: dict[str, Position] = {}
        self.orders: list[Order] = []
        self.journal: list[dict] = []        # one row per fill
        self.equity_curve: list[dict] = []   # one row per mark-to-market
        self.realised_pnl = 0.0
        self.total_charges = 0.0
        self.round_trips: list[dict] = []    # one row per closed trade (buy ... sell)
        self._pending: dict[str, list[Order]] = {}   # open orders by symbol (fast lookup)
        self._ids = itertools.count(1)

    # ------------------------------------------------------------ placing orders
    def place_order(self, symbol, side, qty, kind="MARKET", price=None,
                    product="CNC", reason="", time=None) -> Order:
        side, kind, product = side.upper(), kind.upper(), product.upper()
        if qty <= 0 or int(qty) != qty:
            raise ValueError("qty must be a positive whole number of shares")
        if kind in ("LIMIT", "STOP") and price is None:
            raise ValueError(f"{kind} order needs a price")
        order = Order(next(self._ids), symbol, side, int(qty), kind, price, product, reason,
                      created=time)
        self.orders.append(order)
        self._pending.setdefault(symbol, []).append(order)
        return order

    def cancel(self, order_id: int) -> None:
        for o in self.open_orders():
            if o.id == order_id:
                o.status = "CANCELLED"
        self._tidy()

    def open_orders(self, symbol: str | None = None) -> list[Order]:
        if symbol is not None:
            return [o for o in self._pending.get(symbol, []) if o.status == "OPEN"]
        return [o for lst in self._pending.values() for o in lst if o.status == "OPEN"]

    def _tidy(self) -> None:
        """Forget orders that are no longer open."""
        self._pending = {s: [o for o in lst if o.status == "OPEN"]
                         for s, lst in self._pending.items()}
        self._pending = {s: lst for s, lst in self._pending.items() if lst}

    # ------------------------------------------------------------ filling orders
    def process_candle(self, symbol: str, time, open_, high, low, close) -> list[dict]:
        """Try to fill this symbol's open orders using one new candle.

        Rules (how a real exchange would behave):
        - MARKET fills at the candle's open.
        - LIMIT BUY fills if low <= limit, at the better of open and limit.
          LIMIT SELL fills if high >= limit, at the better of open and limit.
        - STOP SELL (stop-loss) triggers if low <= stop, at the WORSE of open and stop:
          if the price gaps down below your stop overnight, you get the gap price.
          STOP BUY triggers if high >= stop, at the worse of open and stop.
        """
        fills = []
        if symbol not in self._pending:
            return fills
        for o in self.open_orders(symbol):
            px = None
            if o.kind == "MARKET":
                px = open_
            elif o.kind == "LIMIT":
                if o.side == "BUY" and low <= o.price:
                    px = min(open_, o.price)
                elif o.side == "SELL" and high >= o.price:
                    px = max(open_, o.price)
            elif o.kind == "STOP":
                if o.side == "SELL" and low <= o.price:
                    px = min(open_, o.price)
                elif o.side == "BUY" and high >= o.price:
                    px = max(open_, o.price)
            if px is not None:
                f = self._fill(o, px, time, slip=(o.kind != "LIMIT"))
                if f:
                    fills.append(f)
        self._pending[symbol] = [o for o in self._pending.get(symbol, []) if o.status == "OPEN"]
        if not self._pending[symbol]:
            del self._pending[symbol]
        return fills

    def _fill(self, o: Order, px: float, time, slip: bool = True) -> dict | None:
        price = slipped_price(o.side, px) if slip else px
        cost = charges(o.side, o.qty, price, o.product)
        pos = self.positions.get(o.symbol, Position(o.symbol, product=o.product))

        if o.side == "BUY":
            need = o.qty * price + cost["total"]
            if need > self.cash:
                o.status = "REJECTED"
                self._log(o, time, price, cost, pnl=0.0, note=f"insufficient cash (need {need:,.2f})")
                return None
            self.cash -= need
            if pos.qty == 0:
                pos.entry_time = time
            pos.avg_price = (pos.avg_price * pos.qty + price * o.qty) / (pos.qty + o.qty)
            pos.qty += o.qty
            pos.buy_charges += cost["total"]
            pnl = 0.0
        else:  # SELL
            if o.qty > pos.qty:
                o.status = "REJECTED"
                self._log(o, time, price, cost, pnl=0.0,
                          note=f"cannot sell {o.qty}, holding {pos.qty} (no short selling)")
                return None
            self.cash += o.qty * price - cost["total"]
            pnl = (price - pos.avg_price) * o.qty - cost["total"]
            # Per-trade record: share of buy charges for the shares sold + sell charges
            buy_share = pos.buy_charges * o.qty / pos.qty
            pos.buy_charges -= buy_share
            self.round_trips.append({
                "symbol": o.symbol, "entry_time": pos.entry_time, "exit_time": time,
                "qty": o.qty, "entry_price": round(pos.avg_price, 2), "exit_price": round(price, 2),
                "charges": round(buy_share + cost["total"], 2),
                "net_pnl": round(pnl - buy_share, 2),
                "return_pct": round(((price - pos.avg_price) * o.qty - buy_share - cost["total"])
                                    / (pos.avg_price * o.qty) * 100, 3),
                "exit_reason": o.reason,
            })
            pos.qty -= o.qty
            if pos.qty == 0:
                pos.avg_price = 0.0
                pos.buy_charges = 0.0

        self.total_charges += cost["total"]
        self.realised_pnl += pnl if o.side == "SELL" else -cost["total"]
        if pos.qty:
            self.positions[o.symbol] = pos
        else:
            self.positions.pop(o.symbol, None)
        o.status = "FILLED"
        return self._log(o, time, price, cost, pnl)

    def _log(self, o, time, price, cost, pnl, note=""):
        row = {
            "time": time, "order_id": o.id, "symbol": o.symbol, "side": o.side,
            "qty": o.qty, "kind": o.kind, "product": o.product,
            "price": round(price, 2), "value": round(o.qty * price, 2),
            "charges": cost["total"], "pnl": round(pnl, 2),
            "cash_after": round(self.cash, 2), "status": o.status if not note else "REJECTED",
            "reason": o.reason, "note": note,
        }
        self.journal.append(row)
        return row

    # ------------------------------------------------------------ account views
    def equity(self, prices: dict[str, float]) -> float:
        """Cash + current value of all holdings at the given prices."""
        return self.cash + sum(p.qty * prices.get(s, p.avg_price) for s, p in self.positions.items())

    def mark_to_market(self, time, prices: dict[str, float]) -> float:
        eq = self.equity(prices)
        self.equity_curve.append({"time": time, "equity": round(eq, 2), "cash": round(self.cash, 2)})
        return eq

    def unrealised_pnl(self, prices: dict[str, float]) -> float:
        return sum((prices.get(s, p.avg_price) - p.avg_price) * p.qty for s, p in self.positions.items())

    def square_off_intraday(self, time, prices: dict[str, float]) -> list[dict]:
        """Close every MIS (intraday) position at the given prices, like brokers do at ~3:20 PM."""
        fills = []
        for s, p in list(self.positions.items()):
            if p.product == "MIS" and s in prices:
                o = self.place_order(s, "SELL", p.qty, product="MIS", reason="intraday square-off", time=time)
                f = self._fill(o, prices[s], time)
                self._tidy()
                if f:
                    fills.append(f)
        return fills

    def summary(self, prices: dict[str, float] | None = None) -> dict:
        prices = prices or {}
        eq = self.equity(prices)
        return {
            "starting_capital": self.starting_capital,
            "cash": round(self.cash, 2),
            "holdings": {s: (p.qty, round(p.avg_price, 2)) for s, p in self.positions.items()},
            "equity": round(eq, 2),
            "return_pct": round((eq / self.starting_capital - 1) * 100, 2),
            "realised_pnl": round(self.realised_pnl, 2),
            "unrealised_pnl": round(self.unrealised_pnl(prices), 2),
            "total_charges": round(self.total_charges, 2),
            "trades": sum(1 for j in self.journal if j["status"] == "FILLED"),
        }

    # ------------------------------------------------------------ saving / loading
    def to_dict(self) -> dict:
        """Everything needed to rebuild the account tomorrow (saved as JSON by bot/live.py).
        The journal, equity curve and trades are saved separately as CSV files."""
        def ts(x):
            return None if x is None else str(x)
        return {
            "starting_capital": self.starting_capital, "cash": self.cash,
            "realised_pnl": self.realised_pnl, "total_charges": self.total_charges,
            "next_id": next(self._ids),
            "positions": {s: {"qty": p.qty, "avg_price": p.avg_price, "product": p.product,
                              "entry_time": ts(p.entry_time), "buy_charges": p.buy_charges}
                          for s, p in self.positions.items()},
            "open_orders": [{"id": o.id, "symbol": o.symbol, "side": o.side, "qty": o.qty,
                             "kind": o.kind, "price": o.price, "product": o.product,
                             "reason": o.reason, "created": ts(o.created)}
                            for o in self.open_orders()],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PaperBroker":
        b = cls(d["starting_capital"])
        b.cash, b.realised_pnl, b.total_charges = d["cash"], d["realised_pnl"], d["total_charges"]
        b._ids = itertools.count(d["next_id"])
        for s, p in d["positions"].items():
            b.positions[s] = Position(s, p["qty"], p["avg_price"], p["product"],
                                      pd.Timestamp(p["entry_time"]) if p["entry_time"] else None,
                                      p["buy_charges"])
        for o in d["open_orders"]:
            order = Order(o["id"], o["symbol"], o["side"], o["qty"], o["kind"], o["price"],
                          o["product"], o["reason"],
                          created=pd.Timestamp(o["created"]) if o["created"] else None)
            b.orders.append(order)
            b._pending.setdefault(order.symbol, []).append(order)
        return b

    def journal_df(self) -> pd.DataFrame:
        return pd.DataFrame(self.journal)

    def save_journal(self, path) -> None:
        self.journal_df().to_csv(path, index=False)
