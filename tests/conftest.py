"""Some tests read our own price files. data/ is not in the public repository: without it those tests are left out, and pytest says so."""
import config

NEED_PRICES = ("test_dryrun", "test_factors", "test_firms", "test_forward", "test_insights", "test_lab", "test_letter", "test_lowvol", "test_orders",
               "test_pit", "test_reports")
collect_ignore = [] if any(config.DAILY_DIR.glob("*.csv")) else [f"{t}.py" for t in NEED_PRICES]


def pytest_report_header():
    if collect_ignore:
        return f"data/ has no price files, so {len(collect_ignore)} test files that need them are left out: {', '.join(NEED_PRICES)}"
