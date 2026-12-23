"""
bot/briefing.py - the daily Founder's note: the world's markets, an India corner, the 10
insights of the day, and "why did it move?" for the biggest movers.

THE RULE: every sentence is built from numbers we downloaded, and says where they came
from. Nothing is invented. News is shown as HEADLINES with source and time, labelled
"published near the move": a headline is a clue, not proof of the cause.

How "why did it move?" works (facts, not guesses). A stock's move today is split into:
    market part  = its beta x the Nifty's move        (beta: from the last year of daily returns)
    sector part  = how its sector peers moved, beyond the market
    own part     = what is left: news or events about THIS company
The biggest part decides the label: "moved with the market", "whole sector moved" or
"company-specific move".

Run:  python -m bot.briefing        (or the Refresh button in the app; run_daily does it too)
Writes data/cache/briefing.json.

CODING IDEAS: pulling many sources into one JSON, defensive parsing of an outside API that
changes shape, template sentences from data. STOCK IDEAS: market breadth, beta, sector
moves, 52-week highs/lows, unusual volume, the fear gauge (VIX), world indices.
"""
from __future__ import annotations

import json
import math
import re
import warnings
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import config

warnings.filterwarnings("ignore")
OUT = config.DATA_DIR / "cache" / "briefing.json"
FOUNDER = getattr(config, "FOUNDER_NAME", "The founder")

# The 10 largest economies by nominal GDP, IMF World Economic Outlook (October 2026 edition),
# 2026 projection: US, China, Germany, Japan, UK, India, France, Russia, Italy, Brazil.
# Each with its best-known stock index on Yahoo Finance.
WORLD = [
    ("United States", "US", "^GSPC", "S&P 500"),
    ("China", "CN", "000001.SS", "Shanghai Composite"),
    ("Germany", "DE", "^GDAXI", "DAX"),
    ("Japan", "JP", "^N225", "Nikkei 225"),
    ("United Kingdom", "GB", "^FTSE", "FTSE 100"),
    ("India", "IN", "^NSEI", "Nifty 50"),
    ("France", "FR", "^FCHI", "CAC 40"),
    ("Russia", "RU", "IMOEX.ME", "MOEX Russia"),
    ("Italy", "IT", "FTSEMIB.MI", "FTSE MIB"),
    ("Brazil", "BR", "^BVSP", "Bovespa"),
]
WATCH = [   # what the whole world watches
    ("Brent crude oil", "BZ=F", "$ per barrel"),
    ("Gold", "GC=F", "$ per ounce"),
    ("US dollar in rupees", "INR=X", "Rs per $"),
    ("US 10-year bond yield", "^TNX", "%"),
    ("Bitcoin", "BTC-USD", "$"),
]
INDIA = [
    ("Nifty 50", "^NSEI"),
    ("Bank Nifty", "^NSEBANK"),
    ("India VIX (fear gauge)", "^INDIAVIX"),
]


# ---------- downloading ----------

def _download(tickers: list[str], period="1y") -> pd.DataFrame:
    import yfinance as yf
    try:
        d = yf.download(tickers, period=period, progress=False, auto_adjust=True, threads=True)
    except Exception:
        return pd.DataFrame()
    if d.empty:
        return d
    c = d["Close"]
    if isinstance(c, pd.Series):
        c = c.to_frame(tickers[0])
    c.index = pd.to_datetime(c.index).tz_localize(None)
    return c


def _row(series: pd.Series) -> dict | None:
    s = series.dropna()
    if len(s) < 3:
        return None
    last, prev = float(s.iloc[-1]), float(s.iloc[-2])
    m1 = s.iloc[-22] if len(s) > 22 else s.iloc[0]
    return {"last": round(last, 2), "day_pct": round((last / prev - 1) * 100, 2),
            "month_pct": round((last / float(m1) - 1) * 100, 2),
            "as_of": str(s.index[-1].date()),
            "spark": [round(float(v), 2) for v in s.iloc[-22:]]}


def _news_items(raw) -> list[dict]:
    """yfinance has changed its news format over time; accept both shapes."""
    out = []
    for n in raw or []:
        c = n.get("content", n)
        title = c.get("title")
        if not title:
            continue
        prov = c.get("provider") or {}
        url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or c.get("link")
        t = c.get("pubDate") or c.get("displayTime")
        if not t and c.get("providerPublishTime"):
            t = datetime.fromtimestamp(c["providerPublishTime"], tz=timezone.utc).isoformat()
        tickers = [x.get("symbol", "") for x in ((c.get("finance") or {}).get("stockTickers") or [])]
        tickers += n.get("relatedTickers") or []
        out.append({"title": title.strip(), "source": prov.get("displayName") or c.get("publisher") or "",
                    "url": url, "time": t, "tickers": [x.upper() for x in tickers if x]})
    return out


GENERIC = {"the", "limited", "ltd", "india", "indian", "of", "and", "company", "corporation", "industries",
           "bank", "services", "enterprises", "finance", "steel", "motors", "power", "grid", "life", "insurance"}


FAMILY = {"tata", "bajaj", "adani", "hdfc", "icici", "jsw", "sbi", "state", "hindustan", "bharat", "oil"}


def name_keys(symbol: str, name: str | None) -> list[str]:
    """Words that must appear in a headline for it to be about THIS company."""
    keys = {symbol.lower()}
    raw = [w.strip(".,()'").lower() for w in (name or "").split()]
    # Group names ("Tata", "Bajaj", "HDFC"...) are shared by several Nifty companies, so for
    # them only the two-word name counts: "tata steel" is about TATASTEEL, "tata" alone is not.
    if len(raw) > 1 and raw[0] in FAMILY:
        keys.add(f"{raw[0]} {raw[1]}")
    else:
        words = [w for w in raw if len(w) >= 3 and w not in GENERIC]
        if words:
            keys.add(words[0])
    return sorted(keys)


def relevant(item: dict, ticker: str, keys: list[str]) -> bool:
    """Yahoo's news for a stock also lists stories about OTHER companies. Keep a headline only
    if it names this company (or the market, for index news)."""
    title = item["title"].lower()
    # whole words only: "bel" must not match "below", "nse" must not match "response"
    if any(re.search(rf"\b{re.escape(k)}\b", title) for k in keys):
        return True
    return ticker.upper() in item.get("tickers", []) and not item.get("tickers", [])[1:]  # tagged ONLY with this stock


MARKET_KEYS = ["nifty", "sensex", "india", "indian", "rbi", "dalal", "rupee", "sebi", "nse", "bse"]


def headlines(ticker: str, keys: list[str] | None = None, days: int = 4, limit: int = 3) -> list[dict]:
    import yfinance as yf
    try:
        items = _news_items(yf.Ticker(ticker).news)
    except Exception:
        return []
    keys = keys or MARKET_KEYS
    items = [it for it in items if relevant(it, ticker, keys)]
    cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)
    keep = []
    for it in items:
        try:
            ts = pd.Timestamp(it["time"])
            ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
        except Exception:
            continue
        if ts >= cutoff:
            it["time"] = ts.isoformat()
            it.pop("tickers", None)
            keep.append(it)
    return keep[:limit]


# ---------- India: our 50 stocks ----------

def _profiles() -> dict:
    p = config.DATA_DIR / "company_profiles.json"
    return json.loads(p.read_text()) if p.exists() else {}


def stock_table(data: dict, nifty: pd.Series, profiles: dict) -> pd.DataFrame:
    rows = []
    nr = nifty.pct_change()
    for sym, df in data.items():
        c, v = df["Close"], df["Volume"]
        if len(c) < 60:
            continue
        r = c.pct_change()
        both = pd.concat([r, nr], axis=1, keys=["s", "n"]).dropna().iloc[-252:]
        beta = float(np.cov(both.s, both.n)[0, 1] / both.n.var()) if len(both) > 60 else 1.0
        streak, sign = 0, np.sign(r.iloc[-1])
        for x in r.iloc[::-1]:
            if np.sign(x) != sign or x == 0:
                break
            streak += 1
        hi52, lo52 = c.iloc[-252:].max(), c.iloc[-252:].min()
        p = profiles.get(sym) or {}
        rows.append({
            "symbol": sym, "name": p.get("name") or sym, "sector": p.get("sector") or "Other",
            "close": float(c.iloc[-1]), "day_pct": float(r.iloc[-1] * 100),
            "vol_ratio": float(v.iloc[-1] / v.iloc[-21:-1].mean()) if v.iloc[-21:-1].mean() > 0 else np.nan,
            "beta": beta, "streak": int(streak * sign),
            "new_high": bool(c.iloc[-1] >= hi52), "new_low": bool(c.iloc[-1] <= lo52),
            "date": str(c.index[-1].date()),
        })
    t = pd.DataFrame(rows).set_index("symbol")
    # sector move = average of the OTHER stocks in the same sector
    sec_sum = t.groupby("sector")["day_pct"].transform("sum")
    sec_n = t.groupby("sector")["day_pct"].transform("count")
    t["peers_pct"] = np.where(sec_n > 1, (sec_sum - t["day_pct"]) / (sec_n - 1).clip(lower=1), np.nan)
    t["peers_n"] = sec_n - 1
    return t


def why(row, nifty_pct: float) -> dict:
    """Split today's move into market, sector and company-only parts."""
    market = row.beta * nifty_pct
    sector = (row.peers_pct - nifty_pct) if row.peers_n >= 1 and not math.isnan(row.peers_pct) else 0.0
    own = row.day_pct - market - sector
    parts = {"market": market, "sector": sector, "own": own}
    order = sorted(parts, key=lambda k: -abs(parts[k]))
    main, second = order[0], order[1]
    names = {"market": "the whole market", "sector": f"its sector ({row.sector})", "own": "company-specific news"}
    if abs(parts[second]) >= 0.6 * abs(parts[main]) and abs(parts[second]) > 0.5:
        label = f"Two forces: {names[main]} ({parts[main]:+.2f}%) and {names[second]} ({parts[second]:+.2f}%)"
    else:
        label = {"market": "Moved with the whole market",
                 "sector": f"Its whole sector ({row.sector}) moved",
                 "own": "Company-specific move: look for news about this company"}[main]
    facts = [f"{row.name} {row.day_pct:+.2f}% vs Nifty {nifty_pct:+.2f}% (beta {row.beta:.2f}, so the market explains about {market:+.2f}%)."]
    if row.peers_n >= 1 and not math.isnan(row.peers_pct):
        facts.append(f"Other {row.sector} stocks in the Nifty 50 ({int(row.peers_n)}): {row.peers_pct:+.2f}% on average.")
    if not math.isnan(row.vol_ratio):
        facts.append(f"Volume was {row.vol_ratio:.1f}x its 20-day average"
                     + (" (heavy trading: something happened)." if row.vol_ratio >= 2 else "."))
    if row.new_high:
        facts.append("Closed at a new 52-week high.")
    if row.new_low:
        facts.append("Closed at a new 52-week low.")
    return {"label": label, "main": main,
            "parts": {k: round(v, 2) for k, v in parts.items()}, "facts": facts}


# ---------- the note ----------

def _fmt(p):
    return f"{p:+.2f}%"


def build(fetch_news: bool = True) -> dict:
    from bot.backtest import load_benchmark, load_universe
    data = load_universe(include_holdout=True)
    nifty_df = load_benchmark(include_holdout=True)
    nifty = nifty_df["Close"] if isinstance(nifty_df, pd.DataFrame) else nifty_df
    profiles = _profiles()
    t = stock_table(data, nifty, profiles)
    nifty_pct = float(nifty.pct_change().iloc[-1] * 100)
    day = str(nifty.index[-1].date())

    # world + watchlist + India indices, one download
    tick = [w[2] for w in WORLD] + [w[1] for w in WATCH] + [i[1] for i in INDIA]
    px = _download(sorted(set(tick)), period="1y")

    def row_of(tk):
        # The Nifty comes from OUR price files (same numbers as the India corner and insight 1).
        # Yahoo's ^NSEI can lag a day, which once made the note say "Nifty -1.07%" and "+2.12%"
        # in the same breath.
        if tk == "^NSEI":
            return _row(nifty) or {"missing": True}
        r = _row(px[tk]) if tk in px else None
        return r or {"missing": True}

    world = []
    for country, code, tk, index in WORLD:
        world.append({"country": country, "code": code, "ticker": tk, "index": index, **row_of(tk)})
    watch = [{"name": n, "ticker": tk, "unit": u, **row_of(tk)} for n, tk, u in WATCH]
    india_idx = [{"name": n, "ticker": tk, **row_of(tk)} for n, tk in INDIA]

    # India corner
    up = int((t.day_pct > 0).sum())
    sectors = t.groupby("sector")["day_pct"].agg(["mean", "count"]).query("count >= 2").sort_values("mean")
    gainers = t.sort_values("day_pct", ascending=False).head(3)
    losers = t.sort_values("day_pct").head(3)
    movers = []
    big = pd.concat([losers, gainers, t[t.day_pct.abs() >= 4]])
    big = big[~big.index.duplicated()]
    for sym, row in big.iterrows():
        item = {"symbol": sym, "name": row["name"], "sector": row.sector, "day_pct": round(row.day_pct, 2),
                "close": round(row.close, 2), **why(row, nifty_pct)}
        if fetch_news:
            item["headlines"] = headlines(f"{sym}.NS", name_keys(sym, row["name"]))
        movers.append(item)
    market_news = headlines("^NSEI", MARKET_KEYS, days=2, limit=5) if fetch_news else []

    # insights
    ins = []
    ins.append({"kind": "market", "text": f"The Nifty 50 closed {_fmt(nifty_pct)}; {up} of {len(t)} stocks rose.",
                "source": f"daily closes {day}"})
    g, l = gainers.iloc[0], losers.iloc[0]
    ins.append({"kind": "up", "text": f"Top gainer: {g.name} {_fmt(g.day_pct)}. {why(g, nifty_pct)['label']}.", "symbol": g.name,
                "source": "daily closes"})
    ins.append({"kind": "down", "text": f"Biggest fall: {l.name} {_fmt(l.day_pct)}. {why(l, nifty_pct)['label']}.", "symbol": l.name,
                "source": "daily closes"})
    if len(sectors) >= 2:
        ins.append({"kind": "sector", "text": f"Best sector: {sectors.index[-1]} ({_fmt(sectors['mean'].iloc[-1])} on average). "
                                              f"Worst: {sectors.index[0]} ({_fmt(sectors['mean'].iloc[0])}).",
                    "source": "average of Nifty 50 members by sector"})
    vr = t.vol_ratio.dropna().sort_values(ascending=False)
    if len(vr) and vr.iloc[0] >= 2:
        s = vr.index[0]
        ins.append({"kind": "volume", "text": f"Unusual trading: {s} volume was {vr.iloc[0]:.1f}x its 20-day average while it moved "
                                              f"{_fmt(t.loc[s, 'day_pct'])}. Heavy volume often means news.", "symbol": s,
                    "source": "daily volume"})
    highs, lows = list(t.index[t.new_high]), list(t.index[t.new_low])
    if highs or lows:
        ins.append({"kind": "levels", "text": f"New 52-week highs: {', '.join(highs[:5]) or 'none'}. New 52-week lows: {', '.join(lows[:5]) or 'none'}.",
                    "source": "last 252 trading days"})
    st = t.streak.abs().sort_values(ascending=False)
    if len(st) and st.iloc[0] >= 4:
        s = st.index[0]
        n = int(t.loc[s, "streak"])
        ins.append({"kind": "streak", "text": f"{s} has {'risen' if n > 0 else 'fallen'} {abs(n)} days in a row.", "symbol": s,
                    "source": "daily closes"})
    oil = next((w for w in watch if w["ticker"] == "BZ=F" and not w.get("missing")), None)
    if oil:
        linked = _oil_links(data, nifty)
        extra = ""
        if linked and abs(oil["day_pct"]) >= 1:
            hurt = [s for s, b in linked if b < 0][:3]
            helped = [s for s, b in linked if b > 0][:3]
            if oil["day_pct"] > 0:
                extra = f" Stocks that usually move against oil: {', '.join(hurt)}." if hurt else ""
            else:
                extra = f" Stocks that usually move with oil: {', '.join(helped)}." if helped else ""
        ins.append({"kind": "oil", "text": f"Brent crude {_fmt(oil['day_pct'])} to ${oil['last']:.2f}; {_fmt(oil['month_pct'])} over a month.{extra}",
                    "source": f"Yahoo Finance BZ=F, {oil['as_of']}"})
    vix = next((i for i in india_idx if i["ticker"] == "^INDIAVIX" and not i.get("missing")), None)
    if vix and "^INDIAVIX" in px:
        s = px["^INDIAVIX"].dropna()
        pctile = float((s.iloc[-252:] <= s.iloc[-1]).mean() * 100)
        mood = "calm" if pctile < 30 else ("nervous" if pctile > 70 else "normal")
        ins.append({"kind": "fear", "text": f"India VIX (fear gauge) is {vix['last']:.1f}, higher than {pctile:.0f}% of the last year: the market is {mood}.",
                    "source": f"Yahoo Finance ^INDIAVIX, {vix['as_of']}"})
    have = [w for w in world if not w.get("missing")]
    if have:
        rose = sum(w["day_pct"] > 0 for w in have)
        best = max(have, key=lambda w: w["day_pct"])
        worst = min(have, key=lambda w: w["day_pct"])
        ins.append({"kind": "world", "text": f"{rose} of {len(have)} big-economy markets rose on their latest day. "
                                             f"Best: {best['country']} ({best['index']} {_fmt(best['day_pct'])}). "
                                             f"Worst: {worst['country']} ({worst['index']} {_fmt(worst['day_pct'])}).",
                    "source": "latest close of each index; markets close at different times"})
    bot = _bot_today()
    if bot:
        ins.append({"kind": "bot", "text": bot, "source": "data/live/state.json"})
    inr = next((w for w in watch if w["ticker"] == "INR=X" and not w.get("missing")), None)
    if inr:
        ins.append({"kind": "rupee", "text": f"The dollar costs Rs {inr['last']:.2f} ({_fmt(inr['day_pct'])}); "
                                             f"{'a weaker rupee' if inr['day_pct'] > 0 else 'a stronger rupee'} today.",
                    "source": f"Yahoo Finance INR=X, {inr['as_of']}"})
    ins = ins[:10]

    note = _note(world, have, nifty_pct, up, len(t), sectors, movers, oil, vix)
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "market_day": day,
        "founder": FOUNDER,
        "note": note,
        "world": world, "watch": watch,
        "india": {"indices": india_idx, "nifty_pct": round(nifty_pct, 2), "breadth_up": up, "stocks": len(t),
                  "sectors": [{"sector": s, "avg_pct": round(float(r["mean"]), 2), "stocks": int(r["count"])}
                              for s, r in sectors.iloc[::-1].iterrows()],
                  "gainers": [{"symbol": s, "day_pct": round(float(r.day_pct), 2)} for s, r in gainers.iterrows()],
                  "losers": [{"symbol": s, "day_pct": round(float(r.day_pct), 2)} for s, r in losers.iterrows()],
                  "news": market_news},
        "insights": ins,
        "movers": movers,
        "method": ("Every number comes from Yahoo Finance daily closes. 'Why it moved' splits a move into market "
                   "(beta x Nifty), sector (peers beyond the market) and company-only parts. Headlines are shown "
                   "with their source and time; they were published near the move and may not be the cause. "
                   "Educational summary, not investment advice."),
    }


def _oil_links(data, nifty) -> list[tuple[str, float]]:
    try:
        from bot import macro
        links, _ = macro.link_table(data, nifty)
        if links is None or links.empty:
            return []
        l = links[(links.factor == "oil") & (links.status == "clear")]
        return sorted(((r.symbol, float(r.beta)) for r in l.itertuples()), key=lambda x: -abs(x[1]))
    except Exception:
        return []


def _bot_today() -> str | None:
    p = config.LIVE_DIR / "state.json"
    if not p.exists():
        return None
    try:
        st = json.loads(p.read_text())
        b = st["broker"]
        pos = b.get("positions") or {}
        orders = b.get("open_orders") or []
        cash = b.get("cash")
        txt = f"Our paper bot (last run {st.get('last_day')}) holds {len(pos)} stocks"
        if orders:
            txt += f" and has {len(orders)} orders waiting for the next open"
        if cash is not None:
            txt += f"; cash Rs {cash:,.0f}"
        return txt + "."
    except Exception:
        return None


def _note(world, have, nifty_pct, up, n, sectors, movers, oil, vix) -> list[str]:
    """The founder's note: 3 short paragraphs, every clause from a number above."""
    paras = []
    if have:
        rose = sum(w["day_pct"] > 0 for w in have)
        us = next((w for w in have if w["code"] == "US"), None)
        cn = next((w for w in have if w["code"] == "CN"), None)
        s = f"{rose} of the {len(have)} biggest economies' stock markets closed higher on their latest day."
        if us:
            s += f" In the US the S&P 500 moved {_fmt(us['day_pct'])}"
            s += f" and China's Shanghai index {_fmt(cn['day_pct'])}." if cn else "."
        if oil:
            s += f" Oil {'rose' if oil['day_pct'] > 0 else 'fell'} {abs(oil['day_pct']):.1f}% to ${oil['last']:.0f} a barrel."
        paras.append(s)
    tone = "a good day" if nifty_pct > 0.5 else ("a bad day" if nifty_pct < -0.5 else "a quiet day")
    s = f"Here at home it was {tone}: the Nifty 50 closed {_fmt(nifty_pct)}, with {up} of {n} stocks up."
    if len(sectors) >= 2:
        s += f" {sectors.index[-1]} led and {sectors.index[0]} lagged."
    if vix:
        s += f" The fear gauge (India VIX) is at {vix['last']:.1f}."
    paras.append(s)
    if movers:
        m = sorted(movers, key=lambda x: abs(x["day_pct"]), reverse=True)[0]
        s = (f"The story of the day is {m['name']} ({m['symbol']}), {_fmt(m['day_pct'])}. "
             f"{m['label']}.")
        if m.get("headlines"):
            s += f" One headline near the move, from {m['headlines'][0]['source'] or 'the news'}: \"{m['headlines'][0]['title']}\"."
        s += " Remember: one day's move is mostly noise. Look at the trend, not the tick."
        paras.append(s)
    return paras


def save(fetch_news: bool = True) -> dict:
    b = build(fetch_news)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(b, indent=2, default=str))
    return b


def load() -> dict | None:
    return json.loads(OUT.read_text()) if OUT.exists() else None


if __name__ == "__main__":
    b = save()
    print("\n\n".join(b["note"]))
    print()
    for i, x in enumerate(b["insights"], 1):
        print(f"{i:>2}. {x['text']}")
    print(f"\nWorld: {sum(not w.get('missing') for w in b['world'])}/10 markets, movers explained: {len(b['movers'])}, "
          f"headlines: {sum(len(m.get('headlines') or []) for m in b['movers'])}")
    print(f"Saved {OUT}")
