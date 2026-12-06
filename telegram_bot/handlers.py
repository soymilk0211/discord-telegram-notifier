"""Telegram 指令與文字訊息處理（python-telegram-bot v21，async）。

只做通知／訂閱／管理；不含客服問答。回覆文案全部在 common/locales/*.json。
"""

from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ChatType
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from common import DEFAULT_TOPICS, SubscriptionStore, notify_topic, render_status_summary
from common.i18n import I18n, t
from common.intents import match_intent

log = logging.getLogger(__name__)

PLATFORM = "telegram"
_MENU_CMDS = ("subscribe", "status", "help", "lang")  # callback_data 格式 cmd:<name>，Telegram 限 64 bytes


def store_of(ctx: ContextTypes.DEFAULT_TYPE) -> SubscriptionStore:
    return ctx.application.bot_data["store"]


def i18n_of(ctx: ContextTypes.DEFAULT_TYPE) -> I18n:
    return ctx.application.bot_data.get("i18n") or I18n()


def lang_of(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str | None = None) -> str:
    """決定回覆語言：自動偵測關閉 -> 固定；否則使用者偏好／這句話／Telegram 的 language_code。"""
    user = getattr(update, "effective_user", None)
    return i18n_of(ctx).resolve(store_of(ctx), PLATFORM, update.effective_chat.id, text,
                                getattr(user, "language_code", None))


def is_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> bool:
    """白名單 chat_id 且必須是私訊，避免把群組 id 放進白名單後群內任何人都能下管理指令。"""
    chat = update.effective_chat
    return (
        chat is not None
        and chat.type == ChatType.PRIVATE
        and chat.id in ctx.application.bot_data.get("admin_chat_ids", frozenset())
    )


async def can_manage(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> bool:
    """私訊一律可；群組／頻道只有建立者與管理員可改訂閱與語言（與 Discord 的 manage_guild 對齊）。"""
    chat, user = update.effective_chat, getattr(update, "effective_user", None)
    if chat is None or chat.type == ChatType.PRIVATE:
        return chat is not None
    if user is None:
        return False
    try:
        member = await chat.get_member(user.id)
    except TelegramError:
        return False
    return member.status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR)


def topic_keyboard(store: SubscriptionStore, chat_id: int) -> InlineKeyboardMarkup:
    mine = {s.topic for s in store.list_subscriptions(PLATFORM, chat_id)}
    rows = [
        [InlineKeyboardButton(("✅ " if t_ in mine else "☐ ") + t_, callback_data=f"sub:{t_}")]
        for t_ in DEFAULT_TOPICS
    ]
    return InlineKeyboardMarkup(rows)


def menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    """主選單按鈕：訂閱／我的訂閱／說明／切換語言。"""
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(t(lang, "btn.subscribe"), callback_data="cmd:subscribe"),
        InlineKeyboardButton(t(lang, "btn.status"), callback_data="cmd:status"),
    ], [
        InlineKeyboardButton(t(lang, "btn.help"), callback_data="cmd:help"),
        InlineKeyboardButton(t(lang, "btn.lang"), callback_data="cmd:lang"),
    ]])


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    lang = lang_of(update, ctx)
    await update.effective_message.reply_text(t(lang, "tg.start"), reply_markup=menu_keyboard(lang))


async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(t(lang_of(update, ctx), "tg.help"))


async def subscribe(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    kb = topic_keyboard(store_of(ctx), update.effective_chat.id)
    await update.effective_message.reply_text(t(lang_of(update, ctx), "tg.pick_topics"), reply_markup=kb)


async def language(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/language [en|zh]：沒帶參數就切到另一種語言。"""
    arg = (ctx.args[0].lower() if ctx.args else "")
    target = "en" if arg.startswith("en") else "zh_TW" if arg.startswith("zh") else None
    await _switch(update, ctx, target)


async def _switch(update: Update, ctx: ContextTypes.DEFAULT_TYPE, target: str | None) -> None:
    if not await can_manage(update, ctx):
        await update.effective_message.reply_text(t(lang_of(update, ctx), "tg.admin_only"))
        return
    cfg = i18n_of(ctx)
    if target is None:
        target = "en" if lang_of(update, ctx) == "zh_TW" else "zh_TW"
    reply = cfg.switch(store_of(ctx), PLATFORM, update.effective_chat.id, target)
    lang = lang_of(update, ctx)
    await update.effective_message.reply_text(reply, reply_markup=menu_keyboard(lang))


async def on_toggle(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """inline keyboard 回呼：切換訂閱。callback_data 一律驗證，不信任客戶端。"""
    q = update.callback_query
    if update.effective_chat is None:  # inline 訊息的按鈕沒有聊天室，無法判斷訂閱對象
        await q.answer()
        return
    data = q.data or ""
    topic = data[4:] if data.startswith("sub:") else ""
    if topic not in DEFAULT_TOPICS:
        await q.answer(t(lang_of(update, ctx), "tg.bad_option"), show_alert=True)
        return
    if not await can_manage(update, ctx):
        await q.answer(t(lang_of(update, ctx), "tg.admin_only"), show_alert=True)
        return
    store, chat_id = store_of(ctx), update.effective_chat.id
    if not store.unsubscribe(PLATFORM, chat_id, topic):
        store.subscribe(PLATFORM, chat_id, topic)
    await q.answer()
    await q.edit_message_reply_markup(reply_markup=topic_keyboard(store, chat_id))


async def on_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """主選單按鈕回呼（cmd:<name>）：同樣驗證白名單。"""
    q = update.callback_query
    data = q.data or ""
    name = data[4:] if data.startswith("cmd:") else ""
    if name not in _MENU_CMDS:
        await q.answer(t(lang_of(update, ctx), "tg.bad_option"), show_alert=True)
        return
    await q.answer()
    await run_intent(update, ctx, "lang_toggle" if name == "lang" else name)


async def run_intent(update: Update, ctx: ContextTypes.DEFAULT_TYPE, intent: str,
                     topic: str | None = None, text: str | None = None, lang: str | None = None) -> None:
    """把一個已辨識的意圖交給原本的流程；文字訊息、按鈕、LLM 備援共用同一條路。"""
    if intent == "lang_en":
        return await _switch(update, ctx, "en")
    if intent == "lang_zh":
        return await _switch(update, ctx, "zh_TW")
    if intent == "lang_toggle":
        return await _switch(update, ctx, None)
    lang = lang or lang_of(update, ctx, text)
    store, chat_id, msg = store_of(ctx), update.effective_chat.id, update.effective_message
    if intent == "status":
        topics = [s.topic for s in store.list_subscriptions(PLATFORM, chat_id)]
        await msg.reply_text(render_status_summary(PLATFORM, str(chat_id), topics, lang))
    elif intent == "help":
        await msg.reply_text(t(lang, "tg.help"), reply_markup=menu_keyboard(lang))
    elif intent in ("subscribe", "unsubscribe") and topic:
        if intent == "subscribe":
            _, created = store.subscribe(PLATFORM, chat_id, topic)
            await msg.reply_text(t(lang, "common.subscribed" if created else "common.already", topic=topic))
        else:
            ok = store.unsubscribe(PLATFORM, chat_id, topic)
            await msg.reply_text(t(lang, "common.unsubscribed" if ok else "common.not_subscribed", topic=topic))
    elif intent in ("subscribe", "unsubscribe"):
        key = "tg.pick_topics" if intent == "subscribe" else "tg.pick_to_unsub"
        await msg.reply_text(t(lang, key), reply_markup=topic_keyboard(store, chat_id))


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """私訊文字：先走規則；規則失敗才（若店家開啟）問 LLM；仍不懂就給雙語提示與按鈕。"""
    text = (update.effective_message.text or "").strip()
    m = match_intent(text)
    if m:
        return await run_intent(update, ctx, m.intent, m.topic, text)
    lang = lang_of(update, ctx, text)
    llm = ctx.application.bot_data.get("llm")
    if llm:
        result = await llm.classify(str(update.effective_chat.id), text)
        if result:  # 模型只決定走哪個既有流程；回覆文字一律來自語言檔
            return await run_intent(update, ctx, result.intent, lang=result.lang)
    await update.effective_message.reply_text(t(lang, "unknown.hint"), reply_markup=menu_keyboard(lang))


async def status(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await run_intent(update, ctx, "status")


async def stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    lang = lang_of(update, ctx)
    if not is_admin(update, ctx):
        await update.effective_message.reply_text(t(lang, "tg.no_permission"))
        return
    n = store_of(ctx).count_subscriptions(PLATFORM)
    await update.effective_message.reply_text(t(lang, "tg.stats", count=n))


async def broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/broadcast <topic> <text>：只有白名單管理員可用。"""
    lang = lang_of(update, ctx)
    if not is_admin(update, ctx):
        await update.effective_message.reply_text(t(lang, "tg.no_permission"))
        return
    args = ctx.args or []
    if len(args) < 2 or args[0].lower() not in DEFAULT_TOPICS:
        await update.effective_message.reply_text(t(lang, "tg.broadcast_usage", topics="|".join(DEFAULT_TOPICS)))
        return
    ok, failed = await notify_topic(
        store_of(ctx), PLATFORM, args[0].lower(), " ".join(args[1:])[:4096], make_sender(ctx.bot, store_of(ctx))
    )
    await update.effective_message.reply_text(t(lang, "tg.broadcast_done", ok=ok, failed=failed))


def make_sender(bot, store: SubscriptionStore, delay: float = 0.05):
    """回傳 send(target, text)。被封鎖／聊天室不存在時自動移除訂閱；間隔 delay 秒避免觸發群發限速。"""
    import asyncio

    from telegram.error import Forbidden

    async def send(target: str, text: str) -> None:
        try:
            await bot.send_message(chat_id=int(target), text=text[:4096])
        except Forbidden:
            store.unsubscribe_all(PLATFORM, target)
            raise
        finally:
            await asyncio.sleep(delay)

    return send
