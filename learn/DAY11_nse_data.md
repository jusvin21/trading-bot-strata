# Day 11: NSE's own daily files as the price check (free)

## Why
Every price used to come from Yahoo Finance through `yfinance`, an unofficial library. One source
means one **single point of failure**: on 30 Nov 2026 Yahoo's Nifty was a day behind, and the
founder's note said "Nifty -1.07%" and "+2.12%" in the same breath. NSE publishes the exchange's
own numbers every evening, free. Now the bot checks itself against them.

## What NSE publishes (one file per trading day)
| File | URL pattern | What is in it |
|---|---|---|
| Full bhavcopy | `nsearchives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv` | Every stock: open, high, low, close, previous close, volume, delivery % |
| Bhavcopy, new format (UDiFF) | `nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip` | Same prices, new column names (`TckrSymb`, `ClsPric`...), zipped |
| Index closes | `nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv` | Every index: Nifty 50, Nifty Bank... open, high, low, close |

*Bhav* is Hindi for price: a bhavcopy is the day's price sheet.

## How the bot uses them (`bot/nse_data.py`)
After every Yahoo update (daily run or the Run bot button), `sync()` looks at the last 10 weekdays:
1. **Cross-check:** NSE's close vs our saved close. More than 0.5% apart = written to
   `data/cache/nse_check.json` and shown in the status strip (hover the NSE chip).
2. **Fill gaps:** a day NSE has and our file lacks (Yahoo lagging) is added from NSE.
3. **Never fake a crash:** NSE prices are **raw**. On a 1:1 bonus the raw price halves although no
   one lost money; Yahoo's history is **adjusted** for that. So a day is filled only if NSE's
   "previous close" equals our last close. If not, something changed the price base (split,
   bonus), and the day is left for Yahoo, which adjusts it.
4. Raw files are kept in `data/nse/`, so no day is downloaded twice.

If NSE can't be reached, nothing breaks: the chip turns amber and Yahoo's data is kept.

## Coding fundamentals
- **HTTP with headers:** NSE refuses requests that don't look like a browser, so we send a
  `User-Agent` and `Referer`. Polite: one file per day, cached forever.
- **Zip in memory:** `zipfile.ZipFile(io.BytesIO(raw))` opens a download without saving it first.
  The first two bytes of every zip are `PK` (its inventor, Phil Katz), which is how we detect it.
- **Flexible columns:** two formats, one parser. A table of aliases maps `CLOSE_PRICE` and
  `ClsPric` to the same `Close`. When the source changes its format again, add one alias.
- **Tests without internet:** `tests/test_nse_data.py` builds tiny fake files in both formats
  and checks: same numbers from both, a missing day is filled, a 6% gap is flagged, a bonus day is refused.

## Stock fundamentals
- **Raw vs adjusted prices:** raw = what traded that day. Adjusted = old prices rescaled so splits,
  bonuses (and in Yahoo's case dividends) don't look like crashes. Backtests need adjusted prices;
  the exchange publishes raw ones.
- **Corporate actions:** split (one share becomes two, price halves), bonus (free shares, same
  effect), dividend (cash paid out, price drops by about that amount on the ex-date).
- **Why small mismatches are normal:** Yahoo lowers old prices after each dividend. So a day before
  a dividend can differ from NSE's raw close by the dividend yield (often 0.3-2%). The check says so.
- **Delivery %:** the share of traded volume actually taken home (not squared off the same day).
  High delivery on a rising day suggests real buyers, not just day traders. It is saved in the raw
  files for a future Lab clue.

Run: `python -m bot.nse_data` (check now), `python -m tests.test_nse_data` (tests).
