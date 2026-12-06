"""組裝 Application：指令、排程（JobQueue）、polling / webhook 兩種模式。"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from telegram.error import InvalidToken
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from common import (
    I18n, LLMConfig, LLMFallback, PageMonitor, SubscriptionStore, dispatch_due_posts, get_env, load_env, load_jobs,
    parse_int_set, run_monitors,
)

from . import handlers as h

log = logging.getLogger(__name__)
_EXAMPLE_ADMIN_IDS = frozenset({100000001, 100000002})  # 舊版 .env.example 的佔位值，可能是真人帳號


def build_application(token: str, store: SubscriptionStore, admin_chat_ids=frozenset(), posts=(), monitors=(),
                      i18n: I18n | None = None, llm: LLMFallback | None = None) -> Application:
    app = Application.builder().token(token).concurrent_updates(True).build()  # 一則慢處理（如 LLM）不卡住其他人
    app.bot_data.update(store=store, admin_chat_ids=frozenset(admin_chat_ids), posts=list(posts), monitors=list(monitors))
    app.bot_data.update(monitor=PageMonitor(store), i18n=i18n or I18n(), llm=llm)
    for name, fn in (("start", h.start), ("help", h.help_cmd), ("subscribe", h.subscribe),
                     ("status", h.status), ("language", h.language), ("stats", h.stats), ("broadcast", h.broadcast)):
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(h.on_toggle, pattern=r"^sub:"))
    app.add_handler(CallbackQueryHandler(h.on_menu, pattern=r"^cmd:"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, h.on_text))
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


def run(app: Application, mode: str, *, webhook_url: str = "", listen: str = "127.0.0.1", port: int = 8443, secret: str = "") -> None:
    if mode == "polling":
        app.run_polling()
    elif mode == "webhook":
        u = urlparse(webhook_url)
        if u.scheme != "https" or not u.hostname or u.query or u.fragment:
            raise SystemExit("webhook 模式需要 https 的 TELEGRAM_WEBHOOK_URL（不含 ? 或 #），例：https://你的網域/telegram/webhook")
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", secret) or "your" in secret.lower():
            raise SystemExit("TELEGRAM_WEBHOOK_SECRET 必須是 32–256 字元的隨機字串（英數、底線、連字號），不能沿用範例值。"
                             "產生方式：python3 -c \"import secrets;print(secrets.token_urlsafe(32))\"")
        # secret_token 讓 PTB 驗證 X-Telegram-Bot-Api-Secret-Token，擋掉偽造請求
        app.run_webhook(listen=listen, port=port, url_path=urlparse(webhook_url).path.lstrip("/"),
                        webhook_url=webhook_url, secret_token=secret)
    else:
        raise SystemExit("TELEGRAM_MODE 只能是 polling 或 webhook")


def setup_logging() -> None:
    """INFO 等級的 httpx 會把含 bot token 的請求網址寫進 log，所以把它們壓到 WARNING。"""
    logging.basicConfig(level=logging.INFO)
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


def main() -> None:
    setup_logging()
    load_env()
    token = get_env("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("請先設定 TELEGRAM_BOT_TOKEN（見 .env.example）")
    jobs = Path(get_env("BOT_JOBS_FILE", "jobs.json"))
    try:
        posts, monitors = load_jobs(jobs) if jobs.is_file() else ([], [])
        llm_cfg = LLMConfig.from_env()
        llm_cfg.check()
        admins = parse_int_set(get_env("TELEGRAM_ADMIN_CHAT_IDS"))
        if admins & _EXAMPLE_ADMIN_IDS:
            raise ValueError("TELEGRAM_ADMIN_CHAT_IDS 還是範例值，請改成你自己的 chat id（可傳訊息給 @userinfobot 查詢），或留空")
        port = int(get_env("TELEGRAM_WEBHOOK_PORT", "8443"))
    except ValueError as exc:
        raise SystemExit(f"設定有誤：{exc}") from exc
    app = build_application(token, SubscriptionStore(get_env("BOT_DB_PATH", "./data/bots.db")), admins, posts,
                            monitors, I18n.from_env(), LLMFallback(llm_cfg) if llm_cfg.enabled else None)
    try:
        run(app, get_env("TELEGRAM_MODE", "polling"), webhook_url=get_env("TELEGRAM_WEBHOOK_URL"),
            listen=get_env("TELEGRAM_WEBHOOK_LISTEN", "127.0.0.1"), port=port,
            secret=get_env("TELEGRAM_WEBHOOK_SECRET"))
    except InvalidToken:
        raise SystemExit("TELEGRAM_BOT_TOKEN 被 Telegram 拒絕：請到 BotFather 重新取得 token 並貼進 .env") from None


if __name__ == "__main__":
    main()
