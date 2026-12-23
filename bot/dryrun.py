"""
bot/dryrun.py - the month-end dry run: does the order sheet say exactly what the paper books did?

For every rebalance the paper books have already made (data/forward/state.json), rebuild the order
sheet from the signal day's close, as you would on the evening of the last trading day, and compare:

  * names : the sheet's BUY list must equal the names the paper book added, and its SELL list the
            names the paper book dropped. Any difference is a real bug in one of the two.
  * shares: only for a book's first month (from cash), where both start from the same rupees.
            The sheet prices at the signal day's close; the paper book buys at the next open, so
            share counts can differ by a few. The report shows the gap and the overnight move.

Reads only. Writes nothing to the paper books. Not investment advice; nothing goes to a broker.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from bot import forward, orders

SHARE_TOL = 0.05     # share counts within 5% are "close"; the gap is the overnight price move


def _rank_cache(pn):
    cache = {}

    def get(si):
        if si not in cache:
            cache[si] = orders.ranks(pn, si)
        return cache[si]
    return get


def compare(pn, state: dict, raw=forward.nse_raw, capital: float | None = None) -> dict:
    """One row per (book, month) the paper books traded, plus a verdict."""
    capital = capital or forward.FORWARD["capital"]
    ranks = _rank_cache(pn)
    prev_names: dict[str, set] = {}
    rows = []
    for rb in state.get("rebalances", []):
        b = rb["book"]
        sig = pd.Timestamp(rb["signal"])
        if sig not in pn.days:
            rows.append({"book": b, "signal": rb["signal"], "entry": rb["entry"], "status": "no data",
                         "detail": "signal day is not in the price panel"})
            continue
        si = pn.days.get_loc(sig)
        rd = raw(sig)
        prices = rd["Close"] if rd is not None else None
        before = prev_names.get(b, set())
        after = set(rb["holdings"])
        held = {s: 1 for s in before} if before else None
        s = orders.sheet(pn, b, capital=capital, held=held, prices=prices, r=ranks(si),
                         cash=0.0)
        sheet_buy = {x["symbol"] for x in s["rows"] if x["action"] == "BUY"}
        sheet_sell = {x["symbol"] for x in s["rows"] if x["action"] == "SELL"}
        paper_new, paper_gone = after - before, before - after
        skipped = {n.split(":")[0] for n in rb.get("notes", []) if "not bought" in n or "skipped" in n}
        miss_buy = sorted(sheet_buy - paper_new - skipped)
        extra_buy = sorted(paper_new - sheet_buy)
        miss_sell = sorted(sheet_sell - paper_gone)
        extra_sell = sorted(paper_gone - sheet_sell)
        share_gaps = []
        if not before:                                         # first month: same rupees on both sides
            paper_q = {x["symbol"]: x for x in rb["buys"]}
            for x in s["rows"]:
                if x["action"] != "BUY" or x["symbol"] not in paper_q or x["shares"] is None:
                    continue
                p = paper_q[x["symbol"]]
                q_sheet, q_paper = int(x["shares"]), int(round(p["shares"]))
                move = p["price"] / x["price"] - 1 if x["price"] and np.isfinite(x["price"]) else np.nan
                if q_sheet != q_paper:
                    share_gaps.append({"symbol": x["symbol"], "sheet": q_sheet, "paper": q_paper,
                                       "close": x["price"], "next_open": p["price"],
                                       "overnight_pct": round(100 * move, 2) if np.isfinite(move) else None})
        # Known, explained difference: the sheet is made at the signal close and treats "traded today" as
        # "opens tomorrow"; the paper book checks the real open. A held share that did not open on the entry
        # day is dropped by the paper book (and replaced by the next name), never by the sheet.
        explained = []
        ei = pn.days.get_loc(pd.Timestamp(rb["entry"])) if pd.Timestamp(rb["entry"]) in pn.days else None
        ent = raw(pd.Timestamp(rb["entry"])) if ei is not None else None
        def no_open(sym):
            if ent is not None:
                return sym not in ent.index or not np.isfinite(ent.at[sym, "Open"])
            return ei is not None and sym in pn.open.columns and not np.isfinite(pn.open.iat[ei, pn.open.columns.get_loc(sym)])
        gone_no_open = [x for x in extra_sell if no_open(x)]
        if gone_no_open and len(extra_buy) <= len(gone_no_open) + len(miss_buy):
            explained = [f"{x} did not open on {rb['entry']}" for x in gone_no_open]
            extra_sell = [x for x in extra_sell if x not in gone_no_open]
            extra_buy, miss_buy = [], [x for x in miss_buy if x in sheet_buy and x in paper_new]
        names_ok = not (miss_buy or extra_buy or miss_sell or extra_sell)
        big = [g for g in share_gaps if g["paper"] and abs(g["sheet"] / g["paper"] - 1) > SHARE_TOL]
        rows.append({
            "book": b, "signal": rb["signal"], "entry": rb["entry"],
            "status": ("explained" if names_ok and explained else
                       "match" if names_ok and not big else ("names match" if names_ok else "MISMATCH")),
            "explained": explained,
            "sheet_buys": len(sheet_buy), "paper_new": len(paper_new),
            "sheet_sells": len(sheet_sell), "paper_dropped": len(paper_gone),
            "sheet_only_buys": miss_buy, "paper_only_buys": extra_buy,
            "sheet_only_sells": miss_sell, "paper_only_sells": extra_sell,
            "skipped_by_paper": sorted(skipped & sheet_buy),
            "share_gaps": share_gaps, "big_share_gaps": len(big),
            "prices": "raw NSE close" if prices is not None else "none (no NSE file: names only)",
        })
        prev_names[b] = after
    bad = [r for r in rows if r["status"] == "MISMATCH"]
    return {"rows": rows, "checked": len(rows), "mismatches": len(bad),
            "verdict": ("No rebalances to check yet." if not rows else
                        "PASS: every order sheet names exactly the shares the paper books traded."
                        if not bad else
                        f"FAIL: {len(bad)} of {len(rows)} book-months differ. Fix before the next rebalance.")}


def to_markdown(res: dict) -> str:
    out = ["# Month-end dry run: order sheet vs paper books", "", f"**{res['verdict']}**", "",
           "| Book | Signal close | Entry open | Status | Sheet buys / paper new | Sheet sells / paper dropped | Share gaps |",
           "|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        if "sheet_buys" not in r:
            out.append(f"| {r['book']} | {r['signal']} | {r['entry']} | {r['status']} | | | {r['detail']} |")
            continue
        out.append(f"| {r['book']} | {r['signal']} | {r['entry']} | {r['status']} | {r['sheet_buys']} / {r['paper_new']} "
                   f"| {r['sheet_sells']} / {r['paper_dropped']} | {len(r['share_gaps'])} ({r['big_share_gaps']} over 5%) |")
    for r in res["rows"]:
        diffs = {k: r.get(k) for k in ("sheet_only_buys", "paper_only_buys", "sheet_only_sells", "paper_only_sells", "explained")
                 if r.get(k)}
        if diffs:
            out += ["", f"**{r['book']} {r['signal']}**: " + "; ".join(f"{k.replace('_', ' ')}: {', '.join(v)}"
                                                                     for k, v in diffs.items())]
    out += ["", "Share gaps are expected: the sheet prices at the signal close, the paper book buys at the next "
            "open. Names must match exactly. Paper trading only; nothing is sent to a broker."]
    return "\n".join(out)
