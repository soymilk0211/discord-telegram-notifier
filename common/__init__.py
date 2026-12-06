"""Shared utilities for Discord and Telegram notification bots."""

from .config import get_env, load_env, parse_int_set
from .dispatch import dispatch_due_posts, notify_topic, run_monitors
from .i18n import I18n, detect_lang, normalize_lang, t
from .intents import match_intent
from .jobs import load_jobs, parse_jobs
from .llm_fallback import LLMConfig, LLMFallback
from .monitor import MonitorConfig, MonitorDiff, PageMonitor, extract_price, extract_text
from .scheduler import ScheduledPost, pick_due_posts
from .storage import MonitorSnapshot, Subscription, SubscriptionStore
from .templates import (
    DEFAULT_TOPICS,
    build_discord_embed,
    render_announcement,
    render_page_change,
    render_price_alert,
    render_signal_alert,
    render_status_summary,
)

__all__ = [
    "dispatch_due_posts",
    "load_jobs",
    "notify_topic",
    "parse_jobs",
    "run_monitors",
    "DEFAULT_TOPICS",
    "I18n",
    "LLMConfig",
    "LLMFallback",
    "MonitorConfig",
    "MonitorDiff",
    "MonitorSnapshot",
    "PageMonitor",
    "ScheduledPost",
    "Subscription",
    "SubscriptionStore",
    "build_discord_embed",
    "detect_lang",
    "extract_price",
    "extract_text",
    "get_env",
    "load_env",
    "match_intent",
    "normalize_lang",
    "t",
    "parse_int_set",
    "pick_due_posts",
    "render_announcement",
    "render_page_change",
    "render_price_alert",
    "render_signal_alert",
    "render_status_summary",
]
