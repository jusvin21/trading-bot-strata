"""
kit/exam.py - grade strategies honestly: scorecard, benchmark, luck test, locked holdout.

THE FOUR QUESTIONS A JUDGE WILL ASK, and the function that answers each:
  1. "How good is it?"            scorecard()      return, risk, costs, turnover, exposure
  2. "Better than doing nothing?" benchmark = buy and hold, same window, same costs
  3. "Or just lucky?"             reality_check()  White's reality check: bootstrap the BEST of
                                                    everything we tried, so trying many rules is charged
  4. "Will it hold up?"           Exam.holdout()   the last 30% of dates stays locked until we have
                                                    picked ONE rule; it can be opened only once

CODING IDEAS: pure functions for metrics, a small class that keeps a log of every attempt,
vectorised bootstrap with numpy, a JSON log file so the lock survives restarting the notebook.
STOCK IDEAS: CAGR, Sharpe, Sortino, drawdown, Calmar, turnover, cost drag, data snooping.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from kit.data import Panel
from kit.engine import Costs, Result, backtest
from kit.strategies import BuyAndHold

YEAR = 252


# ---------------------------------------------------------------- 1. scorecard
def drawdown(equity: pd.Series) -> pd.Series:
    """How far below its own previous peak the account is, every day (0 = at a new high)."""
    return equity / equity.cummax() - 1


def scorecard(r: Result, bench: Result | None = None, rf: float = 0.0) -> dict:
    """All the numbers for one backtest. rf = yearly risk-free rate for Sharpe/Sortino."""
    eq = r.equity
    ret = r.returns.iloc[1:]
    yrs = max(len(eq) - 1, 1) / YEAR
    ex = ret - ((1 + rf) ** (1 / YEAR) - 1)
    vol = float(ret.std(ddof=1) * np.sqrt(YEAR)) if len(ret) > 2 else np.nan
    down = np.sqrt((np.minimum(ex, 0) ** 2).mean()) * np.sqrt(YEAR)
    dd = drawdown(eq)
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1
    avg_eq = eq.mean()
    out = {
        "strategy": r.name,
        "start": eq.index[0].date(), "end": eq.index[-1].date(),
        "final_value": float(eq.iloc[-1]),
        "total_return": float(eq.iloc[-1] / eq.iloc[0] - 1),
        "cagr": float(cagr),
        "volatility": vol,
        "sharpe": float(ex.mean() / ret.std(ddof=1) * np.sqrt(YEAR)) if vol and vol > 0 else np.nan,
        "sortino": float(ex.mean() * YEAR / down) if down > 0 else np.nan,
        "max_drawdown": float(dd.min()),
        "calmar": float(cagr / -dd.min()) if dd.min() < 0 else np.nan,
        "turnover_per_year": float(r.traded.sum() / avg_eq / yrs),
        "cost_drag_per_year": float(r.costs_paid.sum() / avg_eq / yrs),
        "avg_exposure": float(r.exposure.mean()),
    }
    if bench is not None:
        m = (1 + ret).resample("ME").prod() - 1
        b = (1 + bench.returns.iloc[1:]).resample("ME").prod() - 1
        m, b = m.align(b, join="inner")
        out["months_beating_benchmark"] = float((m > b).mean()) if len(m) else np.nan
        br = bench.returns.iloc[1:].reindex(ret.index).fillna(0)
        var = br.var()
        beta = float(ret.cov(br) / var) if var > 0 else np.nan
        out["beta"] = beta
        out["alpha_per_year"] = float((ret.mean() - beta * br.mean()) * YEAR) if np.isfinite(beta) else np.nan
    return out


def table(rows: list[dict]) -> pd.DataFrame:
    """Scorecards side by side, formatted for a notebook."""
    df = pd.DataFrame(rows).set_index("strategy")
    return df


def pretty(df: pd.DataFrame) -> pd.DataFrame:
    pct = ["total_return", "cagr", "volatility", "max_drawdown", "cost_drag_per_year", "avg_exposure",
           "months_beating_benchmark", "alpha_per_year"]
    out = df.copy()
    for c in out.columns:
        if c in pct:
            out[c] = out[c].map(lambda x: f"{x:.2%}" if pd.notna(x) else "")
        elif c in ("sharpe", "sortino", "calmar", "beta", "turnover_per_year"):
            out[c] = out[c].map(lambda x: f"{x:.2f}" if pd.notna(x) else "")
        elif c == "final_value":
            out[c] = out[c].map(lambda x: f"{x:,.0f}")
    return out


# ---------------------------------------------------------------- 3. luck test
def stationary_bootstrap_index(T: int, n_boot: int, mean_block: float, rng) -> np.ndarray:
    """Politis & Romano (1994): resample days in blocks of random length (average `mean_block`),
    wrapping around the end, so calm and stormy stretches stay together (volatility clusters)."""
    p = 1.0 / mean_block
    idx = np.empty((n_boot, T), dtype=np.int64)
    idx[:, 0] = rng.integers(0, T, n_boot)
    new_block = rng.random((n_boot, T)) < p
    starts = rng.integers(0, T, (n_boot, T))
    for t in range(1, T):
        idx[:, t] = np.where(new_block[:, t], starts[:, t], (idx[:, t - 1] + 1) % T)
    return idx


def reality_check(results: list[Result], bench: Result, n_boot: int = 2000, mean_block: float = 10.0,
                  seed: int = 7) -> dict:
    """White (2000) reality check. Question: could the BEST rule we tried have beaten the benchmark
    by this much if NONE of the rules has any real edge?
    Stat = max over rules of sqrt(T) * average daily lead over the benchmark.
    Under 'no edge' we re-centre every rule's lead at zero, resample days (same days for all rules,
    which keeps their correlation), and see how often luck alone produces a max this big.
    p < 0.05: the best rule's lead is unlikely to be luck, even after counting every rule we tried."""
    b = bench.returns.iloc[1:]
    D = np.column_stack([r.returns.iloc[1:].reindex(b.index).fillna(0).to_numpy() - b.to_numpy() for r in results])
    T, K = D.shape
    dbar = D.mean(axis=0)
    stat = np.sqrt(T) * dbar.max()
    rng = np.random.default_rng(seed)
    boot = np.empty(n_boot)
    for s in range(0, n_boot, 250):                    # chunks keep memory small
        idx = stationary_bootstrap_index(T, min(250, n_boot - s), mean_block, rng)
        means = D[idx].mean(axis=1)                    # (chunk, K)
        boot[s:s + len(idx)] = np.sqrt(T) * (means - dbar).max(axis=1)
    best = int(dbar.argmax())
    return {"best": results[best].name, "rules_tried": K, "days": T,
            "best_lead_per_year": float(dbar[best] * YEAR),
            "p_value": float((boot >= stat).mean()), "n_boot": n_boot, "mean_block_days": mean_block}


# ---------------------------------------------------------------- 4. the exam with a locked holdout
@dataclass
class Exam:
    """Development / holdout split with a paper trail.
    - dev_end is fixed when the exam is created (first 70% of the usable dates by default).
    - every rule run in development is logged; the luck test is charged for all of them.
    - holdout() opens the last 30% for ONE rule, once. The log file remembers, even after a restart."""
    panel: Panel
    costs: Costs = field(default_factory=Costs)
    capital: float = 1_000_000.0
    freq: str = "M"
    warmup: int = YEAR
    dev_frac: float = 0.70
    log_path: str | Path | None = None      # default: exam_logs/<data fingerprint>.json
    engine: dict = field(default_factory=dict)  # extra backtest options: whole_shares, max_volume, adv_days

    def __post_init__(self):
        days = self.panel.days
        if len(days) <= self.warmup + 2 * 63:
            raise ValueError(f"only {len(days)} days: need more than warmup {self.warmup} + 6 months")
        usable = days[self.warmup:]
        self.start = usable[0]
        self.dev_end = usable[int(len(usable) * self.dev_frac) - 1]
        self.hold_start = usable[int(len(usable) * self.dev_frac)]
        self.end = days[-1]
        self.fingerprint = hashlib.sha256(
            pd.util.hash_pandas_object(self.panel.close.fillna(-1), index=True).values.tobytes()).hexdigest()[:12]
        if self.log_path is None:
            self.log_path = Path("exam_logs") / f"{self.fingerprint}.json"
        self.log_path = Path(self.log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log = json.loads(self.log_path.read_text()) if self.log_path.exists() else {}
        if self.log.get("data") not in (None, self.fingerprint):
            raise ValueError(f"{self.log_path} belongs to different data; use a new log_path")
        self.log.setdefault("data", self.fingerprint)
        self.log.setdefault("dev_window", [str(self.start.date()), str(self.dev_end.date())])
        self.log.setdefault("tried", [])
        self.dev_results: dict[str, Result] = {}
        self._save()

    def _save(self):
        self.log_path.write_text(json.dumps(self.log, indent=2, default=str))

    def register(self, plan: dict) -> str:
        """Write the plan down BEFORE seeing results: rules, costs, how the winner will be picked.
        Every version is kept with its time and hash, so a changed plan after peeking is visible."""
        text = json.dumps(plan, sort_keys=True, default=str)
        h = hashlib.sha256(text.encode()).hexdigest()[:12]
        regs = self.log.setdefault("registrations", [])
        if not regs or regs[-1]["hash"] != h:
            regs.append({"hash": h, "at": pd.Timestamp.now().isoformat(timespec="seconds"),
                         "after_results": bool(self.log["tried"]), "plan": plan})
            self._save()
        return h

    def run(self, strategy, start, end) -> Result:
        return backtest(self.panel, strategy, self.capital, self.costs, self.freq, start, end, self.warmup,
                        **self.engine)

    def benchmark(self, window="dev") -> Result:
        s, e = (self.start, self.dev_end) if window == "dev" else (self.hold_start, self.end)
        return self.run(BuyAndHold(), s, e)

    def develop(self, strategies: list) -> pd.DataFrame:
        """Run every rule on the development window only. Returns the scorecard table."""
        bench = self.benchmark("dev")
        rows = [scorecard(bench, bench)]
        for st in strategies:
            r = self.run(st, self.start, self.dev_end)
            self.dev_results[r.name] = r
            if r.name not in self.log["tried"]:
                self.log["tried"].append(r.name)
            rows.append(scorecard(r, bench))
        self._save()
        self.bench_dev = bench
        return table(rows)

    def luck_test(self, **kw) -> dict:
        """Reality check over every rule tried in development (this session's results)."""
        out = reality_check(list(self.dev_results.values()), self.bench_dev, **kw)
        logged = len(self.log["tried"])
        out["rules_tried_ever"] = logged
        if logged > out["rules_tried"]:
            out["warning"] = (f"{logged} rules were tried on this data in total but only "
                              f"{out['rules_tried']} are in this test: rerun develop() with all of them")
        self.log["luck_test"] = out
        self._save()
        return out

    def holdout(self, strategy) -> pd.DataFrame:
        """Open the locked 30% for ONE rule. A second call with a different rule is refused."""
        name = getattr(strategy, "name", type(strategy).__name__)
        opened = self.log.get("holdout_opened_for")
        if opened and opened != name:
            raise PermissionError(f"holdout already opened for '{opened}'. Using it again for '{name}' "
                                  "would turn it into more development data.")
        self.log["holdout_opened_for"] = name
        self._save()
        bench = self.benchmark("hold")
        r = self.run(strategy, self.hold_start, self.end)
        self.hold_results = (r, bench)
        return table([scorecard(bench, bench), scorecard(r, bench)])

    def full(self, strategy) -> tuple[Result, Result]:
        """The chosen rule over the whole usable period (for the final charts), with its benchmark."""
        return self.run(strategy, self.start, self.end), self.run(BuyAndHold(), self.start, self.end)

    # ------------------------------------------------------------ 5. rolling holdouts (inside development)
    def walk_forward(self, rules: dict, folds: int = 3) -> tuple[pd.DataFrame, Result, Result]:
        """Test the whole PROCESS (try every rule, pick by the plan, then trade it), not one rule.
        The development window is cut into folds+1 blocks. For fold k: pick using only blocks before k,
        then trade the pick on block k. Gluing the k blocks together gives an out-of-sample record
        with several holdouts instead of one, and it never touches the locked holdout.
        rules: {name: factory}. Returns (per-fold table, stitched process result, stitched buy-and-hold)."""
        days = self.panel.days
        dev = days[(days >= self.start) & (days <= self.dev_end)]
        edges = [dev[int(len(dev) * k / (folds + 1))] for k in range(1, folds + 1)] + [dev[-1]]
        rows, proc, bench = [], [], []
        for k in range(folds):
            t0 = edges[k]
            train_end = dev[dev < t0][-1]
            t1 = edges[k + 1] if k + 1 < folds else dev[-1]
            if k + 1 < folds:
                t1 = dev[dev < edges[k + 1]][-1]
            b_tr = self.run(BuyAndHold(), self.start, train_end)
            scores = {nm: scorecard(self.run(mk(), self.start, train_end))["sharpe"] for nm, mk in rules.items()}
            best = max(scores, key=scores.get)
            pick = best if scores[best] > scorecard(b_tr)["sharpe"] else "Buy and hold"
            r = self.run(rules.get(pick, BuyAndHold)(), t0, t1)
            b = self.run(BuyAndHold(), t0, t1)
            sr, sb = scorecard(r, b), scorecard(b)
            rows.append({"fold": k + 1, "picked_using": f"{self.start.date()} to {train_end.date()}",
                         "traded": f"{t0.date()} to {t1.date()}", "pick": pick,
                         "return": sr["total_return"], "buy_and_hold": sb["total_return"],
                         "worst_fall": sr["max_drawdown"], "bh_worst_fall": sb["max_drawdown"]})
            proc.append(r.returns.iloc[1:] if k else r.returns)
            bench.append(b.returns.iloc[1:] if k else b.returns)

        def glue(parts, name):
            ret = pd.concat(parts)
            ret = ret[~ret.index.duplicated()]
            eq = self.capital * (1 + ret).cumprod()
            z = pd.Series(0.0, eq.index)
            return Result(name, eq, pd.DataFrame(), z, z, z + 1)
        return pd.DataFrame(rows).set_index("fold"), glue(proc, "Pick-then-trade process"), glue(bench, "Buy and hold")

    # ------------------------------------------------------------ 6. settings stability (does NOT pick anything)
    def sensitivity(self, make, grid: dict, metric: str = "sharpe") -> pd.DataFrame:
        """Run one rule over a grid of settings on the development window and report `metric`.
        A real effect looks like a smooth hill; a lucky setting looks like one spike in a flat field.
        make(**settings) -> strategy. Two settings -> a table (rows = first, columns = second)."""
        keys = list(grid)
        if len(keys) not in (1, 2):
            raise ValueError("grid must have 1 or 2 settings")
        out = {}
        for a in grid[keys[0]]:
            for b in (grid[keys[1]] if len(keys) == 2 else [None]):
                kw = {keys[0]: a} if b is None else {keys[0]: a, keys[1]: b}
                out[(a, b)] = scorecard(self.run(make(**kw), self.start, self.dev_end))[metric]
        s = pd.Series(out)
        if len(keys) == 1:
            return s.droplevel(1).rename(metric).rename_axis(keys[0]).to_frame()
        return s.unstack().rename_axis(index=keys[0], columns=keys[1])
