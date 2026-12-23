"""
api/main.py - the FastAPI backend. It turns the bot's Python functions into web
addresses (endpoints) that the React app calls, and it serves the React app itself.

Start it with run_app.bat, then open http://localhost:8000
Every endpoint is listed, with a "Try it out" button, at http://localhost:8000/docs

How it fits together:
    React page  --fetch("/api/picks")-->  FastAPI  --calls-->  bot/*.py  --reads-->  data/*.csv
    React page  <------- JSON -----------  FastAPI

CODING IDEAS: REST endpoints (GET reads, POST/PUT sends data), JSON, query parameters,
path parameters, caching expensive work, serving static files, a single-page-app fallback.
STOCK IDEAS: nothing new here; this file only exposes what bot/ already computes.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from functools import lru_cache

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import config
from bot import risk_groups
from bot.backtest import load_benchmark, load_universe, run_backtest
from bot.costs import charges
from bot.indicators import breadth, sma
from bot.live import analyst_table, build_strategy, load_fundamentals, load_state
from bot.metrics import drawdown, report

app = FastAPI(title="NSE Paper-Trading Bot API",
              description="Simulated money, real NSE prices and costs. Nothing here places real orders.")
LOCAL_NAMES = {"localhost", "127.0.0.1", "[::1]"}


def from_this_computer(host: str | None, origin: str | None) -> bool:
    """True when the request was sent to localhost, and not by a page of some other website.
    Any site open in the same browser can send requests to http://localhost:8000. Its own address then stands in the Origin
    header; and a site that points its own name at this computer is given away by the Host header."""
    name = lambda x: x[: x.index("]") + 1] if x.startswith("[") and "]" in x else x.split(":")[0]  # noqa: E731
    if name((host or "").lower()) not in LOCAL_NAMES:
        return False
    return not origin or (origin.lower().startswith(("http://", "https://")) and name(origin.lower().split("//", 1)[1]) in LOCAL_NAMES)


@app.middleware("http")
async def only_this_computer(request, call_next):
    if not from_this_computer(request.headers.get("host"), request.headers.get("origin")):
        return JSONResponse({"detail": "This app answers only pages opened on this computer (http://localhost:8000)."}, status_code=403)
    return await call_next(request)


WEB_DIST = config.PROJECT_DIR / "web" / "dist"
PROFILE_FILE = config.DATA_DIR / "profile.json"
CACHE_DIR = config.DATA_DIR / "cache"


# ------------------------------------------------------------------ helpers
def clean(x):
    """Make anything JSON-safe: DataFrames, numpy numbers, dates, and NaN -> null."""
    if isinstance(x, pd.DataFrame):
        return [clean(r) for r in x.reset_index().to_dict("records")] if x.index.name else \
            [clean(r) for r in x.to_dict("records")]
    if isinstance(x, pd.Series):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (pd.Timestamp, datetime, date)):
        return x.isoformat()[:10] if getattr(x, "hour", 0) == 0 and getattr(x, "minute", 0) == 0 \
            else x.isoformat()
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if math.isnan(x) or math.isinf(x) else float(x)
    if isinstance(x, np.bool_):
        return bool(x)
    if x is pd.NaT or x is None:
        return None
    return x


def ok(x):
    return JSONResponse(clean(x))


def data_version() -> float:
    """Newest modification time of any price file. When the daily run downloads new candles
    this number changes, so every cache keyed on it refreshes by itself."""
    files = list(config.DAILY_DIR.glob("*.csv"))
    return max((f.stat().st_mtime for f in files), default=0.0)


def series_points(s: pd.Series, digits: int = 2) -> list[dict]:
    """A price series -> [{"time": "2024-01-02", "value": 123.4}, ...] (the chart library's format)."""
    s = s.dropna()
    return [{"time": str(i.date()), "value": round(float(v), digits)} for i, v in s.items()]


# ------------------------------------------------------------------ cached loaders
@lru_cache(maxsize=2)
def _universe(version: float):
    return load_universe(include_holdout=True), load_benchmark(include_holdout=True)


def universe():
    return _universe(data_version())


@lru_cache(maxsize=2)
def _analysts(version: float) -> pd.DataFrame:
    return analyst_table()


@lru_cache(maxsize=2)
def _risk(version: float) -> pd.DataFrame:
    data, bench = universe()
    return risk_groups.score_table(data, bench)


@lru_cache(maxsize=1)
def _risk_validation(version: float) -> pd.DataFrame:
    data, bench = universe()
    return risk_groups.validate(data, bench)


@lru_cache(maxsize=1)
def _strategy(version: float):
    data, bench = universe()
    return build_strategy(data, bench, load_fundamentals())


# ------------------------------------------------------------------ endpoints
def _nse_brief():
    """Last cross-check against NSE's own daily files (bot/nse_data.py), for the status strip."""
    from bot.nse_data import last_check
    c = last_check()
    return None if not c else {"ok": c.get("ok"), "summary": c.get("summary"), "checked_at": c.get("checked_at"),
                               "problems": (c.get("mismatch") or [])[:8] + (c.get("corporate_action") or [])[:4]}


@app.get("/api/health")
def health():
    data, bench = universe()
    st = load_state()
    return ok({"status": "ok", "stocks": len(data), "last_candle": bench.index[-1],
               "bot_last_day": st["last_day"] if st else None,
               "bot_saved_at": st.get("saved_at") if st else None,
               "nse": _nse_brief(), "momentum": _momentum_brief(),
               "server_time": datetime.now().isoformat(timespec="seconds")})


def _momentum_brief():
    """For the status strip: how fresh the momentum paper books and the NSE files are."""
    try:
        from bot import forward, nse_data
        g = forward.load()
        files = sorted(nse_data.RAW_DIR.glob("bhav_*.bin")) if nse_data.RAW_DIR.exists() else []
        f = files[-1].stem[5:] if files else None
        return {"ready": bool(g.get("ready")), "last_day": g.get("last_day"),
                "nse_file_day": f"{f[:4]}-{f[4:6]}-{f[6:8]}" if f else None, "books": len(forward.BOOKS)}
    except Exception as e:  # the strip must never break the page
        return {"ready": False, "error": str(e)}


@app.get("/api/overview")
def overview():
    data, bench = universe()
    st = load_state()
    a = _analysts(data_version())
    br = breadth({s: df["Close"] for s, df in data.items()})
    out = {"last_candle": bench.index[-1], "nifty": float(bench.iloc[-1]),
           "nifty_1d_pct": float(bench.pct_change().iloc[-1] * 100),
           "breadth_pct": float(br.dropna().iloc[-1]) if br.notna().any() else None,
           "stocks": len(data), "buy_signals": int(a["Signal"].sum()),
           "strategy": st["strategy"] if st else None, "account": None}
    if st:
        b = st["broker"]
        eq = config.LIVE_DIR / "equity.csv"
        last_eq = float(pd.read_csv(eq)["equity"].iloc[-1]) if eq.exists() else b["cash"]
        out["account"] = {"equity": last_eq, "cash": b["cash"], "start": b["starting_capital"],
                          "positions": len(b["positions"]), "open_orders": len(b["open_orders"]),
                          "last_day": st["last_day"]}
    hold = config.DATA_DIR / "holdout_log.csv"
    out["holdout"] = clean(pd.read_csv(hold).to_dict("records")) if hold.exists() else []
    return ok(out)


@app.get("/api/live")
def live():
    st = load_state()
    if not st:
        return ok({"started": False})
    data, _ = universe()
    b = st["broker"]
    positions = []
    for s, p in b["positions"].items():
        close = float(data[s]["Close"].iloc[-1]) if s in data else p["avg_price"]
        positions.append({"symbol": s, "qty": p["qty"], "avg_price": p["avg_price"], "close": close,
                          "value": close * p["qty"], "pnl": (close - p["avg_price"]) * p["qty"],
                          "pnl_pct": (close / p["avg_price"] - 1) * 100})

    def read(name):
        f = config.LIVE_DIR / name
        return pd.read_csv(f) if f.exists() else pd.DataFrame()

    reports = sorted((config.LIVE_DIR / "reports").glob("*.md"), reverse=True)
    return ok({"started": True, "last_day": st["last_day"], "saved_at": st.get("saved_at"),
               "strategy": st["strategy"], "risk": st["risk"],
               "cash": b["cash"], "start": b["starting_capital"], "realised_pnl": b["realised_pnl"],
               "total_charges": b["total_charges"], "positions": positions,
               "open_orders": b["open_orders"],
               "equity": read("equity.csv").to_dict("records"),
               "journal": read("journal.csv").tail(200).to_dict("records"),
               "trades": read("trades.csv").to_dict("records"),
               "reports": [r.stem for r in reports]})


@app.get("/api/live/report/{day}")
def live_report(day: str):
    f = config.LIVE_DIR / "reports" / f"{day}.md"
    if not f.exists() or not f.resolve().is_relative_to((config.LIVE_DIR / "reports").resolve()):
        raise HTTPException(404, "No report for that day")
    return ok({"day": day, "markdown": f.read_text(encoding="utf-8")})


@app.get("/api/risk-groups")
def risk_table():
    t = _risk(data_version()).copy()
    t.index.name = "symbol"
    return ok({"weights": risk_groups.WEIGHTS, "stocks": t})


@app.get("/api/risk-groups/validation")
def risk_validation():
    v = _risk_validation(data_version())
    v.index.name = "year"
    ordered = bool(((v["Low"] < v["Medium"]) & (v["Medium"] < v["High"])).all())
    return ok({"by_year": v, "always_ordered": ordered,
               "note": "Average REAL volatility (% a year) over the 21 trading days after each "
                       "month-end grouping. Low < Medium < High every year means the groups work."})


@app.get("/api/analysts")
def analysts():
    return ok(_analysts(data_version()))


PROFILES = {"Low": ["Low"], "Medium": ["Low", "Medium", "High"], "High": ["High"]}


@app.get("/api/picks")
def picks(per_group: int = 5, budget: float = config.STARTING_CAPITAL):
    """Top stocks in each risk group, ranked by the analyst panel.
    HONEST LABEL: this is a ranking, not a trained prediction. The predictor (phase 2-3)
    will replace the ranking with a tested probability once it passes its walk-forward."""
    v = data_version()
    risk, a = _risk(v), _analysts(v).set_index("Stock")
    groups = {}
    for g in risk_groups.LABELS:
        syms = [s for s in risk.index[risk["group"] == g] if s in a.index]
        rows = []
        for s in syms:
            r, x = risk.loc[s], a.loc[s]
            reasons = [{"name": n, "score": x[n], "reason": x[f"{n} reason"]}
                       for n in ["Trend", "Relative strength", "RSI", "Market breadth", "Fundamentals"]
                       if n in x.index and pd.notna(x[n])]
            price = r["last_close"]
            per_stock = budget / per_group
            rows.append({"symbol": s, "panel_score": x["Panel score"], "signal": int(x["Signal"]),
                         "risk_score": r["risk_score"], "volatility": r["volatility"] * 100,
                         "beta": r["beta"], "max_drawdown": r["max_drawdown"] * 100,
                         "price": price, "monthly_sigma": r["monthly_sigma"] * 100,
                         "range_low": price * (1 - r["monthly_sigma"]),
                         "range_high": price * (1 + r["monthly_sigma"]),
                         "shares_for_budget": int(per_stock // price) if price > 0 else 0,
                         "reasons": reasons})
        rows.sort(key=lambda z: (z["signal"], z["panel_score"]), reverse=True)
        groups[g] = rows[:per_group]
    return ok({"as_of": a["Date"].iloc[0], "groups": groups, "model": "analyst-panel-ranking",
               "honesty": "Ranked by today's analyst panel inside each risk group. This is NOT a "
                          "trained prediction yet. The typical monthly range is +/- one standard "
                          "deviation of past monthly moves: about 2 months in 3 land inside it."})


@app.get("/api/stocks")
def stocks():
    data, _ = universe()
    risk = _risk(data_version())
    return ok([{"symbol": s, "close": float(df["Close"].iloc[-1]),
                "change_pct": float(df["Close"].pct_change().iloc[-1] * 100),
                "group": risk["group"].get(s)} for s, df in sorted(data.items())])


@app.get("/api/stocks/{symbol}")
def stock(symbol: str, days: int = 500):
    data, bench = universe()
    symbol = symbol.upper()
    if symbol not in data:
        raise HTTPException(404, f"{symbol} is not in the saved universe")
    df = data[symbol]
    strat = _strategy(data_version())
    d = df.index[-1]
    tail = df.tail(days)
    candles = [{"time": str(i.date()), "open": round(r.Open, 2), "high": round(r.High, 2),
                "low": round(r.Low, 2), "close": round(r.Close, 2), "volume": float(r.Volume)}
               for i, r in tail.iterrows()]
    lines = {f"sma{n}": series_points(sma(df["Close"], n).loc[tail.index]) for n in (20, 50, 200)}
    nb = bench.reindex(tail.index).ffill()
    rel = {"stock": series_points(tail["Close"] / tail["Close"].iloc[0] * 100),
           "nifty": series_points(nb / nb.iloc[0] * 100)}
    risk = _risk(data_version())
    fund = load_fundamentals()
    return ok({"symbol": symbol, "as_of": d, "candles": candles, "lines": lines, "relative": rel,
               "signal": int(strat.signals(df).loc[d]), "panel_score": float(strat.score(df).loc[d]),
               "analysts": [{"name": n, "score": sc, "reason": why}
                            for n, (sc, why) in strat.explain(symbol, df, d).items()],
               "risk": risk.loc[symbol].to_dict() if symbol in risk.index else None,
               "fundamentals": fund.loc[symbol].to_dict() if fund is not None and symbol in fund.index
               else None})


@lru_cache(maxsize=16)
def _backtest(kind: str, fast: int, slow: int, version: float):
    from bot.risk import RiskManager
    from bot.strategies import AnalystPanel, SMATrend
    data, bm = load_universe(), load_benchmark()          # holdout stays locked here
    if kind == "final":
        opts = {k: v for k, v in config.LIVE_STRATEGY.items() if k not in ("fast", "slow")}
        strat = AnalystPanel(fast, slow, bench=bm,
                             breadth=breadth({s: d["Close"] for s, d in data.items()}), **opts)
        r = run_backtest(strat, data, start="2022-06-01", risk=RiskManager(**config.LIVE_RISK))
    else:
        r = run_backtest(SMATrend(fast, slow), data, start="2022-06-01")
    eq = r.equity
    bmc = bm[(bm.index >= eq.index[0]) & (bm.index <= eq.index[-1])]
    rep = report(r, bm)
    return {"strategy": r.strategy, "equity": series_points(eq, 0),
            "nifty": series_points(bmc / bmc.iloc[0] * eq.iloc[0], 0),
            "drawdown": series_points(drawdown(eq) * 100),
            "report": {c: rep[c].to_dict() for c in rep.columns},
            "trades": r.round_trips.sort_values("exit_time", ascending=False).to_dict("records")}


@app.get("/api/backtest")
def backtest(kind: str = "final", fast: int = 20, slow: int = 200):
    if kind not in ("final", "baseline"):
        raise HTTPException(400, "kind must be final or baseline")
    if fast >= slow:
        raise HTTPException(400, "fast must be shorter than slow")
    return ok(_backtest(kind, fast, slow, data_version()))


@app.get("/api/comparison")
def comparison():
    f = config.DATA_DIR / "strategy_comparison.csv"
    return ok(pd.read_csv(f).to_dict("records") if f.exists() else [])


@app.get("/api/walkforward")
def walkforward(refresh: bool = False):
    """About a minute the first time; then read from data/cache/walkforward.json."""
    from bot.walkforward import walk_forward
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    f = CACHE_DIR / "walkforward.json"
    v = data_version()
    if f.exists() and not refresh:
        saved = json.loads(f.read_text())
        if saved.get("version") == v:
            return JSONResponse(saved)
    res = walk_forward(progress=lambda *_: None)
    bm = load_benchmark()
    eq = res["oos_equity"]
    bm = bm[(bm.index >= eq.index[0]) & (bm.index <= eq.index[-1])]
    summary = res["summary"]
    out = clean({"version": v, "windows": res["windows"].to_dict("records"),
                 "equity": series_points(eq, 0), "nifty": series_points(bm / bm.iloc[0] * eq.iloc[0], 0),
                 "summary": {c: summary[c].to_dict() for c in summary.columns},
                 "avg_train_sharpe": res["avg_train_sharpe"], "avg_test_sharpe": res["avg_test_sharpe"]})
    f.write_text(json.dumps(out))
    return JSONResponse(out)


@app.get("/api/holdout")
def holdout():
    f = config.DATA_DIR / "holdout_log.csv"
    return ok({"start": config.HOLDOUT_START, "runs": pd.read_csv(f).to_dict("records") if f.exists() else []})


class CostIn(BaseModel):
    qty: int = Field(10, ge=1)
    buy_price: float = Field(1500, gt=0)
    sell_price: float = Field(1500, gt=0)
    product: str = "CNC"


@app.post("/api/costs")
def costs(c: CostIn):
    if c.product not in config.COSTS:
        raise HTTPException(400, "product must be CNC or MIS")
    buy = charges("BUY", c.qty, c.buy_price, c.product)
    sell = charges("SELL", c.qty, c.sell_price, c.product)
    gross = (c.sell_price - c.buy_price) * c.qty
    total = buy["total"] + sell["total"]
    breakeven = c.buy_price + total / c.qty
    return ok({"buy": buy, "sell": sell, "total_charges": total, "gross_pnl": gross,
               "net_pnl": gross - total, "charges_pct": total / (c.qty * c.buy_price) * 100,
               "breakeven_sell_price": breakeven})


class Profile(BaseModel):
    name: str = ""
    risk: str = "Medium"            # Low / Medium / High
    budget: float = 100000
    horizon_months: int = 1
    answers: dict = {}


@app.get("/api/profile")
def get_profile():
    if PROFILE_FILE.exists():
        return ok(json.loads(PROFILE_FILE.read_text()))
    return ok({**Profile().model_dump(), "saved": False})


@app.put("/api/profile")
def put_profile(p: Profile):
    if p.risk not in risk_groups.LABELS:
        raise HTTPException(400, "risk must be Low, Medium or High")
    PROFILE_FILE.write_text(json.dumps({**p.model_dump(), "saved": True}, indent=2))
    return ok({**p.model_dump(), "saved": True})


# ------------------------------------------------------------------ insight cards (day 9)
# Hover card, 5-minute report, patterns and glossary. Everything is computed once per data
# version and kept in memory, so hovering is instant.
from bot import macro, verdict  # noqa: E402

PROFILES_FILE = config.DATA_DIR / "company_profiles.json"
CARD_TERMS = ["pe", "roe", "beta", "volatility", "max_drawdown", "debt_to_equity",
              "factor_sensitivity", "market_cap", "profit_margin", "dividend_yield"]


def load_profiles() -> dict:
    return json.loads(PROFILES_FILE.read_text(encoding="utf-8")) if PROFILES_FILE.exists() else {}


def leader(profile: dict) -> dict | None:
    offs = profile.get("officers") or []
    pick = next((o for o in offs if "CEO" in (o.get("title") or "")), offs[0] if offs else None)
    if not pick:
        return None
    return {"name": " ".join((pick.get("name") or "").split()), "title": pick.get("title")}


def term_for(sym: str) -> str:
    """A different term each day, and different stocks show different terms."""
    k = (date.today().toordinal() + sum(map(ord, sym))) % len(CARD_TERMS)
    return CARD_TERMS[k]


@lru_cache(maxsize=1)
def _insights(version: float, profiles_mtime: float):
    data, bench = universe()
    risk = _risk(version)
    fund = load_fundamentals()
    fund = fund if fund is not None else pd.DataFrame()
    profiles = load_profiles()
    links, summary = macro.link_table(data, bench)
    moves = macro.recent_change()
    pem = verdict.sector_pe_medians(fund, profiles) if not fund.empty else {}
    out = {}
    for s, df in data.items():
        L = links[links["symbol"] == s].to_dict("records") if not links.empty else []
        out[s] = verdict.assess(s, df, bench, risk.loc[s].to_dict() if s in risk.index else None,
                                fund.loc[s].to_dict() if s in fund.index else None,
                                profiles.get(s), L, moves, pem)
    return {"verdicts": out, "links": links, "summary": summary, "moves": moves,
            "pe_medians": pem, "profiles": profiles}


def insights():
    m = PROFILES_FILE.stat().st_mtime if PROFILES_FILE.exists() else 0
    return _insights(data_version(), m)


def returns(close: pd.Series, days: int):
    return float(close.iloc[-1] / close.iloc[-1 - days] - 1) * 100 if len(close) > days else None


@app.get("/api/card/{symbol}")
def card(symbol: str):
    symbol = symbol.upper()
    data, bench = universe()
    if symbol not in data:
        raise HTTPException(404, f"{symbol} is not in the saved universe")
    ins = insights()
    df, p, v = data[symbol], ins["profiles"].get(symbol, {}), ins["verdicts"][symbol]
    tail = df["Close"].tail(126)
    nb = bench.reindex(tail.index).ffill()
    risk = _risk(data_version())
    links = ins["links"]
    flags = []
    if not links.empty:
        for L in links[(links["symbol"] == symbol) & (links["status"] == "clear")].to_dict("records"):
            flags.append(f"{macro.LABELS[L['factor']]}-sensitive ({'moves with' if L['beta'] > 0 else 'moves against'} it)")
    gl = {g["id"]: g for g in verdict.load_glossary()}
    t = gl[term_for(symbol)]
    return ok({"symbol": symbol, "name": p.get("name") or symbol, "industry": p.get("industry"),
               "sector": p.get("sector"), "city": p.get("city"), "leader": leader(p),
               "price": float(df["Close"].iloc[-1]), "change_pct": float(df["Close"].pct_change().iloc[-1] * 100),
               "as_of": df.index[-1], "group": risk["group"].get(symbol),
               "spark": [round(float(x / tail.iloc[0] * 100), 2) for x in tail],
               "spark_nifty": [round(float(x / nb.iloc[0] * 100), 2) for x in nb],
               "ret_6m": returns(df["Close"], 126), "nifty_6m": returns(bench, 126),
               "verdict": {k: v[k] for k in ("score", "word", "part_words", "missing", "label")},
               "top_grow": v["grow"][:1], "top_danger": v["danger"][:1], "macro_flags": flags,
               "term": {"id": t["id"], "term": t["term"], "one_line": t["one_line"]}})


@app.get("/api/report/{symbol}")
def stock_report(symbol: str):
    symbol = symbol.upper()
    data, bench = universe()
    if symbol not in data:
        raise HTTPException(404, f"{symbol} is not in the saved universe")
    ins = insights()
    v = ins["verdicts"][symbol]
    p = ins["profiles"].get(symbol, {})
    df = data[symbol]
    close = df["Close"]
    tail = close.tail(504)
    risk = _risk(data_version())
    r = risk.loc[symbol].to_dict() if symbol in risk.index else None
    fund = load_fundamentals()
    f = fund.loc[symbol].to_dict() if fund is not None and symbol in fund.index else {}
    years = [{"year": k[:4], "fiscal_end": k, **val,
              "margin_pct": (val["net_income_cr"] / val["revenue_cr"] * 100)
              if val.get("revenue_cr") and val.get("net_income_cr") is not None else None}
             for k, val in sorted((p.get("years") or {}).items())]
    pe_all = fund["pe"][fund["pe"] > 0].median() if fund is not None else None
    pb_all = pd.Series([x.get("pb") for x in ins["profiles"].values() if x.get("pb")]).median()
    links = ins["links"]
    mine = links[links["symbol"] == symbol].to_dict("records") if not links.empty else []
    macro_rows = [{**L, "label": macro.LABELS[L["factor"]],
                   "sentence": macro.sentence(symbol, L["factor"], L["beta"], L["t"], L["status"])
                   if L["status"] != "none" else None,
                   "move_3m_pct": (ins["moves"].get(L["factor"]) or 0) * 100} for L in mine]
    strat = _strategy(data_version())
    st = load_state()
    held = st and symbol in st["broker"]["positions"]
    pending = [o for o in (st["broker"]["open_orders"] if st else []) if o["symbol"] == symbol]
    used = ["pe", "roe", "factor_sensitivity" if any(m["status"] == "clear" for m in macro_rows) else "max_drawdown"]
    gl = {g["id"]: g for g in verdict.load_glossary()}
    return ok({
        "symbol": symbol, "as_of": df.index[-1],
        "company": {**{k: p.get(k) for k in ("name", "summary", "sector", "industry", "city", "website",
                                             "employees", "updated", "source")},
                    "officers": [{"name": " ".join((o.get("name") or "").split()), "title": o.get("title")}
                                 for o in p.get("officers") or []]},
        "verdict": v,
        "price": {"close": series_points(tail), "sma50": series_points(sma(close, 50).loc[tail.index]),
                  "sma200": series_points(sma(close, 200).loc[tail.index]),
                  "returns": [{"period": lbl, "stock": returns(close, d), "nifty": returns(bench, d)}
                              for lbl, d in (("1 month", 21), ("6 months", 126), ("1 year", 252))]},
        "financials": {"years": years, "profit_margin": p.get("profit_margin"),
                       "revenue_growth": p.get("revenue_growth"), "earnings_growth": f.get("earnings_growth")},
        "valuation": {"pe": f.get("pe"), "pb": p.get("pb"), "dividend_yield": p.get("dividend_yield"),
                      "sector": p.get("sector"), "sector_pe": ins["pe_medians"].get(p.get("sector")),
                      "nifty_pe": pe_all, "nifty_pb": pb_all, "market_cap_cr": f.get("market_cap_cr")},
        "strength": {"roe": f.get("roe"), "debt_to_equity": f.get("debt_to_equity"),
                     "is_financial": p.get("sector") == verdict.FINANCIALS},
        "macro": macro_rows,
        "risk": r,
        "bot": {"signal": int(strat.signals(df).iloc[-1]), "panel_score": float(strat.score(df).iloc[-1]),
                "held": bool(held), "pending": pending,
                "analysts": [{"name": n, "score": sc, "reason": why}
                             for n, (sc, why) in strat.explain(symbol, df, df.index[-1]).items()]},
        "terms": [gl[t] for t in used],
        "fundamentals_updated": f.get("updated"),
    })


@app.get("/api/patterns")
def patterns():
    ins = insights()
    links, summary = ins["links"], ins["summary"]
    if links.empty:
        return ok({"ready": False, "note": "Run: python step8_patterns.py"})
    f = macro.load_factors().ffill()
    out = []
    for n in f.columns:
        L = links[links["factor"] == n].sort_values("beta")
        wk = f[n].resample("W-FRI").last().tail(52)
        out.append({"factor": n, "label": macro.LABELS[n], "ticker": macro.FACTORS[n][0],
                    "rise": macro.FACTORS[n][1], "stats": summary.loc[n].to_dict(),
                    "move_3m_pct": (ins["moves"].get(n) or 0) * 100,
                    "series": series_points(wk / wk.iloc[0] * 100),
                    "stocks": L.to_dict("records")})
    return ok({"ready": True, "factors": out, "as_of": f.index[-1],
               "method": "Weekly returns, 5 years. Each stock's move is explained by the Nifty plus the four "
                         "forces at once, so 'oil' means oil's effect beyond the whole market. A link is "
                         "'clear' if |t| > 2, it points the same way in both halves of the data, and the force "
                         "as a whole is stable (first-half vs second-half correlation above 0.3)."})


@app.get("/api/glossary")
def glossary():
    ins = insights()
    risk = _risk(data_version())
    fund = load_fundamentals()
    prof = pd.DataFrame(ins["profiles"]).T
    pct = {"roe", "profit_margin", "revenue_growth", "earnings_growth", "volatility", "max_drawdown"}
    terms = []
    for g in verdict.load_glossary():
        col, rng = g.get("field"), None
        src = None
        if col:
            for t in (fund, prof, risk):
                if t is not None and col in getattr(t, "columns", []):
                    src = pd.to_numeric(t[col], errors="coerce").dropna()
                    break
        if src is not None and len(src):
            k = 100 if col in pct else 1
            rng = {"p25": float(src.quantile(0.25) * k), "median": float(src.median() * k),
                   "p75": float(src.quantile(0.75) * k), "n": int(len(src))}
        terms.append({**g, "nifty_range": rng})
    return ok(terms)


# ------------------------------------------------------------------ founder's note (day 10)
# The note is built by bot/briefing.py (about 20-60 s: it downloads 18 world series and news).
# GET returns the saved note instantly; POST starts a rebuild in a background thread so the
# page stays responsive, and the page polls /status until it is done.
import threading  # noqa: E402

from bot import briefing, runlock  # noqa: E402

_brief = {"running": False, "error": None, "started": None}
_brief_lock = threading.Lock()


def _rebuild_briefing(update_prices: bool):
    try:
        with runlock.run_lock():                # not while the 7 PM run is working
            if update_prices:
                from bot.data_layer import update_all
                update_all()
            briefing.save()
        _brief["error"] = None
    except Exception as e:  # shown on the page, never crashes the server
        _brief["error"] = f"{type(e).__name__}: {e}"
    finally:
        _brief["running"] = False


@app.get("/api/briefing")
def get_briefing():
    b = briefing.load()
    return ok({"ready": b is not None, **(b or {}), "status": _brief})


@app.post("/api/briefing/refresh")
def refresh_briefing(update_prices: bool = True):
    with _brief_lock:
        if _job["running"]:
            raise HTTPException(409, "The bot is running and will rewrite the note when it finishes.")
        if not _brief["running"]:
            _brief.update(running=True, error=None, started=datetime.now().isoformat(timespec="seconds"))
            threading.Thread(target=_rebuild_briefing, args=(update_prices,), daemon=True).start()
    return ok(_brief)


@app.get("/api/briefing/status")
def briefing_status():
    return ok(_brief)


# ------------------------------------------------------------------ run the bot from the page (day 10)
# The "Run bot now" button does exactly what run_daily.bat does: download today's prices, let
# the paper bot trade any new day, rewrite the founder's note. It runs in a background thread
# and keeps a short log, so the page can show each step while it works.
# SAFE TO PRESS TWICE: run_day only trades days after the account's last_day (idempotent), and
# the lock below stops two runs (or a run and a note refresh) from overlapping.
# CODING IDEAS: a background job + a status endpoint the page polls; a shared lock.
_job = {"running": False, "error": None, "started": None, "finished": None, "log": [], "new_days": None}


def _job_log(msg):
    line = f"{datetime.now():%H:%M:%S}  {msg}"
    print(line)
    _job["log"] = (_job["log"] + [line])[-60:]


def _run_bot(update_prices: bool):
    try:
        from bot.live import run_day
        with runlock.run_lock():                # not while the 7 PM run is working
            res = run_day(update_data=update_prices, log=_job_log)
            _job["new_days"] = res.get("new_days", 0)
            _job_log("Writing the founder's note...")
            try:
                briefing.save()
                _job_log("Founder's note updated.")
            except Exception as e:  # the note must never undo a trading run
                _job_log(f"Founder's note skipped: {e}")
        _job_log("Preparing the pages with the new prices...")
        _warm()
        _job_log(f"Done. {_job['new_days']} new trading day(s) processed.")
    except Exception as e:  # shown on the page, never crashes the server
        _job["error"] = f"{type(e).__name__}: {e}"
        _job_log(f"Failed: {_job['error']}")
    finally:
        _job.update(running=False, finished=datetime.now().isoformat(timespec="seconds"))


@app.post("/api/run")
def run_bot(update_prices: bool = True):
    with _brief_lock:
        if _brief["running"]:
            raise HTTPException(409, "The founder's note is refreshing. Try again in a minute.")
        if not _job["running"]:
            _job.update(running=True, error=None, finished=None, log=[], new_days=None,
                        started=datetime.now().isoformat(timespec="seconds"))
            _job_log("Starting the paper bot (simulated money, no real orders)...")
            threading.Thread(target=_run_bot, args=(update_prices,), daemon=True).start()
    return ok(_job)


@app.get("/api/run/status")
def run_status():
    return ok(_job)


# ------------------------------------------------------------------ warm-up
# The first stock hover after a restart used to wait ~5 s while the server read 49 price files
# and computed every verdict. Doing that once in the background at startup (and after each run)
# makes the first hover as fast as the rest.
def _warm():
    try:
        universe()
        insights()
        _risk(data_version())
    except Exception as e:  # a missing file should not stop the server starting
        print(f"Warm-up skipped: {e}")


@app.on_event("startup")
def _warm_on_start():
    threading.Thread(target=_warm, daemon=True).start()


# ------------------------------------------------------------------ strategy lab (day 10)
# Test your own IF/THEN rules, and a small trained model, on 5 years of real prices with real
# costs, against the Nifty and against luck. bot/lab.py and bot/lab_model.py do the work.
from fastapi import Body  # noqa: E402

from bot import lab, lab_model  # noqa: E402


@lru_cache(maxsize=2)
def _lab_market(version: float, exam: bool):
    return lab.Market(exam=exam)


@app.get("/api/lab/meta")
def lab_meta():
    return ok(lab.meta())


@app.post("/api/lab/run")
def lab_run(rule: dict = Body(...), exam: bool = False):
    try:
        res = lab.run_rule(rule, exam=exam, mk=_lab_market(data_version(), exam))
    except lab.LabError as e:
        raise HTTPException(400, str(e))
    return ok(res)


@app.get("/api/lab/model")
def lab_model_result(refresh: bool = False):
    return ok(lab_model.load_or_run(refresh=refresh, version=data_version()))


@app.get("/api/lab/history")
def lab_history():
    f = lab.LAB_DIR / "tests.csv"
    rows = pd.read_csv(f).tail(100).iloc[::-1] if f.exists() else pd.DataFrame()
    return ok({"tested": lab.rules_tested(), "rows": rows})


# ------------------------------------------------------------------ low-volatility portfolio (day 12)
from bot import lowvol  # noqa: E402


@app.get("/api/lab/lowvol")
def lab_lowvol(refresh: bool = False, source: str = "list"):
    """Monthly calmest-stocks portfolio vs the Nifty and 1,000 random portfolios (cached).
    source=list: today's Nifty 500 list (day 12). source=pit: point-in-time top 500 (day 13)."""
    if source not in ("list", "pit"):
        raise HTTPException(400, "source must be list or pit")
    return ok(lowvol.load_or_run(refresh=refresh, source=source))


# ------------------------------------------------------------------ factor portfolios (day 14)
from bot import factors  # noqa: E402


@app.get("/api/lab/factors")
def lab_factors(refresh: bool = False, source: str = "pit"):
    """Four pre-registered monthly strategies, each against the Nifty and 1,000 random portfolios."""
    if source not in ("list", "pit"):
        raise HTTPException(400, "source must be list or pit")
    return ok(factors.load_or_run(refresh=refresh, source=source))


@app.get("/api/lab/forward")
def lab_forward():
    """Day 16: the momentum paper account (forward test), its grade, and the add-on exam."""
    from bot import forward
    out = forward.load()
    f = forward.ADDON_CACHE
    if f.exists():
        import json as _json
        out["addons"] = _json.loads(f.read_text(encoding="utf-8"))
    out["rules"] = {"forward": forward.FORWARD, "addons": forward.ADDONS, "adopt_rule": forward.ADOPT_RULE}
    return ok(out)


# Frozen numbers from final/STRATEGY_REPORT.txt (final exam, 2015 to Oct 2021, clean data).
MOMENTUM_EVIDENCE = {
    "period": "Jan 2015 to Oct 2021, years the rules never saw", "momentum_cagr": 18.6, "benchmark_cagr": 8.5,
    "momentum_sharpe": 0.84, "benchmark_sharpe": 0.54, "worst_fall": -45.5, "luck_p": 0.046,
    "losing_years": "4 of 11 (2016-2026)",
    "verdict": "Passed narrowly (p = 0.046 against a 0.05 bar), and only after a data fix written once a "
               "first result was seen. Borderline evidence, not proof.",
}

# Phase 2: how to read the forward test's alarm. The alarm level itself is pre-registered and does
# not change; this note only says what a fire would mean, written BEFORE any fire (8 Dec 2026).
ALARM_NOTE = {
    "written_on": "2026-12-08",
    "alarm_pct": -34.6, "history_worst_pct": -45.5,
    "text": ("The alarm (-34.6%) was set on Day 16 from the 2021-2026 exam, before the 8-year history existed. "
             "That history later showed a worst fall of -45.5%. So: a fall between -34.6% and -45.5% stops the test "
             "as pre-registered, but is inside momentum's own history and is not by itself proof the rule broke. "
             "A fall deeper than -45.5% is new ground. Either way we stop, write down what happened, and do not "
             "restart with changed rules on the same months."),
}


def _latest_sheets() -> dict:
    """The newest order sheet per book from data/orders (written by step19_order_sheet.py)."""
    folder = config.DATA_DIR / "orders"
    out = {}
    if not folder.exists():
        return out
    for f in sorted(folder.glob("order_sheet_*.csv")):
        stem = f.stem[len("order_sheet_"):]                   # 2026-12-04_mom_buf35
        day, book = stem[:10], stem[11:]
        if book not in out or day > out[book]["signal_day"]:
            rows = pd.read_csv(f).replace({np.nan: None}).to_dict("records")
            out[book] = {"signal_day": day, "rows": rows}
    return out


@app.get("/api/momentum")
def momentum():
    """Home page (Monthly Momentum Assistant, part 2): the momentum paper books, their holdings,
    the latest order sheet and the evidence behind the rule, with its limits stated."""
    from bot import forward
    fw = forward.load()
    books = {}
    if fw.get("ready"):
        for b in forward.BOOKS:
            h = fw["holdings"].get(b, {})
            g = fw["books"].get(b, {})
            books[b] = {"value": h.get("value"), "cash": h.get("cash"), "stocks": h.get("stocks", []),
                        "return_pct": (h["value"] / forward.FORWARD["capital"] - 1) * 100 if h.get("value") else None,
                        "worst_drawdown_pct": g.get("worst_drawdown_pct")}
    return ok({
        "ready": bool(fw.get("ready")), "reason": fw.get("reason"),
        "last_day": fw.get("last_day"), "verdict": fw.get("verdict"), "not_judged": fw.get("not_judged"),
        "start": forward.FORWARD["start"], "capital": forward.FORWARD["capital"],
        "alarm_drawdown_pct": forward.ALARM_DD * 100, "books": books, "notes": orders_notes(),
        "sheets": _latest_sheets(), "evidence": MOMENTUM_EVIDENCE, "alarm_note": ALARM_NOTE,
        "last_rebalance": max((r.get("entry") for r in fw.get("rebalances") or [] if r.get("entry")), default=None),
        "honesty": "Paper money only. These are the outputs of frozen research rules, not advice. "
                   "Nothing here places an order.",
    })


def orders_notes() -> dict:
    from bot import orders
    return orders.BOOK_NOTES


# ------------------------------------------------------------------ 500-stock screen + reports
# The "500 stocks" page and the "Reports" page. One background job (like Run bot above) can
#   1. (optional) fetch the latest NSE files and update the momentum paper books, exactly what
#      step16_forward.py --daily does every evening, and
#   2. write every report: the 500-stock screen, the 4 order sheets and the paper books report.
# SAFE TO PRESS TWICE: the paper books only process days after their last day, and the lock stops
# two jobs overlapping. Downloads only serve plain csv/md files from data/reports and data/orders.
_rep = {"running": False, "error": None, "started": None, "finished": None, "log": [], "day": None}
_rep_lock = threading.Lock()


def _rep_log(msg):
    line = f"{datetime.now():%H:%M:%S}  {msg}"
    print(line)
    _rep["log"] = (_rep["log"] + [line])[-60:]


def _update_books(log):
    from datetime import timedelta as _td

    from bot import forward, nse_data, pit
    pre = forward.preregistration()
    if not pre["unchanged"]:
        raise RuntimeError("The day 16 rules in the code differ from the pre-registered ones. Nothing was run.")
    log("Fetching the latest NSE daily files...")
    saved = sorted(nse_data.RAW_DIR.glob("bhav_*.bin"))
    last = date.fromisoformat(f"{saved[-1].stem[5:9]}-{saved[-1].stem[9:11]}-{saved[-1].stem[11:13]}") if saved else pit.START
    pit.download(start=last - _td(days=3), log=lambda *a: None)
    try:
        from bot.data_layer import update
        update(config.BENCHMARK)
    except Exception as e:
        log(f"Nifty not updated ({e}); using the saved file.")
    log("Updating the momentum paper books...")
    g = forward.run(log=lambda *a: None)
    log(f"Paper books up to {g['last_day']}.")


def _run_reports(update: bool):
    try:
        from bot import reports
        with runlock.run_lock():                # not while the 7 PM run is working
            if update:
                _update_books(_rep_log)
            res = reports.build_all(log=_rep_log)
        _rep["day"] = res["day"]
    except Exception as e:  # shown on the page, never crashes the server
        _rep["error"] = f"{type(e).__name__}: {e}"
        _rep_log(f"Failed: {_rep['error']}")
    finally:
        _rep.update(running=False, finished=datetime.now().isoformat(timespec="seconds"))


@app.post("/api/reports/build")
def reports_build(update: bool = False):
    """Build every report; with update=true first fetch today's NSE files and update the paper books."""
    with _rep_lock:
        if not _rep["running"]:
            _rep.update(running=True, error=None, finished=None, log=[], day=None,
                        started=datetime.now().isoformat(timespec="seconds"))
            _rep_log("Updating the paper books, then building reports..." if update else "Building reports...")
            threading.Thread(target=_run_reports, args=(update,), daemon=True).start()
    return ok(_rep)


@app.get("/api/reports/status")
def reports_status():
    return ok(_rep)


@app.get("/api/reports")
def reports_list():
    from bot import reports
    return ok({"reports": reports.list_reports(), "job": _rep})


@app.get("/api/reports/file/{folder}/{name}")
def reports_file(folder: str, name: str, download: bool = False):
    from bot import reports
    f = reports.path_for(folder, name)
    if f is None:
        raise HTTPException(404, "No such report")
    media = {".csv": "text/csv", ".md": "text/markdown", ".json": "application/json", ".html": "text/html"}[f.suffix]
    return FileResponse(f, media_type=f"{media}; charset=utf-8", filename=f.name if download else None)


@app.get("/api/screen500")
def screen500_latest():
    """The newest 500-stock screen written by the reports job (or run_daily.bat)."""
    from bot import screen500
    s = screen500.latest()
    if s is None:
        return ok({"ready": False, "reason": "No screen yet. Press 'Build reports' on this page (about a minute)."})
    return ok({"ready": True, **s})


@app.get("/api/pipeline")
def pipeline_status():
    """'How it runs': each nightly step with its live status, read from the files it writes (Day 23)."""
    from bot import pipeline
    return ok(pipeline.status())


@app.get("/api/insights")
def insights_day(day: str | None = None):
    """The daily insights report (newest, or one day) and the list of days on disk."""
    from bot import insights
    x = insights.load_day(day) if day else insights.latest()
    if x is None:
        return ok({"ready": False, "days": insights.history(),
                   "reason": "No insights yet. Press 'Update data' (it builds them after the close), "
                             "or on the laptop run: venv\\Scripts\\python step20_reports.py"})
    return ok({"ready": True, "days": insights.history(), **x})


@app.get("/api/letter")
def letter_month(month: str | None = None):
    """The monthly letter to partners (newest, or one month) and the months on disk."""
    import re as _re
    from bot import letter
    if month and not _re.fullmatch(r"\d{4}-\d{2}", month):
        raise HTTPException(400, "month must look like 2026-12")
    f = letter.REPORTS_DIR / f"letter_{month}.json" if month else None
    x = json.loads(f.read_text(encoding="utf-8")) if f and f.exists() else (None if month else letter.latest())
    if x is None:
        return ok({"ready": False, "months": letter.months(),
                   "reason": "No letter yet. It is written by 'Update data' once the paper books have marked days."})
    return ok({"ready": True, "months": letter.months(), **x})


# ------------------------------------------------------------------ the React app
# web/dist is the built React app (made by `npm run build`). Any path that isn't /api/...
# returns index.html, so React's own router decides which page to show (SPA fallback).
if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Unknown API endpoint")
    f = (WEB_DIST / path).resolve()
    if path and f.is_file() and f.is_relative_to(WEB_DIST.resolve()):
        return FileResponse(f)
    index = WEB_DIST / "index.html"
    if index.exists():
        return FileResponse(index)
    return JSONResponse({"error": "React app not built. Run: cd web && npm install && npm run build"},
                        status_code=503)

