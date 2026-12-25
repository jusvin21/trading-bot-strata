"""
tests/test_watchdog.py - the watchdog must stay quiet when every step is done for today's close, and
name each problem (stale close, a step not run, a log error) when not. It never runs a step itself.
Run: python -m tests.test_watchdog
"""
from bot import watchdog


def _st(ref="2026-12-10", statuses=("done", "done", "waiting"), err=False):
    return {"newest_close": ref,
            "steps": [{"title": f"Step {i}", "status": s} for i, s in enumerate(statuses)],
            "logs": {"reports": {"error": err, "last": "Traceback" if err else "Done"}}}


def test_quiet_when_all_done():
    assert watchdog.problems(_st(), today="2026-12-10") == []


def test_names_each_problem():
    p = watchdog.problems(_st(ref="2026-12-09", statuses=("done", "old", "missing"), err=True), today="2026-12-10")
    assert any("not 2026-12-10" in x for x in p)
    assert any(x.startswith("Step 1: not run for 2026-12-09") for x in p)
    assert any(x.startswith("Step 2: never ran") for x in p)
    assert any("log ends with an error" in x for x in p)
    assert watchdog.problems(_st(ref=None)) == ["No NSE daily file found at all."]


def test_no_notification_off_windows():
    import sys
    if not sys.platform.startswith("win"):
        assert watchdog.notify("t", "x") is False


def test_no_alarm_on_a_holiday(tmp_path, monkeypatch):
    """25 Dec 2026, a Friday: the run was fine, yet the pop-up said that today's data was missing."""
    from datetime import datetime
    from bot import nse_data
    shown = []
    monkeypatch.setattr(watchdog, "LOG", tmp_path / "watchdog_log.txt")
    monkeypatch.setattr(watchdog, "notify", lambda *a: shown.append(a) or True)
    monkeypatch.setattr(nse_data, "RAW_DIR", tmp_path)
    monkeypatch.setattr(watchdog.pipeline, "status", lambda: _st(ref="2026-12-24"))
    evening = datetime(2026, 12, 25, 19, 1)
    assert not watchdog.check(evening)["ok"] and len(shown) == 1              # no word from NSE: still an alarm
    (tmp_path / "holiday_20261225.txt").write_text("x")
    assert watchdog.check(evening)["ok"] and len(shown) == 1
    assert "holiday" in watchdog.LOG.read_text(encoding="utf-8").splitlines()[-1]
    monkeypatch.setattr(watchdog.pipeline, "status", lambda: _st(ref="2026-12-24", statuses=("done", "old")))
    assert not watchdog.check(evening)["ok"] and len(shown) == 2              # a step that failed still alarms


if __name__ == "__main__":
    test_quiet_when_all_done(); test_names_each_problem(); test_no_notification_off_windows()
    print("PASS watchdog")
