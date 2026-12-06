"""從 JSON 載入排程貼文與監控目標（見 jobs.example.json）。"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .monitor import MonitorConfig
from .scheduler import ScheduledPost

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
MAX_PATTERN_LEN = 200  # 限制長度降低惡意／失誤的 regex 風險（不等於完全防 ReDoS）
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
        tz = p.get("timezone", "Asia/Taipei")
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
            raise ValueError(f"post {p['id']}: 不認得的時區 {tz!r}（例：Asia/Taipei）") from exc
        posts.append(
            ScheduledPost(
                post_id=p["id"],
                topic=p.get("topic", "daily"),
                title=p["title"],
                body=p["body"],
                daily_hhmm=p.get("daily_hhmm"),
                interval_minutes=p.get("interval_minutes"),
                run_at=datetime.fromisoformat(p["run_at"]) if p.get("run_at") else None,
                timezone_name=tz,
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
            if len(pattern) > MAX_PATTERN_LEN:
                raise ValueError(f"monitor {m['id']}: price_pattern 超過 {MAX_PATTERN_LEN} 字")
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
    """讀取並驗證 jobs.json；任何問題都轉成說明「哪個檔、哪裡錯」的 ValueError（不噴 traceback）。"""
    try:
        return parse_jobs(json.loads(Path(path).read_text(encoding="utf-8")))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} 不是合法的 JSON（第 {exc.lineno} 行：{exc.msg}）。可對照 jobs.example.json 修正。") from exc
    except KeyError as exc:
        raise ValueError(f"{path} 缺少必填欄位 {exc}（貼文需要 id／title／body，監控需要 id／url）。") from exc
    except OSError as exc:
        raise ValueError(f"讀不到 {path}：{exc.strerror}") from exc
    except (re.error, OverflowError) as exc:
        raise ValueError(f"{path} 內的設定值無法使用（price_pattern 不是合法正規式，或 interval_minutes 數字過大）：{exc}") from exc
    except (TypeError, AttributeError) as exc:
        raise ValueError(f"{path} 格式不對（posts／monitors 應為物件陣列）。可對照 jobs.example.json。") from exc
