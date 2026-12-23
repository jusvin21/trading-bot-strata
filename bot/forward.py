"""
bot/forward.py - day 16: the FORWARD TEST of momentum 12-1, and two small add-ons.

WHY A FORWARD TEST
  Every number so far (momentum +33.4% a year, luck 0.8%) comes from months we have already
  seen, and the data was even repaired after the first look. The only data nobody has seen is
  the future. So from the first trading day of December 2026 a paper account follows the rules
  exactly, month by month, with whole shares, real NSE prices and every charge.

WHAT 3 MONTHS CAN AND CANNOT SHOW (written down before it starts, see FORWARD below)
  CAN:    that the code does in real time exactly what the backtest assumed (same picks, same
          returns within 1 point a month, costs close to the model). That is a PLUMBING test.
  CANNOT: that momentum has an edge. Three months of returns are mostly noise; the luck test
          needed 46 months to say 0.8%. Returns vs the Nifty are shown, never judged.

THE TWO ADD-ONS (pre-registered, judged on history by the rule in ADOPT_RULE)
  mom_buf35   a stock already held is sold only when it falls below rank 35, not 20
              (a "rank buffer": fewer swaps, so fewer charges)
  mom_cap10   no stock may be more than 10% of the account after a rebalance
              (a winner that grew to 15% is trimmed back)
  They control cost and risk; they are not new predictions, so they are not counted as new
  alpha tests. All three books (mom, mom_buf35, mom_cap10) run side by side in the paper account.

HOW A HOLDING SURVIVES A SPLIT OR BONUS
  The account stores "adjusted units" u = shares bought / f, where f = adjusted price / raw price
  that day (from the point-in-time panel). Value = u x adjusted price, and shares held today =
  u x f(today). A 1:2 split doubles f, so the share count doubles and the value is unchanged.

CODING IDEAS: a state file updated day by day (idempotent: running twice changes nothing),
  replaying the backtest engine to grade live results, hashing rules, dependency injection
  (the raw-price reader can be swapped in tests).
STOCK IDEAS: forward testing (paper trading), tracking error, whole-share rounding, rank buffers,
  position caps, corporate actions in a live account.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime

import numpy as np
import pandas as pd

import config
from bot import costs, factors, lowvol

REGISTERED_ON = "2026-12-01"
ADDONS = {
    "mom_buf35": "Momentum 12-1 top 20, but a stock already held is only sold when its momentum rank among "
                 "eligible stocks falls below 35, or it stops being eligible. Empty slots get the best-ranked "
                 "stocks not already held.",
    "mom_cap10": "Momentum 12-1 top 20, and at every monthly rebalance any stock above 10% of the portfolio is "
                 "trimmed to 10%; the cash is spread equally over the stocks below 10%.",
}
ADOPT_RULE = ("Judged against mom on the same point-in-time months (Jan 2023 to Nov 2026) with the same costs. "
              "An add-on is adopted only if ALL hold: (1) its yearly return is at most 2 points below mom's; "
              "(2) its worst fall is at most 2 points deeper than mom's; (3) it does its job: mom_buf35 cuts the "
              "average number of stocks swapped per month by at least 25%, mom_cap10 keeps every position at or "
              "below 10% right after each rebalance. These are cost and risk controls, not return predictions, so "
              "no luck-test bar applies and the count of alpha tests stays at 4.")
FORWARD = {
    "start": "2026-12-01",
    "first_entry": "Open of the first trading day of December 2026 (signal: last close of November 2026).",
    "months": 3,
    "grade": "After the March 2027 entry open, when Dec, Jan and Feb are complete (open to open).",
    "capital": 100000,
    "official_book": "mom",
    "whole_shares": "Buy whole shares at the open plus slippage. If a pick costs more than its budget, buy 1 share "
                    "if the cash allows; otherwise skip it and note it. Leftover cash earns nothing.",
    "checks": {
        "same_picks": "Each month the stocks the paper account holds equal the stocks the backtest engine holds "
                      "for that month when re-run on the full data afterwards.",
        "tracking": "Each month the paper return (open to next open, after all charges) is within 1.0 percentage "
                    "point of the engine's return for the same month.",
        "costs": "Total paper charges and slippage over the test are within 30% of the engine's modelled costs.",
        "alarm": "If the mom book ever closes more than 34.6% below its peak (the backtest's worst fall), the test "
                 "stops early and fails.",
    },
    "not_judged": "Return vs the Nifty is shown but not judged: 3 months cannot separate skill from luck. The bot "
                  "will not call momentum proven before 12 forward months.",
}
CAP = 0.10
KEEP_RANK = 35
TRACK_TOL = 0.01
COST_TOL = 0.30
ALARM_DD = -0.346
ADDON_BOOKS = ("mom", "mom_buf35", "mom_cap10")
BOOKS = ADDON_BOOKS + ("mom_volt",)    # day 17: risk-sized momentum passed its own pre-registered exam (bot/firms.py)

PREREG = config.DATA_DIR / "lab" / "preregistered_day16.json"
FWD_DIR = config.DATA_DIR / "forward"
STATE = FWD_DIR / "state.json"
ADDON_CACHE = config.DATA_DIR / "cache" / "addons.json"


def _rules():
    return {"addons": ADDONS, "adopt_rule": ADOPT_RULE, "forward": FORWARD,
            "numbers": {"cap": CAP, "keep_rank": KEEP_RANK, "track_tol": TRACK_TOL, "cost_tol": COST_TOL,
                        "alarm_drawdown": ALARM_DD}}


def _rules_hash():
    return hashlib.sha1(json.dumps(_rules(), sort_keys=True).encode()).hexdigest()[:12]


def preregistration() -> dict:
    """Write the day 16 rules down once, before anything runs. Later runs only compare."""
    PREREG.parent.mkdir(parents=True, exist_ok=True)
    if not PREREG.exists():
        PREREG.write_text(json.dumps({"registered_on": REGISTERED_ON,
                                      "written_at": datetime.now().isoformat(timespec="seconds"),
                                      "hash": _rules_hash(), **_rules()}, indent=1), encoding="utf-8")
    d = json.loads(PREREG.read_text(encoding="utf-8"))
    d["unchanged"] = d.get("hash") == _rules_hash()
    return d


def book_rules(name: str, n: int):
    """(chooser for the slot engine, cap) for each book."""
    return {"mom": ("top", None), "mom_buf35": ("buffer", None), "mom_cap10": ("top", CAP),
            "mom_volt": ("top", None)}[name]


def _chooser(kind, score, n):
    if kind == "buffer":
        return lowvol.chooser_buffer(score, n, KEEP_RANK)
    return lowvol.chooser_top(score, n)


def engine_replay(pn, months, name: str, capital: float = lowvol.CAPITAL):
    """Run one book through the backtest engine. Returns (monthly returns, swaps, trace).
    capital matters only for the flat DP charge (Rs 15.93 per stock sold), so the grader passes
    the paper account's own starting money."""
    fn, _ = factors.score_table(pn)
    kind, cap = book_rules(name, pn.top)
    trace = []
    R, swaps = lowvol.simulate_slots(months, _chooser(kind, lambda k, m: fn["mom"](m), pn.top), 1, pn.top,
                                     capital=capital, cap=cap, trace=trace)
    if name == "mom_volt":
        from bot import firms
        _, forecast_vol = firms.firm_scores(pn)
        f = volt_exposures(months, trace, forecast_vol)
        cc = config.COSTS["CNC"]
        fees = (config.EXCHANGE_TXN + config.SEBI_FEE) * (1 + config.GST)
        scost = []
        Rv = firms._scale(R, f, months, [t["H"] for t in trace], cc["stt_sell"] + fees,
                          cc["stt_buy"] + cc["stamp_buy"] + fees, capital=capital, costs_out=scost)
        for t, fk, sc in zip(trace, f, scost):
            t["cost"] = fk * t["cost"] + sc
            t["exposure"] = float(fk)
        return Rv[0], swaps, trace
    return R[0], swaps, trace


def volt_exposures(months, trace, forecast_vol):
    """Day 17 rule (bot/firms.py, registered 2 Dec 2026): invest min(1, 20% / forecast volatility)."""
    from bot import firms
    out = []
    for m, t in zip(months, trace):
        v = forecast_vol(m, t["H"][0])
        out.append(min(1.0, firms.TARGET_VOL / v) if np.isfinite(v) and v > 0 else 1.0)
    return np.array(out)


# ---------------------------------------------------------------- the add-on exam (history)
def addon_exam(source: str = "pit") -> dict:
    pre = preregistration()
    pn = lowvol.make_panel(source, exam=False)
    months, syms = lowvol.build(pn)
    months = [m for m in months if m["si"] >= 252]
    if len(months) < 12:
        return {"ready": False, "reason": f"Only {len(months)} months."}
    nifty = np.array([m["nifty"] for m in months])
    out = {}
    for name in ADDON_BOOKS:
        r, swaps, tr = engine_replay(pn, months, name)
        st = lowvol.stats(r, nifty)
        out[name] = {**st, "avg_swaps": round(float(np.mean(swaps[1:])), 2),
                     "max_weight_after_rebalance_pct": round(float(max(t["W"].max() for t in tr)) * 100, 2),
                     "months_with_a_stock_over_10pct_before_trading": int(sum(t["max_w_before_cap"][0] > CAP + 1e-9 for t in tr)),
                     "total_cost_pct": round(float(sum(t["cost"][0] for t in tr)) * 100, 2)}
    base = out["mom"]
    verdicts = {}
    for name in ("mom_buf35", "mom_cap10"):
        o = out[name]
        c1 = o["cagr_pct"] >= base["cagr_pct"] - 2
        c2 = o["max_dd_pct"] >= base["max_dd_pct"] - 2
        if name == "mom_buf35":
            c3 = o["avg_swaps"] <= 0.75 * base["avg_swaps"]
            job = f"swaps {o['avg_swaps']} vs {base['avg_swaps']} a month"
        else:
            c3 = o["max_weight_after_rebalance_pct"] <= CAP * 100 + 1e-6
            job = f"largest position after a rebalance {o['max_weight_after_rebalance_pct']}%"
        verdicts[name] = {"adopt": bool(c1 and c2 and c3), "return_ok": bool(c1), "fall_ok": bool(c2), "job_done": bool(c3),
                          "why": f"return {o['cagr_pct']}% vs {base['cagr_pct']}%, worst fall {o['max_dd_pct']}% vs "
                                 f"{base['max_dd_pct']}%, {job}"}
    return {"ready": True, "source": source, "universe": pn.universe,
            "period": {"from": str(months[0]["entry"].date()), "to": str(months[-1]["exit"].date()), "months": len(months)},
            "books": out, "verdicts": verdicts, "rule": ADOPT_RULE,
            "prereg": {"registered_on": pre["registered_on"], "written_at": pre.get("written_at"),
                       "unchanged": pre["unchanged"], "hash": pre["hash"]}}


def load_addons(refresh: bool = False, source: str = "pit") -> dict:
    version = lowvol.data_version(source)
    if ADDON_CACHE.exists() and not refresh:
        d = json.loads(ADDON_CACHE.read_text(encoding="utf-8"))
        if d.get("_version") == version:
            return d
    res = addon_exam(source)
    res["_version"] = version
    res["_made"] = datetime.now().isoformat(timespec="seconds")
    ADDON_CACHE.parent.mkdir(parents=True, exist_ok=True)
    ADDON_CACHE.write_text(json.dumps(res, default=str), encoding="utf-8")
    return res


# ---------------------------------------------------------------- the paper account
def nse_raw(day: pd.Timestamp) -> pd.DataFrame | None:
    """Raw NSE open/close for one day, straight from the saved bhavcopy."""
    from bot import nse_data, pit
    f = nse_data.RAW_DIR / f"bhav_{day:%Y%m%d}.bin"
    if not f.exists():
        return None
    return nse_data.parse_bhavcopy(f.read_bytes(), pit.SERIES)[["Open", "Close"]]


class Paper:
    """Three books, each Rs 1 lakh, run day by day over the panel. `raw(day)` gives raw prices."""

    def __init__(self, pn, raw=nse_raw, start: str = FORWARD["start"], capital: float = FORWARD["capital"],
                 state_file=STATE, save: bool = True):
        self.pn, self.raw, self.start, self.capital = pn, raw, pd.Timestamp(start), capital
        self.state_file, self.save = state_file, save
        self.adj_o, self.adj_c = pn.open.to_numpy(), pn.close.ffill().to_numpy()
        self.vol, self.traded = lowvol.scores(pn)
        self.fn, _ = factors.score_table(pn)
        self.syms = np.array(pn.close.columns)
        self.col = {s: j for j, s in enumerate(self.syms)}
        self.cc = config.COSTS["CNC"]
        from bot import firms
        _, self.forecast_vol = firms.firm_scores(pn)
        self.state = self._load()

    def _load(self):
        if self.save and self.state_file.exists():
            st = json.loads(self.state_file.read_text(encoding="utf-8"))
            for b in BOOKS:                       # a book added later starts from the same first day
                if b not in st["books"]:
                    st["books"][b] = {"cash": self.capital, "pos": {}, "peak": self.capital, "last_day": None}
            for b, bk in st["books"].items():
                bk.setdefault("last_day", st.get("last_day"))
            return st
        return {"rules_hash": _rules_hash(), "start": str(self.start.date()), "last_day": None,
                "books": {b: {"cash": self.capital, "pos": {}, "peak": self.capital, "last_day": None} for b in BOOKS},
                "rebalances": [], "marks": [], "notes": []}

    def _write(self):
        if self.save:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps(self.state, indent=1, default=str), encoding="utf-8")

    # f = adjusted / raw for a stock on a day (1.0 when the raw file has no price)
    def _f(self, i, s, rawday):
        j = self.col[s]
        if rawday is not None and s in rawday.index and np.isfinite(rawday.at[s, "Close"]) and rawday.at[s, "Close"] > 0 \
                and np.isfinite(self.pn.close.iat[i, j]):
            return float(self.pn.close.iat[i, j] / rawday.at[s, "Close"])
        return None

    def _value(self, book, i, at="close"):
        px = self.adj_o if at == "open" else self.adj_c
        tot = book["cash"]
        for s, p in book["pos"].items():
            a = px[i, self.col[s]] if at == "open" else self.adj_c[i, self.col[s]]
            if not np.isfinite(a):
                a = self.adj_c[i - 1, self.col[s]] if at == "open" else a
            tot += p["u"] * (a if np.isfinite(a) else 0.0)
        return float(tot)

    def update(self, log=print) -> dict:
        days = self.pn.days
        lasts = {b: (pd.Timestamp(bk["last_day"]) if bk.get("last_day") else None) for b, bk in self.state["books"].items()}
        for i in range(1, len(days)):
            d = days[i]
            todo = [b for b in BOOKS if lasts.get(b) is None or d > lasts[b]]
            if d < self.start or not todo:
                continue
            rawday = self.raw(d)
            if rawday is None:
                log(f"  {d.date()}: no NSE file yet, stopping here")
                break
            new_month = d.month != days[i - 1].month
            if new_month:
                for b in todo:
                    self._rebalance(b, i - 1, i, rawday, log)
            for b in todo:
                book = self.state["books"][b]
                book["last_day"] = str(d.date())
                v = self._value(book, i, "close")
                book["peak"] = max(book["peak"], v)
                self.state["marks"].append({"day": str(d.date()), "book": b, "value": round(v, 2),
                                            "drawdown": round(v / book["peak"] - 1, 4)})
            self.state["last_day"] = str(d.date())
        self._write()
        return self.state

    def _open_val(self, book, s, ei):
        j = self.col[s]
        a = self.adj_o[ei, j]
        if not np.isfinite(a):
            a = self.adj_c[ei - 1, j]
        return float(book["pos"][s]["u"] * a) if np.isfinite(a) else 0.0

    def _volt(self, book, si, ei, rawday, new, n, stock_before, dropped_val, rank, sell, buy):
        """Day 17 risk-sized momentum: same stocks as mom, but only min(1, 20% / forecast vol) of the
        money in stocks. Mirrors the engine: kept stocks keep their drifted sizes, new names share the
        money of the stocks sold, then the whole stock part is scaled to the target exposure."""
        from bot import firms
        cols = np.array([self.col[s] for s in list(book["pos"]) + list(new)])
        v = self.forecast_vol({"si": si}, cols) if len(cols) else np.nan
        expo = min(1.0, firms.TARGET_VOL / v) if np.isfinite(v) and v > 0 else 1.0
        equity = self._value(book, ei, "open")
        if stock_before <= 1e-9:                                   # first month: equal slices
            targets = {s: expo * equity / n for s in new}
        else:
            g = expo * equity / stock_before
            targets = {s: self._open_val(book, s, ei) * g for s in book["pos"]}
            if new:
                targets.update({s: dropped_val / len(new) * g for s in new})
        for s in list(book["pos"]):                                # cut first (frees cash)
            px = rawday.at[s, "Open"] if s in rawday.index else np.nan
            diff = targets.get(s, 0.0) - self._open_val(book, s, ei)
            if np.isfinite(px) and px > 0 and diff < 0:
                q = math.floor(-diff / px)
                if q >= 1 and self._f(ei, s, rawday):
                    sell(s, q, f"exposure {expo:.0%}")
        for s, tgt in targets.items():
            px = rawday.at[s, "Open"] if s in rawday.index else np.nan
            cur = self._open_val(book, s, ei) if s in book["pos"] else 0.0
            diff = tgt - cur
            if s not in book["pos"]:
                buy(s, min(tgt, book["cash"]), f"rank {rank[self.col[s]] + 1}, exposure {expo:.0%}")
            elif np.isfinite(px) and diff > px * 1.01 and book["cash"] > px * 1.01:
                buy(s, min(diff, book["cash"]), f"exposure {expo:.0%}")
        return expo

    def _rebalance(self, b, si, ei, rawday, log):
        pn, book = self.pn, self.state["books"][b]
        kind, cap = book_rules(b, pn.top)
        v, t = self.vol.iloc[si].to_numpy(), self.traded.iloc[si].to_numpy()
        ok = lowvol.eligible(pn, v, t, self.adj_o, si, ei)
        sc = np.where(ok, self.fn["mom"]({"si": si}), -np.inf)
        order = np.argsort(-sc, kind="stable")
        rank = np.empty(len(sc), int)
        rank[order] = np.arange(len(sc))
        n = pn.top
        value_before = self._value(book, ei, "open")
        stock_before = value_before - book["cash"]
        held = list(book["pos"])
        if kind == "buffer":
            keep = [s for s in held if np.isfinite(sc[self.col[s]]) and rank[self.col[s]] < KEEP_RANK]
        else:
            top = set(self.syms[order[:n]].tolist())
            keep = [s for s in held if s in top and np.isfinite(sc[self.col[s]])]
        sells, buys, charges, slip_rs, notes = [], [], 0.0, 0.0, []
        dropped_val = sum(self._open_val(book, s, ei) for s in held if s not in keep)
        expo = None

        def sell(s, q_shares, why):
            nonlocal charges, slip_rs
            p = book["pos"][s]
            j = self.col[s]
            f = self._f(ei, s, rawday)
            raw_open = rawday.at[s, "Open"] if s in rawday.index else np.nan
            if f is None or not np.isfinite(raw_open):
                # not trading today: sold whole at the last close (the backtest assumes the same)
                frac, gross, shares = 1.0, p["u"] * self.adj_c[ei - 1, j], None
                notes.append(f"{s}: no open price on {pn.days[ei].date()}, sold at last close")
            else:
                shares_now = p["u"] * f
                q = shares_now if q_shares is None else min(q_shares, shares_now)
                frac = q / shares_now if shares_now else 1.0
                gross = q * raw_open
                shares = q
            sl = lowvol.slippage(t[j]) if np.isfinite(t[j]) else 0.002
            ch = costs.charges("SELL", 1, gross, "CNC")["total"]          # qty 1 x value = same charges
            charges += ch
            slip_rs += gross * sl
            book["cash"] += gross * (1 - sl) - ch
            p["u"] *= (1 - frac)
            if p["u"] <= 1e-9 or frac >= 1 - 1e-9:
                del book["pos"][s]
            sells.append({"symbol": s, "shares": None if shares is None else round(float(shares), 4),
                          "value": round(gross, 2), "why": why})

        def buy(s, budget, why):
            nonlocal charges, slip_rs
            j = self.col[s]
            if s not in rawday.index or not np.isfinite(rawday.at[s, "Open"]):
                notes.append(f"{s}: no open price, not bought")
                return
            raw_open = float(rawday.at[s, "Open"])
            f = self._f(ei, s, rawday) or 1.0
            sl = lowvol.slippage(t[j]) if np.isfinite(t[j]) else 0.002
            unit = raw_open * (1 + sl)
            per_share_cost = unit + raw_open * (self.cc["stt_buy"] + self.cc["stamp_buy"]
                                                + (config.EXCHANGE_TXN + config.SEBI_FEE) * (1 + config.GST))
            q = math.floor(budget / per_share_cost)
            if q < 1:
                if book["cash"] >= per_share_cost:
                    q = 1
                    notes.append(f"{s}: one share (Rs {raw_open:,.0f}) costs more than its budget (Rs {budget:,.0f}); bought 1")
                else:
                    notes.append(f"{s}: price Rs {raw_open:,.0f} above the cash left, skipped")
                    return
            gross = q * raw_open
            ch = costs.charges("BUY", q, raw_open, "CNC")["total"]
            charges += ch
            slip_rs += gross * sl
            book["cash"] -= gross * (1 + sl) + ch
            p = book["pos"].setdefault(s, {"u": 0.0, "since": str(pn.days[ei].date())})
            p["u"] += q / f
            buys.append({"symbol": s, "shares": q, "price": round(raw_open, 2), "value": round(gross, 2), "why": why})

        for s in held:
            if s not in keep:
                why = (f"rank {rank[self.col[s]] + 1}" if np.isfinite(sc[self.col[s]]) else "no longer eligible")
                sell(s, None, why)
        held_set = set(book["pos"])
        new = [self.syms[x] for x in order if self.syms[x] not in held_set and np.isfinite(sc[x])][:n - len(book["pos"])]
        if b == "mom_volt":
            expo = self._volt(book, si, ei, rawday, new, n, stock_before, dropped_val, rank, sell, buy)
        elif new:
            budget = book["cash"] / len(new)
            for s in new:
                buy(s, min(budget, book["cash"]), f"rank {rank[self.col[s]] + 1}")
        if cap is not None and book["pos"]:
            val = self._value(book, ei, "open")
            for s in list(book["pos"]):
                w = book["pos"][s]["u"] * self.adj_o[ei, self.col[s]] / val if np.isfinite(self.adj_o[ei, self.col[s]]) else 0
                f = self._f(ei, s, rawday)
                if w > cap + 1e-9 and f and s in rawday.index:
                    excess_rs = (w - cap) * val
                    q = math.ceil(excess_rs / rawday.at[s, "Open"])
                    if q < book["pos"][s]["u"] * f - 0.5:
                        sell(s, q, f"trim from {w:.1%} to {cap:.0%}")
            val = self._value(book, ei, "open")
            under = [s for s in book["pos"] if book["pos"][s]["u"] * self.adj_o[ei, self.col[s]] / val < cap - 1e-9]
            spare = book["cash"]
            if under and spare > 0:
                for s in under:
                    room = cap * val - book["pos"][s]["u"] * self.adj_o[ei, self.col[s]]
                    budget = min(spare / len(under), room)
                    if s in rawday.index and budget > rawday.at[s, "Open"] * 1.01:   # at least one whole share
                        buy(s, budget, "top-up after a trim")
        self.state["rebalances"].append({
            "book": b, "signal": str(pn.days[si].date()), "entry": str(pn.days[ei].date()),
            "value_before": round(value_before, 2), "holdings": sorted(book["pos"]),
            "sells": sells, "buys": buys, "charges": round(charges, 2), "slippage": round(slip_rs, 2),
            "cash_after": round(book["cash"], 2), "notes": notes,
            **({"exposure": round(expo, 4)} if expo is not None else {})})
        if b == "mom":
            log(f"  {pn.days[ei].date()} {b}: sold {len(sells)}, bought {len(buys)}, charges Rs {charges:,.0f}, "
                f"cash left Rs {book['cash']:,.0f}" + (f" ({len(notes)} notes)" if notes else ""))


# ---------------------------------------------------------------- the grader
def grade(pn, state: dict) -> dict:
    """Compare the paper account with the backtest engine re-run on the same months."""
    start = pd.Timestamp(state["start"])
    months, syms = lowvol.build(pn)
    months = [m for m in months if m["entry"] >= start]
    reb = {}
    for r in state["rebalances"]:
        reb.setdefault(r["book"], []).append(r)
    out = {"books": {}, "complete_months": len(months), "needed": FORWARD["months"]}
    for b in BOOKS:
        rows = reb.get(b, [])
        if not rows:
            continue
        values = [r["value_before"] for r in rows]
        res = {"months": []}
        if months:
            er, _, tr = engine_replay(pn, months, b, capital=values[0])
        for k, m in enumerate(months):
            if k + 1 >= len(rows):
                break
            paper_r = values[k + 1] / values[k] - 1
            eng_r = float(er[k])
            eng_set = sorted(syms[tr[k]["H"][0]].tolist())
            paper_set = rows[k]["holdings"]
            eng_cost = float(tr[k]["cost"][0]) * values[k]
            paper_cost = rows[k]["charges"] + rows[k]["slippage"]
            res["months"].append({"entry": str(m["entry"].date()), "paper_return_pct": round(paper_r * 100, 2),
                                  "engine_return_pct": round(eng_r * 100, 2),
                                  "gap_pct": round((paper_r - eng_r) * 100, 2),
                                  "same_picks": paper_set == eng_set,
                                  "only_paper": sorted(set(paper_set) - set(eng_set)),
                                  "only_engine": sorted(set(eng_set) - set(paper_set)),
                                  "paper_cost_rs": round(paper_cost, 2), "engine_cost_rs": round(eng_cost, 2),
                                  "nifty_pct": round(m["nifty"] * 100, 2)})
        mk = [x for x in state["marks"] if x["book"] == b]
        worst = min([x["drawdown"] for x in mk], default=0.0)
        ms = res["months"]
        pc, ec = sum(x["paper_cost_rs"] for x in ms), sum(x["engine_cost_rs"] for x in ms)
        res["checks"] = {
            "same_picks": all(x["same_picks"] for x in ms) if ms else None,
            "tracking": all(abs(x["gap_pct"]) <= TRACK_TOL * 100 for x in ms) if ms else None,
            "costs": (abs(pc / ec - 1) <= COST_TOL if ec > 0 else None) if ms else None,
            "alarm": worst < ALARM_DD,
        }
        res["worst_drawdown_pct"] = round(worst * 100, 2)
        res["value_now"] = mk[-1]["value"] if mk else None
        res["costs_paper_rs"], res["costs_engine_rs"] = round(pc, 2), round(ec, 2)
        out["books"][b] = res
    m = out["books"].get("mom", {})
    ch = m.get("checks", {})
    if ch.get("alarm"):
        word = "Stopped: the alarm fired (fall deeper than the backtest's worst)"
    elif len(m.get("months", [])) < FORWARD["months"]:
        word = f"In progress: {len(m.get('months', []))} of {FORWARD['months']} months complete"
    elif ch.get("same_picks") and ch.get("tracking") and ch.get("costs"):
        word = "Plumbing pass: live trading matched the backtest. This says nothing yet about edge."
    else:
        word = "Plumbing fail: live trading did not match the backtest; find out why before anything else"
    out["verdict"] = word
    out["not_judged"] = FORWARD["not_judged"]
    return out


def run(source: str = "pit", log=print) -> dict:
    pre = preregistration()
    if not pre["unchanged"]:
        log("WARNING: the day 16 rules in the code differ from the pre-registered ones.")
    pn = lowvol.make_panel(source, exam=True)
    paper = Paper(pn)
    state = paper.update(log=log)
    g = grade(pn, state)
    g["prereg"] = {"registered_on": pre["registered_on"], "written_at": pre.get("written_at"),
                   "unchanged": pre["unchanged"], "hash": pre["hash"]}
    g["last_day"] = state["last_day"]
    g["holdings"] = {}
    for b in BOOKS:
        bk = state["books"][b]
        rows = []
        i = len(pn.days) - 1
        val = paper._value(bk, i, "close")
        for s, p in sorted(bk["pos"].items()):
            a = paper.adj_c[i, paper.col[s]]
            rows.append({"symbol": s, "since": p["since"], "value": round(p["u"] * a, 2),
                         "weight_pct": round(p["u"] * a / val * 100, 2) if val else None})
        g["holdings"][b] = {"value": round(val, 2), "cash": round(bk["cash"], 2), "stocks": rows}
    g["rebalances"] = state["rebalances"][-len(BOOKS):]
    FWD_DIR.mkdir(parents=True, exist_ok=True)
    (FWD_DIR / "grade.json").write_text(json.dumps(g, indent=1, default=str), encoding="utf-8")
    return g


def load() -> dict:
    f = FWD_DIR / "grade.json"
    if f.exists():
        return {"ready": True, **json.loads(f.read_text(encoding="utf-8"))}
    return {"ready": False, "reason": "The forward test has not run yet. On the laptop run: venv\\Scripts\\python step16_forward.py"}
