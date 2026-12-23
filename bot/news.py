"""
bot/news.py - company news and catalysts for the daily insights: exchange filings first, then
newspaper headlines, each tagged to the shares it names and sorted into a catalyst type
(order win / tender, results, dividend or split, fund raise, management change, deal, rating,
regulator action, promoter pledge or insider trade, board meeting).

THE RULES
  * Exchange filings (NSE's own RSS feeds) are the primary source: the company itself files them,
    usually before any newspaper writes the story. Newspapers are secondary and labelled.
  * We keep the HEADLINE, source, time and link only. No article text is stored or shown, so the
    report never copies anyone's journalism. Click the link to read it on the publisher's site.
  * A headline published near a move is a CLUE, not proof of the cause. The report says so.
  * Tagging is strict: a share is tagged only when its NSE symbol (as a capitalised word) or the
    core of its company name appears. Short or common names are skipped, not guessed.
  * Facts only: no buy or sell words (tests/test_news.py checks the report's own sentences).

Feeds (checked 8 Dec 2026; NSE lists its feeds at nseindia.com/static/rss-feed):
  NSE   https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml   (all announcements)
  NSE   https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml
  NSE   https://nsearchives.nseindia.com/content/RSS/Board_Meetings.xml
  NSE   https://nsearchives.nseindia.com/content/RSS/Corporate_action.xml
  NSE   https://nsearchives.nseindia.com/content/RSS/InsiderTrading.xml
  ET    https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms
  ET    https://economictimes.indiatimes.com/news/company/rssfeeds/2143429.cms
  BS    https://www.business-standard.com/rss/companies-101.rss
  BS    https://www.business-standard.com/rss/markets-106.rss
Personal, non-commercial use: headlines with links. Check each publisher's terms before sharing
the report publicly. Paper trading project. Not investment advice.
"""
from __future__ import annotations

import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import pandas as pd

import config

IST = timezone(timedelta(hours=5, minutes=30))
NEWS_DIR = config.DATA_DIR / "news"
FEEDS = [
    # (source, url, kind)   kind: "filing" = the company's own exchange filing; "news" = a newspaper
    ("NSE announcements", "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml", "filing"),
    ("NSE results", "https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml", "filing"),
    ("NSE board meetings", "https://nsearchives.nseindia.com/content/RSS/Board_Meetings.xml", "filing"),
    ("NSE corporate actions", "https://nsearchives.nseindia.com/content/RSS/Corporate_action.xml", "filing"),
    ("NSE insider trading", "https://nsearchives.nseindia.com/content/RSS/InsiderTrading.xml", "filing"),
    ("Economic Times: stocks", "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms", "news"),
    ("Economic Times: companies", "https://economictimes.indiatimes.com/news/company/rssfeeds/2143429.cms", "news"),
    ("Business Standard: companies", "https://www.business-standard.com/rss/companies-101.rss", "news"),
    ("Business Standard: markets", "https://www.business-standard.com/rss/markets-106.rss", "news"),
]
# catalyst types, checked in this order; the first that matches names the item
CATALYSTS = [
    ("Order win / tender", r"(\b(bag\w*|wins?|won|secur\w*|receiv\w*|bags)\b[^.]{0,60}\b(orders?|contracts?|tenders?|"
                           r"projects?|LoA|letter of award)\b|\bletter of (award|intent)\b|\b(L1|lowest) bidder\b|"
                           r"\border (inflow|win)s?\b|\bbagging/receiving\b|\b(award|receipt|receiving) of (orders?|contracts?)\b)"),
    ("Results", r"\b(results?|Q[1-4]\s?(FY)?\d{0,4}|quarter(ly)?|net profit|PAT|EBITDA|revenue (rises|falls|up|down)|earnings)\b"),
    ("Dividend / split / bonus / buyback", r"\b(dividend|bonus|split|sub-division|buy-?back|record date)\b"),
    ("Fund raise", r"\b(QIP|preferential|rights issue|NCDs?|fund ?rais\w*|raises? (Rs|₹|INR)|allotment)\b"),
    ("Management change", r"\b(resign\w*|appoint\w*|CEO|CFO|MD|managing director|chairman|steps down|KMP)\b"),
    ("Deal / acquisition", r"\b(acqui\w+|merger|amalgamation|stake|joint venture|JV|demerger|divest\w*)\b"),
    ("Credit rating", r"\b(CRISIL|ICRA|CARE|India Ratings|Fitch|Moody'?s|S&P|rating (upgrade|downgrade|reaffirm\w*))\b"),
    ("Regulator / legal", r"\b(SEBI|penalty|show[- ]cause|GST (notice|demand)|tax demand|raid|search operation|"
                          r"NCLT|court|ban|probe|fine[ds]?)\b"),
    ("Promoter pledge / insider trade", r"\b(pledge\w*|encumbrance|insider|promoter (sells?|buys?|stake))\b"),
    ("Board meeting", r"\b(board meeting|board to consider|outcome of board)\b"),
]
_CAT = [(n, re.compile(p, re.I)) for n, p in CATALYSTS]
_SUFFIX = re.compile(r"\b(limited|ltd\.?|private|pvt\.?|corporation|corp\.?|company|co\.?|india|\(india\)|"
                     r"industries|enterprises|the)\b", re.I)
# Every night each mutual fund files the value of each of its ETFs ("Declaration of NAV"). In December 2026 that was a third
# of everything in NSE's feed, and it was counted as news about HDFCAMC, BSE, ICICIAMC and others.
FUND_NAV = re.compile(r"\bdeclaration of NAV\b|\bnet asset value \(per unit\)", re.I)
MIN_NAME = 5          # a company-name core shorter than this is too easy to mistake (skipped)
MIN_SYMBOL = 3


# ------------------------------------------------------------------ reading feeds
def _text(el, *tags):
    for t in tags:
        x = el.find(t)
        if x is not None and (x.text or x.get("href")):
            return (x.text or x.get("href") or "").strip()
    return ""


def _when(s: str):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        iso = bool(re.match(r"\d{4}-\d{2}-\d{2}", s.strip()))     # 2026-12-08 must not become 12 Aug
        d = pd.to_datetime(s, errors="coerce", dayfirst=not iso)
        d = None if pd.isna(d) else d.to_pydatetime()
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=IST)                    # Indian feeds without a zone are IST
    return d.astimezone(IST)


def _xml(raw: bytes):
    """Read a feed; if it is not valid XML, remove control characters and escape bare '&' and try once more."""
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        fixed = re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", raw)
        fixed = re.sub(rb"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9A-Fa-f]+);)", b"&amp;", fixed)
        return ET.fromstring(fixed)


def parse_feed(raw: bytes, source: str, kind: str) -> list[dict]:
    """RSS 2.0 or Atom -> [{source, kind, title, link, summary, published}] (summary only for filings)."""
    root = _xml(raw)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    items = root.findall(".//item") or root.findall(".//a:entry", ns)
    out = []
    for it in items:
        title = _text(it, "title", "a:title") if it.tag == "item" else _text(it, "{http://www.w3.org/2005/Atom}title")
        link = _text(it, "link") if it.tag == "item" else (it.find("{http://www.w3.org/2005/Atom}link").get("href")
                                                          if it.find("{http://www.w3.org/2005/Atom}link") is not None else "")
        when = _text(it, "pubDate", "{http://www.w3.org/2005/Atom}updated", "{http://www.w3.org/2005/Atom}published")
        desc = _text(it, "description", "{http://www.w3.org/2005/Atom}summary")
        title = html.unescape(re.sub(r"<[^>]+>", " ", title)).strip()
        if not title:
            continue
        summary = ""
        if kind == "filing":                         # an exchange filing's subject line is public regulatory data
            summary = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", desc))).strip()
            # NSE's announcement feed puts only the company name in <title>; the topic follows "|SUBJECT:"
            m = re.search(r"\|\s*SUBJECT\s*:\s*(.+)$", summary, re.I)
            if m:
                subject = re.sub(r"-XBRL$", "", m.group(1).strip(), flags=re.I)
                detail = summary[:m.start()].strip(" |")
                title = f"{title}: {subject}" + (f" ({detail[:120]})" if detail and detail.lower() != subject.lower() else "")
            elif summary and len(title) < 80 and summary.lower() != title.lower():
                title = f"{title}: {summary[:160]}"
            summary = summary[:300]
        d = _when(when)
        out.append({"source": source, "kind": kind, "title": title[:300], "link": link if link.startswith("http") else "",
                    "summary": summary, "published": d.isoformat() if d else None})
    return out


def fetch_all(http_get=None, feeds=FEEDS, log=print) -> list[dict]:
    """Download every feed (on the laptop). A feed that fails is logged and skipped."""
    if http_get is None:
        import requests
        http_get = requests.get
    items = []
    for source, url, kind in feeds:
        try:
            r = http_get(url, headers={"User-Agent": "Mozilla/5.0 (personal research script)",
                                       "Accept": "application/rss+xml, application/xml, text/xml"}, timeout=20)
            r.raise_for_status()
            got = parse_feed(r.content, source, kind)
            items += got
            log(f"  {source}: {len(got)} items")
        except Exception as e:
            log(f"  {source}: skipped ({type(e).__name__}: {str(e)[:80]})")
    return dedupe(items)


def is_fund_notice(x: dict) -> bool:
    return x.get("kind") == "filing" and bool(FUND_NAV.search(f"{x.get('title', '')} {x.get('summary', '')}"))


def dedupe(items: list[dict]) -> list[dict]:
    """Each item once, and no fund NAV notices. Reading, saving and loading all pass through here, so old files are cleaned too."""
    seen, out = set(), []
    for x in items:
        if is_fund_notice(x):
            continue
        k = x["link"] or re.sub(r"\W+", "", x["title"].lower())
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out


# ------------------------------------------------------------------ tagging and types
def name_core(name: str) -> str:
    core = _SUFFIX.sub(" ", str(name).replace("&", " and "))
    return re.sub(r"[^A-Za-z0-9 ]+", " ", core).strip().lower()


def matchers(companies: dict) -> list[tuple]:
    """companies = {symbol: company name} -> compiled patterns, skipping ones too short to trust."""
    out = []
    for sym, name in companies.items():
        pats = []
        if len(sym) >= MIN_SYMBOL:
            pats.append(re.compile(rf"(?<![A-Za-z0-9&-]){re.escape(sym)}(?![A-Za-z0-9&-])"))   # case-sensitive
        core = name_core(name)
        if len(core) >= MIN_NAME:
            words = r"\W+".join(re.escape(w) for w in core.split())
            pats.append(re.compile(rf"\b{words}\b", re.I))
        if pats:
            out.append((sym, pats))
    return out


def tag(items: list[dict], companies: dict) -> list[dict]:
    m = matchers(companies)
    for x in items:
        text = f"{x['title']} {x.get('summary', '')}"
        alt = text.replace("&", " and ")              # "Larsen & Toubro" matches the core "larsen and toubro"
        x["symbols"] = sorted({s for s, pats in m if any(p.search(text) or p.search(alt) for p in pats)})
        x["catalyst"] = next((n for n, p in _CAT if p.search(text)), "Other")
    return items


def companies_from_list(path=None) -> dict:
    """{symbol: company name} from the Nifty 500 list (or the Nifty 50 list in tests)."""
    from bot import lowvol
    for f in ([path] if path else [lowvol.LIST500, config.DATA_DIR / "nifty50.csv"]):
        if f and f.exists():
            df = pd.read_csv(f)
            return dict(zip(df["Symbol"], df["Company Name"]))
    return {}


# ------------------------------------------------------------------ the day's news, joined to the movers
def window(day: str) -> tuple[datetime, datetime]:
    """News that could explain day d's move: from the previous weekday's 3:30 PM to d's 3:30 PM IST."""
    d = pd.Timestamp(day)
    prev = d - pd.offsets.BDay(1)
    return (datetime(prev.year, prev.month, prev.day, 15, 30, tzinfo=IST),
            datetime(d.year, d.month, d.day, 15, 30, tzinfo=IST))


def for_day(items: list[dict], day: str, insights: dict | None = None) -> dict:
    a, b = window(day)
    inside = [x for x in items if x.get("published") and a <= datetime.fromisoformat(x["published"]) <= b]
    tagged = [x for x in inside if x["symbols"]]
    by_sym: dict[str, list] = {}
    for x in tagged:
        for s in x["symbols"]:
            by_sym.setdefault(s, []).append(x)
    for v in by_sym.values():
        v.sort(key=lambda x: (x["kind"] != "filing", x["published"]))          # filings first, then by time
    cat = pd.Series([x["catalyst"] for x in tagged]).value_counts().to_dict() if tagged else {}
    movers = []
    if insights:
        for side in ("gainers", "losers", "volume_spikes", "gap_up", "gap_down"):
            for g in insights.get(side, []):
                s = g["symbol"]
                if s in by_sym and s not in [m["symbol"] for m in movers]:
                    movers.append({"symbol": s, "day_pct": g["day_pct"], "label": g["label"],
                                   "headlines": by_sym[s][:4]})
    catalysts = {}
    for x in tagged:
        if x["catalyst"] != "Other":
            catalysts.setdefault(x["catalyst"], []).append(x)
    lines = [f"{len(inside)} filings and headlines between {a:%d %b %H:%M} and {b:%d %b %H:%M} IST; "
             f"{len(tagged)} name a share on our list."]
    if movers:
        lines.append(f"{len(movers)} of today's big movers have a filing or headline near the move. "
                     f"A headline near a move is a clue, not proof of the cause.")
    if catalysts:
        lines.append("By type: " + ", ".join(f"{k} {len(v)}" for k, v in
                                             sorted(catalysts.items(), key=lambda kv: -len(kv[1]))) + ".")
    top = sorted(tagged, key=lambda x: (x["kind"] != "filing", x["catalyst"] == "Other", x["published"] or ""))[:25]
    return {"day": day, "from": a.isoformat(), "to": b.isoformat(), "count": len(inside), "tagged": len(tagged),
            "top": top,
            "lines": lines, "movers_with_news": movers,
            "catalysts": {k: v[:15] for k, v in catalysts.items()}, "by_type": cat}


def save(items: list[dict], day: str, folder=NEWS_DIR) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"news_{day}.json"
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    allx = dedupe(items + old)                  # a fresh read wins over an older copy of the same item
    f.write_text(json.dumps(allx, indent=1, ensure_ascii=False), encoding="utf-8")
    return str(f)


def load(days: list[str], folder=NEWS_DIR) -> list[dict]:
    out = []
    for d in days:
        f = folder / f"news_{d}.json"
        if f.exists():
            out += json.loads(f.read_text(encoding="utf-8"))
    return dedupe(out)
