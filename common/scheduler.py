"""Deterministic schedule selection helpers for periodic broadcasts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


@dataclass
class ScheduledPost:
    """Definition of a scheduled broadcast item.

    Supported modes:
    - Daily at HH:MM (`daily_hhmm="09:00"`): fires once per calendar day at/after HH:MM.
    - Interval (`interval_minutes=60`): fires when `now - last_sent_at >= interval`.
    - One-shot (`run_at=datetime(...)`): fires once when `now >= run_at` and `last_sent_at is None`.
    """

    post_id: str
    topic: str
    title: str
    body: str
    daily_hhmm: str | None = None
    interval_minutes: int | None = None
    run_at: datetime | None = None
    timezone_name: str = "Asia/Taipei"
    enabled: bool = True
    last_sent_at: datetime | None = None

    def is_due(self, now: datetime) -> bool:
        """Return True if this post should be sent at `now`."""
        if not self.enabled:
            return False

        tz = ZoneInfo(self.timezone_name)
        local_now = now.astimezone(tz) if now.tzinfo else now.replace(tzinfo=tz)
        local_last = (
            self.last_sent_at.astimezone(tz)
            if self.last_sent_at and self.last_sent_at.tzinfo
            else (self.last_sent_at.replace(tzinfo=tz) if self.last_sent_at else None)
        )

        if self.daily_hhmm is not None:
            hour_str, minute_str = self.daily_hhmm.split(":", 1)
            target_today = local_now.replace(
                hour=int(hour_str),
                minute=int(minute_str),
                second=0,
                microsecond=0,
            )
            if local_now < target_today:
                return False
            if local_last is not None and local_last.date() == local_now.date():
                return False
            return True

        if self.interval_minutes is not None:
            if self.interval_minutes <= 0:
                raise ValueError("interval_minutes must be positive")
            if local_last is None:
                return True
            return (local_now - local_last) >= timedelta(minutes=self.interval_minutes)

        if self.run_at is not None:
            local_run_at = (
                self.run_at.astimezone(tz) if self.run_at.tzinfo else self.run_at.replace(tzinfo=tz)
            )
            if local_last is not None:
                return False
            return local_now >= local_run_at

        return False


def pick_due_posts(posts: list[ScheduledPost], now: datetime) -> list[ScheduledPost]:
    """Return all posts that are due to be dispatched at `now`."""
    return [post for post in posts if post.is_due(now)]
