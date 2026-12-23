# Day 8: React + FastAPI app (and predictor phase 1: risk groups)

## What we built
A real web app on top of the bot. Python still does every calculation; the browser only shows it.

```
Browser (React)  --GET /api/picks-->  FastAPI (api/main.py)  --calls-->  bot/*.py  --reads-->  data/*.csv
Browser (React)  <------ JSON -------
```

Start it: double-click `run_app.bat`, then open http://localhost:8000.
See and try every endpoint: http://localhost:8000/docs (FastAPI writes this page for you).

## Files
| File | What it does |
|---|---|
| `bot/risk_groups.py` | Risk score 0-100 per stock, Low / Medium / High groups, and `validate()` |
| `api/main.py` | 17 endpoints + serves the built React app |
| `web/src/main.jsx` | Entry point: draws `<App/>` into the page |
| `web/src/App.jsx` | Sidebar + routes (which address shows which page) |
| `web/src/api.js` | `useApi(url)` hook, number formatting (₹1,00,000) |
| `web/src/components/ui.jsx` | Card, Stat, Table, RiskBadge, ScoreBar... reused everywhere |
| `web/src/components/Chart.jsx` | Wrapper around TradingView lightweight-charts |
| `web/src/pages/*.jsx` | One file per page |
| `web/dist/` | The BUILT app (plain HTML/JS/CSS). FastAPI serves this, so the laptop needs no Node |

## Coding fundamentals used
**Python / FastAPI**
- **Decorators**: `@app.get("/api/picks")` attaches a function to a web address.
- **Query parameters**: `/api/backtest?kind=final&fast=20&slow=200` become function arguments, with types checked for you.
- **Path parameters**: `/api/stocks/{symbol}` -> `def stock(symbol: str)`.
- **Pydantic models**: `class CostIn(BaseModel)` validates the JSON a POST sends (qty must be >= 1, and so on).
- **Caching with `lru_cache`**: expensive work runs once. The cache key includes `data_version()` (newest price-file time), so when the daily run downloads new prices, every cache refreshes by itself.
- **JSON cleaning**: pandas has NaN and Timestamps, JSON has neither. `clean()` converts them.
- **Static files + SPA fallback**: any non-`/api` address returns `index.html`, and React's router picks the page.

**JavaScript / React**
- **Components**: functions that return JSX (HTML-like code). `<Card title="...">children</Card>`.
- **Props**: a component's inputs. **State** (`useState`): values that, when changed, redraw the component.
- **Effects** (`useEffect`): run code after drawing, such as fetching data or building a chart. The returned function cleans up.
- **Custom hook**: `useApi(url)` returns `{data, error, loading}` so pages only write the happy path.
- **Refs** (`useRef`): hold the chart's `<div>` without causing redraws.
- **Routing**: `react-router-dom` maps `/stock/TCS` to `<Stock/>`, and `useParams()` reads `TCS`.
- **Derived data**: the Analysts filter is computed from the full list every render, never stored twice.
- **Debouncing**: the cost calculator waits 250 ms after you stop typing before asking the server.
- **Tailwind CSS**: style with class names (`rounded-xl border bg-panel`). Theme colours are named by job (`text-good`, `text-bad`), defined once in `index.css`.

## Stock fundamentals used
- **Volatility**: standard deviation of daily returns × √252 (yearly).
- **Beta**: how much a stock moves when the Nifty moves 1%. cov(stock, Nifty) / var(Nifty).
- **Max drawdown**: worst fall from a previous peak.
- **Liquidity**: average ₹ traded per day. Thin stocks are harder to exit, so riskier.
- **Volatility persistence**: jumpy stocks tend to stay jumpy. That is why risk groups work and "will it go up?" is much harder.
- **Typical 1-month range**: price ± one monthly standard deviation (daily σ × √21). Roughly 2 months in 3 end inside it.

## Technicality
- **Percentile ranks** make different units comparable (beta 1.3 vs volatility 30%).
- **Terciles** (`qcut` into 3) give equal-sized groups.
- **Validation without lookahead**: at each month-end the groups use only past data; then we measure the NEXT 21 days.

## Result (real data)
Next-month volatility, % a year:

| Year | Low | Medium | High |
|---|---|---|---|
| 2022 | 18.6 | 22.2 | 29.5 |
| 2023 | 17.9 | 21.3 | 28.2 |
| 2024 | 21.9 | 25.6 | 32.9 |
| 2025 | 18.5 | 21.6 | 27.6 |
| 2026 | 23.3 | 26.7 | 31.0 |

Low < Medium < High every year, so phase 1 passes.

## Honest limits
- Picks are a **ranking** by the analyst panel inside each group, not a trained prediction. The page says so.
- The predictor (phase 2-3) replaces the ranking only if it beats the ranking on purged walk-forward.

## Changing the React code
You only need Node.js if you edit files in `web/src`:
```
cd web
npm install          # once
npm run dev          # live-reload at http://localhost:5173 (keep run_app.bat running for the API)
npm run build        # rebuild web/dist when done
```
