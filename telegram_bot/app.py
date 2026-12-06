"""組裝 Application：指令、排程（JobQueue）、polling / webhook 兩種模式。"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from common import (
    PageMonitor, SubscriptionStore, dispatch_due_posts, get_env, load_env, load_jobs,
    parse_int_set, run_monitors,
)

from . import handlers as h

log = logging.getLogger(__name__)


def build_application(token: str, store: SubscriptionStore, admin_chat_ids=frozenset(), posts=(), monitors=()) -> Application:
    app = Application.builder().token(token).build()
    app.bot_data.update(store=store, admin_chat_ids=frozenset(admin_chat_ids), posts=list(posts), monitors=list(monitors))
    app.bot_data["monitor"] = PageMonitor(store)
    for name, fn in (("start", h.start), ("help", h.help_cmd), ("subscribe", h.subscribe),
                     ("status", h.status), ("stats", h.stats), ("broadcast", h.broadcast)):
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(h.on_toggle, pattern=r"^sub:"))
    app.job_queue.run_repeating(post_job, interval=60, first=5, name="posts")
    if monitors:
        app.job_queue.run_repeating(monitor_job, interval=300, first=10, name="monitors")
    return app


async def post_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    d = ctx.application.bot_data
    await dispatch_due_posts(d["store"], h.PLATFORM, d["posts"], datetime.now(timezone.utc), h.make_sender(ctx.bot, d["store"]))


async def monitor_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    d = ctx.application.bot_data
    await run_monitors(d["store"], h.PLATFORM, d["monitor"], d["monitors"], h.make_sender(ctx.bot, d["store"]))


def run(app: Application, mode: str, *, webhook_url: str = "", listen: str = "0.0.0.0", port: int = 8443, secret: str = "") -> None:
    if mode == "polling":
        app.run_polling()
    elif mode == "webhook":
        if not webhook_url.startswith("https://") or not secret:
            raise SystemExit("webhook 模式需要 https 的 TELEGRAM_WEBHOOK_URL 與 TELEGRAM_WEBHOOK_SECRET")
        # secret_token 讓 PTB 驗證 X-Telegram-Bot-Api-Secret-Token，擋掉偽造請求
        app.run_webhook(listen=listen, port=port, url_path=urlparse(webhook_url).path.lstrip("/"),
                        webhook_url=webhook_url, secret_token=secret)
    else:
        raise SystemExit("TELEGRAM_MODE 只能是 polling 或 webhook")


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    load_env()
    token = get_env("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("請先設定 TELEGRAM_BOT_TOKEN（見 .env.example）")
    jobs = Path(get_env("BOT_JOBS_FILE", "jobs.json"))
    posts, monitors = load_jobs(jobs) if jobs.is_file() else ([], [])
    app = build_application(token, SubscriptionStore(get_env("BOT_DB_PATH", "./data/bots.db")),
                            parse_int_set(get_env("TELEGRAM_ADMIN_CHAT_IDS")), posts, monitors)
    run(app, get_env("TELEGRAM_MODE", "polling"), webhook_url=get_env("TELEGRAM_WEBHOOK_URL"),
        listen=get_env("TELEGRAM_WEBHOOK_LISTEN", "0.0.0.0"), port=int(get_env("TELEGRAM_WEBHOOK_PORT", "8443")),
        secret=get_env("TELEGRAM_WEBHOOK_SECRET"))


if __name__ == "__main__":
    main()
