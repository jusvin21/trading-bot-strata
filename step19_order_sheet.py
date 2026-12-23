"""
step19_order_sheet.py - the monthly order sheet (Monthly Momentum Assistant, part 1).

Run it on the laptop AFTER the last close of the month (after 4:15 PM, once run_daily.bat has
saved that day's NSE file), before the next morning's open:

    venv\\Scripts\\python step19_order_sheet.py                   # all 4 paper books, their current holdings
    venv\\Scripts\\python step19_order_sheet.py --fresh --capital 500000   # a new Rs 5 lakh account, from cash
    venv\\Scripts\\python step19_order_sheet.py --book mom_volt

Writes data/orders/order_sheet_<date>_<book>.csv and .md, and prints the sheet.
Paper-trading output of frozen research rules. Not investment advice. Nothing is sent to a broker.
"""
from __future__ import annotations

import argparse
import json

import pandas as pd

from bot import forward, lowvol, orders


def main() -> None:
    ap = argparse.ArgumentParser(description="Monthly order sheet for the momentum paper books")
    ap.add_argument("--book", choices=sorted(orders.BOOK_NOTES), help="one book (default: all four)")
    ap.add_argument("--capital", type=float, default=100_000.0, help="account size in rupees when starting from cash")
    ap.add_argument("--fresh", action="store_true", help="ignore the paper books' holdings and start from cash")
    a = ap.parse_args()

    pn = lowvol.make_panel("pit", exam=True)
    day = pn.days[-1]
    raw = forward.nse_raw(day)
    prices = raw["Close"] if raw is not None else None
    if raw is None:
        print(f"Note: no raw NSE file for {day.date()}; using adjusted closes as prices.")
    if day.month == (day + pd.offsets.BDay(1)).month:     # weekends only; NSE holidays not counted
        print(f"Note: {day.date()} is not the last trading day of its month. The paper books rebalance only "
              f"after a month's last close, so this sheet is a preview.")
    state = None
    if not a.fresh and forward.STATE.exists():
        state = json.loads(forward.STATE.read_text(encoding="utf-8"))
    r = orders.ranks(pn)
    for book in ([a.book] if a.book else list(forward.BOOKS)):
        if state is not None:
            held = orders.held_from_state(state, book, pn, prices)
            cash = float(state["books"].get(book, {}).get("cash", 0.0))
        else:
            held, cash = {}, 0.0
        s = orders.sheet(pn, book, capital=a.capital, held=held, prices=prices, r=r, cash=cash)
        paths = orders.save(s)
        print(orders.to_markdown(s))
        print(f"Saved {paths['md']}\n")


if __name__ == "__main__":
    main()
