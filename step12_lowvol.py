"""
STEP 12 (day 12) - the low-volatility portfolio exam.
      python step12_lowvol.py              download the Nifty 500 list + 5 years of prices (~5 min), then run
      python step12_lowvol.py --no-update  use what is already saved (data/nifty500.csv, data/daily500/)

Every month: hold the 20 calmest liquid stocks of the Nifty 500, pay every cost, and compare with
the Nifty and with 1,000 random portfolios that trade just as often. Then open the app ->
Strategy Lab -> Low-vol portfolio. Nothing here trades. Educational, not advice.
"""
import sys

from bot import lowvol

if "--no-update" not in sys.argv:
    try:
        lst = lowvol.download_list()
        syms = [s for s in lst["Symbol"].astype(str).str.strip() if s]
        print(f"Downloading 5 years of daily prices for {len(syms)} stocks from Yahoo (50 at a time)...")
        res = lowvol.download_prices(syms)
        print(f"Saved {res['saved']} stocks. Failed: {len(res['failed'])} {res['failed'][:20]}")
    except Exception as e:
        print(f"Download skipped: {e}. Testing whatever is saved.")

print("\nRunning the exam (1,000 random portfolios, a minute or two)...")
r = lowvol.load_or_run(refresh=True)
if not r.get("ready"):
    print("Not ready:", r.get("reason"))
    sys.exit(0)
c, n, w, a = r["calm"], r["nifty"], r["wild"], r["avg"]
print(f"\n{r['universe']}: calmest {r['top']} of ~{r['eligible_avg']} liquid stocks, "
      f"{r['period']['from']} to {r['period']['to']} ({r['period']['months']} months), "
      f"about {r['avg_swaps']} stocks swapped per month.")
print(f"{'':22}{'CAGR':>8}{'Vol':>8}{'Sharpe':>8}{'Max fall':>10}")
for name, s in (("Calmest (after costs)", c), ("Nifty 50", n), ("Wildest (after costs)", w), ("Average stock (no cost)", a)):
    print(f"{name:22}{s['cagr_pct']:>7.2f}%{s['vol_pct']:>7.2f}%{s['sharpe']:>8.2f}{s['max_dd_pct']:>9.2f}%")
print(f"Beta {c.get('beta')}, alpha {c.get('alpha_pct')}% a year. In falling months: calm {c.get('avg_in_falling_pct')}% "
      f"vs Nifty {c.get('nifty_in_falling_pct')}%.")
L = r["luck"]
print(f"Luck test: {L['p_sharpe']:.0%} of random portfolios had a Sharpe at least as good (median random Sharpe {L['random_sharpe_median']}).")
for h in r["halves"]:
    print(f"  {h['half']}: calm Sharpe {h['calm']['sharpe']} vs Nifty {h['nifty']['sharpe']}")
print(f"\nVERDICT: {r['verdict']['word']}. {r['verdict']['why']}")
print(f"Note: {r['bias_note']}")
print(f"\nThis month's calmest (as of {r['now']['as_of']}, logged to data/lab/lowvol_picks.csv for the forward test):")
print(", ".join(p["symbol"] for p in r["now"]["picks"]))
print("\nSTEP 12 DONE. Open the app -> Strategy Lab -> Low-vol portfolio.")
