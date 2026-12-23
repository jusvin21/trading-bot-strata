"""
bot/orders.py - the MONTHLY ORDER SHEET (Monthly Momentum Assistant, part 1).

WHAT IT DOES
  After the last close of a month, it lists what each paper book's FROZEN rules say to hold next
  month: which shares to keep, which to sell, which to buy, how many WHOLE shares an account of a
  given size can afford, and roughly what each trade costs. It uses exactly the same scoring and
  eligibility code as the day 16 paper account (bot/forward.py), so the sheet and the paper books
  cannot disagree about the picks.

WHAT IT IS NOT
  Not advice and not an order to a broker. Nothing here connects to a broker. Prices are the LAST
  CLOSE; the paper account (and any real trade) fills at the NEXT OPEN, which can gap. Quantities
  are estimates for that reason.

ONE DIFFERENCE FROM THE PAPER ACCOUNT, ON PURPOSE
  The paper account checks "has an open price on the entry day". The sheet is made before that
  open exists, so it checks "traded on the signal day" instead. A share that fails to open the
  next morning is skipped by the paper account and should be skipped by you too.

CODING IDEAS: reusing one scoring function in two places (no copy = no drift), pure functions that
  return plain dicts (easy to test and to print), CSV + Markdown outputs for people.
STOCK IDEAS: rebalancing, rank buffers, whole-share rounding, the flat DP charge on small accounts,
  volatility targeting (risk-sized exposure).
"""
from __future__ import annotations

import math
from datetime import datetime

import numpy as np
import pandas as pd

import config
from bot import costs, factors, lowvol

BOOK_NOTES = {
    "mom": "Top 20 by 12-1 momentum. A held share is sold when it leaves the top 20.",
    "mom_buf35": "Top 20, but a held share is sold only when it falls below rank 35.",
    "mom_cap10": "Top 20; after buying, trim any share above 10% of the account.",
    "mom_volt": "Same picks as mom, but only min(1, 20% / forecast volatility) of the money is in shares.",
}
ORDERS_DIR = config.DATA_DIR / "orders"


def _buy_cost_rate(cc) -> float:
    """Charges on a buy as a share of its value (STT, stamp, exchange + SEBI with GST)."""
    return cc["stt_buy"] + cc["stamp_buy"] + (config.EXCHANGE_TXN + config.SEBI_FEE) * (1 + config.GST)


def ranks(pn, si: int | None = None) -> dict:
    """Momentum score and rank of every eligible share at the close of day si (default: the last day)."""
    si = len(pn.days) - 1 if si is None else si
    vol, traded = lowvol.scores(pn)
    v, t = vol.iloc[si].to_numpy(), traded.iloc[si].to_numpy()
    o = pn.open.to_numpy()
    ok = lowvol.eligible(pn, v, t, o, si, si)         # "traded today" stands in for "opens tomorrow"
    fn, _ = factors.score_table(pn)
    sc = np.where(ok, fn["mom"]({"si": si}), -np.inf)
    order = np.argsort(-sc, kind="stable")
    rank = np.empty(len(sc), int)
    rank[order] = np.arange(len(sc))
    return {"si": si, "day": pn.days[si], "score": sc, "order": order, "rank": rank, "traded": t,
            "syms": np.array(pn.close.columns), "eligible": int(np.isfinite(sc).sum())}


def exposure(pn, si: int, cols) -> float:
    """mom_volt's share of money in stocks: min(1, 20% / forecast volatility of the proposed portfolio)."""
    from bot import firms
    _, forecast_vol = firms.firm_scores(pn)
    v = forecast_vol({"si": si}, np.array(cols)) if len(cols) else np.nan
    return min(1.0, firms.TARGET_VOL / v) if np.isfinite(v) and v > 0 else 1.0


def sheet(pn, book: str = "mom", capital: float = 100_000.0, held: dict | None = None,
          prices: pd.Series | None = None, r: dict | None = None, cash: float = 0.0) -> dict:
    """The order sheet for one book.

    held   : {symbol: shares} the book owns now (None or {} = starting from `capital` in cash)
    cash   : cash the book holds besides those shares (only used with `held`)
    prices : RAW last-close price per symbol, from that day's NSE file. Required for share counts:
             the panel's repaired closes are chained from 2021, so after any split or bonus they are
             NOT today's traded price (CUPID showed Rs 34,219). Without raw prices the sheet still
             ranks and picks, but leaves shares and values blank.
    """
    if book not in BOOK_NOTES:
        raise ValueError(f"unknown book {book!r}; choose from {sorted(BOOK_NOTES)}")
    r = r or ranks(pn)
    si, sc, order, rank, syms, t = r["si"], r["score"], r["order"], r["rank"], r["syms"], r["traded"]
    col = {s: j for j, s in enumerate(syms)}
    n = pn.top
    held = {s: q for s, q in (held or {}).items() if q > 0}

    def px(s):
        p = prices.get(s, np.nan) if prices is not None else np.nan
        return float(p) if np.isfinite(p) and p > 0 else float("nan")

    def rk(s):
        j = col.get(s)
        return int(rank[j]) + 1 if j is not None and np.isfinite(sc[j]) else None

    limit = 35 if book == "mom_buf35" else n
    keep = [s for s in held if rk(s) is not None and rk(s) <= limit]
    sell = [s for s in held if s not in keep]
    new = [syms[x] for x in order if np.isfinite(sc[x]) and syms[x] not in held][:n - len(keep)]
    target = keep + new

    expo = exposure(pn, si, [col[s] for s in target if s in col]) if book == "mom_volt" else 1.0
    cc = config.COSTS["CNC"]
    rate = _buy_cost_rate(cc)
    held_value = sum(q * px(s) for s, q in held.items() if np.isfinite(px(s)))
    sell_value = sum(held[s] * px(s) for s in sell if np.isfinite(px(s)))
    equity = capital if not held else held_value + cash   # an existing book: its own value at the close
    spendable = capital if not held else sell_value + cash
    cash_for_new = spendable * expo
    if book == "mom_volt" and held:                        # risk sizing resizes the whole stock part
        cash_for_new = min(spendable, equity * expo / max(len(target), 1) * len(new))

    rows, total_buy_charges, total_sell_charges = [], 0.0, 0.0
    for s in sell:
        p = px(s)
        gross = held[s] * p if np.isfinite(p) else float("nan")
        ch = costs.charges("SELL", 1, gross, "CNC")["total"] if np.isfinite(gross) else float("nan")
        total_sell_charges += ch if np.isfinite(ch) else 0.0
        why = f"rank {rk(s)}" if rk(s) else "no longer eligible (left the top 500 or stopped trading)"
        rows.append({"action": "SELL", "symbol": s, "rank": rk(s), "price": round(p, 2), "shares": held[s],
                     "value": round(gross, 2), "est_charges": round(ch, 2), "why": why})
    for s in keep:
        p = px(s)
        rows.append({"action": "KEEP", "symbol": s, "rank": rk(s), "price": round(p, 2), "shares": held[s],
                     "value": round(held[s] * p, 2), "est_charges": 0.0,
                     "why": f"rank {rk(s)}, inside the keep zone (top {limit})"})
    slot = cash_for_new / len(new) if new else 0.0
    left = spendable                                        # mirrors the paper account's running cash
    for s in new:
        p = px(s)
        j = col[s]
        if not np.isfinite(p):
            rows.append({"action": "BUY", "symbol": s, "rank": rk(s), "price": float("nan"), "shares": None,
                         "value": float("nan"), "est_charges": float("nan"),
                         "why": f"rank {rk(s)}, slot Rs {slot:,.0f}; no raw NSE price, shares not computed"})
            continue
        sl = lowvol.slippage(t[j]) if np.isfinite(t[j]) else 0.002
        per_share = p * (1 + sl) + p * rate
        q = math.floor(min(slot, left) / per_share)
        note = ""
        if q < 1:                                           # same rule as bot/forward.py: buy 1 if the cash allows
            if left >= per_share:
                q, note = 1, f"; one share (Rs {p:,.0f}) is above the slot, 1 bought as the paper account does"
            else:
                note = f"; one share (Rs {p:,.0f}) is above the cash left, skipped"
        ch = costs.charges("BUY", q, p, "CNC")["total"] if q >= 1 else 0.0
        left -= q * p * (1 + sl) + ch
        total_buy_charges += ch
        rows.append({"action": "BUY", "symbol": s, "rank": rk(s), "price": round(p, 2), "shares": q,
                     "value": round(q * p, 2), "est_charges": round(ch, 2),
                     "why": f"rank {rk(s)}, slot Rs {slot:,.0f}{note}"})
    spent = sum(x["value"] for x in rows if x["action"] == "BUY" and np.isfinite(x["value"]))
    return {
        "book": book, "rule": BOOK_NOTES[book], "signal_day": str(pd.Timestamp(r["day"]).date()),
        "capital": round(equity, 2), "starting_from": "cash" if not held else "current holdings",
        "eligible_shares": r["eligible"], "exposure": round(expo, 4), "rows": rows,
        "counts": {a: sum(1 for x in rows if x["action"] == a) for a in ("SELL", "KEEP", "BUY")},
        "buy_value": round(spent, 2), "est_buy_charges": round(total_buy_charges, 2),
        "est_sell_charges": round(total_sell_charges, 2),
        "cash_left_estimate": round(spendable - spent - total_buy_charges
                                    - total_sell_charges, 2),
        "cap_note": ("After the open, trim any share above 10% of the account." if book == "mom_cap10" else
                     "Risk sizing may also trim or top up kept shares at the open; the paper account does this."
                     if book == "mom_volt" and held else ""),
    }


def to_markdown(s: dict) -> str:
    lines = [f"# Order sheet: {s['book']}, signal close {s['signal_day']}",
             "",
             f"Rule: {s['rule']}",
             f"Account: Rs {s['capital']:,.0f}, starting from {s['starting_from']}. "
             f"Eligible shares: {s['eligible_shares']}." +
             (f" Money in shares: {s['exposure']:.0%}." if s["book"] == "mom_volt" else ""),
             "",
             "Prices are the last close. Trades fill at the next open, so quantities are estimates.",
             "Paper-trading output of frozen research rules. Not investment advice.",
             "",
             "| Action | Symbol | Rank | Price (Rs) | Shares | Value (Rs) | Est. charges (Rs) | Why |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for x in s["rows"]:
        num = lambda v, f: "-" if v is None or not np.isfinite(v) else format(v, f)  # noqa: E731
        lines.append(f"| {x['action']} | {x['symbol']} | {x['rank'] or '-'} | {num(x['price'], ',.2f')} "
                     f"| {'-' if x['shares'] is None else x['shares']} | {num(x['value'], ',.0f')} "
                     f"| {num(x['est_charges'], ',.2f')} | {x['why']} |")
    c = s["counts"]
    lines += ["",
              f"Sell {c['SELL']}, keep {c['KEEP']}, buy {c['BUY']}. Buys Rs {s['buy_value']:,.0f}, "
              f"estimated charges Rs {s['est_buy_charges'] + s['est_sell_charges']:,.0f}, "
              f"cash left about Rs {s['cash_left_estimate']:,.0f}."]
    if s["cap_note"]:
        lines.append(s["cap_note"])
    return "\n".join(lines) + "\n"


def save(s: dict, folder=ORDERS_DIR) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"order_sheet_{s['signal_day']}_{s['book']}"
    csv, md = folder / f"{stem}.csv", folder / f"{stem}.md"
    df = pd.DataFrame(s["rows"])
    for k in ("rank", "shares"):                       # whole numbers in Excel, not 12.0
        if k in df:
            df[k] = pd.to_numeric(df[k], errors="coerce").astype("Int64")
    df.to_csv(csv, index=False)
    md.write_text(to_markdown(s), encoding="utf-8")
    return {"csv": str(csv), "md": str(md), "made": datetime.now().isoformat(timespec="seconds")}


def held_from_state(state: dict, book: str, pn, raw_close: pd.Series | None) -> dict:
    """Shares each paper book owns, from data/forward/state.json (adjusted units x adjusted/raw)."""
    bk = state.get("books", {}).get(book, {})
    last = pn.close.ffill().iloc[-1]
    out = {}
    for s, p in bk.get("pos", {}).items():
        a = last.get(s, np.nan)
        raw = raw_close.get(s, np.nan) if raw_close is not None else np.nan
        if not (np.isfinite(a) and np.isfinite(raw) and raw > 0):
            raise ValueError(f"{s}: no raw NSE close for the last day, so its share count is unknown. "
                             "Run run_daily.bat first so today's NSE file is saved.")
        out[s] = int(round(p["u"] * a / raw))
    return out
