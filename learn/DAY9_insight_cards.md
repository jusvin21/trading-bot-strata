# Day 9: Hover cards, 5-minute report, Patterns and Learn

## What we built
Hover over (or tab to) any blue stock name and, after 0.3 seconds, a card opens with: company, leader, price, a 6-month chart vs the Nifty, a 4-part verdict, the top "could grow" and "could be in danger" reasons, outside forces that clearly move it, and a finance term to learn. Click the name and you get the 5-minute report.

```
StockLink (hover) --GET /api/card/TCS-------> api/main.py --> bot/verdict.py (rules)
Report page       --GET /api/report/TCS-----> api/main.py --> bot/macro.py (oil, rupee, ... links)
Patterns page     --GET /api/patterns-------> api/main.py --> data/macro/*.csv
Learn page        --GET /api/glossary-------> bot/content/glossary.json + live Nifty ranges
```

New pages in the sidebar, under **Understand**: 5-minute report, Patterns (oil, rupee...), Learn the terms.

## Files
| File | What it does |
|---|---|
| `bot/verdict.py` | Verdict = Trend + Quality + Value + Calm, 25 points each; grow / danger reasons |
| `bot/macro.py` | Adds `link_table()` (clear / possible / none per stock and factor), `recent_change()`, `sentence()` |
| `bot/content/glossary.json` | 24 terms: one line, formula, "watch out" |
| `bot/content/sector_notes.json` | 4 sourced notes (AI deflation in IT, weak rupee, oil and refiners) |
| `tests/test_verdict.py` | 5 tests. Run: `python -m tests.test_verdict` |
| `api/main.py` | New: `/api/card/{sym}`, `/api/report/{sym}`, `/api/patterns`, `/api/glossary` |
| `web/src/components/StockLink.jsx` | The hover card (portal, flips above if no room below, caches results) |
| `web/src/components/Term.jsx` | Dotted-underline finance word that links to the Learn page |
| `web/src/pages/Report.jsx` | 12-section report |
| `web/src/pages/Patterns.jsx` | One card per outside force, with a "real" or "luck" badge |
| `web/src/pages/Learn.jsx` | Term of the day + "I know this" ticks (saved in your browser) |

## How the verdict works (rules, not a trained model)
| Part | Points | Rule |
|---|---|---|
| Trend | 25 | 8 if price > 200-day avg, 8 if 50-day > 200-day, 9 scaled by 6-month return vs Nifty (-20 pts to +20 pts) |
| Quality | 25 | ROE (8% bad, 18% good), 3-year profit growth (-5% to +15%), debt/equity (150% to 50%, skipped for banks) |
| Value | 25 | P/E vs the median P/E of the same sector in the Nifty 50 (2x median = 0, at or below median = 25). Loss-making = 0 |
| Calm | 25 | 25 x (1 - risk score / 100) |

70+ = Strong, 45-69 = Mixed, below 45 = Weak. A missing part is left out and the rest are scaled up to 100.
**This score has NOT been tested against future returns.** It is a summary of today's data, labelled educational.

## Stock fundamentals used
- **P/E vs sector median**: a bank and a software company are never compared on P/E directly.
- **ROE, debt to equity, profit CAGR**: is the business good, and is it growing?
- **Factor sensitivity**: "in weeks oil rose 1%, ONGC rose about 0.21% more than the market explains".
- Only **oil** passed our check (19 of 49 stocks on the laptop data, the two halves of history agree at 0.51). Rupee, US tech and gold did not beat luck, so cards do not show them.

## Coding fundamentals used
- **React portal**: the card is drawn at the top of the page so a table's edges cannot cut it off.
- **Debounce**: wait 300 ms before opening, so moving the mouse across a table does not fire 20 requests.
- **Module-level cache**: each stock's card is fetched once per visit.
- **Shared promise**: every `<Term>` on a page waits for ONE glossary download.
- **lru_cache keyed on data version**: the server recomputes verdicts only when a new day of prices arrives.
- **localStorage**: "I know this" ticks survive a refresh without any database.

## Technicality
- Multiple testing: 49 stocks x 4 forces = 196 tests; at |t| > 2 about 2.5 per force pass by luck. That is why the first-half vs second-half check exists.
- SEBI: unregistered people cannot give investment advice, so every card and report says "educational summary, not a recommendation".
- Company text comes from the Yahoo Finance profile, never typed from memory.
