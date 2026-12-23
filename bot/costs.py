"""
bot/costs.py - what one trade really costs on NSE.

A strategy that makes 0.2% per trade before costs can lose money after them.
This file turns every fill into an exact rupee cost, item by item.

CODING IDEAS: a pure function (same inputs -> same outputs, no side effects),
dictionaries as return values, round() for paise.
STOCK IDEAS: STT, stamp duty, exchange charges, SEBI fee, GST, DP charges,
delivery (CNC) vs intraday (MIS).
"""
import config


def charges(side: str, qty: int, price: float, product: str = "CNC") -> dict:
    """Return a breakdown of all charges for one fill, in rupees.

    side: "BUY" or "SELL"   product: "CNC" (delivery) or "MIS" (intraday)
    """
    side, product = side.upper(), product.upper()
    if side not in ("BUY", "SELL"):
        raise ValueError("side must be BUY or SELL")
    if product not in config.COSTS:
        raise ValueError(f"product must be one of {list(config.COSTS)}")

    c = config.COSTS[product]
    value = qty * price                                   # turnover of this fill

    brokerage = min(value * c["brokerage_pct"], c["brokerage_max"]) if c["brokerage_max"] else 0.0
    stt = value * (c["stt_buy"] if side == "BUY" else c["stt_sell"])
    stamp = value * c["stamp_buy"] if side == "BUY" else 0.0
    exchange = value * config.EXCHANGE_TXN
    sebi = value * config.SEBI_FEE
    gst = (brokerage + exchange + sebi) * config.GST     # GST is NOT charged on STT or stamp duty
    dp = c["dp_per_sell"] if side == "SELL" else 0.0

    out = {
        "brokerage": brokerage, "stt": stt, "exchange": exchange, "sebi": sebi,
        "gst": gst, "stamp": stamp, "dp": dp,
    }
    out = {k: round(v, 2) for k, v in out.items()}
    out["total"] = round(sum(out.values()), 2)
    return out


def slipped_price(side: str, price: float) -> float:
    """Price after slippage: you buy a little higher and sell a little lower."""
    if side.upper() == "BUY":
        return price * (1 + config.SLIPPAGE)
    return price * (1 - config.SLIPPAGE)
