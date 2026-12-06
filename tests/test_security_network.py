"""網路與設定檔相關的安全回歸測試：全部只打本機假伺服器或 monkeypatch，不連外。"""
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

from common import PageMonitor, SubscriptionStore, parse_jobs
from common import monitor as monitor_mod
from common.monitor import _check_public_http_url
from discord_bot.webhook import send_webhook

HITS: list[str] = []


def _serve(handler):
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class Secret(BaseHTTPRequestHandler):
    def do_GET(self):
        HITS.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"INTERNAL-SECRET")

    def log_message(self, *a):
        pass


class Drip(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        try:
            for _ in range(20):
                self.wfile.write(b"a")
                self.wfile.flush()
                time.sleep(0.3)
        except OSError:
            pass

    def log_message(self, *a):
        pass


@pytest.fixture
def mon():
    s = SubscriptionStore(":memory:")
    yield PageMonitor(s, timeout=2)
    s.close()


def test_dns_rebinding_to_loopback_is_blocked(monkeypatch, mon):
    """檢查時解析成公開 IP、連線時解析成 127.0.0.1：必須在讀取回應前拒絕。"""
    HITS.clear()
    srv = _serve(Secret)
    real = socket.getaddrinfo
    calls = {"n": 0}

    def rebinding(host, *a, **k):
        if host == "rebind.test":
            calls["n"] += 1
            return real("93.184.216.34" if calls["n"] == 1 else "127.0.0.1", *a, **k)
        return real(host, *a, **k)

    monkeypatch.setattr(socket, "getaddrinfo", rebinding)
    try:
        with pytest.raises(ValueError, match="公開"):
            mon.fetch_html(f"http://rebind.test:{srv.server_port}/secret")
    finally:
        srv.shutdown()


def test_slow_drip_hits_total_deadline(monkeypatch):
    """每次讀取都在 timeout 內但總時間很長的回應，要被總時間上限中止。"""
    monkeypatch.setattr(monitor_mod, "MAX_SECONDS", 1.0)
    srv = _serve(Drip)
    s = SubscriptionStore(":memory:")
    t0 = time.monotonic()
    try:
        with pytest.raises(ValueError, match="秒"):
            PageMonitor(s, timeout=2, allow_private=True).fetch_html(f"http://127.0.0.1:{srv.server_port}/")
    finally:
        srv.shutdown()
        s.close()
    assert time.monotonic() - t0 < 3


@pytest.mark.parametrize("host", ["[64:ff9b::7f00:1]", "[64:ff9b::a9fe:a9fe]", "[::ffff:127.0.0.1]",
                                  "127.0.0.1", "169.254.169.254", "10.0.0.1", "[::1]", "2130706433"])
def test_internal_addresses_rejected(host):
    with pytest.raises(ValueError):
        _check_public_http_url(f"http://{host}/")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/", "gopher://example.com/", "http:///x"])
def test_non_http_schemes_rejected(url):
    with pytest.raises(ValueError):
        _check_public_http_url(url)


def test_redirect_to_internal_is_blocked(monkeypatch, mon):
    """公開站 302 轉去內網位址：該跳要被擋，內網伺服器 0 次命中。"""
    HITS.clear()
    inner = _serve(Secret)
    target = f"http://127.0.0.1:{inner.server_port}/secret"

    class Redirect(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", target)
            self.end_headers()

        def log_message(self, *a):
            pass

    outer = _serve(Redirect)
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda h, *a, **k: real("127.0.0.1" if h == "pub.test" else h, *a, **k))
    # pub.test 在檢查階段也解析成 127.0.0.1 → 第一跳就被擋；內網伺服器同樣 0 命中
    try:
        with pytest.raises(ValueError):
            mon.fetch_html(f"http://pub.test:{outer.server_port}/")
    finally:
        outer.shutdown()
        inner.shutdown()
    assert HITS == []


def test_big_response_is_capped(monkeypatch):
    monkeypatch.setattr(monitor_mod, "MAX_BYTES", 1000)

    class Big(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"a" * 50_000)

        def log_message(self, *a):
            pass

    srv = _serve(Big)
    s = SubscriptionStore(":memory:")
    try:
        with pytest.raises(ValueError, match="上限"):
            PageMonitor(s, allow_private=True).fetch_html(f"http://127.0.0.1:{srv.server_port}/")
    finally:
        srv.shutdown()
        s.close()


def test_jobs_rejects_unknown_timezone():
    data = {"posts": [{"id": "a", "title": "t", "body": "b", "daily_hhmm": "09:00", "timezone": "Not/AZone"}]}
    with pytest.raises(ValueError, match="時區"):
        parse_jobs(data)


def test_jobs_rejects_overlong_price_pattern():
    data = {"monitors": [{"id": "m", "url": "https://example.com", "price_pattern": "(a+)+$" + "x" * 300}]}
    with pytest.raises(ValueError, match="price_pattern"):
        parse_jobs(data)


def test_jobs_rejects_bad_regex_and_file_url():
    with pytest.raises(Exception):
        parse_jobs({"monitors": [{"id": "m", "url": "https://example.com", "price_pattern": "("}]})
    with pytest.raises(ValueError):
        parse_jobs({"monitors": [{"id": "m", "url": "file:///etc/passwd"}]})


def test_webhook_error_does_not_leak_token():
    url = "https://discord.com/api/webhooks/123/SECRET_TOKEN_abc"
    c = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with pytest.raises(httpx.HTTPError) as ei:
        send_webhook(url, "hi", client=c)
    assert "SECRET_TOKEN_abc" not in str(ei.value) and "SECRET_TOKEN_abc" not in repr(ei.value)


@pytest.mark.parametrize("url", [
    "http://discord.com/api/webhooks/1/a", "https://discord.com.evil.test/api/webhooks/1/a",
    "https://discord.com@evil.test/api/webhooks/1/a", "https://discord.com/api/webhooks/1/a?x=1",
    "https://discord.com/api/webhooks/1/../x", "https://127.0.0.1/api/webhooks/1/a",
    "https://discord.com/api/webhooks/abc/a",
])
def test_webhook_url_validation_rejects_spoofs(url):
    with pytest.raises(ValueError):
        send_webhook(url, "hi")


def test_webhook_blocks_mass_mentions():
    seen = {}

    def h(req):
        seen["body"] = req.content.decode()
        return httpx.Response(204)

    send_webhook("https://discord.com/api/webhooks/1/a", "@everyone hi", client=httpx.Client(transport=httpx.MockTransport(h)))
    assert json.loads(seen["body"])["allowed_mentions"] == {"parse": []}
