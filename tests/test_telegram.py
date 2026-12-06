from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from telegram.error import Forbidden

from telegram_bot import app as tapp
from telegram_bot import handlers as h

ADMIN = 111


def make(chat_id=5, chat_type="private", args=None, admins=(ADMIN,), store=None, data=None, bot=None):
    msg = NS(reply_text=AsyncMock())
    q = NS(data=data, answer=AsyncMock(), edit_message_reply_markup=AsyncMock())
    update = NS(effective_chat=NS(id=chat_id, type=chat_type), effective_message=msg, callback_query=q)
    ctx = NS(args=args, bot=bot or NS(send_message=AsyncMock()),
             application=NS(bot_data={"store": store, "admin_chat_ids": frozenset(admins)}))
    return update, ctx, msg, q


async def test_start_help(store):
    u, c, m, _ = make(store=store)
    await h.start(u, c)
    await h.help_cmd(u, c)
    assert m.reply_text.await_count == 2 and "/subscribe" in m.reply_text.await_args.args[0]


async def test_toggle_subscribe_and_back(store):
    u, c, _, q = make(store=store, data="sub:daily")
    await h.on_toggle(u, c)
    assert store.get_subscribers_for_topic("telegram", "daily") == ["5"]
    await h.on_toggle(u, c)
    assert store.get_subscribers_for_topic("telegram", "daily") == []
    assert q.edit_message_reply_markup.await_count == 2


@pytest.mark.parametrize("data", ["sub:evil", "other", None, "sub:"])
async def test_toggle_rejects_bad_callback(store, data):
    u, c, _, q = make(store=store, data=data)
    await h.on_toggle(u, c)
    assert store.count_subscriptions() == 0
    assert q.answer.await_args.kwargs.get("show_alert") is True


async def test_subscribe_shows_keyboard_and_status(store):
    store.subscribe("telegram", 5, "daily")
    u, c, m, _ = make(store=store)
    await h.subscribe(u, c)
    kb = m.reply_text.await_args.kwargs["reply_markup"]
    assert "✅ daily" in kb.inline_keyboard[0][0].text
    await h.status(u, c)
    assert "daily" in m.reply_text.await_args.args[0]


async def test_admin_whitelist(store):
    for chat_id, ctype in ((999, "private"), (ADMIN, "group")):  # 非白名單、或白名單 id 卻在群組
        u, c, m, _ = make(chat_id=chat_id, chat_type=ctype, store=store, args=["daily", "hi"])
        await h.broadcast(u, c)
        await h.stats(u, c)
        assert all(call.args[0] == "沒有權限。" for call in m.reply_text.await_args_list)
        c.bot.send_message.assert_not_awaited()


async def test_broadcast_by_admin(store):
    store.subscribe("telegram", 7, "daily")
    store.subscribe("telegram", 8, "daily")
    bot = NS(send_message=AsyncMock(side_effect=[None, Forbidden("blocked")]))
    u, c, m, _ = make(chat_id=ADMIN, store=store, args=["daily", "公告", "內容"], bot=bot)
    await h.broadcast(u, c)
    assert "成功 1、失敗 1" in m.reply_text.await_args.args[0]
    assert store.get_subscribers_for_topic("telegram", "daily") == ["7"]  # 封鎖者被移除


async def test_broadcast_usage_errors(store):
    u, c, m, _ = make(chat_id=ADMIN, store=store, args=["nope", "x"])
    await h.broadcast(u, c)
    assert "用法" in m.reply_text.await_args.args[0]
    u, c, m, _ = make(chat_id=ADMIN, store=store, args=None)
    await h.broadcast(u, c)
    assert "用法" in m.reply_text.await_args.args[0]


async def test_stats_admin(store):
    store.subscribe("telegram", 1, "daily")
    u, c, m, _ = make(chat_id=ADMIN, store=store)
    await h.stats(u, c)
    assert "1" in m.reply_text.await_args.args[0]


def test_build_application_registers_handlers_and_jobs(store):
    app = tapp.build_application("123:fake", store, {ADMIN})
    names = {n for hd in app.handlers[0] for n in getattr(hd, "commands", [])}
    assert {"start", "help", "subscribe", "status", "broadcast", "stats"} <= names
    assert [j.name for j in app.job_queue.jobs()] == ["posts"]


def test_run_mode_validation(store):
    app = tapp.build_application("123:fake", store)
    with pytest.raises(SystemExit):
        tapp.run(app, "webhook", webhook_url="http://x/y", secret="s")
    with pytest.raises(SystemExit):
        tapp.run(app, "webhook", webhook_url="https://x/y", secret="")
    with pytest.raises(SystemExit):
        tapp.run(app, "carrier-pigeon")


def test_run_webhook_passes_secret(store, monkeypatch):
    app = tapp.build_application("123:fake", store)
    called = {}
    monkeypatch.setattr(tapp.Application, "run_webhook", lambda self, **kw: called.update(kw))
    tapp.run(app, "webhook", webhook_url="https://bot.example.com/tg/hook", secret="s3cret", port=8443)
    assert called["secret_token"] == "s3cret" and called["url_path"] == "tg/hook"
