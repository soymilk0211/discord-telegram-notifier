import httpx
import pytest

from discord_bot import handlers
from discord_bot.bot import NotifyBot
from discord_bot.webhook import send_webhook, validate_webhook_url

URL = "https://discord.com/api/webhooks/1/abc"


def test_handlers_subscribe_flow(store):
    assert handlers.ping() == "pong"
    assert "已訂閱" in handlers.subscribe(store, 10, "daily")
    assert "已訂閱過" in handlers.subscribe(store, 10, "DAILY")
    assert "daily" in handlers.status(store, 10)
    assert "已取消" in handlers.unsubscribe(store, 10, "daily")
    assert "未訂閱" in handlers.unsubscribe(store, 10, "daily")
    assert "尚未訂閱" in handlers.status(store, 10)


def test_handlers_reject_unknown_topic(store):
    assert "未知主題" in handlers.subscribe(store, 10, "hack'; --")
    assert store.count_subscriptions() == 0


def test_commands_registered_and_restricted(store):
    bot = NotifyBot(store, [], [])
    cmds = {c.name: c for c in bot.tree.get_commands()}
    assert set(cmds) == {"ping", "help", "language", "subscribe", "unsubscribe", "status"}
    for n in ("subscribe", "unsubscribe"):
        assert cmds[n].guild_only is True
        assert cmds[n].default_permissions.manage_guild is True


def test_validate_webhook_url():
    assert validate_webhook_url(URL) == URL
    for bad in ("http://discord.com/api/webhooks/1/a", "https://evil.example/api/webhooks/1/a",
                "https://discord.com/other", "https://discord.com.evil.io/api/webhooks/1/a",
                "https://discord.com/api/webhooks/1/a?x=1", "https://discord.com/api/webhooks/1/a#f",
                "https://discord.com/api/webhooks/abc/tok", "https://discord.com/api/webhooks/1/a/../b"):
        with pytest.raises(ValueError):
            validate_webhook_url(bad)


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_webhook_payload_truncates_and_blocks_mentions():
    seen = {}

    def h(req):
        seen["json"] = __import__("json").loads(req.content)
        return httpx.Response(204)

    assert send_webhook(URL, "x" * 3000 + " @everyone", client=_client(h))
    assert len(seen["json"]["content"]) == 2000
    assert seen["json"]["allowed_mentions"] == {"parse": []}


def test_webhook_retries_on_429(monkeypatch):
    monkeypatch.setattr("discord_bot.webhook.time.sleep", lambda s: None)
    calls = []

    def h(req):
        calls.append(1)
        return httpx.Response(429, json={"retry_after": 0.1}) if len(calls) == 1 else httpx.Response(204)

    assert send_webhook(URL, "hi", client=_client(h)) and len(calls) == 2


def test_webhook_gives_up_and_errors(monkeypatch):
    monkeypatch.setattr("discord_bot.webhook.time.sleep", lambda s: None)
    with pytest.raises(RuntimeError):
        send_webhook(URL, "hi", client=_client(lambda r: httpx.Response(429, json={"retry_after": 0})), max_retries=1)
    with pytest.raises(httpx.HTTPStatusError):
        send_webhook(URL, "hi", client=_client(lambda r: httpx.Response(404)))


def test_webhook_requires_content_and_valid_url():
    with pytest.raises(ValueError):
        send_webhook(URL, None)
    with pytest.raises(ValueError):
        send_webhook("https://example.com/x", "hi")


def test_handlers_english_and_fallback(store):
    assert "Subscribed" in handlers.subscribe(store, 10, "daily", "en")
    assert "no subscriptions" in handlers.status(store, 11, "en")
    assert "Unknown topic" in handlers.subscribe(store, 10, "x", "en")
    assert "已訂閱過" in handlers.subscribe(store, 10, "daily", "zh_TW")
    assert "/subscribe" in handlers.help_text("en") and "/subscribe" in handlers.help_text()


def test_set_language_and_auto_off(store):
    from common import I18n
    assert "English" in handlers.set_language(I18n(), store, 1, "en")
    assert I18n().resolve(store, "discord", 1, None, "zh-TW") == "en"
    assert "固定使用中文" in handlers.set_language(I18n("zh_TW", False), store, 2, "en")


def test_webhook_cli_friendly_errors(monkeypatch, capsys):
    from discord_bot import webhook as w
    monkeypatch.setattr(w, "load_env", lambda: None)
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://example.com/nope")
    assert w.main(["hi"]) == 2
    assert "Webhook 網址或內容有問題" in capsys.readouterr().err
