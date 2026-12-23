"""
bot/risk.py - the risk manager. It can't make the bot more profitable on its own,
but it decides how much can be lost: per trade, per stock, and in total.

Three jobs:
  1. Position size: how many shares to buy.
     "equal": same rupees in every stock.
     "atr":   size so that hitting the stop loses about risk_per_trade of equity.
              Jumpy stocks get fewer shares, calm stocks more.
  2. Stop-loss: a trailing stop atr_stop x ATR below the highest close since entry.
     It only moves up, never down, so profits get locked in as the stock rises.
  3. Circuit breaker: if the account falls max_drawdown_halt below its peak,
     stop opening new trades until it recovers half of that fall.

STOCK IDEAS: position sizing, risk per trade, trailing stops, drawdown control.
CODING IDEAS: a dataclass with behaviour (methods), state that persists (halted, peak).
"""
from __future__ import annotations

from dataclasses import dataclass

import config


@dataclass
class RiskManager:
    sizing: str = "equal"               # "equal" or "atr"
    risk_per_trade: float = 0.01        # 1% of equity at risk per trade (atr sizing)
    atr_stop: float | None = None       # e.g. 3.0 -> trailing stop 3 ATR below the best close
    max_position_pct: float = 0.15      # never more than 15% of equity in one stock
    max_drawdown_halt: float | None = None   # e.g. 0.15 -> pause new entries after a 15% fall
    peak: float = 0.0
    halted: bool = False

    def size(self, equity, cash_left, price, atr, max_positions) -> int:
        if self.sizing == "atr" and atr and atr > 0:
            per_share_risk = (self.atr_stop or 3.0) * atr
            value = equity * self.risk_per_trade / per_share_risk * price
            value = min(value, equity * self.max_position_pct)
        else:
            value = equity / max_positions * 0.98          # 2% buffer for gaps and charges
        return int(min(value, cash_left) // price)

    def allow_entries(self, equity) -> bool:
        self.peak = max(self.peak, equity)
        if not self.max_drawdown_halt:
            return True
        fall = 1 - equity / self.peak
        if not self.halted and fall >= self.max_drawdown_halt:
            self.halted = True
        elif self.halted and fall <= self.max_drawdown_halt / 2:
            self.halted = False
        return not self.halted

    def stop_price(self, close, atr) -> float | None:
        if not self.atr_stop or not atr or atr != atr:     # atr != atr is True only for NaN
            return None
        return round(close - self.atr_stop * atr, 2)

    def to_dict(self):
        return dict(self.__dict__)


# The bot used for live paper trading (chosen by the day 5 walk-forward experiments,
# see learn/DAY5_analysts.md). Change here, not in the code.
def live_risk() -> RiskManager:
    return RiskManager(**config.LIVE_RISK)
