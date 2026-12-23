"""
Tests for the paper broker. Run from the trading-bot folder:
    python -m tests.test_broker

CODING IDEA: automated tests. Each test sets up a situation, does one thing,
and uses `assert` to check the result. If an assert fails, Python stops and
tells you which check broke. We run these after every change, so a later
"improvement" can't silently break the money maths.
"""
import config
config.SLIPPAGE = 0.0          # turn slippage off so hand calculations are exact

from bot.broker import PaperBroker
from bot.costs import charges


def close(a, b, tol=0.02):
    return abs(a - b) <= tol


def test_hand_calculated_delivery_buy():
    # Buy 10 shares at Rs 1,500 (delivery). Turnover = 15,000.
    c = charges("BUY", 10, 1500, "CNC")
    assert c["brokerage"] == 0.00
    assert c["stt"] == 15.00          # 0.1% of 15,000
    assert c["stamp"] == 2.25         # 0.015% of 15,000
    assert c["exchange"] == 0.45      # 0.00297% of 15,000 = 0.4455
    assert c["sebi"] in (0.01, 0.02)  # 0.0001% of 15,000 = 0.015
    assert c["gst"] == 0.08           # 18% of (0 + 0.4455 + 0.015) = 0.083
    assert close(c["total"], 17.79)


def test_hand_calculated_intraday_sell():
    # Sell 100 shares at Rs 1,000 intraday. Turnover = 1,00,000.
    c = charges("SELL", 100, 1000, "MIS")
    assert c["brokerage"] == 20.00    # 0.03% = 30, capped at 20
    assert c["stt"] == 25.00          # 0.025% of 1,00,000
    assert c["stamp"] == 0.00         # no stamp duty on sell
    assert c["exchange"] == 2.97
    assert c["gst"] == round((20 + 2.97 + 0.1) * 0.18, 2)


def test_buy_then_sell_profit():
    b = PaperBroker(100_000)
    b.place_order("RELIANCE", "BUY", 10)
    b.process_candle("RELIANCE", "d1", 1500, 1510, 1490, 1505)
    buy_cost = charges("BUY", 10, 1500)["total"]
    assert close(b.cash, 100_000 - 15_000 - buy_cost)
    assert b.positions["RELIANCE"].qty == 10

    b.place_order("RELIANCE", "SELL", 10)
    b.process_candle("RELIANCE", "d2", 1600, 1610, 1590, 1605)
    sell_cost = charges("SELL", 10, 1600)["total"]
    expected_cash = 100_000 - 15_000 - buy_cost + 16_000 - sell_cost
    assert close(b.cash, expected_cash)
    assert "RELIANCE" not in b.positions
    # Profit = 1,000 price gain minus both sides' charges
    assert close(b.realised_pnl, 1_000 - buy_cost - sell_cost)


def test_cannot_sell_what_you_dont_own():
    b = PaperBroker()
    b.place_order("TCS", "SELL", 5)
    b.process_candle("TCS", "d1", 3000, 3010, 2990, 3005)
    assert b.orders[0].status == "REJECTED"
    assert b.cash == config.STARTING_CAPITAL


def test_insufficient_cash_rejected():
    b = PaperBroker(10_000)
    b.place_order("TCS", "BUY", 10)             # needs ~30,000
    b.process_candle("TCS", "d1", 3000, 3010, 2990, 3005)
    assert b.orders[0].status == "REJECTED"
    assert b.cash == 10_000


def test_stop_loss_gap_down_fills_at_open_not_stop():
    b = PaperBroker()
    b.place_order("INFY", "BUY", 10)
    b.process_candle("INFY", "d1", 1500, 1500, 1500, 1500)
    b.place_order("INFY", "SELL", 10, kind="STOP", price=1450)
    # Bad news overnight: opens at 1400, below our 1450 stop.
    fills = b.process_candle("INFY", "d2", 1400, 1420, 1390, 1410)
    assert fills and fills[0]["price"] == 1400   # we get the gap price, not 1450


def test_limit_buy_only_fills_when_price_reached():
    b = PaperBroker()
    b.place_order("ITC", "BUY", 100, kind="LIMIT", price=400)
    assert not b.process_candle("ITC", "d1", 410, 415, 405, 412)   # never touched 400
    fills = b.process_candle("ITC", "d2", 408, 409, 398, 402)      # dipped to 398
    assert fills and fills[0]["price"] == 400


def test_intraday_square_off():
    b = PaperBroker()
    b.place_order("SBIN", "BUY", 50, product="MIS")
    b.process_candle("SBIN", "09:15", 800, 805, 795, 802)
    b.square_off_intraday("15:20", {"SBIN": 810})
    assert "SBIN" not in b.positions


def test_equity_equals_start_plus_pnl():
    b = PaperBroker()
    b.place_order("LT", "BUY", 5)
    b.process_candle("LT", "d1", 3500, 3510, 3490, 3505)
    prices = {"LT": 3600}
    assert close(b.equity(prices), b.starting_capital + b.realised_pnl + b.unrealised_pnl(prices))


def test_save_and_reload_account():
    b = PaperBroker()
    b.place_order("LT", "BUY", 5)
    b.process_candle("LT", "2026-01-05", 3500, 3510, 3490, 3505)
    b.place_order("LT", "SELL", 5, kind="STOP", price=3300, reason="stop")
    b2 = PaperBroker.from_dict(b.to_dict())
    assert close(b2.cash, b.cash) and b2.positions["LT"].qty == 5
    assert len(b2.open_orders("LT")) == 1 and b2.open_orders("LT")[0].price == 3300
    fills = b2.process_candle("LT", "2026-01-06", 3250, 3260, 3200, 3220)   # gap below stop
    assert fills and "LT" not in b2.positions


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS  {t.__name__}")
    print(f"\nAll {len(tests)} broker tests passed.")
