"""只用 Webhook URL 推訊息的小工具（不需要建 bot）。

用法：DISCORD_WEBHOOK_URL=... python -m discord_bot.webhook "訊息"
"""

from __future__ import annotations

import re
import sys
import time
from urllib.parse import urlparse

import httpx

from common import get_env, load_env

_PATH = re.compile(r"^/api/webhooks/\d+/[A-Za-z0-9_-]+$")
_HOSTS = {"discord.com", "discordapp.com", "canary.discord.com", "ptb.discord.com"}


def validate_webhook_url(url: str, *, allow_any_host: bool = False) -> str:
    """只接受 https://discord.com/api/webhooks/... ；allow_any_host 僅供本機假伺服器測試。"""
    u = urlparse(url)
    if not allow_any_host:
        if (u.scheme != "https" or u.hostname not in _HOSTS or u.query or u.fragment
                or not _PATH.match(u.path)):
            raise ValueError("不是合法的 Discord Webhook 網址（應為 https://discord.com/api/webhooks/<id>/<token>）")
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
                except (ValueError, KeyError, AttributeError, TypeError):
                    wait = 1.0
                time.sleep(min(wait, 30))
                continue
            if r.is_error or r.is_redirect:  # 不用 raise_for_status：它的訊息會帶出含 token 的完整網址
                raise httpx.HTTPError(f"Discord Webhook 回應 HTTP {r.status_code}")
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
    try:
        send_webhook(url, " ".join(argv))
    except ValueError as exc:
        print(f"Webhook 網址或內容有問題：{exc}", file=sys.stderr)
        return 2
    except (httpx.HTTPError, RuntimeError) as exc:
        print(f"送出失敗（{type(exc).__name__}）。請確認 Webhook 沒被刪除、網路正常。", file=sys.stderr)
        return 1
    print("已送出")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
