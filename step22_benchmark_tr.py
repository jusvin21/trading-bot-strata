"""
step22_benchmark_tr.py - our momentum vs total return indices (price + dividends).

1. Download a TRI history, e.g. Nifty 50 TRI and Nifty 500 TRI, 1 Jan 2015 to 30 Nov 2026, from
   niftyindices.com > Reports > Historical Data > Total Returns Index, as CSV.
2. Save each in data\\benchmarks\\ (e.g. nifty50_tri.csv, nifty500_tri.csv).
3. venv\\Scripts\\python step22_benchmark_tr.py

Writes final/benchmark_tr.md and .json. Reported only: changes no rule and no pass/fail. Not investment advice.
"""
import json

from bot import benchmark_tr as bt

res = bt.run_all()
md = bt.to_markdown(res)
print(md)
if res and res[0].get("status") != "missing":
    (bt.ROOT / "final" / "benchmark_tr.md").write_text(md, encoding="utf-8")
    (bt.ROOT / "final" / "benchmark_tr.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print("Saved final/benchmark_tr.md and .json")
