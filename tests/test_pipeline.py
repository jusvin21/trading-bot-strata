"""
tests/test_pipeline.py - the "How it runs" page reads each step's status from the files the step writes:
done for the newest NSE close, old if only an earlier output exists, missing if none, and a traceback
in a log shows as an error unless a later line says the run finished.
Run: python -m tests.test_pipeline
"""
import json
import tempfile
from pathlib import Path

from bot import pipeline


def _touch(p: Path, text=""):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_done_old_missing_and_log_errors():
    old = pipeline.DATA
    with tempfile.TemporaryDirectory() as d:
        D = Path(d)
        pipeline.DATA = D
        try:
            _touch(D / "nse" / "bhav_20261208.bin")
            _touch(D / "nse" / "index_20261208.csv")
            _touch(D / "forward" / "state.json", json.dumps({"last_day": "2026-12-08"}))
            _touch(D / "reports" / "screen500_2026-12-08.json", "{}")
            _touch(D / "reports" / "insights_2026-12-04.json", json.dumps({"themes": {"lines": ["x"]}, "watch": {"rows": [1, 2]}}))
            _touch(D / "live" / "reports_log.txt", "Traceback (most recent call last):\n  boom\n")
            _touch(D / "live" / "run_log.txt", "Traceback (most recent call last):\n  x\nDone: 8 reports\n")
            s = pipeline.status()
            st = {x["id"]: x["status"] for x in s["steps"]}
            assert s["newest_close"] == "2026-12-08"
            assert st["prices"] == "done" and st["books"] == "done" and st["screen"] == "done"
            assert st["insights"] == "old" and st["themes"] == "old"
            assert st["orders"] == "missing" and st["letter"] == "missing" and st["grading"] == "waiting"
            assert s["logs"]["reports"]["error"] and not s["logs"]["daily"]["error"] and s["any_error"]
            ins = next(x for x in s["steps"] if x["id"] == "insights")
            assert ins["view"] == "reports/insights_2026-12-04.md" and ins["counts"]["watch"] == 2
            assert s["done"] == 3 and s["total"] == len(s["steps"]) and s["waiting"] == 1 and s["to_fix"] == s["total"] - 4
        finally:
            pipeline.DATA = old
    print("PASS pipeline: done / old / missing and log errors read correctly")


if __name__ == "__main__":
    test_done_old_missing_and_log_errors()
