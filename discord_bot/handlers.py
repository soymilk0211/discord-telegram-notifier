"""Discord 指令的純邏輯（不依賴 discord.py，方便測試）。回傳要回覆的文字。"""

from __future__ import annotations

from common import DEFAULT_TOPICS, SubscriptionStore, render_status_summary

PLATFORM = "discord"


def ping() -> str:
    return "pong"


def subscribe(store: SubscriptionStore, channel_id: int, topic: str) -> str:
    topic = topic.strip().lower()
    if topic not in DEFAULT_TOPICS:  # 白名單主題，避免使用者塞任意字串進資料庫
        return f"未知主題：可用主題為 {', '.join(DEFAULT_TOPICS)}"
    _, created = store.subscribe(PLATFORM, channel_id, topic)
    return f"已訂閱「{topic}」" if created else f"本頻道已訂閱過「{topic}」"


def unsubscribe(store: SubscriptionStore, channel_id: int, topic: str) -> str:
    topic = topic.strip().lower()
    if topic not in DEFAULT_TOPICS:
        return f"未知主題：可用主題為 {', '.join(DEFAULT_TOPICS)}"
    return f"已取消訂閱「{topic}」" if store.unsubscribe(PLATFORM, channel_id, topic) else f"本頻道未訂閱「{topic}」"


def status(store: SubscriptionStore, channel_id: int) -> str:
    topics = [s.topic for s in store.list_subscriptions(PLATFORM, channel_id)]
    return render_status_summary(PLATFORM, str(channel_id), topics)
