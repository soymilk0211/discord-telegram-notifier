"""從 JSON 載入排程貼文與監控目標（見 jobs.example.json）。"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from .monitor import MonitorConfig
from .scheduler import ScheduledPost

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def parse_jobs(data: dict) -> tuple[list[ScheduledPost], list[MonitorConfig]]:
    posts: list[ScheduledPost] = []
    for p in data.get("posts", []):
        if not _ID.match(p.get("id", "")):
            raise ValueError(f"invalid post id: {p.get('id')!r}")
        modes = [k for k in ("daily_hhmm", "interval_minutes", "run_at") if p.get(k) is not None]
        if len(modes) != 1:
            raise ValueError(f"post {p['id']}: exactly one of daily_hhmm/interval_minutes/run_at required")
        if p.get("daily_hhmm") is not None and not _HHMM.match(p["daily_hhmm"]):
            raise ValueError(f"post {p['id']}: daily_hhmm must be HH:MM")
        if p.get("interval_minutes") is not None and int(p["interval_minutes"]) <= 0:
            raise ValueError(f"post {p['id']}: interval_minutes must be positive")
        posts.append(
            ScheduledPost(
                post_id=p["id"],
                topic=p.get("topic", "daily"),
                title=p["title"],
                body=p["body"],
                daily_hhmm=p.get("daily_hhmm"),
                interval_minutes=p.get("interval_minutes"),
                run_at=datetime.fromisoformat(p["run_at"]) if p.get("run_at") else None,
                timezone_name=p.get("timezone", "Asia/Taipei"),
                enabled=p.get("enabled", True),
            )
        )
    monitors: list[MonitorConfig] = []
    for m in data.get("monitors", []):
        if not _ID.match(m.get("id", "")):
            raise ValueError(f"invalid monitor id: {m.get('id')!r}")
        if not str(m.get("url", "")).lower().startswith(("http://", "https://")):
            raise ValueError(f"monitor {m['id']}: url must be http(s)")
        pattern = m.get("price_pattern")
        if pattern:
            re.compile(pattern)
        monitors.append(
            MonitorConfig(
                monitor_id=m["id"],
                label=m.get("label", m["id"]),
                url=m["url"],
                topic=m.get("topic", "site-updates"),
                element_id=m.get("element_id"),
                price_pattern=pattern,
                max_price=m.get("max_price"),
            )
        )
    return posts, monitors


def load_jobs(path: str | Path) -> tuple[list[ScheduledPost], list[MonitorConfig]]:
    return parse_jobs(json.loads(Path(path).read_text(encoding="utf-8")))
