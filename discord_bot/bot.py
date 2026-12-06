"""Discord bot：slash commands + 定時貼文 + 網站監控。只需 default intents（不需 Message Content）。"""

from __future__ import annotations

import logging
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import tasks

from common import (
    DEFAULT_TOPICS, I18n, PageMonitor, SubscriptionStore, dispatch_due_posts, get_env,
    load_env, load_jobs, run_monitors,
)

from common.i18n import SUPPORTED, t

from . import handlers

log = logging.getLogger(__name__)
_CHOICES = [app_commands.Choice(name=t, value=t) for t in DEFAULT_TOPICS]


class NotifyBot(discord.Client):
    def __init__(self, store: SubscriptionStore, posts, monitors, guild_id: int | None = None,
                 i18n: I18n | None = None):
        super().__init__(intents=discord.Intents.default())
        self.store, self.posts, self.monitors, self.guild_id = store, posts, monitors, guild_id
        self.i18n = i18n or I18n()
        self.page_monitor = PageMonitor(store)
        self.tree = app_commands.CommandTree(self)
        self._register()

    async def send_to_channel(self, target_id: str, text: str) -> None:
        ch = self.get_channel(int(target_id)) or await self.fetch_channel(int(target_id))
        # allowed_mentions=none：訊息內容不會觸發 @everyone
        await ch.send(text[:2000], allowed_mentions=discord.AllowedMentions.none())

    def _register(self) -> None:
        # 訂閱／取消訂閱限「管理伺服器」權限（預設值，伺服器管理員可在整合設定調整），且只能在伺服器頻道用
        # 指令說明用預設語言；回覆語言依使用者（偏好 > Discord 語系 > 預設）。slash command 不讀訊息內容，
        # 所以 Discord 沒有「看不懂」的情況，也不使用 LLM 備援。
        d = self.i18n.default_lang

        def lang(i: discord.Interaction) -> str:
            return self.i18n.resolve(self.store, handlers.PLATFORM, i.user.id, None, str(i.locale))

        @self.tree.command(name="ping", description=t(d, "dc.cmd.ping"))
        async def ping(i: discord.Interaction):
            await i.response.send_message(handlers.ping(lang(i)), ephemeral=True)

        @self.tree.command(name="help", description=t(d, "dc.cmd.help"))
        async def help_(i: discord.Interaction):
            await i.response.send_message(handlers.help_text(lang(i)), ephemeral=True)

        @self.tree.command(name="language", description=t(d, "dc.cmd.language"))
        @app_commands.choices(language=[app_commands.Choice(name=t(d, f"lang.name.{c}"), value=c) for c in SUPPORTED])
        async def language(i: discord.Interaction, language: str):
            await i.response.send_message(
                handlers.set_language(self.i18n, self.store, i.user.id, language), ephemeral=True)

        @app_commands.guild_only()
        @app_commands.default_permissions(manage_guild=True)
        @self.tree.command(name="subscribe", description=t(d, "dc.cmd.subscribe"))
        @app_commands.choices(topic=_CHOICES)
        async def subscribe(i: discord.Interaction, topic: str):
            await i.response.send_message(handlers.subscribe(self.store, i.channel_id, topic, lang(i)), ephemeral=True)

        @app_commands.guild_only()
        @app_commands.default_permissions(manage_guild=True)
        @self.tree.command(name="unsubscribe", description=t(d, "dc.cmd.unsubscribe"))
        @app_commands.choices(topic=_CHOICES)
        async def unsubscribe(i: discord.Interaction, topic: str):
            await i.response.send_message(handlers.unsubscribe(self.store, i.channel_id, topic, lang(i)), ephemeral=True)

        @self.tree.command(name="status", description=t(d, "dc.cmd.status"))
        async def status(i: discord.Interaction):
            await i.response.send_message(handlers.status(self.store, i.channel_id, lang(i)), ephemeral=True)

    async def setup_hook(self) -> None:
        if self.guild_id:  # 指定測試伺服器：指令同步立即生效
            g = discord.Object(id=self.guild_id)
            self.tree.copy_global_to(guild=g)
            await self.tree.sync(guild=g)
        else:
            await self.tree.sync()
        self.post_loop.start()
        if self.monitors:
            self.monitor_loop.start()

    @tasks.loop(minutes=1)
    async def post_loop(self):
        await dispatch_due_posts(self.store, handlers.PLATFORM, self.posts, datetime.now(ZoneInfo("UTC")), self.send_to_channel)

    @tasks.loop(minutes=5)
    async def monitor_loop(self):
        await run_monitors(self.store, handlers.PLATFORM, self.page_monitor, self.monitors, self.send_to_channel)

    @post_loop.before_loop
    @monitor_loop.before_loop
    async def _wait(self):
        await self.wait_until_ready()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    load_env()
    token = get_env("DISCORD_BOT_TOKEN")
    if not token:
        raise SystemExit("請先設定 DISCORD_BOT_TOKEN（見 .env.example）")
    jobs = Path(get_env("BOT_JOBS_FILE", "jobs.json"))
    gid = get_env("DISCORD_GUILD_ID")
    if gid and not gid.isdigit():
        raise SystemExit("設定有誤：DISCORD_GUILD_ID 須為數字（伺服器 ID）或留空")
    try:
        posts, monitors = load_jobs(jobs) if jobs.is_file() else ([], [])
    except ValueError as exc:
        raise SystemExit(f"設定有誤：{exc}") from exc
    guild_id = int(gid) if gid else None
    store = SubscriptionStore(get_env("BOT_DB_PATH", "./data/bots.db"))
    try:
        NotifyBot(store, posts, monitors, guild_id, I18n.from_env()).run(token)
    except discord.LoginFailure:
        raise SystemExit("DISCORD_BOT_TOKEN 被 Discord 拒絕：請到 Developer Portal → Bot → Reset Token 重新取得並貼進 .env") from None


if __name__ == "__main__":
    main()
