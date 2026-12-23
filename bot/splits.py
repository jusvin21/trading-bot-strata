"""
bot/splits.py - keep the old SMA account right when a held share splits or gives bonus shares.

Yahoo rewrites a share's WHOLE price history after a split: a Rs 100 close becomes Rs 50. The
account still remembers the old share count, so its value would halve for no reason. The account
therefore saves its last few closes. If those same days come back at a different price, the ratio
is the split: Rs 100 -> Rs 50 means 2 new shares for each old one.

The OLDEST saved close is used, because Yahoo sometimes rewrites history a day or two late.
Dividends move old prices a little too; only ratios that real splits and bonuses use are accepted.

STOCK IDEAS: splits, bonus issues, adjusted prices, cash paid for a fraction of a share.
"""
from __future__ import annotations

import pandas as pd

# new shares per old share: splits, bonuses (1:1 -> 2, 1:2 -> 1.5, 1:10 -> 1.1 ...) and reverse splits
RATIOS = [11 / 10, 6 / 5, 5 / 4, 4 / 3, 3 / 2, 5 / 3, 2, 5 / 2, 3, 4, 5, 6, 8, 10, 20, 1 / 2, 1 / 5, 1 / 10]
TOLERANCE = 0.015
KEEP_DAYS = 10


def recent_closes(broker, data, day) -> dict:
    """{symbol: {date: close}} for every share held or on order, to compare with at the next run."""
    symbols = set(broker.positions) | {o.symbol for o in broker.open_orders()}
    out = {}
    for s in sorted(symbols):
        if s in data:
            c = data[s]["Close"]
            out[s] = {str(d.date()): float(x) for d, x in c[c.index <= day].tail(KEEP_DAYS).items()}
    return out


def find_ratio(saved: dict, close: pd.Series):
    """(ratio, price today for the oldest saved day), ratio None when prices were not rewritten.
    ratio 0 means the history changed a lot, but not by any split ratio."""
    for day, old in sorted(saved.items()):
        d = pd.Timestamp(day)
        if d not in close.index or not close.at[d] > 0:
            continue
        k = old / float(close.at[d])
        best = min(RATIOS, key=lambda r: abs(k / r - 1))
        if abs(k / best - 1) <= TOLERANCE:
            return best, float(close.at[d])
        return (0 if abs(k - 1) > 0.05 else None), float(close.at[d])
    return None, None


def apply(broker, saved: dict, data: dict, log=print) -> list[dict]:
    """Correct shares, average price and waiting orders for every split since the last run."""
    done = []
    for s, closes in (saved or {}).items():
        if s not in data:
            continue
        ratio, price = find_ratio(closes, data[s]["Close"])
        if ratio == 0:
            log(f"WARNING {s}: Yahoo changed its old prices, but not by a split ratio. Check this share by hand.")
        if not ratio:
            continue
        p = broker.positions.get(s)
        if p:
            exact = p.qty * ratio
            whole = int(exact + 1e-6)
            fraction = max(0.0, exact - whole)
            cash = round(fraction * price, 2) if fraction > 1e-6 else 0.0      # paid out in cash
            cost = p.qty * p.avg_price
            log(f"{s}: split or bonus found, {p.qty} shares become {whole}"
                + (f", plus Rs {cash:,.2f} for the fraction" if cash else "") + ".")
            broker.cash += cash
            p.avg_price = cost / exact
            broker.realised_pnl += fraction * (price - p.avg_price) if cash else 0.0
            p.qty = whole
            if whole == 0:
                del broker.positions[s]
            done.append({"symbol": s, "ratio": ratio, "qty": whole, "cash": cash})
        for o in broker.open_orders(s):
            o.qty = p.qty if (p and o.side == "SELL" and o.qty * ratio >= p.qty) else int(o.qty * ratio + 1e-6)
            if o.price:
                o.price = round(o.price / ratio, 2)
            if o.qty == 0:
                broker.cancel(o.id)
    return done
