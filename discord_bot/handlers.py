"""Discord 指令的純邏輯（不依賴 discord.py，方便測試）。回傳要回覆的文字；文案在 common/locales/*.json。"""

from __future__ import annotations

from common import DEFAULT_TOPICS, SubscriptionStore, render_status_summary
from common.i18n import I18n, t

PLATFORM = "discord"


def _unknown(lang: str | None) -> str:
    return t(lang, "common.unknown_topic", topics=t(lang, "topics.sep").join(DEFAULT_TOPICS))


def ping(lang: str | None = None) -> str:
    return t(lang, "common.ping")


def help_text(lang: str | None = None) -> str:
    return t(lang, "dc.help")


def subscribe(store: SubscriptionStore, channel_id: int, topic: str, lang: str | None = None) -> str:
    topic = topic.strip().lower()
    if topic not in DEFAULT_TOPICS:  # 白名單主題，避免使用者塞任意字串進資料庫
        return _unknown(lang)
    _, created = store.subscribe(PLATFORM, channel_id, topic)
    return t(lang, "common.subscribed" if created else "common.already", topic=topic)


def unsubscribe(store: SubscriptionStore, channel_id: int, topic: str, lang: str | None = None) -> str:
    topic = topic.strip().lower()
    if topic not in DEFAULT_TOPICS:
        return _unknown(lang)
    ok = store.unsubscribe(PLATFORM, channel_id, topic)
    return t(lang, "common.unsubscribed" if ok else "common.not_subscribed", topic=topic)


def status(store: SubscriptionStore, channel_id: int, lang: str | None = None) -> str:
    topics = [s.topic for s in store.list_subscriptions(PLATFORM, channel_id)]
    return render_status_summary(PLATFORM, str(channel_id), topics, lang)


def set_language(i18n: I18n, store: SubscriptionStore, user_id: int, lang: str) -> str:
    return i18n.switch(store, PLATFORM, user_id, lang)
