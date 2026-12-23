"""
tests/test_api_local.py - the app on localhost:8000 must answer this computer only, never a page of another website.
Run: python -m tests.test_api_local
"""
import asyncio

from api.main import app, from_this_computer


def _status(path: str, host: str, origin: str | None = None, method: str = "GET") -> int:
    """One request straight into the app (no web server and no extra package needed)."""
    heads = [(b"host", host.encode())] + ([(b"origin", origin.encode())] if origin else [])
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path, "raw_path": path.encode(),
             "query_string": b"", "headers": heads, "scheme": "http", "server": ("127.0.0.1", 8000), "client": ("127.0.0.1", 5000), "root_path": ""}
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        sent.append(m)
    asyncio.run(app(scope, receive, send))
    return next(m["status"] for m in sent if m["type"] == "http.response.start")


def test_names():
    for host in ("localhost:8000", "127.0.0.1:8000", "[::1]:8000", "LOCALHOST"):
        assert from_this_computer(host, None), host
    assert from_this_computer("localhost:8000", "http://localhost:5173")           # the React development server
    for host, origin in (("evil.example:8000", None), (None, None), ("localhost.evil.example", None), ("localhost:8000", "https://evil.example"),
                         ("localhost:8000", "null"), ("localhost:8000", "http://localhost.evil.example"), ("192.168.1.5:8000", None)):
        assert not from_this_computer(host, origin), (host, origin)
    print("PASS local only: the right names are let in, look-alikes are not")


def test_requests():
    assert _status("/openapi.json", "localhost:8000") == 200
    assert _status("/openapi.json", "evil.example") == 403
    assert _status("/api/profile", "localhost:8000", "https://evil.example", "PUT") == 403
    print("PASS local only: a page of another website gets 403")


if __name__ == "__main__":
    test_names()
    test_requests()
