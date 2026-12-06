"""只用 Webhook URL 推訊息的小工具（不需要建 bot）。

用法：DISCORD_WEBHOOK_URL=... python -m discord_bot.webhook "訊息"
"""

from __future__ import annotations

import sys
import time
from urllib.parse import urlparse

import httpx

from common import get_env, load_env

_HOSTS = {"discord.com", "discordapp.com", "canary.discord.com", "ptb.discord.com"}


def validate_webhook_url(url: str, *, allow_any_host: bool = False) -> str:
    """只接受 https://discord.com/api/webhooks/... ；allow_any_host 僅供本機假伺服器測試。"""
    u = urlparse(url)
    if not allow_any_host:
        if u.scheme != "https" or u.hostname not in _HOSTS or not u.path.startswith("/api/webhooks/"):
            raise ValueError("not a Discord webhook URL")
    return url


def send_webhook(
    url: str,
    content: str | None = None,
    embeds: list[dict] | None = None,
    *,
    username: str | None = None,
    client: httpx.Client | None = None,
    allow_any_host: bool = False,
    max_retries: int = 3,
) -> bool:
    """送出訊息；遇 429 依 retry_after 重試。成功回 True，否則 raise。

    allowed_mentions.parse=[] 讓內容裡的 @everyone / @here 不會真的提及人。
    """
    validate_webhook_url(url, allow_any_host=allow_any_host)
    if not content and not embeds:
        raise ValueError("content or embeds required")
    payload: dict = {"allowed_mentions": {"parse": []}}
    if content:
        payload["content"] = content[:2000]  # Discord 單則上限 2000 字
    if embeds:
        payload["embeds"] = embeds[:10]
    if username:
        payload["username"] = username[:80]
    own = client is None
    client = client or httpx.Client(timeout=15)
    try:
        for _ in range(max_retries + 1):
            r = client.post(url, json=payload)
            if r.status_code == 429:
                try:
                    wait = float(r.json().get("retry_after", 1))
                except (ValueError, KeyError):
                    wait = 1.0
                time.sleep(min(wait, 30))
                continue
            r.raise_for_status()
            return True
        raise RuntimeError("webhook rate limited, retries exhausted")
    finally:
        if own:
            client.close()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    load_env()
    url = get_env("DISCORD_WEBHOOK_URL")
    if not url or not argv:
        print("用法：設定 DISCORD_WEBHOOK_URL 後執行 python -m discord_bot.webhook \"訊息\"", file=sys.stderr)
        return 2
    send_webhook(url, " ".join(argv))
    print("sent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
