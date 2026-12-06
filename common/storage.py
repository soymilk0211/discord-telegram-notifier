"""SQLite storage for subscriptions and page-monitor snapshots."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Subscription:
    """A single channel/chat subscription to a notification topic."""

    id: int
    platform: str
    target_id: str
    topic: str
    created_at: str
    metadata: dict[str, Any]


@dataclass(frozen=True)
class MonitorSnapshot:
    """Last observed state of a monitored web page or price target."""

    monitor_id: str
    url: str
    content_hash: str
    extracted_value: str | None
    checked_at: str


class SubscriptionStore:
    """SQLite-backed store for bot subscriptions and monitor snapshots.

    Supports both file paths and ':memory:' for testing.
    """

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = str(db_path)
        self._shared_conn: sqlite3.Connection | None = None
        if self._db_path == ":memory:":
            self._shared_conn = self._open_connection()
        else:
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _open_connection(self) -> sqlite3.Connection:
        # check_same_thread=False：監控會在 asyncio.to_thread 內存取；檔案 DB 每次呼叫各開新連線，記憶體 DB 僅供測試／demo
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _connect(self) -> sqlite3.Connection:
        if self._shared_conn is not None:
            return self._shared_conn
        return self._open_connection()

    def _release(self, conn: sqlite3.Connection) -> None:
        if self._shared_conn is None:
            conn.close()

    def close(self) -> None:
        """Close the in-memory connection if held open."""
        if self._shared_conn is not None:
            self._shared_conn.close()
            self._shared_conn = None

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS subscriptions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        platform TEXT NOT NULL,
                        target_id TEXT NOT NULL,
                        topic TEXT NOT NULL,
                        metadata_json TEXT NOT NULL DEFAULT '{}',
                        created_at TEXT NOT NULL,
                        UNIQUE(platform, target_id, topic)
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_subscriptions_platform_topic
                    ON subscriptions (platform, topic)
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS monitor_snapshots (
                        monitor_id TEXT PRIMARY KEY,
                        url TEXT NOT NULL,
                        content_hash TEXT NOT NULL,
                        extracted_value TEXT,
                        checked_at TEXT NOT NULL
                    )
                    """
                )
                # 每位使用者的語言偏好；explicit=1 表示使用者自己切換過（自動偵測不會覆蓋）
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS user_prefs (
                        platform TEXT NOT NULL,
                        user_id TEXT NOT NULL,
                        lang TEXT NOT NULL,
                        explicit INTEGER NOT NULL DEFAULT 0,
                        PRIMARY KEY (platform, user_id)
                    )
                    """
                )
                # 排程貼文的「上次送出時間」，重啟後才不會重複發每日公告
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS post_state (
                        post_id TEXT PRIMARY KEY,
                        last_sent_at TEXT NOT NULL
                    )
                    """
                )
        finally:
            self._release(conn)

    @staticmethod
    def _normalize_topic(topic: str) -> str:
        cleaned = topic.strip().lower()
        if not cleaned:
            raise ValueError("topic must not be empty")
        return cleaned

    @staticmethod
    def _row_to_subscription(row: sqlite3.Row) -> Subscription:
        return Subscription(
            id=int(row["id"]),
            platform=str(row["platform"]),
            target_id=str(row["target_id"]),
            topic=str(row["topic"]),
            created_at=str(row["created_at"]),
            metadata=json.loads(row["metadata_json"] or "{}"),
        )

    def subscribe(
        self,
        platform: str,
        target_id: str | int,
        topic: str,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[Subscription, bool]:
        """Add or update a subscription.

        Returns (subscription, created) where created is True for a new record.
        """
        plat = platform.strip().lower()
        tid = str(target_id).strip()
        if not plat or not tid:
            raise ValueError("platform and target_id must not be empty")
        norm_topic = self._normalize_topic(topic)
        meta_json = json.dumps(metadata or {}, ensure_ascii=False)
        now = _utc_now_iso()

        conn = self._connect()
        try:
            with conn:
                existing = conn.execute(
                    """
                    SELECT id, platform, target_id, topic, metadata_json, created_at
                    FROM subscriptions
                    WHERE platform = ? AND target_id = ? AND topic = ?
                    """,
                    (plat, tid, norm_topic),
                ).fetchone()
                if existing is not None:
                    if metadata is not None:
                        conn.execute(
                            """
                            UPDATE subscriptions
                            SET metadata_json = ?
                            WHERE id = ?
                            """,
                            (meta_json, existing["id"]),
                        )
                    updated = conn.execute(
                        """
                        SELECT id, platform, target_id, topic, metadata_json, created_at
                        FROM subscriptions
                        WHERE id = ?
                        """,
                        (existing["id"],),
                    ).fetchone()
                    return self._row_to_subscription(updated), False

                cur = conn.execute(
                    """
                    INSERT INTO subscriptions (platform, target_id, topic, metadata_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (plat, tid, norm_topic, meta_json, now),
                )
                created_row = conn.execute(
                    """
                    SELECT id, platform, target_id, topic, metadata_json, created_at
                    FROM subscriptions
                    WHERE id = ?
                    """,
                    (cur.lastrowid,),
                ).fetchone()
                return self._row_to_subscription(created_row), True
        finally:
            self._release(conn)

    def unsubscribe(self, platform: str, target_id: str | int, topic: str) -> bool:
        """Remove a subscription. Returns True if a record was deleted."""
        plat = platform.strip().lower()
        tid = str(target_id).strip()
        norm_topic = self._normalize_topic(topic)

        conn = self._connect()
        try:
            with conn:
                cur = conn.execute(
                    """
                    DELETE FROM subscriptions
                    WHERE platform = ? AND target_id = ? AND topic = ?
                    """,
                    (plat, tid, norm_topic),
                )
                return cur.rowcount > 0
        finally:
            self._release(conn)

    def list_subscriptions(
        self,
        platform: str | None = None,
        target_id: str | int | None = None,
        topic: str | None = None,
    ) -> list[Subscription]:
        """List subscriptions filtered by optional platform, target_id, and topic."""
        clauses: list[str] = []
        params: list[Any] = []
        if platform is not None:
            clauses.append("platform = ?")
            params.append(platform.strip().lower())
        if target_id is not None:
            clauses.append("target_id = ?")
            params.append(str(target_id).strip())
        if topic is not None:
            clauses.append("topic = ?")
            params.append(self._normalize_topic(topic))

        sql = "SELECT id, platform, target_id, topic, metadata_json, created_at FROM subscriptions"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id ASC"

        conn = self._connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_subscription(r) for r in rows]
        finally:
            self._release(conn)

    def get_subscribers_for_topic(self, platform: str, topic: str) -> list[str]:
        """Return target_ids subscribed to a given platform and topic."""
        subs = self.list_subscriptions(platform=platform, topic=topic)
        return [s.target_id for s in subs]

    def count_subscriptions(self, platform: str | None = None) -> int:
        """Count total subscriptions, optionally filtered by platform."""
        conn = self._connect()
        try:
            if platform is None:
                row = conn.execute("SELECT COUNT(*) AS cnt FROM subscriptions").fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM subscriptions WHERE platform = ?",
                    (platform.strip().lower(),),
                ).fetchone()
            return int(row["cnt"])
        finally:
            self._release(conn)

    def get_monitor_snapshot(self, monitor_id: str) -> MonitorSnapshot | None:
        """Fetch the last saved snapshot for a monitor_id."""
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT monitor_id, url, content_hash, extracted_value, checked_at
                FROM monitor_snapshots
                WHERE monitor_id = ?
                """,
                (monitor_id,),
            ).fetchone()
            if row is None:
                return None
            return MonitorSnapshot(
                monitor_id=str(row["monitor_id"]),
                url=str(row["url"]),
                content_hash=str(row["content_hash"]),
                extracted_value=row["extracted_value"],
                checked_at=str(row["checked_at"]),
            )
        finally:
            self._release(conn)

    def save_monitor_snapshot(
        self,
        monitor_id: str,
        url: str,
        content_hash: str,
        extracted_value: str | None = None,
        checked_at: str | None = None,
    ) -> MonitorSnapshot:
        """Insert or update a monitor snapshot."""
        ts = checked_at or _utc_now_iso()
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO monitor_snapshots (monitor_id, url, content_hash, extracted_value, checked_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(monitor_id) DO UPDATE SET
                        url = excluded.url,
                        content_hash = excluded.content_hash,
                        extracted_value = excluded.extracted_value,
                        checked_at = excluded.checked_at
                    """,
                    (monitor_id, url, content_hash, extracted_value, ts),
                )
        finally:
            self._release(conn)
        return MonitorSnapshot(
            monitor_id=monitor_id,
            url=url,
            content_hash=content_hash,
            extracted_value=extracted_value,
            checked_at=ts,
        )

    def unsubscribe_all(self, platform: str, target_id: str | int) -> int:
        """Remove every subscription of one target (e.g. user blocked the bot). Returns rows deleted."""
        conn = self._connect()
        try:
            with conn:
                cur = conn.execute(
                    "DELETE FROM subscriptions WHERE platform = ? AND target_id = ?",
                    (platform.strip().lower(), str(target_id).strip()),
                )
                return cur.rowcount
        finally:
            self._release(conn)

    def get_last_sent(self, post_id: str) -> datetime | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT last_sent_at FROM post_state WHERE post_id = ?", (post_id,)
            ).fetchone()
            return datetime.fromisoformat(row["last_sent_at"]) if row else None
        finally:
            self._release(conn)

    def set_last_sent(self, post_id: str, when: datetime) -> None:
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO post_state (post_id, last_sent_at) VALUES (?, ?)
                    ON CONFLICT(post_id) DO UPDATE SET last_sent_at = excluded.last_sent_at
                    """,
                    (post_id, when.isoformat()),
                )
        finally:
            self._release(conn)

    def get_lang_pref(self, platform: str, user_id: str | int) -> tuple[str, bool] | None:
        """回傳 (lang, explicit)；沒有紀錄回 None。"""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT lang, explicit FROM user_prefs WHERE platform = ? AND user_id = ?",
                (platform, str(user_id)),
            ).fetchone()
        finally:
            self._release(conn)
        return (row["lang"], bool(row["explicit"])) if row else None

    def set_lang_pref(self, platform: str, user_id: str | int, lang: str, explicit: bool) -> None:
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    "INSERT INTO user_prefs (platform, user_id, lang, explicit) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(platform, user_id) DO UPDATE SET lang = excluded.lang, explicit = excluded.explicit",
                    (platform, str(user_id), lang, int(explicit)),
                )
        finally:
            self._release(conn)
