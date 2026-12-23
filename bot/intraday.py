"""
bot/intraday.py - READ-ONLY intraday market data (Upstox API v3) and a 15-minute snapshot.

What it does: every 15 minutes during market hours, reads the latest 15-minute candles for a list
of shares and describes what is happening: change since the open and since yesterday's close,
where the price sits against the day's VWAP and the first 15 minutes' range, which industries are
moving, and how heavy the trading is. Facts only, like bot/insights.py: no tips, no forecasts.

SAFETY (tested in tests/test_intraday.py):
  * There is NO function here that places, modifies or cancels an order. The client can only send
    GET requests, and only to the market-quote and historical-candle paths listed in ALLOWED.
  * The access token is read from the local .env file (UPSTOX_ACCESS_TOKEN). It is never written,
    logged or sent anywhere except api.upstox.com. Never paste it into a chat.
  * Without a token it runs on a SAMPLE feed (clearly labelled) so the app can be built and tested.

Upstox v3 endpoints used (checked against upstox.com/developer/api-documentation on 8 Dec 2026):
  GET /v3/market-quote/ltp?instrument_key=NSE_EQ|<ISIN>,...      last_price, volume, cp (prev close)
  GET /v3/historical-candle/intraday/<instrument_key>/minutes/15   candles [ts, o, h, l, c, vol, oi]
Paper trading project. Not investment advice.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, time
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd

import config

BASE = "https://api.upstox.com"
ALLOWED = (re.compile(r"^/v3/market-quote/ltp$"),
           re.compile(r"^/v3/historical-candle/intraday/NSE_(EQ|INDEX)\|[A-Za-z0-9 _&-]+/minutes/\d{1,3}$"))
MARKET_OPEN, MARKET_CLOSE = time(9, 15), time(15, 30)
BAR_MINUTES = 15
SAMPLE_LABEL = "SAMPLE DATA (made up for testing; not real prices)"


class ReadOnlyError(RuntimeError):
    pass


def _token(env_file: Path | None = None) -> str | None:
    """UPSTOX_ACCESS_TOKEN from the environment or the local .env file (never from anywhere else)."""
    if os.environ.get("UPSTOX_ACCESS_TOKEN"):
        return os.environ["UPSTOX_ACCESS_TOKEN"].strip()
    f = env_file or (config.PROJECT_DIR / ".env")
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("UPSTOX_ACCESS_TOKEN="):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                return v or None
    return None


class UpstoxReadOnly:
    """A GET-only client. `http_get(url, headers, timeout)` can be swapped in tests."""

    def __init__(self, token: str, http_get=None):
        if not token:
            raise ValueError("No Upstox access token. Put UPSTOX_ACCESS_TOKEN=... in the local .env file.")
        self._headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
        if http_get is None:
            import requests
            http_get = requests.get
        self._http_get = http_get

    def __repr__(self):                       # never show the token
        return "UpstoxReadOnly(token=***)"

    def _get(self, path: str, query: str = "") -> dict:
        if not any(p.match(path) for p in ALLOWED):
            raise ReadOnlyError(f"refused: {path} is not a read-only market-data path")
        url = BASE + quote(path, safe="/|") + (f"?{query}" if query else "")
        r = self._http_get(url, headers=self._headers, timeout=15)
        r.raise_for_status()
        js = r.json()
        if js.get("status") != "success":
            raise RuntimeError(f"Upstox answered status={js.get('status')!r}")
        return js["data"]

    def ltp(self, keys: list[str]) -> pd.DataFrame:
        """Last price, today's volume and previous close for up to 500 instrument keys."""
        out = []
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            data = self._get("/v3/market-quote/ltp", "instrument_key=" + quote(",".join(chunk), safe=","))
            for k, v in data.items():
                out.append({"key": v.get("instrument_token", k), "last_price": v.get("last_price"),
                            "volume": v.get("volume"), "prev_close": v.get("cp")})
        return pd.DataFrame(out)

    def candles(self, key: str, minutes: int = BAR_MINUTES) -> pd.DataFrame:
        """Today's candles for one instrument, oldest first."""
        data = self._get(f"/v3/historical-candle/intraday/{key}/minutes/{int(minutes)}")
        rows = data.get("candles", [])
        df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "oi"][:len(rows[0])] if rows else
                          ["ts", "open", "high", "low", "close", "volume"])
        if df.empty:
            return df
        df["ts"] = pd.to_datetime(df["ts"])
        return df.sort_values("ts").reset_index(drop=True)


def sample_feed(symbols: list[str], day: str = "2026-12-08", bars: int = 12, seed: int = 7) -> dict:
    """Made-up 15-minute candles for testing the snapshot without an account. Labelled as sample."""
    rng = np.random.default_rng(seed)
    t0 = pd.Timestamp(f"{day} 09:15")
    market = rng.normal(0, 0.002, bars)
    feed = {}
    for k, s in enumerate(symbols):
        prev = 100 + 10 * k
        r = market * rng.uniform(0.6, 1.4) + rng.normal(0, 0.003, bars)
        close = prev * (1 + rng.normal(0, 0.006)) * np.cumprod(1 + r)
        open_ = np.concatenate([[prev * (1 + rng.normal(0, 0.006))], close[:-1]])
        hi = np.maximum(open_, close) * (1 + rng.uniform(0, 0.002, bars))
        lo = np.minimum(open_, close) * (1 - rng.uniform(0, 0.002, bars))
        vol = rng.integers(5_000, 50_000, bars).astype(float)
        feed[s] = {"prev_close": prev, "candles": pd.DataFrame({
            "ts": [t0 + pd.Timedelta(minutes=BAR_MINUTES * i) for i in range(bars)],
            "open": open_, "high": hi, "low": lo, "close": close, "volume": vol})}
    return feed


def snapshot(feed: dict, industry: dict | None = None, momentum_rank: dict | None = None,
             usual_volume: dict | None = None, source: str = "upstox") -> dict:
    """Describe the session so far. feed = {symbol: {"prev_close": float, "candles": DataFrame}}."""
    industry, momentum_rank, usual_volume = industry or {}, momentum_rank or {}, usual_volume or {}
    rows = []
    last_ts = None
    for s, x in feed.items():
        c = x["candles"]
        if c is None or c.empty:
            continue
        o, last = float(c["open"].iloc[0]), float(c["close"].iloc[-1])
        prev = x.get("prev_close")
        typical = (c["high"] + c["low"] + c["close"]) / 3
        vwap = float((typical * c["volume"]).sum() / c["volume"].sum()) if c["volume"].sum() > 0 else np.nan
        or_hi, or_lo = float(c["high"].iloc[0]), float(c["low"].iloc[0])
        place = ("above the first 15 minutes' range" if last > or_hi else
                 "below the first 15 minutes' range" if last < or_lo else "inside the first 15 minutes' range")
        vol_today = float(c["volume"].sum())
        uv = usual_volume.get(s)
        rows.append({
            "symbol": s, "industry": industry.get(s), "momentum_rank": momentum_rank.get(s),
            "last": round(last, 2), "since_open_pct": round((last / o - 1) * 100, 2),
            "vs_prev_close_pct": None if not prev else round((last / prev - 1) * 100, 2),
            "gap_pct": None if not prev else round((o / prev - 1) * 100, 2),
            "vs_vwap_pct": None if not np.isfinite(vwap) else round((last / vwap - 1) * 100, 2),
            "day_high": round(float(c["high"].max()), 2), "day_low": round(float(c["low"].min()), 2),
            "opening_range": place, "volume": vol_today,
            "volume_vs_usual": None if not uv else round(vol_today / uv, 2),
            "last_bar_pct": round((last / float(c["open"].iloc[-1]) - 1) * 100, 2),
        })
        last_ts = max(last_ts, c["ts"].iloc[-1]) if last_ts is not None else c["ts"].iloc[-1]
    df = pd.DataFrame(rows)
    if df.empty:
        return {"ready": False, "reason": "No candles yet (before 9:15 or no data)."}
    chg = df["vs_prev_close_pct"].dropna()
    up, down = int((chg > 0.05).sum()), int((chg < -0.05).sum())
    sec = (df.dropna(subset=["industry", "vs_prev_close_pct"]).groupby("industry")["vs_prev_close_pct"]
           .agg(["median", "count"]).query("count >= 2").sort_values("median", ascending=False))
    above_vwap = int((df["vs_vwap_pct"] > 0).sum())
    lines = [f"As of {pd.Timestamp(last_ts):%H:%M}: {up} of {len(df)} shares are above yesterday's close, {down} below; "
             f"the middle share is {chg.median():+.2f}%." if len(chg) else f"As of {pd.Timestamp(last_ts):%H:%M}."]
    lines.append(f"{above_vwap} of {len(df)} are above their volume-weighted average price (VWAP) for the day.")
    if len(sec):
        lines.append(f"Strongest industry so far: {sec.index[0]} ({sec['median'].iloc[0]:+.2f}%); weakest: "
                     f"{sec.index[-1]} ({sec['median'].iloc[-1]:+.2f}%).")
    out_of_range = df[df["opening_range"] != "inside the first 15 minutes' range"]
    lines.append(f"{len(out_of_range)} shares have moved outside their first 15 minutes' range.")
    return {
        "ready": True, "source": source, "sample": source == "sample",
        "label": SAMPLE_LABEL if source == "sample" else "Upstox market data (read-only)",
        "as_of": str(last_ts), "shares": len(df), "up": up, "down": down,
        "lines": lines,
        "sectors": [{"industry": k, "median_pct": round(float(v["median"]), 2), "shares": int(v["count"])} for k, v in sec.iterrows()],
        "leaders": df.sort_values("vs_prev_close_pct", ascending=False).head(10).to_dict("records"),
        "laggards": df.sort_values("vs_prev_close_pct").head(10).to_dict("records"),
        "rows": df.to_dict("records"),
    }


def market_open(now: datetime | None = None) -> bool:
    now = now or datetime.now()
    return now.weekday() < 5 and MARKET_OPEN <= now.time() <= MARKET_CLOSE
