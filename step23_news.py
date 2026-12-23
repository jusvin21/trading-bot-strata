"""
step23_news.py - read today's exchange filings and business headlines, tag them to shares, and
save them to data/news/news_<day>.json. run_daily.bat's reports step does this too; run this one
by itself before the open (around 9:00 AM) to see the night's filings.

    venv\\Scripts\\python step23_news.py

Headlines and links only (no article text). A headline near a move is a clue, not proof.
Not investment advice.
"""
from datetime import datetime

from bot import news

items = news.tag(news.fetch_all(), news.companies_from_list())
day = datetime.now(news.IST).date().isoformat()
print(f"Saved {news.save(items, day)}")
tagged = [x for x in items if x["symbols"]]
print(f"{len(items)} items, {len(tagged)} name a share on the list.\n")
for x in sorted(tagged, key=lambda x: x["published"] or "", reverse=True)[:40]:
    print(f"{(x['published'] or '')[11:16]}  {', '.join(x['symbols']):<14} {x['catalyst']:<34} [{x['source']}] {x['title'][:90]}")
