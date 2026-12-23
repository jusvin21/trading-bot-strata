"""
STEP 5 (day 4) - walk-forward test, then (only when told) the holdout.
Run:  python step5_walkforward.py                 (walk-forward, ~1 minute)
      python step5_walkforward.py holdout 20 50   (THE FINAL EXAM. Logged. Don't run it yet.)
"""
import sys

import pandas as pd

from bot.walkforward import run_holdout, walk_forward

pd.set_option("display.width", 200)

if len(sys.argv) > 1 and sys.argv[1] == "holdout":
    fast, slow = int(sys.argv[2]), int(sys.argv[3])
    ok = input("This uses the locked final 12 months and is logged forever. Type YES to continue: ")
    if ok != "YES":
        sys.exit("Cancelled. Good: the holdout stays unseen.")
    r, table, n = run_holdout(fast, slow)
    print(table.to_string())
    print(f"\nThe holdout has now been used {n} time(s). Only the first one is a fair test.")
    sys.exit()

res = walk_forward()
print("\nEACH WINDOW (only the Test columns count)")
print(res["windows"].to_string(index=False))
print("\nSTITCHED OUT-OF-SAMPLE RESULT vs NIFTY 50")
print(res["summary"].to_string())
print(f"\nAverage Sharpe in training: {res['avg_train_sharpe']:.2f}   "
      f"in testing: {res['avg_test_sharpe']:.2f}")
print("A big drop from training to testing means the parameters were fitted to noise.")
res["windows"].to_csv("data/walkforward_windows.csv", index=False)
res["oos_equity"].to_csv("data/walkforward_equity.csv")
print("\nSaved to data/walkforward_*.csv. STEP 5 PASSED")
