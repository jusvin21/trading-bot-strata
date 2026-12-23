"""
bot/pit.py - day 13: POINT-IN-TIME data. The market as it really was on each day.

THE PROBLEM (survivorship bias):
  Day 12 tested on TODAY's Nifty 500 list. A company that was big in 2022 and then collapsed
  is not on today's list, so our backtest never owned it and never felt the loss. A small
  company that soared IS on the list, so our backtest "owned" it from 2022, although in 2022
  nobody would have called it a top-500 stock. Every test on today's list flatters the past.

THE FIX:
  NSE's daily bhavcopy lists EVERY share that traded that day, including companies that later
  fell, merged or were delisted. So for each past month we rank all shares by how much money
  traded in them, using only data up to that day, and take the top 500. That is the universe a
  person really had in front of them then.

PRICES AND CORPORATE ACTIONS (corrected on day 15):
  NSE prices are raw, and so is NSE's PREV_CLOSE column: on TECHM's 30 Nov 2026 split the file
  says previous close 1813.90, close 950.50. Day 13 wrongly assumed PREV_CLOSE was adjusted, so
  every bonus/split/demerger looked like a crash (ELECON -50%, COCHINSHIP -40%, RAYMOND -37%).
  Day 15 repairs every daily move of -20% or worse (or +25% or more):
    1. If Yahoo has the share (data/daily500, data/daily or data/pit/yahoo), use Yahoo's ADJUSTED
       return for that day when the two disagree by more than 10 points.
    2. Otherwise, if the move matches a standard bonus/split ratio (1/2, 1/3, 2/3, 1/4, 3/4, 1/5,
       1/10, or 2x/5x/10x), divide it out.
    3. Otherwise a move beyond +-50% is set to 0 (no circuit allows it), and anything else is
       kept as a real move. Every decision is written to data/pit/corp_actions.csv.
  (Dividends are not added back, same as the Nifty price index we compare with.)

WHAT IS LEFT OUT (and why):
  - Not shares: ETFs (an index fund is the "calmest stock" of all and would win the low-vol
    contest by definition), gold/silver funds, REITs and InvITs (they trade in other series).
  - Anything that moves almost exactly with the Nifty (correlation above 0.95): an index fund
    we failed to recognise by name.
  KNOWN LIMITS: a company that changes its symbol looks like one company ending and another
  starting (sec_bhavdata_full has no ISIN). A delisted share is sold at its last traded price,
  which can be kinder than reality.

CODING IDEAS: long vs wide tables (pivot), cumulative products, caching a big table to disk,
resumable downloads (each day is saved, so a stopped download continues where it stopped).
STOCK IDEAS: survivorship bias, point-in-time universes, adjusted vs raw prices, ETFs, series EQ/BE.
"""
from __future__ import annotations

import io
import re
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

import config
from bot import nse_data

PIT_DIR = config.DATA_DIR / "pit"
PANEL = PIT_DIR / "panel.pkl"
ACTIONS = PIT_DIR / "corp_actions.csv"
YAHOO_DIR = PIT_DIR / "yahoo"
RATIOS = {"1:1 bonus or 1:2 split": 1 / 2, "2:1 bonus": 1 / 3, "1:2 bonus": 2 / 3, "3:1 bonus": 1 / 4,
          "1:3 bonus": 3 / 4, "1:5 split": 1 / 5, "1:10 split": 1 / 10,
          "2:1 consolidation": 2.0, "5:1 consolidation": 5.0, "10:1 consolidation": 10.0}
ETF_LIST = PIT_DIR / "etf_list.csv"
START = date(2021, 11, 1)                 # 5 years back, like the Yahoo history
SERIES = ("EQ", "BE")
ETF_URLS = ["https://nsearchives.nseindia.com/content/equities/eq_etfseclist.csv",
            "https://archives.nseindia.com/content/equities/eq_etfseclist.csv"]
NOT_A_SHARE = re.compile(r"BEES$|ETF|IETF|^LIQUID|GOLD|SILVER|NIFTY|SENSEX|^MON100|^MAFANG|^N100|^MOM\d|^HNG|BHARATBOND|EBBETF", re.I)


# ---------------------------------------------------------------- download (laptop, ~1 hour)
def download(start: date = START, end: date | None = None, pause: float = 0.4, log=print) -> dict:
    """Fetch every weekday's bhavcopy since `start`. Already-saved days are skipped, so this can
    be stopped and started again. Holidays are recognised by the date printed inside the file."""
    end = end or date.today()
    days, got, missing = [], 0, []
    d = start
    while d <= end:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    t0 = time.time()
    for k, d in enumerate(days, 1):
        cached = (nse_data.RAW_DIR / f"bhav_{d:%Y%m%d}.bin").exists() or (nse_data.RAW_DIR / f"holiday_{d:%Y%m%d}.txt").exists()
        stocks, _ = nse_data.fetch_day(d, log=log, with_index=False, series=SERIES, pause=pause)
        if stocks is not None:
            got += 1
        elif not (nse_data.RAW_DIR / f"holiday_{d:%Y%m%d}.txt").exists():
            missing.append(str(d))
        if not cached:
            time.sleep(pause)
        if k % 50 == 0 or k == len(days):
            log(f"  {k}/{len(days)} weekdays checked, {got} trading days saved, {len(missing)} not found "
                f"({time.time() - t0:.0f}s)")
    try:
        import requests
        for u in ETF_URLS:
            r = requests.get(u, headers=nse_data.HEADERS, timeout=20)
            if r.status_code == 200 and b"SYMBOL" in r.content.upper()[:500]:
                PIT_DIR.mkdir(parents=True, exist_ok=True)
                ETF_LIST.write_bytes(r.content)
                log(f"ETF list saved ({len(pd.read_csv(io.BytesIO(r.content)))} ETFs)")
                break
    except Exception as e:
        log(f"ETF list not downloaded ({e}); using the name filter only.")
    return {"weekdays": len(days), "trading_days": got, "missing": missing}


# ---------------------------------------------------------------- the panel
def _etf_symbols() -> set:
    if not ETF_LIST.exists():
        return set()
    df = pd.read_csv(ETF_LIST)
    df.columns = [c.strip().upper() for c in df.columns]
    return set(df["SYMBOL"].astype(str).str.strip()) if "SYMBOL" in df.columns else set()


def build_panel(log=print, refresh: bool = False, raw_dirs=None, panel_path=None, actions_path=None) -> dict:
    """Read every saved bhavcopy once into wide tables (days x shares). Cached to data/pit/panel.pkl
    and only rebuilt when new days arrive.
    Day 18: raw_dirs / panel_path / actions_path let the long-history panel (step18_history.py) read
    data/nse_hist + data/nse into its own file, so the daily bot's panel is never touched."""
    dirs = raw_dirs or [nse_data.RAW_DIR]
    panel_path, actions_path = panel_path or PANEL, actions_path or ACTIONS
    files = sorted((f for d in dirs for f in Path(d).glob("bhav_*.bin")), key=lambda f: f.name)
    ysig = len(list(YAHOO_DIR.glob("*.csv"))) if YAHOO_DIR.exists() else 0
    if panel_path.exists() and not refresh:
        old = pd.read_pickle(panel_path)
        if old.get("files") == [f.name for f in files] and old.get("yahoo_files") == ysig and old.get("repaired"):
            return old
    rows = []
    for f in files:
        d = pd.Timestamp(f.stem.split("_")[1])
        try:
            t = nse_data.parse_bhavcopy(f.read_bytes(), SERIES)
        except Exception as e:
            log(f"  skip {f.name}: {e}")
            continue
        inside = nse_data.file_date(t)
        if inside is not None and pd.Timestamp(inside) != d:
            continue                                         # a holiday reply saved by old code
        t = t[["Open", "Close", "prev_close", "Volume"]].copy()
        t["date"] = d
        rows.append(t.reset_index())
    if not rows:
        return {"files": [], "days": 0}
    long = pd.concat(rows, ignore_index=True)
    wide = {c: long.pivot_table(index="date", columns="symbol", values=c, aggfunc="first").sort_index()
            for c in ("Open", "Close", "prev_close", "Volume")}
    raw_c, prev = wide["Close"], wide["prev_close"]
    ret = raw_c / prev - 1                                   # RAW: a bonus day looks like a crash...
    ret, audit = repair_returns(ret, raw_c, log)             # ...so corporate actions are repaired here
    PIT_DIR.mkdir(parents=True, exist_ok=True)
    audit.to_csv(actions_path, index=False)
    adj = (1 + ret.fillna(0)).cumprod()
    adj = adj.where(raw_c.notna())                           # only on days the share traded
    first = raw_c.bfill().iloc[0]
    adj_close = adj * first / adj.bfill().iloc[0]
    factor = adj_close / raw_c                               # raw -> adjusted for that day
    out = {"files": [f.name for f in files], "days": int(len(raw_c)),
           "open": wide["Open"] * factor, "close": adj_close,
           "traded": raw_c * wide["Volume"],                 # rupees traded that day (raw price x shares)
           "symbols": int(raw_c.shape[1]), "repaired": True, "yahoo_files": ysig,
           "actions": audit["how"].value_counts().to_dict() if len(audit) else {}}
    PIT_DIR.mkdir(parents=True, exist_ok=True)
    pd.to_pickle(out, panel_path)
    log(f"Panel: {out['days']} trading days, {out['symbols']} different shares. "
        f"Big daily moves checked: {len(audit)} -> {out['actions']} (details: data/pit/corp_actions.csv)")
    return out


def _yahoo_close(sym: str):
    for folder in (YAHOO_DIR, config.DATA_DIR / "daily500", config.DAILY_DIR):
        f = folder / f"{sym}.csv"
        if f.exists():
            df = pd.read_csv(f, index_col="Date", parse_dates=True)
            c = df["Close"].dropna()
            return c[~c.index.duplicated(keep="last")].sort_index()
    return None


def repair_returns(ret: pd.DataFrame, raw_c: pd.DataFrame, log=print):
    """Fix fake crashes/jumps from corporate actions. Returns (repaired returns, audit table)."""
    ret = ret.copy()
    ev = ret.stack()
    ev = ev[(ev <= -0.20) | (ev >= 0.25)]
    rows, ycache = [], {}
    for (d, sym), r in ev.items():
        new, how = r, "kept: real move"
        if sym not in ycache:
            ycache[sym] = _yahoo_close(sym)
        yc = ycache[sym]
        yret = None
        if yc is not None and d in yc.index:
            prev_days = raw_c[sym].loc[:d].dropna().index
            if len(prev_days) >= 2 and prev_days[-2] in yc.index:
                yret = float(yc.loc[d] / yc.loc[prev_days[-2]] - 1)
        if yret is not None:
            if abs(r - yret) > 0.10:
                new, how = yret, "yahoo adjusted"
            else:
                how = "kept: Yahoo agrees it is real"
        else:
            ratio = 1 + r
            hit = [(k, f) for k, f in RATIOS.items() if abs(ratio / f - 1) < 0.03]
            if hit:
                k, f = hit[0]
                new, how = ratio / f - 1, f"ratio: {k}"
            elif abs(r) > 0.5:
                new, how = 0.0, "impossible: set to 0"
        ret.loc[d, sym] = new
        rows.append({"date": d.date(), "symbol": sym, "raw_move_pct": round(r * 100, 2),
                     "yahoo_move_pct": None if yret is None else round(yret * 100, 2),
                     "used_pct": round(float(new) * 100, 2), "how": how})
    audit = pd.DataFrame(rows, columns=["date", "symbol", "raw_move_pct", "yahoo_move_pct", "used_pct", "how"])
    return ret, audit


def symbols_to_check(audit: pd.DataFrame) -> list[str]:
    """Shares whose big moves could not be checked against Yahoo (worth downloading)."""
    if audit.empty:
        return []
    m = ~audit["how"].isin(["yahoo adjusted", "kept: Yahoo agrees it is real"])
    return sorted(set(audit.loc[m, "symbol"]))


def download_yahoo(symbols: list[str], log=print) -> dict:
    """Yahoo's adjusted history for shares with unexplained big moves (many delisted ones will fail)."""
    from bot.lowvol import DAILY500
    import yfinance as yf
    from bot.data_layer import clean, to_yahoo
    YAHOO_DIR.mkdir(parents=True, exist_ok=True)
    need = [s for s in symbols if not (YAHOO_DIR / f"{s}.csv").exists() and not (DAILY500 / f"{s}.csv").exists()
            and not (config.DAILY_DIR / f"{s}.csv").exists()]
    got, failed = 0, []
    for i in range(0, len(need), 50):
        part = need[i:i + 50]
        try:
            raw = yf.download([to_yahoo(s) for s in part], period="6y", interval="1d", auto_adjust=True,
                              group_by="ticker", progress=False, threads=True)
        except Exception as e:
            log(f"  Yahoo batch failed: {e}")
            failed += part
            continue
        for s in part:
            try:
                df = clean(raw[to_yahoo(s)].copy()) if isinstance(raw.columns, pd.MultiIndex) else clean(raw.copy())
            except KeyError:
                df = pd.DataFrame()
            if len(df) < 30:
                failed.append(s)
                continue
            df.to_csv(YAHOO_DIR / f"{s}.csv")
            got += 1
        log(f"  Yahoo: {min(i + 50, len(need))}/{len(need)} checked")
        time.sleep(1)
    return {"asked": len(need), "saved": got, "failed": len(failed)}


def available() -> bool:
    return PANEL.exists() or len(list(nse_data.RAW_DIR.glob("bhav_*.bin"))) > 300


class PitPanel:
    """Same shape as lowvol.Panel, built from NSE's own files: every share that traded,
    ranked each month by money traded. Only the top `rank_limit` are eligible that month."""

    def __init__(self, exam: bool = False, rank_limit: int = 500):
        p = build_panel()
        nifty = pd.read_csv(config.DAILY_DIR / "IDX_NSEI.csv", index_col="Date", parse_dates=True)
        nifty = nifty[~nifty.index.duplicated(keep="last")].sort_index()
        days = p["close"].index.intersection(nifty.index)
        lost = p["close"].index[p["close"].index > nifty.index[0]].difference(nifty.index)
        if len(lost):          # bot/nse_data.py fills these from NSE's own index file; if one is left, say so instead of dropping it silently
            print(f"WARNING: no Nifty 50 price for {len(lost)} trading day(s), left out: {', '.join(str(d.date()) for d in lost[-5:])}")
        if not exam:
            days = days[days < pd.Timestamp(getattr(config, "LAB_EXAM_START", "2026-12-01"))]
        etfs = _etf_symbols()
        cols = [c for c in p["close"].columns if c not in etfs and not NOT_A_SHARE.search(str(c))]
        self.open = p["open"].reindex(index=days, columns=cols)
        self.close = p["close"].reindex(index=days, columns=cols)
        self.volume = (p["traded"].reindex(index=days, columns=cols) / self.close)   # so close x volume = rupees
        self.nifty_open, self.nifty_close = nifty["Open"].reindex(days), nifty["Close"].reindex(days)
        self.days = days
        self.last_day = days[-1] if len(days) else None
        self.universe = f"Point-in-time top {rank_limit}"
        self.top = 20
        self.rank_limit = rank_limit
        self.industry = {}
        self.excluded_names = len(p["close"].columns) - len(cols)
        ret = self.close.pct_change(fill_method=None)
        self._ret = ret.to_numpy()
        self._nret = self.nifty_close.pct_change().to_numpy()

    def extra_ok(self, i: int, window: int = 252) -> np.ndarray:
        """False for anything that moves almost exactly with the Nifty (an index fund in disguise)."""
        lo = max(1, i - window + 1)
        r, n = self._ret[lo:i + 1], self._nret[lo:i + 1]
        ok = np.isfinite(r) & np.isfinite(n)[:, None]
        cnt = ok.sum(0)
        r0 = np.where(ok, r, 0.0)
        n0 = np.where(ok, n[:, None], 0.0)
        mr, mn = r0.sum(0) / np.maximum(cnt, 1), n0.sum(0) / np.maximum(cnt, 1)
        cov = (np.where(ok, (r0 - mr) * (n0 - mn), 0)).sum(0)
        vr = (np.where(ok, (r0 - mr) ** 2, 0)).sum(0)
        vn = (np.where(ok, (n0 - mn) ** 2, 0)).sum(0)
        with np.errstate(invalid="ignore", divide="ignore"):
            corr = cov / np.sqrt(vr * vn)
        return ~(np.nan_to_num(corr) > 0.95)
