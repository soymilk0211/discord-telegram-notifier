import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import SubscriptionStore  # noqa: E402


@pytest.fixture
def store():
    s = SubscriptionStore(":memory:")
    yield s
    s.close()


@pytest.fixture
def fake_site():
    """本機假頁面：state['html'] 可在測試中改，模擬網站變動。"""
    state = {"html": "<html><body><p id='price'>NT$ 1,200</p></body></html>"}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            body = state["html"].encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{srv.server_port}/"
    yield state
    srv.shutdown()
