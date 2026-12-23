"""
bot/lowvol.py - day 12: a monthly LOW-VOLATILITY portfolio, given an honest exam.

THE IDEA (the "low-volatility anomaly"):
  Finance textbooks say more risk should earn more return. In real markets the calmest stocks
  have often done about as well as the wildest ones, with much smaller falls. Our own screen
  (step9_screen.py) found the 10 calmest Nifty 50 stocks beat the 10 wildest by about 2% a month.
  A screen is not a strategy. This file asks the real question:

      "If I had held the calmest stocks, rebalanced once a month, paid every rupee of cost,
       would I have done better than (a) just holding the Nifty and (b) picking stocks at random?"

THE RULES (all known at the close of the last trading day of the month; nothing from the future):
  1. Universe: the Nifty 500 list (or the Nifty 50 if the 500 has not been downloaded yet).
  2. Liquidity filter: median daily traded value (price x volume) over 60 days of at least
     Rs 10 crore, so we could really buy and sell without moving the price.
  3. Needs one year of history. Volatility = standard deviation of daily returns over 252 days.
  4. Buy the N calmest (N = 20 for the 500, 10 for the 50) at the NEXT day's open, equal money each.
  5. Next month: sell stocks that dropped out, buy the ones that came in with that money.
     Stocks that stay are NOT trimmed back to equal size: trimming Rs 150 of a stock would cost
     a Rs 15.93 DP charge, so no sensible person does it.

THE EXAM:
  - Costs: STT, stamp duty, exchange, SEBI, GST, the DP charge per stock sold, and slippage
    that depends on how liquid each stock is (0.05% / 0.10% / 0.20%).
  - Compared with the Nifty 50 (same open-to-open dates), with the average stock in the list,
    and with the N WILDEST stocks (the mirror image).
  - Luck test: 1,000 random portfolios that trade EXACTLY as often as ours (same number of stocks
    swapped each month, chosen at random from the same eligible list). If many of them beat us,
    our "edge" is just the list itself.
  - Both halves of the years, year by year, rising vs falling months, beta and alpha.
  - Fresh exam: data from LAB_EXAM_START (1 Dec 2026) is locked away, like the Strategy Lab.

HONEST WARNING (survivorship bias): today's Nifty 500 list only contains companies that are big
TODAY. Companies that shrank or failed since 2021 are missing, which flatters every backtest on
this list. The random portfolios use the same list, so the luck test cancels most of that bias,
but the comparison with the Nifty does not.

CODING IDEAS: wide tables (dates x stocks), month-end resampling, vectorised returns,
simulation with fixed turnover, a random-portfolio null model.
STOCK IDEAS: volatility, beta, alpha, Sharpe ratio, drawdown, turnover, liquidity, DP charges.
"""
from __future__ import annotations

import io
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import requests

import config

DAILY50 = config.DATA_DIR / "daily"
DAILY500 = config.DATA_DIR / "daily500"
LIST500 = config.DATA_DIR / "nifty500.csv"
CACHE = config.DATA_DIR / "cache" / "lowvol.json"
PICKS_LOG = config.DATA_DIR / "lab" / "lowvol_picks.csv"
EXAM_START = getattr(config, "LAB_EXAM_START", "2026-12-01")

NIFTY500_URLS = [
    "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
    "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
]
CRORE = 1e7
MIN_TRADED = 10 * CRORE          # Rs 10 crore median daily traded value
VOL_DAYS = 252                   # one year of daily returns
LIQ_DAYS = 60
SIMS = 1000
CAPITAL = 100_000.0              # Rs 1 lakh of simulated money (DP charge matters at this size)


def slippage(traded_value: float) -> float:
    """How much worse than the open price we assume we trade, by how liquid the stock is."""
    if traded_value >= 100 * CRORE:
        return 0.0005
    if traded_value >= 25 * CRORE:
        return 0.0010
    return 0.0020


# ---------------------------------------------------------------- downloads (laptop only)
def download_list() -> pd.DataFrame:
    """Nifty 500 constituents from NSE: Company Name, Industry, Symbol, Series, ISIN."""
    for url in NIFTY500_URLS:
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            r.raise_for_status()
            df = pd.read_csv(io.StringIO(r.text))
            df.columns = [c.strip() for c in df.columns]
            if "Symbol" in df.columns and len(df) >= 400:
                df.to_csv(LIST500, index=False)
                print(f"Nifty 500 list: {len(df)} stocks from {url}")
                return df
        except Exception as e:
            print(f"Could not get the Nifty 500 list from {url}: {e}")
    if LIST500.exists():
        print("Using the saved Nifty 500 list.")
        return pd.read_csv(LIST500)
    raise RuntimeError("No Nifty 500 list (NSE unreachable and none saved).")


def download_prices(symbols: list[str], period: str = "5y", chunk: int = 50, pause: float = 1.0) -> dict:
    """Daily candles for many stocks, 50 per Yahoo request. Saved to data/daily500/."""
    import yfinance as yf
    from bot.data_layer import clean, to_yahoo

    DAILY500.mkdir(parents=True, exist_ok=True)
    got, failed = 0, []
    for i in range(0, len(symbols), chunk):
        part = symbols[i:i + chunk]
        tick = [to_yahoo(s) for s in part]
        try:
            raw = yf.download(tick, period=period, interval="1d", auto_adjust=True,
                              group_by="ticker", progress=False, threads=True)
        except Exception as e:
            print(f"  batch {i // chunk + 1} failed: {e}")
            failed += part
            continue
        for s, t in zip(part, tick):
            try:
                df = clean(raw[t].copy()) if isinstance(raw.columns, pd.MultiIndex) else clean(raw.copy())
            except KeyError:
                df = pd.DataFrame()
            if len(df) < 30:
                failed.append(s)
                continue
            df.to_csv(DAILY500 / f"{s}.csv")
            got += 1
        print(f"  {min(i + chunk, len(symbols))}/{len(symbols)} done")
        time.sleep(pause)
    return {"saved": got, "failed": failed}


# ---------------------------------------------------------------- loading
class Panel:
    """Wide tables: one row per trading day, one column per stock."""

    def __init__(self, exam: bool = False):
        use500 = LIST500.exists() and DAILY500.exists() and len(list(DAILY500.glob("*.csv"))) >= 100
        folder = DAILY500 if use500 else DAILY50
        self.universe = "Nifty 500" if use500 else "Nifty 50"
        self.top = 20 if use500 else 10
        self.industry = {}
        if use500:
            lst = pd.read_csv(LIST500)
            self.industry = dict(zip(lst["Symbol"], lst.get("Industry", pd.Series(dtype=str))))
            names = set(lst["Symbol"])
        nifty = pd.read_csv(DAILY50 / "IDX_NSEI.csv", index_col="Date", parse_dates=True)
        nifty = nifty[~nifty.index.duplicated(keep="last")].sort_index()
        cut = None if exam else pd.Timestamp(EXAM_START)
        if cut is not None:
            nifty = nifty[nifty.index < cut]
        days = nifty.index
        o, c, v = {}, {}, {}
        for p in sorted(folder.glob("*.csv")):
            s = p.stem
            if s.startswith("IDX_") or s in config.EXCLUDE or (use500 and s not in names):
                continue
            df = pd.read_csv(p, index_col="Date", parse_dates=True)
            df = df[~df.index.duplicated(keep="last")].sort_index().reindex(days)
            o[s], c[s], v[s] = df["Open"], df["Close"], df["Volume"]
        if not use500:
            prof = config.DATA_DIR / "company_profiles.json"
            if prof.exists():
                try:
                    pr = json.loads(prof.read_text(encoding="utf-8"))
                    self.industry = {k: (x.get("sector") or x.get("industry")) for k, x in pr.items() if isinstance(x, dict)}
                except Exception:
                    pass
        self.open, self.close, self.volume = pd.DataFrame(o), pd.DataFrame(c), pd.DataFrame(v)
        self.nifty_open, self.nifty_close = nifty["Open"], nifty["Close"]
        self.days = days
        self.last_day = days[-1] if len(days) else None


def make_panel(source: str = "list", exam: bool = False):
    """'list' = today's Nifty 500 list with Yahoo prices (day 12, has survivorship bias).
    'pit'  = point-in-time top 500 from NSE's own daily files (day 13)."""
    if source == "pit":
        from bot.pit import PitPanel
        return PitPanel(exam=exam)
    return Panel(exam=exam)


# ---------------------------------------------------------------- the strategy
def month_ends(days: pd.DatetimeIndex) -> list[int]:
    """Index of the last trading day of each month."""
    s = pd.Series(np.arange(len(days)), index=days)
    return s.groupby([days.year, days.month]).max().tolist()


def scores(pn: Panel):
    """Volatility and liquidity known at each day's close."""
    ret = pn.close.pct_change(fill_method=None)
    vol = ret.rolling(VOL_DAYS, min_periods=VOL_DAYS - 12).std()
    traded = (pn.close * pn.volume).rolling(LIQ_DAYS, min_periods=LIQ_DAYS - 5).median()
    return vol, traded


def schedule(pn: Panel):
    """List of (signal_i, entry_i): signal at a month's last close, trade at the next open.
    The last month is open-ended: its exit is the latest day we have."""
    ends = [i for i in month_ends(pn.days) if i + 1 < len(pn.days)]
    return [(s, s + 1) for s in ends]


def eligible(pn: Panel, v: np.ndarray, t: np.ndarray, o: np.ndarray, si: int, ei: int) -> np.ndarray:
    """Which stocks may be bought at day ei's open, using what was known at day si's close:
    a year of prices, Rs 10 crore traded a day, an open price on the entry day and, point-in-time,
    not an index fund in disguise and inside the top 500 by money traded. Shared by the backtest
    and the day 16 paper account so both use exactly the same rule."""
    ok = np.isfinite(v) & np.isfinite(t) & (t >= MIN_TRADED) & np.isfinite(o[ei])
    if hasattr(pn, "extra_ok"):                     # point-in-time: drop index funds in disguise
        ok &= pn.extra_ok(si)
    if getattr(pn, "rank_limit", None):             # point-in-time: only the top N by money traded THEN
        tv = np.where(ok, t, -np.inf)
        keep = np.argsort(-tv)[:pn.rank_limit]
        top = np.zeros_like(ok)
        top[keep] = True
        ok &= top
    return ok


def build(pn: Panel):
    """Everything the simulation needs, month by month."""
    vol, traded = scores(pn)
    sched = schedule(pn)
    o = pn.open.to_numpy()
    c_ff = pn.close.ffill().to_numpy()
    syms = np.array(pn.open.columns)
    months = []
    for k, (si, ei) in enumerate(sched):
        xi = sched[k + 1][1] if k + 1 < len(sched) else None   # exit at next entry's open
        if xi is None:
            break
        v, t = vol.iloc[si].to_numpy(), traded.iloc[si].to_numpy()
        ok = eligible(pn, v, t, o, si, ei)
        idx = np.where(ok)[0]
        if len(idx) < 2 * pn.top:
            continue
        px_in = o[ei, idx]
        px_out = np.where(np.isfinite(o[xi, idx]), o[xi, idx], c_ff[xi - 1, idx])  # stopped trading -> last close
        r = px_out / px_in - 1
        r = np.where(np.isfinite(r), r, 0.0)
        elig = np.zeros(len(syms), bool)
        elig[idx] = True
        ret_full = np.zeros(len(syms))
        ret_full[idx] = r
        slip_full = np.full(len(syms), 0.002)
        slip_full[idx] = [slippage(x) for x in t[idx]]
        months.append({"signal": pn.days[si], "entry": pn.days[ei], "exit": pn.days[xi], "si": si,
                       "idx": idx, "vol": v[idx], "traded": t[idx], "ret": r,
                       "elig": elig, "ret_full": ret_full, "slip_full": slip_full,
                       "nifty": float(pn.nifty_open.iloc[xi] / pn.nifty_open.iloc[ei] - 1)})
    return months, syms


def _trade_cost(sold_frac, bought_frac, slip_sold, slip_bought, n_sold, value_rs):
    """Cost of one rebalance as a fraction of the portfolio's value."""
    cc = config.COSTS["CNC"]
    fees = (config.EXCHANGE_TXN + config.SEBI_FEE) * (1 + config.GST)
    stat = sold_frac * (cc["stt_sell"] + fees) + bought_frac * (cc["stt_buy"] + cc["stamp_buy"] + fees)
    return stat + slip_sold + slip_bought + n_sold * cc["dp_per_sell"] / max(value_rs, 1.0)


def simulate(months, pick, capital=CAPITAL):
    """Run one portfolio. pick(k, m, held) -> positions (into m['idx']) to hold this month.
    Returns monthly net returns, turnover counts and the holdings each month."""
    held = {}           # stock column -> weight (drifted)
    value = capital
    rets, swaps, hold_log = [], [], []
    for k, m in enumerate(months):
        pos = pick(k, m, held)
        want = set(m["idx"][pos].tolist())
        lookup = dict(zip(m["idx"].tolist(), range(len(m["idx"]))))
        if not held:
            new_w = {s: 1.0 / len(want) for s in want}
            sold, bought, n_sold = 0.0, 1.0, 0
            slip_s, slip_b = 0.0, sum(new_w[s] * slippage(m["traded"][lookup[s]]) for s in want)
        else:
            out = [s for s in held if s not in want]
            inn = [s for s in want if s not in held]
            sold = sum(held[s] for s in out)
            slip_s = sum(held[s] * slippage(m["traded"][lookup[s]]) if s in lookup else held[s] * 0.002 for s in out)
            new_w = {s: w for s, w in held.items() if s in want}
            for s in inn:
                new_w[s] = sold / len(inn) if inn else 0.0
            bought = sold if inn else 0.0
            if not inn:   # nothing came in (list shrank): keep the cash in the rest, pro rata
                tot = sum(new_w.values()) or 1.0
                new_w = {s: w / tot for s, w in new_w.items()}
                bought = sold
            slip_b = sum(new_w[s] * slippage(m["traded"][lookup[s]]) for s in inn)
            n_sold = len(out)
        cost = _trade_cost(sold, bought, slip_s, slip_b, n_sold, value)
        w = np.array([new_w[s] for s in want]) if want else np.array([])
        order = list(want)
        r_each = np.array([m["ret"][lookup[s]] for s in order])
        gross = float((w * r_each).sum())
        net = (1 - cost) * (1 + gross) - 1
        value *= 1 + net
        held = {s: wi * (1 + ri) / (1 + gross) for s, wi, ri in zip(order, w, r_each)}
        rets.append(net)
        swaps.append(0 if k == 0 else n_sold)
        hold_log.append(order)
    return np.array(rets), swaps, hold_log


# ---------------------------------------------------------------- fast engine (day 14)
# The loop above (simulate) is easy to read but runs one portfolio at a time: 1,000 random
# portfolios = 1,000 slow Python loops. The "slot" engine below runs ALL portfolios at once with
# numpy: a portfolio is a row of n slots, each slot holds one stock and its weight. Swapping a
# stock = putting a new stock in a slot. Same rules, same costs, tested to give the same answer.
def _apply_cap(W, cap, slip, sell_rate, buy_rate, dp_frac):
    """Trim every weight above `cap` to `cap` and spread the cash equally over the stocks below it
    (repeated until nothing is above). Returns (new weights, cost as a fraction of the portfolio)."""
    over = np.maximum(W - cap, 0.0)
    if not (over > 1e-12).any():
        return W, np.zeros(W.shape[0])
    Wc = W - over
    spare = over.sum(1)
    for _ in range(50):
        under = Wc < cap - 1e-12
        Wc = Wc + under * (spare / np.maximum(under.sum(1), 1))[:, None]
        ex = np.maximum(Wc - cap, 0.0)
        Wc = Wc - ex
        spare = ex.sum(1)
        if (spare < 1e-12).all():
            break
    bought = np.maximum(Wc - (W - over), 0.0)
    cost = (over.sum(1) * sell_rate + bought.sum(1) * buy_rate + (over * slip).sum(1) + (bought * slip).sum(1)
            + (over > 1e-12).sum(1) * dp_frac)
    return Wc, cost


def simulate_slots(months, choose, sims: int, n: int, capital: float = CAPITAL, invested=None, cap=None, trace=None):
    """choose(k, m, H) -> (H_new, dropped): H is (sims x n) stock columns held (None at the start);
    H_new has the new stocks in the dropped slots. invested[k] = False means hold cash that month
    (sell everything; cash earns the safe rate). Returns (monthly net returns [sims x months], swaps [months]).
    Day 16: cap=0.10 trims any stock above 10% at each rebalance and spreads the cash over the rest.
    trace=[] collects, per month, the stocks held, their weights after trading and the cost."""
    cc = config.COSTS["CNC"]
    fees = (config.EXCHANGE_TXN + config.SEBI_FEE) * (1 + config.GST)
    sell_rate, buy_rate = cc["stt_sell"] + fees, cc["stt_buy"] + cc["stamp_buy"] + fees
    rf_m = config.RISK_FREE / 12
    rows = np.arange(sims)[:, None]
    H = W = None
    value = np.full(sims, float(capital))
    out = np.zeros((sims, len(months)))
    swaps = []
    for k, m in enumerate(months):
        slip = m["slip_full"]
        if invested is not None and not invested[k]:
            cost = np.zeros(sims)
            if H is not None:                                    # sell everything
                cost = W.sum(1) * sell_rate + (W * slip[H]).sum(1) + n * cc["dp_per_sell"] / value
            net = (1 - cost) * (1 + rf_m) - 1
            out[:, k] = net
            value *= 1 + net
            swaps.append(n if H is not None else 0)
            H = W = None
            continue
        if H is None:
            H, _ = choose(k, m, None)
            W = np.full((sims, n), 1.0 / n)
            cost = buy_rate + (W * slip[H]).sum(1)
            swaps.append(0)
        else:
            H_new, dropped = choose(k, m, H)
            k_drop = dropped.sum(1)
            sold = (W * dropped).sum(1)
            slip_s = (W * dropped * slip[H]).sum(1)
            W = np.where(dropped, (sold / np.maximum(k_drop, 1))[:, None], W)
            slip_b = (W * dropped * slip[H_new]).sum(1)
            cost = sold * (sell_rate + buy_rate) + slip_s + slip_b + k_drop * cc["dp_per_sell"] / value
            H = H_new
            swaps.append(int(k_drop[0]) if sims == 1 else int(np.round(k_drop.mean())))
        w_before_cap = W.copy()
        if cap is not None:
            W, extra = _apply_cap(W, cap, slip[H], sell_rate, buy_rate, cc["dp_per_sell"] / value)
            cost = cost + extra
        if trace is not None:
            trace.append({"H": H.copy(), "W": W.copy(), "max_w_before_cap": w_before_cap.max(1), "cost": np.asarray(cost) * np.ones(sims)})
        r = m["ret_full"][H]
        gross = (W * r).sum(1)
        net = (1 - cost) * (1 + gross) - 1
        out[:, k] = net
        value *= 1 + net
        W = W * (1 + r) / (1 + gross)[:, None]
    return out, swaps


def chooser_top(score_of, n: int):
    """Deterministic strategy for the slot engine: hold the n best-scoring eligible stocks.
    score_of(k, m) -> score for every stock column (higher = better, -inf = not allowed)."""
    def choose(k, m, H):
        sc = np.where(m["elig"], score_of(k, m), -np.inf)
        want = np.argsort(-sc, kind="stable")[:n]
        if H is None:
            return want[None, :], np.ones((1, n), bool)
        h = H[0]
        dropped = ~np.isin(h, want)
        new = [x for x in want if x not in set(h)]
        h2 = h.copy()
        h2[np.where(dropped)[0]] = new
        return h2[None, :], dropped[None, :]
    return choose


def chooser_buffer(score_of, n: int, keep_rank: int):
    """Day 16 add-on: like chooser_top, but a stock already held is only sold when its rank among
    eligible stocks falls below `keep_rank` (or it is no longer eligible). Fewer swaps = lower costs.
    Deterministic: one portfolio (sims = 1)."""
    def choose(k, m, H):
        sc = np.where(m["elig"], score_of(k, m), -np.inf)
        order = np.argsort(-sc, kind="stable")
        if H is None:
            return order[:n][None, :], np.ones((1, n), bool)
        h = H[0]
        rank = np.empty(len(sc), int)
        rank[order] = np.arange(len(sc))
        dropped = ~(np.isfinite(sc[h]) & (rank[h] < keep_rank))
        held = set(h.tolist())
        new = [x for x in order if x not in held and np.isfinite(sc[x])][:int(dropped.sum())]
        h2 = h.copy()
        h2[np.where(dropped)[0]] = new
        return h2[None, :], dropped[None, :]
    return choose


def chooser_random(n: int, swaps: list, sims: int, rng):
    """Random portfolios that swap exactly as many stocks each month as the real strategy."""
    def choose(k, m, H):
        elig = m["elig"]
        ncol = len(elig)
        if H is None:
            keys = rng.random((sims, ncol))
            keys[:, ~elig] = -1
            return np.argpartition(-keys, n, axis=1)[:, :n], np.ones((sims, n), bool)
        forced = ~elig[H]                                        # no longer eligible: must go
        want = np.maximum(swaps[k] if k < len(swaps) else 0, forced.sum(1))
        keys = rng.random(H.shape)
        keys[forced] = -1
        order = np.argsort(keys, axis=1)                         # forced first, then random
        rank = np.empty_like(order)
        np.put_along_axis(rank, order, np.arange(n)[None, :].repeat(sims, 0), axis=1)
        dropped = rank < want[:, None]
        ck = rng.random((sims, ncol))
        ck[:, ~elig] = -1
        np.put_along_axis(ck, H, -1, axis=1)                    # never re-buy what we hold or just sold
        pick = np.argpartition(-ck, n, axis=1)[:, :n]
        pick = np.take_along_axis(pick, np.argsort(-np.take_along_axis(ck, pick, 1), axis=1), 1)
        H_new = H.copy()
        slot_order = np.argsort(~dropped, axis=1, kind="stable")  # dropped slots first
        for j in range(n):
            s_j = slot_order[:, j]
            use = j < want
            H_new[np.arange(sims)[use], s_j[use]] = pick[use, j]
        return H_new, dropped
    return choose


def _calm(n):
    return lambda k, m, held: np.argsort(m["vol"])[:n]


def _wild(n):
    return lambda k, m, held: np.argsort(m["vol"])[::-1][:n]


def _random(n, swaps, rng):
    """Random portfolio that swaps exactly as many stocks each month as the real one did."""
    def pick(k, m, held):
        pos_of = {s: i for i, s in enumerate(m["idx"].tolist())}
        if not held:
            return rng.choice(len(m["idx"]), size=n, replace=False)
        pool = [s for s in held if s in pos_of]                 # held and still eligible
        gone = len(held) - len(pool)                            # forced out (no longer eligible)
        want_swaps = swaps[k] if k < len(swaps) else 0
        drop = min(max(want_swaps - gone, 0), len(pool))
        keep = list(rng.choice(pool, size=len(pool) - drop, replace=False)) if drop else pool
        taken = [pos_of[s] for s in pool]                       # never re-buy what we just sold
        free = np.setdiff1d(np.arange(len(m["idx"])), taken)
        add = rng.choice(free, size=n - len(keep), replace=False)
        return np.array([pos_of[s] for s in keep] + list(add), dtype=int)
    return pick


# ---------------------------------------------------------------- statistics
def stats(r: np.ndarray, nifty: np.ndarray | None = None) -> dict:
    r = np.asarray(r, dtype=float)
    if not len(r):
        return {}
    yrs = len(r) / 12
    curve = np.cumprod(1 + r)
    cagr = curve[-1] ** (1 / yrs) - 1
    vol = r.std(ddof=1) * np.sqrt(12) if len(r) > 1 else np.nan
    rf = config.RISK_FREE
    sharpe = (r.mean() * 12 - rf) / vol if vol and vol > 0 else np.nan
    peak = np.maximum.accumulate(np.concatenate([[1.0], curve]))
    dd = (np.concatenate([[1.0], curve]) / peak - 1).min()
    out = {"cagr_pct": round(cagr * 100, 2), "vol_pct": round(vol * 100, 2), "sharpe": round(float(sharpe), 2),
           "max_dd_pct": round(dd * 100, 2), "worst_month_pct": round(r.min() * 100, 2),
           "total_pct": round((curve[-1] - 1) * 100, 1), "months": int(len(r))}
    if nifty is not None and len(nifty) == len(r) and len(r) > 2:
        n = np.asarray(nifty)
        beta = np.cov(r, n, ddof=1)[0, 1] / n.var(ddof=1)
        alpha = ((r.mean() - rf / 12) - beta * (n.mean() - rf / 12)) * 12
        down = n < 0
        out.update({"beta": round(float(beta), 2), "alpha_pct": round(float(alpha) * 100, 2),
                    "beat_nifty_pct": round(float((r > n).mean() * 100), 1),
                    "down_months": int(down.sum()),
                    "avg_in_falling_pct": round(float(r[down].mean() * 100), 2) if down.any() else None,
                    "nifty_in_falling_pct": round(float(n[down].mean() * 100), 2) if down.any() else None,
                    "avg_in_rising_pct": round(float(r[~down].mean() * 100), 2) if (~down).any() else None,
                    "nifty_in_rising_pct": round(float(n[~down].mean() * 100), 2) if (~down).any() else None})
    return out


def fast_sharpe_cagr(R: np.ndarray):
    """Sharpe and CAGR (%) of many monthly return series at once (rows), rounded like stats()."""
    yrs = R.shape[1] / 12
    cagr = (np.prod(1 + R, axis=1) ** (1 / yrs) - 1) * 100
    vol = R.std(axis=1, ddof=1) * np.sqrt(12)
    with np.errstate(divide="ignore", invalid="ignore"):
        sh = (R.mean(axis=1) * 12 - config.RISK_FREE) / vol
    return np.round(sh, 2), np.round(cagr, 2)


def _verdict(o, halves, p_sharpe, nifty):
    if o["months"] < 24:
        return {"word": "Too little history", "tone": "muted", "why": "Fewer than 24 months to judge."}
    better_both = all(h["calm"]["sharpe"] > h["nifty"]["sharpe"] for h in halves)
    calmer = o["vol_pct"] < nifty["vol_pct"] and o["max_dd_pct"] > nifty["max_dd_pct"]
    if p_sharpe < 0.05 and better_both:
        return {"word": "Promising", "tone": "good",
                "why": "Better risk-adjusted return than the Nifty in both halves, and fewer than 5% of random portfolios did as well."}
    if p_sharpe >= 0.05 and calmer and o["cagr_pct"] <= nifty["cagr_pct"]:
        return {"word": "Calmer, not better", "tone": "warn",
                "why": "Smaller swings and falls than the Nifty, but no extra return, and random picks from the same list often did as well."}
    if p_sharpe < 0.2 and better_both:
        return {"word": "Could be luck", "tone": "warn",
                "why": f"Beat the Nifty on Sharpe in both halves, but {round(p_sharpe * 100)}% of random portfolios did as well."}
    if p_sharpe < 0.05:
        return {"word": "Mixed", "tone": "warn", "why": "Beats random picks overall, but not in both halves."}
    return {"word": "No edge", "tone": "bad",
            "why": f"{round(p_sharpe * 100)}% of random portfolios trading just as often did as well or better."}


# ---------------------------------------------------------------- the exam
def run(exam: bool = False, sims: int = SIMS, capital: float = CAPITAL, seed: int = 12, source: str = "list") -> dict:
    pn = make_panel(source, exam)
    months, syms = build(pn)
    if len(months) < 6:
        return {"ready": False, "reason": f"Only {len(months)} months with enough data in the {pn.universe}."}
    n = pn.top
    calm, swaps, holds = simulate(months, _calm(n), capital)
    wild, _, _ = simulate(months, _wild(n), capital)
    nifty = np.array([m["nifty"] for m in months])
    avg = np.array([m["ret"].mean() for m in months])        # equal-weight, no costs: "the average stock"
    rng = np.random.default_rng(seed)
    rnd, _ = simulate_slots(months, chooser_random(n, swaps, sims, rng), sims, n, capital)

    s_calm, s_nifty = stats(calm, nifty), stats(nifty)
    rnd_sharpe, rnd_cagr = fast_sharpe_cagr(rnd)
    p_sharpe = float((rnd_sharpe >= s_calm["sharpe"]).mean())
    p_cagr = float((rnd_cagr >= s_calm["cagr_pct"]).mean())

    h = len(months) // 2
    halves = []
    for name, sl in (("First half", slice(0, h)), ("Second half", slice(h, None))):
        halves.append({"half": name, "from": str(months[sl][0]["entry"].date()), "to": str(months[sl][-1]["exit"].date()),
                       "calm": stats(calm[sl], nifty[sl]), "nifty": stats(nifty[sl]), "wild": stats(wild[sl])})

    years = []
    yrs = np.array([m["entry"].year for m in months])
    for y in sorted(set(yrs)):
        k = yrs == y
        g = lambda x: round((np.prod(1 + x[k]) - 1) * 100, 2)
        years.append({"year": int(y), "months": int(k.sum()), "calm_pct": g(calm), "nifty_pct": g(nifty),
                      "wild_pct": g(wild), "avg_pct": g(avg), "excess_pct": round(g(calm) - g(nifty), 2)})

    curve = [{"time": str(months[0]["entry"].date()), "calm": capital, "nifty": capital, "wild": capital, "avg": capital}]
    vc = vn = vw = va = capital
    for m, a, b, c_, d in zip(months, calm, nifty, wild, avg):
        vc, vn, vw, va = vc * (1 + a), vn * (1 + b), vw * (1 + c_), va * (1 + d)
        curve.append({"time": str(m["exit"].date()), "calm": round(vc), "nifty": round(vn), "wild": round(vw), "avg": round(va)})

    hist_counts, edges = np.histogram(rnd_sharpe[np.isfinite(rnd_sharpe)], bins=30)
    hist = [{"x": round(float((edges[i] + edges[i + 1]) / 2), 3), "n": int(hist_counts[i])} for i in range(len(hist_counts))]

    # this month's picks (from the latest close we have, even inside the locked exam period)
    now = current_picks(n, source)
    last = months[-1]
    held_now = holds[-1]
    sectors = pd.Series([pn.industry.get(syms[i]) or "Unknown" for i in held_now]).value_counts()

    return {
        "ready": True, "universe": pn.universe, "top": n, "capital": capital, "sims": sims,
        "rules": {"min_traded_cr": MIN_TRADED / CRORE, "vol_days": VOL_DAYS, "liq_days": LIQ_DAYS},
        "period": {"from": str(months[0]["entry"].date()), "to": str(last["exit"].date()), "months": len(months)},
        "eligible_avg": int(np.mean([len(m["idx"]) for m in months])),
        "avg_swaps": round(float(np.mean(swaps[1:])) if len(swaps) > 1 else 0.0, 1),
        "calm": s_calm, "nifty": s_nifty, "wild": stats(wild, nifty), "avg": stats(avg, nifty),
        "luck": {"p_sharpe": round(p_sharpe, 3), "p_cagr": round(p_cagr, 3),
                 "random_sharpe_median": round(float(np.nanmedian(rnd_sharpe)), 2),
                 "random_cagr_median": round(float(np.nanmedian(rnd_cagr)), 2), "hist": hist},
        "halves": halves, "years": years, "curve": curve,
        "last_holdings": [{"symbol": str(syms[i]), "sector": pn.industry.get(syms[i]) or "Unknown"} for i in held_now],
        "sector_mix": [{"sector": k, "stocks": int(v)} for k, v in sectors.items()],
        "verdict": _verdict(s_calm, halves, p_sharpe, s_nifty),
        "exam_start": EXAM_START, "exam": exam, "now": now, "source": source,
        "bias_note": ("Built from NSE's daily files as they were: each month's top 500 by money traded, "
                      "including companies that later fell or were delisted. ETFs, REITs and index look-alikes left out. "
                      "Limits: a symbol change looks like a new company; a delisted share is sold at its last price.")
                     if source == "pit" else ("Today's Nifty 500 list leaves out companies that shrank or failed since 2021 "
                      "(survivorship bias). The luck test uses the same list, so it is fairer than the Nifty comparison.")
                     if pn.universe == "Nifty 500" else
                     ("Only the Nifty 50 is downloaded, so the calmest 10 of ~49 stocks are tested. "
                      "Run step12_lowvol.py on the laptop to test the Nifty 500."),
    }


def current_picks(n: int | None = None, source: str = "list") -> dict:
    """The calmest stocks as of the latest close: what the rule would hold next month.
    Written to data/lab/lowvol_picks.csv once per month so the future can grade it (forward test)."""
    pn = make_panel(source, exam=True)
    n = n or pn.top
    vol, traded = scores(pn)
    i = len(pn.days) - 1
    v, t = vol.iloc[i], traded.iloc[i]
    ok = v.notna() & t.notna() & (t >= MIN_TRADED)
    if hasattr(pn, "extra_ok"):
        ok &= pd.Series(pn.extra_ok(i), index=ok.index)
    if getattr(pn, "rank_limit", None):
        ok &= t.where(ok).rank(ascending=False) <= pn.rank_limit
    best = v[ok].sort_values().head(n)
    as_of = str(pn.days[i].date())
    rows = [{"symbol": s, "vol_pct": round(float(x * np.sqrt(252) * 100), 1),
             "traded_cr": round(float(t[s] / CRORE), 1), "sector": pn.industry.get(s) or "Unknown"} for s, x in best.items()]
    try:
        PICKS_LOG.parent.mkdir(parents=True, exist_ok=True)
        month = as_of[:7]
        old = pd.read_csv(PICKS_LOG) if PICKS_LOG.exists() else pd.DataFrame(columns=["as_of"])
        seen = old[old["as_of"].astype(str).str.startswith(month)]
        if "universe" not in seen or not (seen["universe"] == pn.universe).any():
            pd.DataFrame([{"as_of": as_of, "universe": pn.universe, **r} for r in rows]).to_csv(
                PICKS_LOG, mode="a", header=not PICKS_LOG.exists(), index=False)
    except Exception as e:
        print(f"Could not log picks: {e}")
    return {"as_of": as_of, "eligible": int(ok.sum()), "picks": rows}


def data_version(source: str = "list") -> float:
    """Newest price file this exam reads. Re-run only when those prices change
    (the big downloads are separate steps, so the daily run does not trigger a slow re-test)."""
    if source == "pit":
        from bot.pit import PANEL
        return PANEL.stat().st_mtime if PANEL.exists() else 0.0
    use500 = LIST500.exists() and DAILY500.exists()
    files = list((DAILY500 if use500 else DAILY50).glob("*.csv"))
    return max((f.stat().st_mtime for f in files), default=0.0)


def load_or_run(refresh: bool = False, version: float | None = None, source: str = "list") -> dict:
    if source == "pit":
        from bot.pit import available
        if not available():
            return {"ready": False, "source": "pit",
                    "reason": "Point-in-time data is not downloaded yet. On the laptop run: venv\\Scripts\\python step13_pit.py (about an hour, once)."}
    version = data_version(source) if version is None else version
    cache = CACHE if source == "list" else CACHE.with_name(f"lowvol_{source}.json")
    if cache.exists() and not refresh:
        d = json.loads(cache.read_text(encoding="utf-8"))
        if d.get("_version") == version:
            return d
    res = run(source=source)
    res["_version"] = version
    res["_made"] = datetime.now().isoformat(timespec="seconds")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(res, default=str), encoding="utf-8")
    return res
