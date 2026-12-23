"""
STEP 17b - how much of our momentum return is just "owning mid-caps in a mid-cap boom"?
      python step17b_attribution.py
Regresses our monthly momentum returns on the Nifty 50 and on a mid-cap ETF (MOM100), same dates.
alpha = what is left after paying for that market and mid-cap exposure. A t-stat above 2 = real.
"""
import json

import numpy as np
import pandas as pd

from bot import pit

p = pit.build_panel()
o, c = p["open"], p["close"].ffill()
d = json.load(open("data/cache/factors_pit.json"))
t = pd.to_datetime(d["curves"]["time"])
mom = np.array(d["curves"]["mom"], float)
nif = np.array(d["curves"]["nifty"], float)
rm, rn = mom[1:] / mom[:-1] - 1, nif[1:] / nif[:-1] - 1
rf = 0.065 / 12


def etf(s):
    x = o[s].reindex(t).fillna(c[s].reindex(t)).values
    return x[1:] / x[:-1] - 1


def ols(y, cols, names):
    X = np.column_stack([np.ones(len(y))] + cols)
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    s2 = e @ e / (len(y) - X.shape[1])
    se = np.sqrt(np.diag(s2 * np.linalg.inv(X.T @ X)))
    r2 = 1 - (e @ e) / ((y - y.mean()) @ (y - y.mean()))
    print(f"  alpha {b[0] * 100:+.2f}% a month ({((1 + b[0]) ** 12 - 1) * 100:+.1f}% a year), t-stat {b[0] / se[0]:.2f}")
    for k, nm in enumerate(names, 1):
        print(f"  beta to {nm}: {b[k]:.2f} (t {b[k] / se[k]:.1f})")
    print(f"  R-squared {r2:.2f}  (share of our monthly ups and downs explained)")


ex = rm - rf
print(f"{len(rm)} months, {t[0].date()} to {t[-1].date()}")
print("\nA) Ours vs Nifty 50 only:")
ols(ex, [rn - rf], ["Nifty 50"])
for s in ("MOM100", "MOMOMENTUM"):
    if s in o.columns:
        print(f"\nB) Ours vs Nifty 50 and {s}:")
        ols(ex, [rn - rf, etf(s) - rf], ["Nifty 50", s])
print("\nSTEP 17b DONE.")
