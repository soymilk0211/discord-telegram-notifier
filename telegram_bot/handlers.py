"""Telegram 指令處理（python-telegram-bot v21，async）。

只做通知／訂閱／管理；不含客服問答。
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from common import DEFAULT_TOPICS, SubscriptionStore, notify_topic, render_status_summary

PLATFORM = "telegram"
# callback_data 格式：sub:<topic>（Telegram 限 64 bytes）
HELP = (
    "指令：\n/start 開始\n/help 說明\n/subscribe 選擇要訂閱的主題\n/status 查看目前訂閱\n"
    "管理員：/broadcast <主題> <內容>、/stats"
)


def store_of(ctx: ContextTypes.DEFAULT_TYPE) -> SubscriptionStore:
    return ctx.application.bot_data["store"]


def is_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> bool:
    """白名單 chat_id 且必須是私訊，避免把群組 id 放進白名單後群內任何人都能下管理指令。"""
    chat = update.effective_chat
    return (
        chat is not None
        and chat.type == ChatType.PRIVATE
        and chat.id in ctx.application.bot_data.get("admin_chat_ids", frozenset())
    )


def topic_keyboard(store: SubscriptionStore, chat_id: int) -> InlineKeyboardMarkup:
    mine = {s.topic for s in store.list_subscriptions(PLATFORM, chat_id)}
    rows = [
        [InlineKeyboardButton(("✅ " if t in mine else "☐ ") + t, callback_data=f"sub:{t}")]
        for t in DEFAULT_TOPICS
    ]
    return InlineKeyboardMarkup(rows)


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("你好！這是通知機器人。\n" + HELP)


async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP)


async def subscribe(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    kb = topic_keyboard(store_of(ctx), update.effective_chat.id)
    await update.effective_message.reply_text("點選主題即可訂閱／取消：", reply_markup=kb)


async def on_toggle(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """inline keyboard 回呼：切換訂閱。callback_data 一律驗證，不信任客戶端。"""
    q = update.callback_query
    data = q.data or ""
    topic = data[4:] if data.startswith("sub:") else ""
    if topic not in DEFAULT_TOPICS:
        await q.answer("無效的選項", show_alert=True)
        return
    store, chat_id = store_of(ctx), update.effective_chat.id
    if not store.unsubscribe(PLATFORM, chat_id, topic):
        store.subscribe(PLATFORM, chat_id, topic)
    await q.answer()
    await q.edit_message_reply_markup(reply_markup=topic_keyboard(store, chat_id))


async def status(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    topics = [s.topic for s in store_of(ctx).list_subscriptions(PLATFORM, chat_id)]
    await update.effective_message.reply_text(render_status_summary(PLATFORM, str(chat_id), topics))


async def stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, ctx):
        await update.effective_message.reply_text("沒有權限。")
        return
    n = store_of(ctx).count_subscriptions(PLATFORM)
    await update.effective_message.reply_text(f"Telegram 訂閱總數：{n}")


async def broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """/broadcast <topic> <text>：只有白名單管理員可用。"""
    if not is_admin(update, ctx):
        await update.effective_message.reply_text("沒有權限。")
        return
    args = ctx.args or []
    if len(args) < 2 or args[0].lower() not in DEFAULT_TOPICS:
        await update.effective_message.reply_text(f"用法：/broadcast <{'|'.join(DEFAULT_TOPICS)}> <內容>")
        return
    ok, failed = await notify_topic(
        store_of(ctx), PLATFORM, args[0].lower(), " ".join(args[1:])[:4096], make_sender(ctx.bot, store_of(ctx))
    )
    await update.effective_message.reply_text(f"已送出：成功 {ok}、失敗 {failed}")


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
