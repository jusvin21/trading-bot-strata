"""
tests/test_verdict.py - hand-checked cases for the verdict rules.
Run:  python -m tests.test_verdict
"""
import numpy as np
import pandas as pd

from bot import verdict


def prices(trend: float, n: int = 300) -> pd.DataFrame:
    idx = pd.bdate_range("2025-01-01", periods=n)
    close = 100 * (1 + trend) ** np.arange(n)
    return pd.DataFrame({"Close": close}, index=idx)


def test_helpers():
    assert verdict.lin(0.18, 0.08, 0.18) == 1.0
    assert verdict.lin(0.08, 0.08, 0.18) == 0.0
    assert abs(verdict.lin(0.13, 0.08, 0.18) - 0.5) < 1e-9
    assert verdict.lin(100, 150, 50) == 0.5          # reversed scale: less debt is better
    assert verdict.lin(None, 0, 1) is None
    assert verdict.word(70) == "Strong" and verdict.word(69.9) == "Mixed" and verdict.word(44) == "Weak"


def test_profit_cagr():
    years = {"2023-03-31": {"net_income_cr": 100}, "2024-03-31": {"net_income_cr": 110},
             "2025-03-31": {"net_income_cr": 121}}
    assert abs(verdict.profit_cagr(years) - 0.10) < 1e-9          # 100 -> 121 in 2 years = 10%/yr
    assert verdict.profit_cagr({"2025": {"net_income_cr": 5}}) is None
    assert verdict.profit_fell_twice({"a": {"net_income_cr": 3}, "b": {"net_income_cr": 2},
                                      "c": {"net_income_cr": 1}})


def test_strong_vs_weak():
    bench = prices(0.0002)["Close"]
    good = verdict.assess("GOOD", prices(0.002), bench,
                          {"risk_score": 10, "group": "Low", "volatility": 0.18, "max_drawdown": -0.1},
                          {"roe": 0.25, "debt_to_equity": 20, "pe": 15, "sector": "Technology"},
                          {"sector": "Technology", "years": {"a": {"net_income_cr": 100},
                                                            "b": {"net_income_cr": 120},
                                                            "c": {"net_income_cr": 145}}},
                          [], {}, {"Technology": 20})
    bad = verdict.assess("BAD", prices(-0.002), bench,
                         {"risk_score": 95, "group": "High", "volatility": 0.5, "max_drawdown": -0.5},
                         {"roe": 0.02, "debt_to_equity": 300, "pe": 80, "sector": "Technology"},
                         {"sector": "Technology", "years": {"a": {"net_income_cr": 100},
                                                           "b": {"net_income_cr": 80},
                                                           "c": {"net_income_cr": 60}}},
                         [], {}, {"Technology": 20})
    assert good["word"] == "Strong" and good["score"] >= 90, good
    assert bad["word"] == "Weak" and bad["score"] <= 10, bad
    assert any("debt" in d.lower() for d in bad["danger"])
    assert any("ROE" in g for g in good["grow"])


def test_bank_skips_debt_and_missing_part_rescales():
    bench = prices(0.0002)["Close"]
    bank = verdict.assess("BANK", prices(0.001), bench, None,
                          {"roe": 0.18, "debt_to_equity": 900, "pe": None},
                          {"sector": "Financial Services", "years": {}}, [], {}, {})
    assert "Calm" in bank["missing"] and "Value" in bank["missing"]
    assert not any("debt" in d.lower() for d in bank["danger"])      # lenders borrow by design
    assert bank["parts"]["Quality"] == 25.0                          # ROE 18% = full marks alone


def test_macro_point_uses_only_clear_links():
    bench = prices(0.0002)["Close"]
    links = [{"factor": "oil", "beta": -0.15, "t": -4.0, "status": "clear"},
             {"factor": "gold", "beta": 0.3, "t": 3.0, "status": "possible"}]
    a = verdict.assess("PAINT", prices(0.001), bench, None, None, {"years": {}}, links,
                       {"oil": 0.20, "gold": 0.20}, {})
    assert any("Crude oil rose 20%" in d for d in a["danger"]), a["danger"]
    assert not any("Gold" in g for g in a["grow"])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("All verdict tests passed.")
