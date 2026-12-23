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


if __name__ == "__main__":
    test_quiet_when_all_done(); test_names_each_problem(); test_no_notification_off_windows()
    print("PASS watchdog")
