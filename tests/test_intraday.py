"""
tests/test_intraday.py - the intraday connector must be READ-ONLY: no order functions, GET only,
only market-data paths, the token never shown; and its snapshot must be facts only.
Run: python -m tests.test_intraday
"""
import ast
import inspect

from bot import insights, intraday


class _Resp:
    def __init__(self, js):
        self._js = js

    def raise_for_status(self):
        pass

    def json(self):
        return self._js


def test_no_order_code():
    tree = ast.parse(inspect.getsource(intraday))
    names = {n.name.lower() for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    calls = {n.attr.lower() for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    strings = [n.value.lower() for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
               and not n.value.lstrip().startswith(("\n", "bot/"))]
    assert not [n for n in names if "order" in n or "trade" in n or "place" in n], names
    assert not calls & {"post", "put", "delete", "patch"}, calls & {"post", "put", "delete", "patch"}
    assert not [s for s in strings if "/order" in s or "place" in s and "/" in s], strings
    print("PASS read-only: no order/trade function, no POST/PUT/DELETE call, no order path in the code")


def test_get_only_and_allowed_paths():
    seen = []

    def fake_get(url, headers, timeout):
        seen.append(url)
        if "ltp" in url:
            return _Resp({"status": "success", "data": {"NSE_EQ:TCS": {"last_price": 3000.5, "volume": 10,
                                                                         "cp": 2990.0, "instrument_token": "NSE_EQ|INE467B01029"}}})
        return _Resp({"status": "success", "data": {"candles": [["2026-12-08T09:15:00+05:30", 1, 2, 0.5, 1.5, 100, 0]]}})

    c = intraday.UpstoxReadOnly("SECRET123", http_get=fake_get)
    df = c.ltp(["NSE_EQ|INE467B01029"])
    assert df.loc[0, "last_price"] == 3000.5 and df.loc[0, "prev_close"] == 2990.0
    k = c.candles("NSE_EQ|INE467B01029")
    assert list(k.columns[:6]) == ["ts", "open", "high", "low", "close", "volume"] and k.loc[0, "close"] == 1.5
    assert all(u.startswith("https://api.upstox.com/v3/") for u in seen), seen
    for bad in ("/v2/order/place", "/v3/order/place", "/v2/user/profile", "/v3/market-quote/ltp/../../order"):
        try:
            c._get(bad)
            raise AssertionError(f"should refuse {bad}")
        except intraday.ReadOnlyError:
            pass
    assert "SECRET123" not in repr(c)
    print("PASS client: GET to api.upstox.com/v3 market data only; order and profile paths refused; token hidden")


def test_no_token_no_client(tmp=None):
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / ".env"
        f.write_text("OTHER=1\n")
        assert intraday._token(f) is None or intraday._token(f) == __import__("os").environ.get("UPSTOX_ACCESS_TOKEN")
        f.write_text('UPSTOX_ACCESS_TOKEN="abc"\n')
        if not __import__("os").environ.get("UPSTOX_ACCESS_TOKEN"):
            assert intraday._token(f) == "abc"
    try:
        intraday.UpstoxReadOnly("")
        raise AssertionError("should refuse")
    except ValueError:
        pass
    print("PASS token: read only from .env; no token -> no client")


def test_sample_snapshot_facts_only():
    syms = ["TCS", "INFY", "HDFCBANK", "ICICIBANK", "RELIANCE", "ONGC"]
    ind = {"TCS": "IT", "INFY": "IT", "HDFCBANK": "Banks", "ICICIBANK": "Banks", "RELIANCE": "Energy", "ONGC": "Energy"}
    s = intraday.snapshot(intraday.sample_feed(syms), industry=ind, source="sample")
    assert s["sample"] and "SAMPLE" in s["label"]
    assert s["up"] + s["down"] <= s["shares"] == 6
    assert len(s["sectors"]) == 3
    bad = [t for t in s["lines"] if insights.BANNED.search(t)]
    assert not bad, bad
    r = s["rows"][0]
    assert r["day_low"] <= r["last"] <= r["day_high"]
    print(f"PASS snapshot: sample session described in {len(s['lines'])} factual lines, clearly labelled as sample")


if __name__ == "__main__":
    test_no_order_code()
    test_get_only_and_allowed_paths()
    test_no_token_no_client()
    test_sample_snapshot_facts_only()
