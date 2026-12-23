"""
tests/test_account_safety.py - the paper accounts must survive splits, crashes and overlapping runs.
Uses made-up prices in a temporary folder, so it needs no saved data and touches no real account.
Run: python -m tests.test_account_safety
"""
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd

import config
from bot import live, runlock, safe_io, splits
from bot.broker import PaperBroker

DAYS = pd.bdate_range("2026-01-01", periods=300)


def prices(factor=1.0, n=300):
    """One share near Rs 100. factor=0.5 is the whole history as Yahoo shows it after a 1:1 bonus."""
    c = pd.Series([(100 + 0.1 * i) * factor for i in range(n)], index=DAYS[:n])
    return pd.DataFrame({"Open": c, "High": c * 1.001, "Low": c * 0.999, "Close": c, "Volume": 1e6})


def held(qty=100, price=100.0):
    b = PaperBroker(100_000.0)
    b.place_order("X", "BUY", qty)
    b.process_candle("X", DAYS[0], price, price, price, price)
    return b


def saved(b, df):
    return splits.recent_closes(b, {"X": df}, df.index[-1])


def test_bonus_keeps_the_value():
    b, old, new = held(), prices(n=290), prices(0.5)
    b.place_order("X", "SELL", 100, kind="STOP", price=90)
    before = b.equity({"X": old["Close"].iloc[-1]})
    splits.apply(b, saved(b, old), {"X": new}, log=lambda *a: None)
    assert b.positions["X"].qty == 200
    assert abs(b.equity({"X": new["Close"].loc[old.index[-1]]}) - before) < 0.01
    assert b.open_orders("X")[0].qty == 200 and b.open_orders("X")[0].price == 45
    # the next run compares with the new prices, so the same bonus is never applied twice
    assert splits.apply(b, saved(b, new), {"X": new}) == []


def test_fraction_is_paid_in_cash():
    b, old, new = held(qty=5), prices(n=290), prices(2 / 3)      # 1:2 bonus: 5 shares -> 7.5
    before = b.equity({"X": old["Close"].iloc[-1]})
    splits.apply(b, saved(b, old), {"X": new}, log=lambda *a: None)
    assert b.positions["X"].qty == 7
    assert abs(b.equity({"X": new["Close"].loc[old.index[-1]]}) - before) < 1


def test_split_that_yahoo_applies_a_day_late():
    b, late = held(), prices(n=290)
    late.iloc[-1] *= 0.5                                         # split day: old history not rewritten yet
    splits.apply(b, saved(b, late), {"X": prices(0.5)}, log=lambda *a: None)
    assert b.positions["X"].qty == 200


def test_dividends_and_odd_changes_leave_shares_alone():
    b, old, said = held(), prices(n=290), []
    assert splits.apply(b, saved(b, old), {"X": prices(0.985)}, log=said.append) == [] and not said
    assert splits.apply(b, saved(b, old), {"X": prices(0.7)}, log=said.append) == [] and "WARNING" in said[0]
    assert b.positions["X"].qty == 100


class StoppedClock(datetime):
    @classmethod
    def now(cls):
        return cls(2026, 1, 1, 19, 0)


def test_crash_while_saving_keeps_the_old_file():
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "state.json"
        safe_io.save_account(f, "one")
        real = safe_io.os.replace

        def power_cut(*a):
            raise OSError("power cut")
        safe_io.os.replace = power_cut
        try:
            safe_io.save_account(f, "two")
            raise AssertionError("the crash was hidden")
        except OSError:
            pass
        finally:
            safe_io.os.replace = real
        assert f.read_text() == "one" and not list(Path(t).glob("*.tmp"))
        clock = safe_io.datetime
        safe_io.datetime = StoppedClock                          # as on Windows: many saves see the same time
        try:
            for i in range(40):
                safe_io.save_account(f, f"v{i}")
        finally:
            safe_io.datetime = clock
        kept = sorted((Path(t) / "backups").glob("state_*.json"))
        assert len(kept) == 30 and kept[-1].read_text() == "v38"
        assert safe_io.save_account(f, "v39") is False           # nothing new: no extra backup


class Strat:
    def describe(self):
        return "test"

    def explain(self, *a):
        return {}


class FakeEngine:
    """Buys once, then holds: enough to exercise the saving, the logs and the split step."""
    def __init__(self, strategy, data, broker, risk):
        self.strategy, self.data, self.broker, self.last_close, self.decisions = strategy, data, broker, {}, []

    def step(self, d):
        c = self.data["X"]["Close"].at[d]
        if not self.broker.positions:
            self.broker.place_order("X", "BUY", 100, time=d)
            self.broker.process_candle("X", d, c, c, c, c)
        self.last_close["X"] = c
        self.broker.mark_to_market(d, {"X": c})


def test_live_run_split_and_half_finished_run():
    names = ("load_universe", "load_benchmark", "load_fundamentals", "build_strategy", "Engine", "STATE")
    old = {k: getattr(live, k) for k in names}
    old_dir = config.LIVE_DIR
    with tempfile.TemporaryDirectory() as t:
        config.LIVE_DIR = live_dir = Path(t)
        live.STATE = live_dir / "state.json"
        live.load_benchmark = lambda **k: None
        live.load_fundamentals = lambda: None
        live.build_strategy = lambda *a: Strat()
        live.Engine = FakeEngine

        def run(df):
            live.load_universe = lambda **k: {"X": df}
            return live.run_day(update_data=False, log=lambda *a: None)
        try:
            # past dates only: a run before 3:45 PM ignores today's candle
            run(prices(n=200))
            first = live.STATE.read_text()
            run(prices(0.5, n=201))
            eq = pd.read_csv(live_dir / "equity.csv")
            assert json.loads(live.STATE.read_text())["broker"]["positions"]["X"]["qty"] == 200
            assert eq["equity"].iloc[-1] >= eq["equity"].iloc[-2]          # no fake loss
            # the laptop dies after the logs are written but before state.json is saved, then runs again
            live.STATE.write_text(first)
            run(prices(0.5, n=201))
            again = pd.read_csv(live_dir / "equity.csv")
            assert again.equals(eq) and again["time"].is_unique
            assert len(pd.read_csv(live_dir / "journal.csv")) == 1
        finally:
            config.LIVE_DIR = old_dir
            for k, v in old.items():
                setattr(live, k, v)


def test_second_program_cannot_run_at_the_same_time():
    old = runlock.LOCK_FILE
    with tempfile.TemporaryDirectory() as t:
        runlock.LOCK_FILE = Path(t) / "run.lock"
        code = ("import sys; from pathlib import Path; from bot import runlock\n"
                "runlock.LOCK_FILE = Path(sys.argv[1])\n"
                "f = runlock.acquire(); print('held', flush=True); sys.stdin.read()")
        p = subprocess.Popen([sys.executable, "-c", code, str(runlock.LOCK_FILE)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True, cwd=Path(__file__).resolve().parent.parent)
        try:
            assert p.stdout.readline().strip() == "held"
            try:
                with runlock.run_lock():
                    raise AssertionError("two runs at once")
            except runlock.Busy:
                pass
            p.kill()                                             # a crashed run must not leave it locked
            p.wait()
            with runlock.run_lock(wait=5, poll=0.1):
                pass
        finally:
            p.kill()
            p.communicate()
            runlock.LOCK_FILE = old


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
        print(f"PASS  {fn.__name__}")
    print(f"\nAll {len(tests)} account safety tests passed.")
