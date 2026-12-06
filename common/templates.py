"""Message formatting templates for Discord and Telegram notifications."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .i18n import I18n, t

DEFAULT_TOPICS: tuple[str, ...] = ("daily", "price-alert", "site-updates", "market-signal")


def _lang(lang: str | None) -> str:
    return lang or I18n.from_env().default_lang


def render_announcement(title: str, body: str, timestamp: datetime | None = None, lang: str | None = None) -> str:
    """Format a scheduled announcement message."""
    lang = _lang(lang)
    lines = [t(lang, "announcement.title", title=title), body.strip()]
    if timestamp is not None:
        lines.append(t(lang, "announcement.time", time=timestamp.strftime(t(lang, "fmt.datetime"))))
    return "\n".join(lines)


def render_price_alert(
    item_name: str,
    old_price: str | None,
    new_price: str,
    url: str,
    threshold: float | None = None,
    lang: str | None = None,
) -> str:
    """Format a price change / threshold alert message."""
    lang = _lang(lang)
    lines = [t(lang, "price.title", item=item_name)]
    if old_price is not None:
        lines.append(t(lang, "price.change", old=old_price, new=new_price))
    else:
        lines.append(t(lang, "price.now", new=new_price))
    if threshold is not None:
        lines.append(t(lang, "price.threshold", threshold=f"{threshold:g}"))
    lines.append(t(lang, "price.source", url=url))
    return "\n".join(lines)


def render_page_change(
    label: str,
    url: str,
    old_summary: str | None,
    new_summary: str | None,
    lang: str | None = None,
) -> str:
    """Format a website content change notification."""
    lang = _lang(lang)
    lines = [t(lang, "page.title", label=label)]
    if old_summary is not None and new_summary is not None:
        lines.append(t(lang, "page.old", old=old_summary))
        lines.append(t(lang, "page.new", new=new_summary))
    elif new_summary is not None:
        lines.append(t(lang, "page.detected", new=new_summary))
    else:
        lines.append(t(lang, "page.hash"))
    lines.append(t(lang, "page.link", url=url))
    return "\n".join(lines)


def render_signal_alert(
    symbol: str,
    trigger_rule: str,
    current_value: str,
    disclaimer: str | None = None,
    lang: str | None = None,
) -> str:
    """Format a market/financial signal alert with a mandatory disclaimer line."""
    lang = _lang(lang)
    return "\n".join(
        [
            t(lang, "signal.title", symbol=symbol),
            t(lang, "signal.rule", rule=trigger_rule),
            t(lang, "signal.value", value=current_value),
            disclaimer or t(lang, "signal.disclaimer"),
        ]
    )


def render_status_summary(platform: str, target_id: str, topics: list[str], lang: str | None = None) -> str:
    """Format a subscription status reply."""
    lang = _lang(lang)
    if topics:
        return t(lang, "status.some", platform=platform.upper(), target=target_id,
                 topics=t(lang, "topics.sep").join(topics), count=len(topics))
    return t(lang, "status.none", platform=platform.upper(), target=target_id)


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
