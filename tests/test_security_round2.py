"""第二輪安全回歸測試：範例值不可上線、LLM 阻塞與費用上限、標頭慢速滴送、設定檔錯誤、檔案權限。
全部只用 mock／本機假伺服器，不連外。"""
import asyncio
import json
import os
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from common import LLMConfig, LLMFallback, PageMonitor, SubscriptionStore, load_jobs
from common import monitor as monitor_mod
from common.monitor import _is_public_ip
from discord_bot.webhook import send_webhook
from telegram_bot import app as tapp

ROOT = Path(__file__).resolve().parent.parent


# ---- 範例值不可當成真的設定 ----
@pytest.mark.parametrize("secret", ["a", "YOUR_RANDOM_SECRET", "password", "your-secret-" + "x" * 30, "x" * 31])
def test_webhook_refuses_weak_or_placeholder_secret(store, secret):
    app = tapp.build_application("123:fake", store)
    with pytest.raises(SystemExit) as e:
        tapp.run(app, "webhook", webhook_url="https://bot.example.com/hook", secret=secret)
    assert "secrets.token_urlsafe" in str(e.value)  # 錯誤訊息要教人怎麼產生


def test_env_example_has_no_usable_secret_or_admin():
    env = {k: v for k, _, v in (l.partition("=") for l in (ROOT / ".env.example").read_text().splitlines()
                                if l and not l.startswith("#"))}
    assert env["TELEGRAM_WEBHOOK_SECRET"] == "" and env["TELEGRAM_ADMIN_CHAT_IDS"] == ""


def test_main_refuses_example_admin_ids(monkeypatch, tmp_path):
    for k, v in {"TELEGRAM_BOT_TOKEN": "123:fake", "TELEGRAM_ADMIN_CHAT_IDS": "100000001,100000002",
                 "BOT_DB_PATH": str(tmp_path / "b.db"), "BOT_JOBS_FILE": str(tmp_path / "none.json")}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(tapp, "load_env", lambda: None)
    with pytest.raises(SystemExit) as e:
        tapp.main()
    assert "範例值" in str(e.value)


# ---- LLM：不阻塞其他人、全域費用上限 ----
def test_application_handles_updates_concurrently(store):
    assert tapp.build_application("123:fake", store).concurrent_updates > 1


class _Counter:
    def __init__(self):
        self.calls = 0

    def complete(self, system, user):
        self.calls += 1
        return '{"intent":"help","lang":"en"}'


async def test_llm_global_rate_limit_caps_total_calls():
    prov = _Counter()
    cfg = LLMConfig(enabled=True, base_url="https://x.example/v1", model="m", api_key="k",
                    rate_limit_per_min=5, global_rate_limit_per_min=20)
    llm = LLMFallback(cfg, provider=prov, clock=lambda: 0.0)
    for chat in range(200):  # 200 個聊天室各問 3 次
        for _ in range(3):
            await llm.classify(str(chat), "hello")
    assert prov.calls == 20


def test_llm_default_timeout_is_short_and_global_limit_configurable(monkeypatch):
    monkeypatch.setenv("LLM_GLOBAL_RATE_LIMIT_PER_MIN", "7")
    cfg = LLMConfig.from_env()
    assert cfg.timeout <= 3 and cfg.global_rate_limit_per_min == 7


# ---- 標頭慢速滴送要受總時間上限 ----
class _HeaderDrip(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            self.wfile.write(b"HTTP/1.1 200 OK\r\n")
            for i in range(200):
                time.sleep(0.2)
                self.wfile.write(f"X-Pad-{i}: 1\r\n".encode())
                self.wfile.flush()
        except OSError:
            pass

    def log_message(self, *a):
        pass


def test_header_drip_is_cut_off_by_total_deadline(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _HeaderDrip)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(monitor_mod, "MAX_SECONDS", 1.5)
    pm = PageMonitor(SubscriptionStore(":memory:"), timeout=5, allow_private=True)
    t0 = time.monotonic()
    with pytest.raises(ValueError, match="超過"):
        pm.fetch_html(f"http://127.0.0.1:{srv.server_port}/")
    assert time.monotonic() - t0 < 5
    srv.shutdown()


@pytest.mark.parametrize("ip", ["::127.0.0.1", "::1", "fec0::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1"])
def test_legacy_ipv6_ranges_not_public(ip):
    assert not _is_public_ip(ip)


def test_public_ips_still_allowed():
    assert _is_public_ip("93.184.216.34") and _is_public_ip("2606:2800:220:1:248:1893:25c8:1946")


# ---- jobs.json 壞設定：友善錯誤，不是 traceback ----
@pytest.mark.parametrize("patch", [{"price_pattern": "("}, {"price_pattern": "[a-"}])
def test_bad_regex_gives_friendly_error(tmp_path, patch):
    f = tmp_path / "jobs.json"
    f.write_text(json.dumps({"monitors": [{"id": "m", "url": "https://example.com", **patch}]}))
    with pytest.raises(ValueError, match="price_pattern"):
        load_jobs(f)


def test_huge_interval_gives_friendly_error(tmp_path):
    f = tmp_path / "jobs.json"
    f.write_text('{"posts":[{"id":"p","title":"t","body":"b","interval_minutes":1e999}]}')
    with pytest.raises(ValueError, match="interval_minutes"):
        load_jobs(f)


# ---- Discord Webhook：轉址不算成功；壞的 429 內容不崩潰 ----
URL = "https://discord.com/api/webhooks/1/abc"


def test_webhook_redirect_is_not_reported_as_sent():
    c = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "https://evil.invalid"})))
    with pytest.raises(httpx.HTTPError):
        send_webhook(URL, "hi", client=c)


@pytest.mark.parametrize("body", [b"[]", b'"x"', b"null"])
def test_webhook_malformed_429_body_does_not_crash(monkeypatch, body):
    monkeypatch.setattr("discord_bot.webhook.time.sleep", lambda s: None)
    c = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429, content=body)))
    with pytest.raises(RuntimeError):
        send_webhook(URL, "hi", client=c, max_retries=1)


# ---- 訂閱資料庫檔案只給本帳號讀寫 ----
def test_sqlite_file_is_owner_only(tmp_path):
    db = tmp_path / "d" / "bots.db"
    SubscriptionStore(db).close()
    assert stat.S_IMODE(os.stat(db).st_mode) == 0o600
