"""Message formatting templates for Discord and Telegram notifications."""

from __future__ import annotations

from datetime import datetime
from typing import Any

DEFAULT_TOPICS: tuple[str, ...] = ("daily", "price-alert", "site-updates", "market-signal")

SIGNAL_DISCLAIMER = "※ 僅供資訊通知參考，不構成任何投資建議，亦不保證獲利。"


def render_announcement(title: str, body: str, timestamp: datetime | None = None) -> str:
    """Format a scheduled announcement message."""
    lines = [f"[公告] {title}", body.strip()]
    if timestamp is not None:
        lines.append(f"時間：{timestamp.strftime('%Y-%m-%d %H:%M')}")
    return "\n".join(lines)


def render_price_alert(
    item_name: str,
    old_price: str | None,
    new_price: str,
    url: str,
    threshold: float | None = None,
) -> str:
    """Format a price change / threshold alert message."""
    lines = [f"[價格變動通知] {item_name}"]
    if old_price is not None:
        lines.append(f"價格：{old_price} -> {new_price}")
    else:
        lines.append(f"目前價格：{new_price}")
    if threshold is not None:
        lines.append(f"設定門檻：{threshold:g}")
    lines.append(f"來源：{url}")
    return "\n".join(lines)


def render_page_change(
    label: str,
    url: str,
    old_summary: str | None,
    new_summary: str | None,
) -> str:
    """Format a website content change notification."""
    lines = [f"[網站更新通知] {label}"]
    if old_summary is not None and new_summary is not None:
        lines.append(f"前次內容：{old_summary}")
        lines.append(f"最新內容：{new_summary}")
    elif new_summary is not None:
        lines.append(f"偵測內容：{new_summary}")
    else:
        lines.append("頁面內容雜湊值已變更。")
    lines.append(f"連結：{url}")
    return "\n".join(lines)


def render_signal_alert(
    symbol: str,
    trigger_rule: str,
    current_value: str,
    disclaimer: str = SIGNAL_DISCLAIMER,
) -> str:
    """Format a market/financial signal alert with a mandatory disclaimer line."""
    return "\n".join(
        [
            f"[訊號通知] {symbol}",
            f"觸發條件：{trigger_rule}",
            f"目前數值：{current_value}",
            disclaimer,
        ]
    )


def render_status_summary(platform: str, target_id: str, topics: list[str]) -> str:
    """Format a subscription status reply."""
    if topics:
        topic_list = ", ".join(topics)
        return f"[{platform.upper()}] 目標 {target_id} 目前訂閱主題：{topic_list}（共 {len(topics)} 項）"
    return f"[{platform.upper()}] 目標 {target_id} 目前尚未訂閱任何主題。"


def build_discord_embed(
    title: str,
    description: str,
    *,
    color: int = 0x2B82CB,
    url: str | None = None,
    fields: list[tuple[str, str, bool]] | None = None,
    footer: str | None = None,
) -> dict[str, Any]:
    """Build a Discord webhook / bot embed payload dict."""
    embed: dict[str, Any] = {
        "title": title[:256],
        "description": description[:4096],
        "color": color,
    }
    if url:
        embed["url"] = url
    if fields:
        embed["fields"] = [
            {"name": name[:256], "value": value[:1024], "inline": inline}
            for name, value, inline in fields[:25]
        ]
    if footer:
        embed["footer"] = {"text": footer[:2048]}
    return embed
