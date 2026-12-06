"""排程貼文與監控結果的共用派送邏輯（Discord / Telegram 共用，send 由各平台注入）。"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Awaitable, Callable

from .monitor import MonitorConfig, MonitorDiff, PageMonitor
from .scheduler import ScheduledPost, pick_due_posts
from .storage import SubscriptionStore
from .templates import render_announcement, render_page_change, render_price_alert

log = logging.getLogger(__name__)

# send(target_id, text)：失敗請 raise；回傳值不使用
Sender = Callable[[str, str], Awaitable[None]]


async def notify_topic(
    store: SubscriptionStore,
    platform: str,
    topic: str,
    text: str,
    send: Sender,
    on_error: Callable[[str, Exception], Awaitable[None] | None] | None = None,
) -> tuple[int, int]:
    """送給某主題所有訂閱者。單一對象失敗不影響其他人。回傳 (成功, 失敗)。"""
    ok = failed = 0
    for target in store.get_subscribers_for_topic(platform, topic):
        try:
            await send(target, text)
            ok += 1
        except Exception as exc:  # noqa: BLE001 - 單一失敗不可中斷整批
            failed += 1
            log.warning("send to %s failed: %s", target, type(exc).__name__)
            if on_error is not None:
                res = on_error(target, exc)
                if asyncio.iscoroutine(res):
                    await res
    return ok, failed


async def dispatch_due_posts(
    store: SubscriptionStore,
    platform: str,
    posts: list[ScheduledPost],
    now: datetime,
    send: Sender,
    on_error=None,
) -> list[str]:
    """送出到期的排程貼文並記錄 last_sent。回傳已處理的 post_id。

    shortcut: 一旦嘗試送出就標記已送（即使部分對象失敗），避免失敗時每分鐘重送轟炸；
    需要補送機制時再升級為逐對象紀錄。
    """
    for post in posts:
        post.last_sent_at = store.get_last_sent(post.post_id)
    done: list[str] = []
    for post in pick_due_posts(posts, now):
        try:
            text = render_announcement(post.title, post.body, now)
            await notify_topic(store, platform, post.topic, text, send, on_error)
        except Exception as exc:  # noqa: BLE001 - 單一貼文壞掉不可讓整個排程停擺
            log.warning("post %s failed: %s", post.post_id, type(exc).__name__)
        store.set_last_sent(post.post_id, now)
        post.last_sent_at = now
        done.append(post.post_id)
    return done


def render_diff(config: MonitorConfig, diff: MonitorDiff) -> str:
    if config.price_pattern is not None:
        return render_price_alert(config.label, diff.old_value, diff.new_value or "", config.url, config.max_price)
    return render_page_change(config.label, config.url, diff.old_value, diff.new_value)


async def run_monitors(
    store: SubscriptionStore,
    platform: str,
    monitor: PageMonitor,
    configs: list[MonitorConfig],
    send: Sender,
    on_error=None,
) -> list[str]:
    """逐一檢查監控目標；有變動（或價格達門檻）才通知該主題。回傳有通知的 monitor_id。

    抓頁面是同步 httpx，丟到 thread 避免卡住 event loop。單一目標抓取失敗只記 log。
    """
    notified: list[str] = []
    for cfg in configs:
        pending: list[MonitorDiff] = []
        try:
            await asyncio.to_thread(monitor.check_and_notify, cfg, pending.append)
        except Exception as exc:  # noqa: BLE001
            log.warning("monitor %s failed: %s", cfg.monitor_id, type(exc).__name__)
            continue
        for diff in pending:
            await notify_topic(store, platform, cfg.topic, render_diff(cfg, diff), send, on_error)
            notified.append(cfg.monitor_id)
    return notified
