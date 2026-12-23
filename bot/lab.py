"""
bot/lab.py - the Strategy Lab (day 10). YOU write a rule; the lab gives it an exam.

A rule is "IF these things are true at today's close, THEN buy these stocks at tomorrow's open
and hold N days". Example:

    IF   Brent crude fell more than 5% in the last 5 days
    AND  the Nifty is above its 200-day average
    THEN buy ASIANPAINT, hold 10 days (stop-loss 6%)

The exam (every rule gets the same one):
  1. Real costs: brokerage, STT, GST, stamp duty, DP charge and slippage on every trade.
  2. Against the Nifty: each trade is compared with the Nifty over the SAME days ("excess").
     Making 3% while the Nifty made 4% is a loss of skill, not a win.
  3. Luck test: 2,000 fake versions of the rule that buy the same stocks on RANDOM days.
     If 20% of random versions do as well, your rule's result is 20% likely to be luck.
  4. Both halves: the rule must work in the first half of the years AND the second half.
     An edge that only existed in 2022 is history, not an edge.
  5. Scenarios: rising vs falling market, calm vs wild market. Many rules only work in one.

WHAT THE LAB NEVER DOES: look at the future. A rule decides at today's close using data up
to today; foreign markets (oil, Nasdaq...) close after India, so the lab only lets a rule
see their PREVIOUS day's close. Trades start at the NEXT open.

FRESH EXAM: data from LAB_EXAM_START (1 Dec 2026) on is locked. Build and tune rules on the
past; when you have ONE rule you believe in, unlock the exam once (exam=True) and it is
judged on days nobody has seen. Every unlock is logged in data/lab/exam_log.csv.

CODING IDEAS: a small "rule language" stored as JSON, vectorised pandas conditions,
a simulation loop with non-overlapping trades, Monte Carlo (random) baselines with numpy.
STOCK IDEAS: event studies, excess return vs a benchmark, base rate, regimes, multiple testing.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime

import numpy as np
import pandas as pd

import config
from bot.costs import charges

LAB_DIR = config.DATA_DIR / "lab"
MACRO_DIR = config.DATA_DIR / "macro"
PROFILE_FILE = config.DATA_DIR / "company_profiles.json"
EXAM_START = getattr(config, "LAB_EXAM_START", "2026-12-01")

# Outside series a rule can use: name -> (Yahoo ticker, label, same_day)
# same_day=False: the market closes AFTER India (US, commodities), so on an Indian day the
# rule may only use its PREVIOUS close. India VIX is Indian, so same day is fine.
FACTORS = {
    "oil": ("BZ=F", "Brent crude oil", False),
    "usdinr": ("INR=X", "US dollar in rupees (up = weaker rupee)", False),
    "nasdaq": ("^IXIC", "Nasdaq (US tech)", False),
    "sp500": ("^GSPC", "S&P 500 (US market)", False),
    "gold": ("GC=F", "Gold", False),
    "aluminium": ("ALI=F", "Aluminium", False),
    "copper": ("HG=F", "Copper", False),
    "accenture": ("ACN", "Accenture share price", False),
    "indiavix": ("^INDIAVIX", "India VIX (fear gauge)", True),
}

MEASURES = {
    "change": "% change over the last N days",
    "vs_sma": "% above (+) or below (-) its N-day average",
    "level": "its value (price, rate or index level)",
    "pctile": "percentile of today's value vs the last year (0 = lowest, 100 = highest)",
    "vol_pctile": "percentile of its N-day volatility vs the last year (100 = wildest)",
}

# Ready-made rules to start from. Each one is a QUESTION, not a claim: run it and see.
EXAMPLES = [
    {"name": "Oil crash, buy paint makers",
     "why": "Paint is made from crude-oil chemicals, so cheaper oil should mean fatter margins.",
     "when": [{"series": "oil", "measure": "change", "days": 5, "op": "<", "value": -5}],
     "then": {"stocks": ["ASIANPAINT"], "hold": 10}},
    {"name": "Oil jump, buy ONGC",
     "why": "ONGC sells the oil it pumps, so a higher price should mean more profit.",
     "when": [{"series": "oil", "measure": "change", "days": 5, "op": ">", "value": 5}],
     "then": {"stocks": ["ONGC"], "hold": 10}},
    {"name": "Weak rupee, buy IT exporters",
     "why": "TCS and Infosys earn in dollars and pay salaries in rupees.",
     "when": [{"series": "usdinr", "measure": "change", "days": 20, "op": ">", "value": 1.5}],
     "then": {"stocks": ["TCS", "INFY", "HCLTECH", "TECHM"], "hold": 20}},
    {"name": "US tech rally, buy Indian IT",
     "why": "Indian IT sells to US companies; a Nasdaq rally may mean bigger tech budgets.",
     "when": [{"series": "nasdaq", "measure": "change", "days": 5, "op": ">", "value": 3}],
     "then": {"sector": "Technology", "hold": 5}},
    {"name": "Buy the fear",
     "why": "Your pattern screen found +2.56% in the 20 days after VIX spikes vs +0.70% normally.",
     "when": [{"series": "NIFTY", "measure": "vol_pctile", "days": 20, "op": ">", "value": 90}],
     "then": {"stocks": ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS"], "hold": 20}},
    {"name": "Buy the fear (the index itself)",
     "why": "Same signal, but buy the whole Nifty (an ETF). Judged against random days, not the Nifty.",
     "when": [{"series": "NIFTY", "measure": "vol_pctile", "days": 20, "op": ">", "value": 90}],
     "then": {"index": True, "hold": 20}},
    {"name": "Dip in an uptrend",
     "why": "A strong stock that falls 5% in a week may bounce. SELF means each stock tests itself.",
     "when": [{"series": "SELF", "measure": "change", "days": 5, "op": "<", "value": -5},
              {"series": "SELF", "measure": "vs_sma", "days": 200, "op": ">", "value": 0}],
     "then": {"all": True, "hold": 10, "stop": 7}},
    {"name": "Aluminium up, buy HINDALCO",
     "why": "Your pattern screen's strongest link: HINDALCO moves +0.60% per 1% aluminium move.",
     "when": [{"series": "aluminium", "measure": "change", "days": 5, "op": ">", "value": 3}],
     "then": {"stocks": ["HINDALCO"], "hold": 10}},
    {"name": "Accenture up, buy Indian IT",
     "why": "Your pattern screen: 14 clear links between Accenture and Indian IT stocks.",
     "when": [{"series": "accenture", "measure": "change", "days": 5, "op": ">", "value": 4}],
     "then": {"sector": "Technology", "hold": 10}},
]


# ---------------------------------------------------------------- data
def download_factors() -> dict:
    """Download 5 years of every outside series into data/macro/ (needs internet)."""
    import yfinance as yf

    from bot.data_layer import clean
    MACRO_DIR.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, (tk, label, _) in FACTORS.items():
        try:
            df = clean(yf.download(tk, period="5y", interval="1d", auto_adjust=True, progress=False, threads=False))
            if not df.empty:
                df.to_csv(MACRO_DIR / f"{name}.csv")
            out[name] = len(df)
            print(f"{label} ({tk}): {len(df)} days")
        except Exception as e:
            out[name] = 0
            print(f"{label} ({tk}): FAILED ({e})")
    return out


class Market:
    """All prices the lab needs, loaded once. Cut at EXAM_START unless exam=True."""

    def __init__(self, exam: bool = False):
        from bot.backtest import load_universe
        from bot.data_layer import load
        cut = None if exam else pd.Timestamp(EXAM_START)
        self.data = {s: (df[df.index < cut] if cut is not None else df).sort_index()
                     for s, df in load_universe(include_holdout=True).items()}
        nf = load(config.BENCHMARK).sort_index()
        self.nifty = nf[nf.index < cut] if cut is not None else nf
        self.days = self.nifty.index
        self.profiles = json.loads(PROFILE_FILE.read_text(encoding="utf-8")) if PROFILE_FILE.exists() else {}
        self._factors = {}

    def sector(self, sym):
        return (self.profiles.get(sym) or {}).get("sector")

    def sectors(self):
        return sorted({self.sector(s) for s in self.data if self.sector(s)})

    def factor(self, name) -> pd.Series:
        if name not in self._factors:
            p = MACRO_DIR / f"{name}.csv"
            if not p.exists():
                raise LabError(f"No data for '{name}' yet. Run step10_lab.py on your laptop once to download it.")
            s = pd.read_csv(p, index_col="Date", parse_dates=True)["Close"].sort_index()
            s = s[~s.index.duplicated(keep="last")]
            s.index = pd.to_datetime(s.index).tz_localize(None) if getattr(s.index, "tz", None) else s.index
            al = s.reindex(s.index.union(self.days)).ffill().reindex(self.days)
            if not FACTORS[name][2]:
                al = al.shift(1)       # only yesterday's foreign close is known at India's close
            self._factors[name] = al
        return self._factors[name]

    def series(self, name, self_symbol=None) -> pd.Series:
        if name == "SELF":
            return self.data[self_symbol]["Close"].reindex(self.days)
        if name == "NIFTY":
            return self.nifty["Close"]
        if name in FACTORS:
            return self.factor(name)
        if name in self.data:
            return self.data[name]["Close"].reindex(self.days)
        raise LabError(f"Unknown series '{name}'. Use NIFTY, SELF, a stock symbol or one of {list(FACTORS)}.")

    def available(self):
        return {n: (MACRO_DIR / f"{n}.csv").exists() for n in FACTORS}


class LabError(ValueError):
    pass


# ---------------------------------------------------------------- the rule language
def measure(s: pd.Series, how: str, days: int) -> pd.Series:
    days = max(1, int(days))
    if how == "change":
        return s.pct_change(days, fill_method=None) * 100
    if how == "vs_sma":
        return (s / s.rolling(days).mean() - 1) * 100
    if how == "level":
        return s
    if how == "pctile":
        return s.rolling(252, min_periods=120).apply(lambda w: (w <= w[-1]).mean() * 100, raw=True)
    if how == "vol_pctile":
        vol = s.pct_change(fill_method=None).rolling(days).std()
        return vol.rolling(252, min_periods=120).apply(lambda w: (w <= w[-1]).mean() * 100, raw=True)
    raise LabError(f"Unknown measure '{how}'. Use one of {list(MEASURES)}.")


OPS = {"<": np.less, ">": np.greater, "<=": np.less_equal, ">=": np.greater_equal}


def condition(mk: Market, c: dict, sym=None) -> pd.Series:
    if c.get("op") not in OPS:
        raise LabError(f"Operator must be one of {list(OPS)}")
    m = measure(mk.series(c["series"], sym), c.get("measure", "change"), c.get("days", 5))
    return pd.Series(OPS[c["op"]](m.values, float(c["value"])), index=m.index) & m.notna()


def describe(rule: dict) -> str:
    def one(c):
        name = c["series"] if c["series"] in ("NIFTY", "SELF") else FACTORS.get(c["series"], (0, c["series"]))[1]
        what = {"change": f"{c.get('days', 5)}-day change", "vs_sma": f"distance from {c.get('days')}-day average",
                "level": "level", "pctile": "1-year percentile",
                "vol_pctile": f"{c.get('days')}-day volatility percentile"}.get(c.get("measure", "change"), c.get("measure"))
        unit = "" if c.get("measure") in ("level", "pctile", "vol_pctile") else "%"
        return f"{name} {what} {c['op']} {c['value']}{unit}"
    t = rule.get("then", {})
    who = "the Nifty 50 index (ETF)" if t.get("index") else ", ".join(t["stocks"]) if t.get("stocks") else (f"all {t['sector']} stocks" if t.get("sector") else "every Nifty 50 stock")
    extra = (f", stop-loss {t['stop']}%" if t.get("stop") else "") + (f", take profit {t['take']}%" if t.get("take") else "")
    return f"IF {' AND '.join(one(c) for c in rule['when'])} THEN buy {who} at the next open, hold {t.get('hold', 10)} days{extra}"


def targets(mk: Market, then: dict) -> list[str]:
    if then.get("index"):
        return ["NIFTY"]                  # buy the index itself (in real life: a Nifty ETF such as NIFTYBEES)
    if then.get("stocks"):
        bad = [s for s in then["stocks"] if s not in mk.data]
        if bad:
            raise LabError(f"Not in the saved Nifty 50 data: {', '.join(bad)}")
        return list(then["stocks"])
    if then.get("sector"):
        out = [s for s in mk.data if mk.sector(s) == then["sector"]]
        if not out:
            raise LabError(f"No stocks in sector '{then['sector']}'. Sectors: {mk.sectors()}")
        return out
    return list(mk.data)


# ---------------------------------------------------------------- costs
def round_trip_cost(trade_value: float = 10_000) -> float:
    """All charges for one buy + one sell of Rs 10,000, plus slippage on both sides, as a fraction."""
    c = charges("BUY", 1, trade_value)["total"] + charges("SELL", 1, trade_value)["total"]
    return c / trade_value + 2 * config.SLIPPAGE


# ---------------------------------------------------------------- simulation
def simulate(sig: np.ndarray, o, h, l, no, nc, hold, stop, take, cost, start_i=0):
    """Trades for ONE stock. sig[i] = rule true at close i -> buy at open i+1.
    Exit at the open `hold` days after entry, or earlier at the stop / target price.
    One trade at a time per stock (no stacking)."""
    n, out, free = len(o), [], 0
    for s in np.flatnonzero(sig):
        e = s + 1
        if e < max(free, start_i) or e >= n or not np.isfinite(o[e]):
            continue
        entry, x, xi, why = o[e], None, e + hold, "time"
        for k in range(e, min(e + hold, n)):
            if stop and l[k] <= entry * (1 - stop / 100):
                x, xi, why = (min(o[k], entry * (1 - stop / 100)) if k > e else entry * (1 - stop / 100)), k, "stop"
                break
            if take and h[k] >= entry * (1 + take / 100):
                x, xi, why = (max(o[k], entry * (1 + take / 100)) if k > e else entry * (1 + take / 100)), k, "target"
                break
        if x is None:
            if xi >= n:
                break                     # still open at the end of the data
            x = o[xi]
        gross = x / entry - 1
        nx = nc[xi] if why != "time" else no[xi]
        nifty = nx / no[e] - 1
        net = gross - cost
        out.append((s, e, xi, entry, x, gross, net, nifty, net - nifty, why))
        free = xi if why == "time" else xi + 1
    return out


def _random_baseline(arrs, counts, hold, cost, sims=2000, seed=7, start_i=0):
    """Mean excess of `sims` fake rules that buy the same stocks, same number of times,
    on random days, with the same hold (no stop). Returns (sim_means, base_rate)."""
    rng = np.random.default_rng(seed)
    total = np.zeros(sims)
    n_all = 0
    allx = []
    for sym, k in counts.items():
        o, no = arrs[sym]
        e = np.arange(max(1, start_i), len(o) - hold)   # every possible entry day
        ex = (o[e + hold] / o[e] - 1 - cost) - (no[e + hold] / no[e] - 1)
        ok = np.isfinite(ex)
        ex = ex[ok]
        if not len(ex):
            continue
        allx.append(ex)
        pick = rng.integers(0, len(ex), size=(sims, k))
        total += ex[pick].sum(axis=1)
        n_all += k
    base = float(np.concatenate(allx).mean() * 100) if allx else None
    return (total / max(n_all, 1)) * 100, base


def _stats(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"trades": 0}
    ex = df["excess"]
    sd = ex.std(ddof=1) if len(ex) > 1 else np.nan
    return {"trades": int(len(df)), "avg_net_pct": round(df["net"].mean() * 100, 2),
            "avg_nifty_pct": round(df["nifty"].mean() * 100, 2),
            "avg_excess_pct": round(ex.mean() * 100, 2), "win_rate": round((df["net"] > 0).mean() * 100, 1),
            "beat_nifty_rate": round((ex > 0).mean() * 100, 1),
            "t_stat": round(float(ex.mean() / (sd / np.sqrt(len(ex)))), 2) if sd and np.isfinite(sd) and sd > 0 else None,
            "best_pct": round(df["net"].max() * 100, 2), "worst_pct": round(df["net"].min() * 100, 2),
            "profit_rs_per_10k": round(float(df["net"].sum() * 10_000)),
            "excess_rs_per_10k": round(float(ex.sum() * 10_000))}


def _rule_id(rule):
    core = json.dumps({"when": rule["when"], "then": rule["then"]}, sort_keys=True)
    return hashlib.sha1(core.encode()).hexdigest()[:10]


def _log(rule, res, exam):
    LAB_DIR.mkdir(parents=True, exist_ok=True)
    f = LAB_DIR / ("exam_log.csv" if exam else "tests.csv")
    new = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["time", "rule_id", "name", "rule", "trades", "avg_excess_pct", "p_luck", "verdict"])
        s = res["stats"]
        w.writerow([datetime.now().isoformat(timespec="seconds"), res["rule_id"], rule.get("name", ""), res["text"],
                    s.get("trades", 0), s.get("avg_excess_pct"), res.get("p_luck"), res["verdict"]["word"]])


def rules_tested() -> int:
    f = LAB_DIR / "tests.csv"
    if not f.exists():
        return 0
    return int(pd.read_csv(f)["rule_id"].nunique())


# ---------------------------------------------------------------- the exam
def run_rule(rule: dict, exam: bool = False, mk: Market | None = None, log: bool = True, max_trades: int | None = 200) -> dict:
    if not rule.get("when"):
        raise LabError("A rule needs at least one IF condition.")
    then = rule.get("then") or {}
    hold = int(then.get("hold", 10))
    if not 1 <= hold <= 120:
        raise LabError("Hold must be between 1 and 120 trading days.")
    stop, take = float(then.get("stop") or 0), float(then.get("take") or 0)
    mk = mk or Market(exam=exam)
    syms = targets(mk, then)
    cost = round_trip_cost()

    shared = [c for c in rule["when"] if c["series"] != "SELF"]
    own = [c for c in rule["when"] if c["series"] == "SELF"]
    base_sig = pd.Series(True, index=mk.days)
    for c in shared:
        base_sig &= condition(mk, c)

    no = mk.nifty["Open"].to_numpy(float)
    nc = mk.nifty["Close"].to_numpy(float)
    start_i = int(mk.days.searchsorted(pd.Timestamp(EXAM_START))) if exam else 0
    rows, arrs, today = [], {}, []
    # Buying the index: compare with doing nothing (cash), so the "Nifty" leg is flat (all ones).
    bench_o, bench_c = (np.ones_like(no), np.ones_like(nc)) if then.get("index") else (no, nc)
    for sym in syms:
        df = mk.nifty if sym == "NIFTY" else mk.data[sym].reindex(mk.days)
        sig = base_sig.copy()
        for c in own:
            sig &= condition(mk, c, sym)
        o, h, l = (df[k].to_numpy(float) for k in ("Open", "High", "Low"))
        arrs[sym] = (o, bench_o)
        if len(sig) and bool(sig.iloc[-1]):
            today.append(sym)
        for s, e, xi, entry, x, gross, net, nifty, excess, why in simulate(sig.to_numpy(), o, h, l, bench_o, bench_c, hold, stop, take, cost, start_i):
            rows.append({"symbol": sym, "signal": mk.days[s], "entry_date": mk.days[e], "exit_date": mk.days[xi],
                         "entry": entry, "exit": x, "gross": gross, "net": net, "nifty": nifty, "excess": excess, "exit_reason": why})
    t = pd.DataFrame(rows)
    res = {"rule_id": _rule_id(rule), "name": rule.get("name") or "My rule", "text": describe(rule), "exam": exam,
           "period": [str(mk.days[start_i].date()) if len(mk.days) else None, str(mk.days[-1].date()) if len(mk.days) else None],
           "cost_pct": round(cost * 100, 3), "stocks": syms, "fires_today": today,
           "fires_today_date": str(mk.days[-1].date()) if len(mk.days) else None, "stats": _stats(t)}

    if t.empty:
        res.update(verdict={"word": "No trades", "tone": "muted",
                            "text": "The rule never fired in this period. Loosen a condition (smaller move, shorter window)."},
                   p_luck=None, halves=[], years=[], scenarios=[], curve=[], trades=[], luck_hist=[], base_rate_pct=None)
    else:
        t = t.sort_values("entry_date").reset_index(drop=True)
        # luck test
        counts = t["symbol"].value_counts().to_dict()
        sims, base = _random_baseline(arrs, counts, hold, cost, start_i=start_i)
        obs = t["excess"].mean() * 100
        p = float((sims >= obs).mean())
        res["p_luck"] = round(p, 3)
        res["base_rate_pct"] = round(base, 2) if base is not None else None
        hist, edges = np.histogram(sims, bins=30)
        res["luck_hist"] = [{"x": round(float((edges[i] + edges[i + 1]) / 2), 3), "n": int(hist[i])} for i in range(len(hist))]
        # halves: split the calendar period in two
        mid = mk.days[start_i] + (mk.days[-1] - mk.days[start_i]) / 2
        first, second = t[t["entry_date"] < mid], t[t["entry_date"] >= mid]
        res["halves"] = [{"label": f"First half (to {mid.date()})", **_stats(first)},
                         {"label": f"Second half (from {mid.date()})", **_stats(second)}]
        res["years"] = [{"label": str(y), **_stats(g)} for y, g in t.groupby(t["entry_date"].dt.year)]
        # scenarios at the signal day
        sma200 = mk.nifty["Close"].rolling(200).mean()
        volp = measure(mk.nifty["Close"], "vol_pctile", 20)
        up = (mk.nifty["Close"] > sma200).reindex(t["signal"]).to_numpy()
        wild = (volp > 50).reindex(t["signal"]).to_numpy()
        res["scenarios"] = [
            {"label": "Rising market (Nifty above its 200-day average)", **_stats(t[up])},
            {"label": "Falling market (Nifty below its 200-day average)", **_stats(t[~up])},
            {"label": "Calm market (Nifty volatility below its 1-year middle)", **_stats(t[~wild])},
            {"label": "Wild market (Nifty volatility above its 1-year middle)", **_stats(t[wild])},
        ]
        # cumulative curve, Rs 10,000 per trade, by exit date
        c = t.sort_values("exit_date")
        pts = {str(d.date()): (pn, ex) for d, pn, ex in zip(c["exit_date"], c["net"].cumsum(), c["excess"].cumsum())}
        res["curve"] = [{"time": d, "profit": round(float(pn) * 10_000), "excess": round(float(ex) * 10_000)}
                        for d, (pn, ex) in pts.items()]           # one point per day (charts need unique dates)
        res["trades"] = [{**{k: (str(v.date()) if isinstance(v, pd.Timestamp) else v) for k, v in r.items()},
                          "gross": round(r["gross"] * 100, 2), "net": round(r["net"] * 100, 2),
                          "nifty": round(r["nifty"] * 100, 2), "excess": round(r["excess"] * 100, 2),
                          "entry": round(r["entry"], 2), "exit": round(r["exit"], 2)}
                         for r in (t.tail(max_trades) if max_trades else t).to_dict("records")][::-1]
        res["benchmark"] = "cash" if then.get("index") else "Nifty"
        res["verdict"] = verdict(res)
    res["rules_tested"] = rules_tested() + (0 if exam else 1)
    if log:
        _log(rule, res, exam)
    return res


def verdict(res) -> dict:
    s, p = res["stats"], res["p_luck"]
    vs = "cash" if res.get("benchmark") == "cash" else "the Nifty"
    halves = [h.get("avg_excess_pct") for h in res["halves"] if h.get("trades", 0) >= 5]
    both = len(halves) == 2 and all(x > 0 for x in halves)
    n, ex = s["trades"], s["avg_excess_pct"]
    if n < 20:
        return {"word": "Too few trades", "tone": "muted",
                "text": f"Only {n} trades. Under 20, one or two lucky trades decide everything. Widen the rule or add stocks."}
    if ex <= 0:
        return {"word": "No edge", "tone": "bad",
                "text": f"After costs it did {ex:+.2f}% per trade against {vs} over the same days. {'Doing nothing' if vs == 'cash' else 'Holding the Nifty'} was better."}
    if p < 0.05 and both:
        return {"word": "Promising", "tone": "good",
                "text": f"Beat {vs} by {ex:+.2f}% per trade, worked in both halves, and only {p:.0%} of random versions did as well. "
                        f"Next: run it on the fresh exam data before trusting it."}
    if p < 0.05:
        return {"word": "Mixed", "tone": "warn",
                "text": f"Beat luck overall ({p:.0%} of random versions did as well) but failed in one half. The edge may have faded."}
    return {"word": "Could be luck", "tone": "warn",
            "text": f"Beat {vs} by {ex:+.2f}% per trade, but {p:.0%} of random versions did as well. Not enough evidence."}


def meta() -> dict:
    mk = Market()
    return {"factors": [{"name": n, "label": l, "ticker": tk, "available": (MACRO_DIR / f"{n}.csv").exists()}
                        for n, (tk, l, _) in FACTORS.items()],
            "measures": MEASURES, "ops": list(OPS), "stocks": sorted(mk.data), "sectors": mk.sectors(),
            "examples": EXAMPLES, "exam_start": EXAM_START, "cost_pct": round(round_trip_cost() * 100, 3),
            "data_to": str(mk.days[-1].date()), "rules_tested": rules_tested()}
