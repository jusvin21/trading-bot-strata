"""
bot/verdict.py - the "investable opinion": a scored checklist with every reason shown,
plus "why it could grow" and "why it could be in danger".

Score out of 100 = four parts of 25 (a part with no data is left out and the rest is
scaled up to 100, and the card says which part was missing):
    Trend    price above its 200-day average, 50-day above 200-day, beating the Nifty
    Quality  ROE, profit growth over 3 years, debt (debt skipped for banks/lenders)
    Value    P/E compared with the median P/E of its own sector in the Nifty 50
    Calm     the opposite of the risk score from risk_groups.py
70+ Strong, 45-69 Mixed, below 45 Weak.

HONEST LABEL: this describes the company TODAY. Free fundamentals exist only for today,
so the Quality and Value parts cannot be backtested without lookahead bias. It is an
educational summary, not a recommendation to buy or sell.

CODING IDEAS: small pure functions, clip/scale helpers, building lists of reasons,
sorting by size. STOCK IDEAS: trend, quality, valuation vs peers, risk, macro links.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from bot.indicators import sma

CONTENT = Path(__file__).resolve().parent / "content"
FINANCIALS = "Financial Services"


def lin(x, bad, good):
    """Map x to 0..1: 0 at `bad`, 1 at `good`, straight line between (works either way round)."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    return float(np.clip((x - bad) / (good - bad), 0, 1))


def word(score):
    return "Strong" if score >= 70 else "Mixed" if score >= 45 else "Weak"


def load_notes():
    return json.loads((CONTENT / "sector_notes.json").read_text(encoding="utf-8"))


def load_glossary():
    return json.loads((CONTENT / "glossary.json").read_text(encoding="utf-8"))


def profit_cagr(years: dict) -> float | None:
    """Net-profit growth per year over the saved fiscal years (oldest -> newest)."""
    pts = [(k, v.get("net_income_cr")) for k, v in sorted((years or {}).items())]
    pts = [(k, v) for k, v in pts if v is not None]
    if len(pts) < 3:
        return None
    first, last, n = pts[0][1], pts[-1][1], len(pts) - 1
    if first <= 0 or last <= 0:
        return None
    return (last / first) ** (1 / n) - 1


def profit_fell_twice(years: dict) -> bool:
    v = [x.get("net_income_cr") for _, x in sorted((years or {}).items())]
    v = [x for x in v if x is not None]
    return len(v) >= 3 and v[-1] < v[-2] < v[-3]


def sector_pe_medians(fund: pd.DataFrame, profiles: dict) -> dict:
    df = fund.copy()
    df["sector"] = [profiles.get(s, {}).get("sector") or df.loc[s, "sector"] for s in df.index]
    df = df[df["pe"] > 0]
    return df.groupby("sector")["pe"].median().to_dict()


def assess(sym: str, df: pd.DataFrame, bench: pd.Series, risk: dict | None, fund: dict | None,
           profile: dict | None, links: list[dict], moves: dict, pe_medians: dict) -> dict:
    """Everything the card and report need about one stock's verdict."""
    profile, fund, risk = profile or {}, fund or {}, risk or {}
    sector = profile.get("sector") or fund.get("sector")
    is_fin = sector == FINANCIALS
    close = df["Close"]
    c, s50, s200 = close.iloc[-1], sma(close, 50).iloc[-1], sma(close, 200).iloc[-1]
    nb = bench.reindex(close.index).ffill()
    rel6 = (close.iloc[-1] / close.iloc[-127] - 1) - (nb.iloc[-1] / nb.iloc[-127] - 1) if len(close) > 127 else None

    parts, checks = {}, []

    # --- Trend
    t = 0.0
    above = c > s200
    t += 8 if above else 0
    t += 8 if s50 > s200 else 0
    t += 9 * (lin(rel6, -0.20, 0.20) or 0) if rel6 is not None else 0
    parts["Trend"] = t
    checks.append(("Trend", f"Price ₹{c:,.0f} is {'above' if above else 'below'} its 200-day average ₹{s200:,.0f}; "
                            f"50-day average is {'above' if s50 > s200 else 'below'} the 200-day"
                   + (f"; {rel6 * 100:+.1f} pts vs Nifty over 6 months" if rel6 is not None else "")))

    # --- Quality
    roe, de = fund.get("roe"), fund.get("debt_to_equity")
    cagr = profit_cagr(profile.get("years"))
    q_bits = [(10, lin(roe, 0.08, 0.18)), (8, lin(cagr, -0.05, 0.15))]
    if not is_fin:
        q_bits.append((7, lin(de, 150, 50)))
    have = [(w, v) for w, v in q_bits if v is not None]
    if have:
        parts["Quality"] = 25 * sum(w * v for w, v in have) / sum(w for w, _ in have)
        bits = []
        if roe is not None:
            bits.append(f"ROE {roe * 100:.0f}%")
        if cagr is not None:
            bits.append(f"profit {cagr * 100:+.0f}% a year over {len(profile.get('years', {})) - 1} years")
        if de is not None and not is_fin:
            bits.append(f"debt {de:.0f}% of equity")
        if is_fin:
            bits.append("debt rule skipped (lenders borrow by design)")
        checks.append(("Quality", ", ".join(bits)))

    # --- Value
    pe = fund.get("pe")
    med = pe_medians.get(sector)
    if pe is not None and not (isinstance(pe, float) and math.isnan(pe)) and pe > 0 and med:
        ratio = pe / med
        parts["Value"] = 25 * lin(ratio, 2.0, 1.0)
        checks.append(("Value", f"P/E {pe:.1f} vs {med:.1f} median for {sector} in the Nifty 50 "
                                f"({ratio:.1f}× the median)"))
    elif profile.get("profit_margin") is not None and profile["profit_margin"] < 0:
        parts["Value"] = 0.0
        checks.append(("Value", "The company is making a loss, so P/E is not meaningful"))

    # --- Calm
    if risk.get("risk_score") is not None:
        parts["Calm"] = 25 * (1 - risk["risk_score"] / 100)
        checks.append(("Calm", f"{risk.get('group')} risk group (risk score {risk['risk_score']:.0f}/100, "
                               f"volatility {risk.get('volatility', 0) * 100:.0f}% a year)"))

    total = sum(parts.values()) / (25 * len(parts)) * 100 if parts else None
    missing = [p for p in ["Trend", "Quality", "Value", "Calm"] if p not in parts]

    # --- grow / danger points: (size, text) so we can keep the biggest 3 of each
    grow, danger = [], []
    if cagr is not None and cagr >= 0.15:
        grow.append((cagr, f"Profit grew {cagr * 100:.0f}% a year over the last {len(profile['years']) - 1} years"))
    if profit_fell_twice(profile.get("years")):
        danger.append((0.5, "Net profit fell two years in a row"))
    if roe is not None and roe >= 0.18:
        grow.append((roe, f"High ROE of {roe * 100:.0f}%: earns well on owners' money"))
    if roe is not None and roe < 0.08:
        danger.append((0.3, f"Low ROE of {roe * 100:.0f}%"))
    if de is not None and not is_fin and de > 150:
        danger.append((de / 300, f"High debt: {de:.0f}% of equity"))
    if rel6 is not None and rel6 > 0 and above:
        grow.append((rel6, f"Beating the Nifty by {rel6 * 100:.0f} pts over 6 months and above its 200-day average"))
    if not above:
        danger.append((0.4, "Price is below its 200-day average (downtrend)"))
    dd = risk.get("max_drawdown")
    if dd is not None and dd < -0.30:
        danger.append((-dd, f"Fell {abs(dd) * 100:.0f}% from its peak in the last year"))
    if pe and med and pe > 2 * med:
        danger.append((pe / med / 4, f"Expensive: P/E {pe:.0f} is over twice its sector's median {med:.0f}"))
    from bot.macro import LABELS
    for L in links:
        if L["status"] != "clear":            # only links that are strong AND stable
            continue
        mv = moves.get(L["factor"])
        if mv is None or abs(mv) < 0.05:      # the force barely moved: nothing to say
            continue
        effect = L["beta"] * mv               # + = the recent move helps this stock
        name = LABELS[L["factor"]]
        txt = (f"{name} {'rose' if mv > 0 else 'fell'} {abs(mv) * 100:.0f}% in the last 3 months, and "
               f"{sym} usually moves {'the same way as' if L['beta'] > 0 else 'opposite to'} "
               f"{name.lower()} (clear link)")
        (grow if effect > 0 else danger).append((abs(effect) * 5, txt))
    notes = []
    for n in load_notes():
        if profile.get("industry") in n["industries"]:
            notes.append(n)
            if n["kind"] == "danger":
                danger.append((0.35, f"{n['title']} (source: {n['source_title']})"))

    grow = [t for _, t in sorted(grow, key=lambda x: -x[0])[:3]]
    danger = [t for _, t in sorted(danger, key=lambda x: -x[0])[:3]]
    return {
        "score": None if total is None else round(total),
        "word": None if total is None else word(total),
        "parts": {k: round(v, 1) for k, v in parts.items()},
        "part_words": {k: ("Strong" if v >= 17.5 else "OK" if v >= 11 else "Weak") for k, v in parts.items()},
        "missing": missing, "checks": [{"part": p, "text": x} for p, x in checks],
        "grow": grow, "danger": danger, "notes": notes,
        "label": "Educational summary of today's data, not a recommendation to buy or sell.",
    }
