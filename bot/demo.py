"""
bot/demo.py - run one simple demo trade through the paper broker.

Used by the dashboard and kept separate from the UI code, so the same logic
can be tested without a screen. (CODING IDEA: separate logic from display.)
"""
from __future__ import annotations

import pandas as pd

from bot.broker import PaperBroker


def run_demo(df: pd.DataFrame, symbol: str, invest: float = 50_000,
             stop_pct: float = 5.0, hold_days: int = 60,
             capital: float = 100_000) -> tuple[PaperBroker, pd.DataFrame]:
    """Buy at the open of the first candle, protect with a stop-loss, exit after hold_days.

    df must hold at least hold_days + 1 daily candles; the demo uses its last hold_days + 1.
    Returns the broker (journal, equity curve) and the candles that were used.
    """
    window = df.tail(hold_days + 1)
    b = PaperBroker(capital)
    qty = int(invest // window.iloc[0]["Open"])
    if qty < 1:
        raise ValueError("Investment is smaller than one share's price")
    b.place_order(symbol, "BUY", qty, reason="demo entry at market open")

    stop_placed = False
    for day, c in window.iloc[:-1].iterrows():
        b.process_candle(symbol, day, c["Open"], c["High"], c["Low"], c["Close"])
        if symbol in b.positions and not stop_placed:
            stop = round(b.positions[symbol].avg_price * (1 - stop_pct / 100), 2)
            b.place_order(symbol, "SELL", qty, kind="STOP", price=stop,
                          reason=f"{stop_pct:g}% stop-loss hit")
            stop_placed = True
        b.mark_to_market(day, {symbol: c["Close"]})

    last_day, last = window.index[-1], window.iloc[-1]
    if symbol in b.positions:
        for o in b.open_orders(symbol):
            b.cancel(o.id)
        b.place_order(symbol, "SELL", qty, reason=f"exit after {hold_days} days")
        b.process_candle(symbol, last_day, last["Open"], last["High"], last["Low"], last["Close"])
    b.mark_to_market(last_day, {symbol: last["Close"]})
    return b, window
