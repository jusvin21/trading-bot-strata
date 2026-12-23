"""
step18_clean.py - day 18: undo wrong "bonus/split" repairs on penny-share price ticks.

THE BUG (found by the final exam's impossible buy-and-hold number):
  A share at Rs 0.20 that ticks to 0.25 and back moves +25% then -20%; at 0.15 -> 0.20 -> 0.15 it is
  +33% then -25%. bot/pit.py's repair saw the -25% / -33% / -50% DOWN moves as bonus or split ratios and
  set them to 0, but kept the UP moves. Each round trip therefore ratcheted the price up: KSERASERA
  reached 1e25. This is the classic danger of an ASYMMETRIC data rule.

THE RULE (written in final/data_fix_rule.json before any re-run):
  repair a move as a ratio only if the raw close before it was >= Rs 10 AND the raw price does not
  return to within 10% of that close in the next 10 trading days. Otherwise keep the raw move.

HOW (no re-download needed): corp_actions*.csv records every repaired move with its raw size, so we can
  rebuild the raw price path, re-decide each ratio repair, and multiply the adjusted prices from that
  day on by (1 + new move) / (1 + old move).

  python step18_clean.py                      # data/pit/panel_long.pkl -> panel_long_clean.pkl
  python step18_clean.py --check-short        # just REPORT how many ratchets the bot's 5-year panel has

CODING IDEAS: undo/redo with multiplicative factors, cumulative products per column, audit tables.
STOCK IDEAS: tick size, penny stocks, why a split never reverses, asymmetric errors compound.
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
ROOT = Path(__file__).resolve().parent
PIT = ROOT / "data" / "pit"
MIN_PRICE, LOOK, BACK_TOL, RATCHET = 10.0, 10, 0.10, 1000.0


def clean(panel_path, actions_path, out_path=None, log=print):
    d = pd.read_pickle(panel_path)
    close, opn = d["close"], d["open"]
    act = pd.read_csv(actions_path, parse_dates=["date"])
    act = act[act["symbol"].isin(close.columns) & act["date"].isin(close.index)]
    ret_adj = close.pct_change(fill_method=None)
    # 1. rebuild the RAW path: every recorded repair undone (raw move put back)
    raw_ret = ret_adj.copy()
    for r in act.itertuples():
        raw_ret.at[r.date, r.symbol] = r.raw_move_pct / 100
    first_px = close.bfill().iloc[0]
    raw = (1 + raw_ret.fillna(0)).cumprod() * first_px / (1 + raw_ret.fillna(0)).cumprod().bfill().iloc[0]
    raw = raw.where(close.notna())
    # 2. re-decide every ratio repair
    mult = pd.DataFrame(1.0, index=close.index, columns=close.columns)
    pos = {d: i for i, d in enumerate(close.index)}
    rows = []
    for r in act[act["how"].str.startswith("ratio")].itertuples():
        s = raw[r.symbol]
        i = pos[r.date]
        before = s.iloc[:i].dropna()
        if before.empty:
            continue
        p0 = before.iloc[-1]
        after = s.iloc[i: i + LOOK + 1].dropna()
        reverses = bool(((after / p0 - 1).abs() <= BACK_TOL).any())
        keep_repair = p0 >= MIN_PRICE and not reverses
        if not keep_repair:
            new, old = r.raw_move_pct / 100, r.used_pct / 100
            mult.at[r.date, r.symbol] = (1 + new) / (1 + old)
        rows.append({"date": r.date.date(), "symbol": r.symbol, "raw_close_before": round(float(p0), 4),
                     "raw_move_pct": r.raw_move_pct, "reverses_within_10d": reverses,
                     "decision": "ratio repair kept" if keep_repair else "UNDONE: kept as real move"})
    cum = mult.cumprod()
    new_close, new_open = close * cum, opn * cum
    audit = pd.DataFrame(rows)
    ratio_before = (close.max() / close.min())
    ratio_after = (new_close.max() / new_close.min())
    undone = int((audit["decision"] != "ratio repair kept").sum()) if len(audit) else 0
    log(f"ratio repairs re-checked: {len(audit)}, undone: {undone}")
    log(f"shares with max/min > 100: before {int((ratio_before > 100).sum())}, after {int((ratio_after > 100).sum())}")
    log(f"shares with max/min > {RATCHET:g}: before {int((ratio_before > RATCHET).sum())}, after {int((ratio_after > RATCHET).sum())}")
    still = ratio_after[ratio_after > RATCHET].sort_values(ascending=False)
    if len(still):
        log("still above 1000x (listed, not removed): " + ", ".join(f"{k} {v:.3g}" for k, v in still.head(20).items()))
    if out_path is not None:
        out = dict(d)
        out.update({"close": new_close, "open": new_open, "cleaned": "step18_clean.py tick-reversal rule"})
        pd.to_pickle(out, out_path)
        audit.to_csv(Path(out_path).with_name(Path(out_path).stem + "_audit.csv"), index=False)
        log(f"saved {out_path}")
    return audit, ratio_before, ratio_after


if __name__ == "__main__":
    if "--check-short" in sys.argv:
        clean(PIT / "panel.pkl", PIT / "corp_actions.csv")
    else:
        clean(PIT / "panel_long.pkl", PIT / "corp_actions_long.csv", PIT / "panel_long_clean.pkl")
