"""
tests/test_news.py - news and filings: read RSS and Atom, keep headlines not article text, tag
shares strictly (no guessing on short names), sort catalysts, keep only the day's window, and join
headlines to the day's movers with the "clue, not proof" line.
Run: python -m tests.test_news
"""
from bot import insights, news

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Larsen &amp; Toubro bags order worth Rs 2,500 crore from NHAI</title><link>https://ex.com/a</link>
<description>Full article text that must not be stored for a newspaper.</description><pubDate>Tue, 08 Dec 2026 10:05:00 +0530</pubDate></item>
<item><title>TCS Q3 results: net profit rises 8%</title><link>https://ex.com/b</link><pubDate>Tue, 08 Dec 2026 16:10:00 +0530</pubDate></item>
<item><title>M&amp;M wins award for design</title><link>https://ex.com/c</link><pubDate>Tue, 08 Dec 2026 09:00:00 +0530</pubDate></item>
<item><title>Market wrap: Nifty ends lower</title><link>https://ex.com/d</link><pubDate>Mon, 07 Dec 2026 15:45:00 +0530</pubDate></item>
<item><title>Larsen &amp; Toubro bags order worth Rs 2,500 crore from NHAI</title><link>https://ex.com/a</link><pubDate>Tue, 08 Dec 2026 10:05:00 +0530</pubDate></item>
</channel></rss>"""
ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Infosys Limited - Outcome of Board Meeting</title><link href="https://nse.example/f1"/>
<updated>2026-12-08T11:00:00+05:30</updated><summary>Board approved buyback of shares</summary></entry></feed>"""
COS = {"LT": "Larsen & Toubro Ltd.", "TCS": "Tata Consultancy Services Ltd.", "INFY": "Infosys Ltd.",
       "M&M": "Mahindra & Mahindra Ltd.", "ITC": "ITC Ltd.", "M": "M Ltd."}


def _items():
    x = news.dedupe(news.parse_feed(RSS, "Paper", "news") + news.parse_feed(ATOM, "NSE announcements", "filing"))
    return news.tag(x, COS)


def test_parse_and_no_article_text():
    x = _items()
    assert len(x) == 5, len(x)                                  # one duplicate removed
    paper = [i for i in x if i["kind"] == "news"]
    assert all(i["summary"] == "" for i in paper)               # newspaper text never kept
    filing = next(i for i in x if i["kind"] == "filing")
    assert "buyback" in filing["summary"] and filing["published"].startswith("2026-12-08T11:00")
    print("PASS read: RSS and Atom parsed, duplicate dropped, newspaper text not stored, filing subject kept")


def test_fund_nav_notices_are_dropped():
    """Real wording from NSE's feed, December 2026: it was tagged to HDFCAMC and BSE as if it were company news."""
    who = "HDFC Asset Management Company Limited has informed the Exchange that the Net Asset Value (per unit) of HDFC Mutual Fund - HDFC BSE 500 ETF"
    nav = [{"source": "NSE announcements", "kind": "filing", "title": "HDFC Mutual Fund - HDFC BSE 500 ETF: Declaration of NAV", "link": "https://nse.example/1",
            "summary": who, "published": "2026-12-08T09:00:00+05:30"},
           {"source": "NSE announcements", "kind": "filing", "title": "HDFC Mutual Fund - HDFC BSE 500 ETF", "link": "https://nse.example/2", "summary": who,
            "published": "2026-12-08T09:00:00+05:30"}]
    real = {"source": "NSE announcements", "kind": "filing", "title": "HDFC Asset Management Company Limited: Press Release", "link": "https://nse.example/3",
            "summary": "", "published": "2026-12-08T09:00:00+05:30"}
    paper = {"source": "Paper", "kind": "news", "title": "HDFC AMC: net asset value of its funds rises", "link": "https://nse.example/4", "summary": "",
             "published": "2026-12-08T09:00:00+05:30"}
    assert news.dedupe(nav + [real, paper]) == [real, paper]
    print("PASS fund notices: nightly NAV filings are dropped, the company's own filing and headlines stay")


def test_untidy_feed_is_repaired():
    bad = RSS.replace(b"Market wrap: Nifty", b"Market wrap\x0b: S&P and Nifty")
    x = news.parse_feed(bad, "Paper", "news")
    assert len(x) == 5 and x[3]["title"] == "Market wrap: S&P and Nifty ends lower"
    try:
        news.parse_feed(RSS[:300], "Paper", "news")             # a cut-off download is still an error
        raise AssertionError("a cut-off feed was accepted")
    except news.ET.ParseError:
        pass
    print("PASS untidy feed: a bare & and a control character are repaired; a cut-off feed is still refused")


def test_strict_tagging():
    x = {i["link"]: i for i in _items()}
    assert x["https://ex.com/a"]["symbols"] == ["LT"]            # by company name
    assert x["https://ex.com/b"]["symbols"] == ["TCS"]           # by symbol
    assert x["https://nse.example/f1"]["symbols"] == ["INFY"]
    assert x["https://ex.com/d"]["symbols"] == []                # no share named
    assert "M" not in sum((i["symbols"] for i in x.values()), [])  # 1-letter symbol never guessed
    print("PASS tags: name and symbol matches found; one-letter and untagged items not guessed")


def test_catalysts():
    x = {i["link"]: i for i in _items()}
    assert x["https://ex.com/a"]["catalyst"] == "Order win / tender"
    assert x["https://ex.com/b"]["catalyst"] == "Results"
    assert x["https://ex.com/c"]["catalyst"] != "Order win / tender"   # 'wins award' is not an order
    assert x["https://nse.example/f1"]["catalyst"] == "Dividend / split / bonus / buyback"
    print("PASS types: order win, results and buyback sorted; 'wins award' not counted as an order")


def test_window_and_movers():
    ins = {"gainers": [{"symbol": "LT", "day_pct": 4.1, "label": "company-specific move"}], "losers": [],
           "volume_spikes": [], "gap_up": [], "gap_down": []}
    d = news.for_day(_items(), "2026-12-08", ins)
    links = [h["link"] for m in d["movers_with_news"] for h in m["headlines"]]
    assert links == ["https://ex.com/a"]
    assert d["count"] == 4                     # 16:10 results (after the close) excluded; 7 Dec 15:45 included
    assert any("clue, not proof" in l for l in d["lines"])
    assert not [l for l in d["lines"] if insights.BANNED.search(l)]
    print("PASS day: only 3:30 PM-to-3:30 PM news counted; LT's +4.1% shows its order headline as a clue")


NSE = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Dhampur Bio Organics Limited</title><link>https://nsearchives.nseindia.com/x.pdf</link>
<description>Joint venture agreements |SUBJECT: Agreements,Contracts,Arrangements,MOU-XBRL</description><pubDate>08-Dec-2026 11:09:48</pubDate></item>
<item><title>Larsen &amp; Toubro Limited</title><link>https://nsearchives.nseindia.com/y.pdf</link>
<description>|SUBJECT: Bagging/Receiving of orders/contracts</description><pubDate>08-Dec-2026 12:00:00</pubDate></item>
<item><title>Infosys Limited</title><link>https://nsearchives.nseindia.com/z.pdf</link>
<description>|SUBJECT: Resignation of Director/KMP/SMP</description><pubDate>08-Dec-2026 13:00:00</pubDate></item>
</channel></rss>"""


def test_nse_subject_and_dates():
    x = news.tag(news.parse_feed(NSE, "NSE announcements", "filing"), COS)
    t = {i["link"][-5:]: i for i in x}
    assert t["x.pdf"]["title"].startswith("Dhampur Bio Organics Limited: Agreements,Contracts")
    assert "XBRL" not in t["x.pdf"]["title"] and "Joint venture" in t["x.pdf"]["title"]
    assert t["y.pdf"]["catalyst"] == "Order win / tender" and t["y.pdf"]["symbols"] == ["LT"]
    assert t["z.pdf"]["catalyst"] == "Management change" and t["z.pdf"]["symbols"] == ["INFY"]
    assert t["y.pdf"]["published"].startswith("2026-12-08T12:00:00+05:30")
    print("PASS NSE: the topic after |SUBJECT: becomes the headline; an order filing and a resignation are typed; "
          "'08-Dec-2026 12:00' read as IST")


if __name__ == "__main__":
    test_nse_subject_and_dates()
    test_parse_and_no_article_text()
    test_untidy_feed_is_repaired()
    test_strict_tagging()
    test_catalysts()
    test_window_and_movers()
