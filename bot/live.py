"""
bot/live.py - the live paper-trading account. Run once per trading day after the
market closes (run_daily.bat does it for you; setup_schedule.bat makes Windows do it).

What one run does:
  1. Download today's candles (and any days missed while the laptop was off).
  2. Load the account from data/live/state.json.
  3. For every new trading day, in order, run the SAME Engine.step() as the backtest:
     fill yesterday's orders at today's open, value at close, exits, stops, entries.
  4. Save the account, append to the journal, and write a daily report that explains
     every decision with each analyst's score and reason.

Because live uses the exact engine we tested, the live bot can't drift from the backtest.

CODING IDEAS: saving state to JSON between runs, appending to CSV logs, writing a
Markdown report file, idempotency (running twice on the same day changes nothing).
STOCK IDEAS: end-of-day trading, orders that wait for the next open, a trade journal.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime

import pandas as pd

import config
from bot import safe_io, splits
from bot.backtest import Engine, load_benchmark, load_universe
from bot.broker import PaperBroker
from bot.indicators import breadth
from bot.risk import RiskManager
from bot.strategies import AnalystPanel

STATE = config.LIVE_DIR / "state.json"


def build_strategy(data, bench, fundamentals=None):
    br = breadth({s: df["Close"] for s, df in data.items()})
    return AnalystPanel(**config.LIVE_STRATEGY, bench=bench, breadth=br, fundamentals=fundamentals)


def load_fundamentals():
    p = config.FUNDAMENTALS_FILE
    return pd.read_csv(p, index_col="symbol") if p.exists() else None


def load_state():
    if not STATE.exists():
        return None
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except ValueError as e:
        raise RuntimeError(f"{STATE} is damaged ({e}). Copy the newest good file from "
                           f"{STATE.parent / 'backups'} over it and run again.") from e


def run_day(update_data: bool = True, log=print) -> dict:
    config.LIVE_DIR.mkdir(parents=True, exist_ok=True)
    (config.LIVE_DIR / "reports").mkdir(exist_ok=True)

    if update_data:
        from bot.data_layer import update_all
        log("Updating prices...")
        update_all()

    data = load_universe(include_holdout=True)        # live = today's real data
    bench = load_benchmark(include_holdout=True)
    fundamentals = load_fundamentals()
    strategy = build_strategy(data, bench, fundamentals)

    st = load_state()
    if st is None:
        broker, risk, last = PaperBroker(), RiskManager(**config.LIVE_RISK), None
        log(f"New paper account with Rs {broker.cash:,.0f}.")
    else:
        broker = PaperBroker.from_dict(st["broker"])
        risk = RiskManager(**st["risk"])
        last = pd.Timestamp(st["last_day"])

    eng = Engine(strategy, data, broker, risk)
    for s, df in data.items():                        # remember latest known closes
        known = df[df.index <= last] if last is not None else df
        if not known.empty:
            eng.last_close[s] = known["Close"].iloc[-1]

    all_days = sorted(set().union(*[df.index for df in data.values()]))
    # Never trade on a candle that isn't final: before 3:45 PM IST today's candle is still moving.
    now_ist = pd.Timestamp.now(tz="Asia/Kolkata")
    if now_ist.hour * 60 + now_ist.minute < 15 * 60 + 45:
        all_days = [d for d in all_days if d.date() < now_ist.date()]
    new_days = [d for d in all_days if last is None or d > last]
    if last is None:
        new_days = new_days[-1:]                      # first run: start from the latest day
    if not new_days:
        log("No new trading day since the last run (weekend, holiday, or already done today).")
        return {"new_days": 0}

    if st is not None:                                # a split since the last run changes the share count
        splits.apply(broker, st.get("recent_closes"), data, log=log)

    reports = []
    for d in new_days:
        n_journal = len(broker.journal)
        eng.step(d)
        reports.append(write_report(d, eng, data, broker.journal[n_journal:]))
        log(f"{d.date()}: equity Rs {broker.equity_curve[-1]['equity']:,.0f}, "
            f"{len(broker.positions)} positions, {len(broker.open_orders())} orders for next open")

    # save everything. The CSV logs go first and state.json last: if the laptop dies in between, the
    # next run repeats these days, and _append_csv drops the rows the broken run left behind.
    _append_csv(config.LIVE_DIR / "journal.csv", broker.journal, new_days[0], "time")
    _append_csv(config.LIVE_DIR / "equity.csv", broker.equity_curve, new_days[0], "time")
    _append_csv(config.LIVE_DIR / "trades.csv", broker.round_trips, new_days[0], "exit_time")
    safe_io.save_account(STATE, json.dumps({"broker": broker.to_dict(), "risk": risk.to_dict(),
                                 "last_day": str(new_days[-1].date()),
                                 "saved_at": datetime.now().isoformat(timespec="seconds"),
                                 "recent_closes": splits.recent_closes(broker, data, new_days[-1]),
                                 "strategy": strategy.describe()}, indent=2))
    return {"new_days": len(new_days), "reports": reports}


def _append_csv(path, rows, first_day, column):
    """Add rows for the days from first_day on. Rows already there for those days come from a run
    that stopped before saving the account, so they are dropped first."""
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            old = list(csv.DictReader(f))
        keep = [r for r in old if pd.Timestamp(r[column]) < first_day]
        if len(keep) < len(old):
            out = io.StringIO()
            w = csv.DictWriter(out, fieldnames=list(old[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(keep)
            safe_io.write_atomic(path, out.getvalue())
    if rows:
        pd.DataFrame(rows).to_csv(path, mode="a", index=False, header=not path.exists())


def write_report(d, eng, data, fills) -> str:
    """A Markdown file explaining every decision of the day."""
    b, strat = eng.broker, eng.strategy
    eq = b.equity_curve[-1]["equity"]
    lines = [f"# Daily report {d.date()}", "",
             f"Strategy: {strat.describe()}  ",
             f"Equity: Rs {eq:,.2f} ({(eq / b.starting_capital - 1):+.2%} since start)  ",
             f"Cash: Rs {b.cash:,.2f}  ", ""]
    lines += ["## Decisions", ""]
    if not eng.decisions:
        lines.append("No trades today: nothing new met every rule.")
    for x in eng.decisions:
        lines.append(f"### {x['symbol']}: {x['action']}")
        lines.append(x["detail"])
        s = x["symbol"]
        if s in data and d in data[s].index:
            for name, (score, why) in strat.explain(s, data[s], d).items():
                lines.append(f"- **{name}** ({score:+.2f}): {why}")
        lines.append("")
    lines += ["## Holdings", ""]
    if b.positions:
        lines += ["| Stock | Qty | Avg price | Close | P&L % | Stop |", "|---|---|---|---|---|---|"]
        for s, p in b.positions.items():
            c = eng.last_close.get(s, p.avg_price)
            stop = next((o.price for o in b.open_orders(s) if o.kind == "STOP"), None)
            lines.append(f"| {s} | {p.qty} | {p.avg_price:,.2f} | {c:,.2f} | "
                         f"{(c / p.avg_price - 1):+.2%} | {stop if stop else '-'} |")
    else:
        lines.append("None.")
    text = "\n".join(lines) + "\n"
    (config.LIVE_DIR / "reports" / f"{d.date()}.md").write_text(text, encoding="utf-8")
    return text


def analyst_table(day=None) -> pd.DataFrame:
    """Every stock's analyst scores and reasons for one day (default: latest). For the dashboard."""
    data = load_universe(include_holdout=True)
    bench = load_benchmark(include_holdout=True)
    strat = build_strategy(data, bench, load_fundamentals())
    rows = []
    for s, df in data.items():
        d = df.index[-1] if day is None else day
        if d not in df.index:
            continue
        ex = strat.explain(s, df, d)
        row = {"Stock": s, "Date": d.date(), "Signal": int(strat.signals(df).loc[d]),
               "Panel score": round(float(strat.score(df).loc[d]), 2)}
        for name, (score, why) in ex.items():
            row[name] = score
            row[f"{name} reason"] = why
        rows.append(row)
    return pd.DataFrame(rows).sort_values("Panel score", ascending=False)
