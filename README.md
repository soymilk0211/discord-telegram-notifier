# chat-bots：Discord / Telegram 通知機器人模板

> 給需要「訂閱、排程公告、網站／價格變動通知」的小型社群或店家：一份可直接改來交件的 Python 模板（Discord、Telegram、共用模組）。**不含客服問答。**

## Demo

```bash
python scripts/demo.py
```

全部資料為**虛構**；網站是本機假伺服器，「推播」以印出代替，沒有連任何真實服務。實際輸出存於 [docs/demo-output.txt](docs/demo-output.txt)：

```
== 2. 排程公告（每日 09:00，台北時間）
  --> 送到 1001:
      [公告] 每日公告
  09:01 到期的貼文： ['daily-hello']
  同一天再跑一次： []
== 3. 價格監控（本機假頁面，門檻 NT$ 1,000）
  [降到 950（達門檻）]
  --> 送到 1001:
      [價格變動通知] 虛構商品
      價格：1100 -> 950
```

## 功能

- **common/**：SQLite 訂閱儲存、訊息模板、排程挑選（每日 HH:MM／間隔／一次性，記錄上次送出避免重啟重發）、網站／價格變動監控（抓公開頁面、比對、達門檻才通知）、JSON 設定載入（`jobs.example.json`）。
- **discord_bot/**：discord.py slash commands（`/ping` `/subscribe` `/unsubscribe` `/status`）、`tasks.loop` 定時貼文與監控、**Webhook 小工具**（只要 webhook URL，不需建 bot）。
- **telegram_bot/**：python-telegram-bot v21（async）：`/start` `/help` `/subscribe`（inline keyboard 切換主題）`/status`、JobQueue 排程推播與監控、polling／webhook 兩種模式、管理指令 `/broadcast` `/stats` 只允許白名單 chat_id（且須私訊）。被使用者封鎖的對象會自動移除訂閱。

## 怎麼跑

需要 Python 3.11+（開發環境 3.13）。

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                      # 不需網路、不需任何金鑰
cp .env.example .env           # 填入自己的 token（.env 已在 .gitignore）
cp jobs.example.json jobs.json # 排程貼文與監控目標，改成你的內容
```

```bash
python -m discord_bot          # Discord bot
python -m telegram_bot         # Telegram bot（TELEGRAM_MODE=polling 或 webhook）
python -m discord_bot.webhook "測試訊息"   # 只用 webhook URL 推播
```

### Discord 設定（Developer Portal）
1. Developer Portal → New Application → Bot → Reset Token，貼到 `DISCORD_BOT_TOKEN`。
2. **Intents**：本模板只用 slash commands 與預設 intents，**不要開 Message Content**（privileged intent）。
3. 邀請連結：OAuth2 → URL Generator，scope 勾 `bot`、`applications.commands`，權限只勾通知用得到的（View Channel、Send Messages；要用 embed 再加 Embed Links），不要勾 Administrator。
4. 開發時設 `DISCORD_GUILD_ID`，指令同步立即生效；全域指令可能需要一段時間才出現。
5. `/subscribe`、`/unsubscribe` 預設限「管理伺服器」權限且僅限伺服器頻道，伺服器管理員可在整合設定調整。

### Telegram 設定（BotFather）
1. 對 @BotFather 傳 `/newbot`，依指示取得 token，填入 `TELEGRAM_BOT_TOKEN`。
2. `TELEGRAM_ADMIN_CHAT_IDS` 填管理員**私訊**的數字 chat_id（逗號分隔）。
3. polling 適合本機／VPS；webhook 需公開 https 網址與 `TELEGRAM_WEBHOOK_SECRET`（1–256 字元，限 A-Z a-z 0-9 _ -），模板用 `secret_token` 驗證來源。Telegram webhook 支援埠 443、80、88、8443。

## 怎麼部署

模板本身沒有部署設定，也**沒有實際部署過**。常見做法：VPS／雲端主機以 systemd 或容器常駐 `python -m ...`，`BOT_DB_PATH` 指到有持久化的磁碟（容器重啟後 SQLite 檔不能遺失）。Telegram 用 webhook 時需放在 HTTPS 反向代理後面。同一個 bot token 只能有一個程序在 polling。

## 金融訊號類需求：免責與責任界線建議（報價／合約時參考）
- 只做「通知」，不做交易、不下單、不保證獲利；訊息固定附上免責句（`common/templates.py` 的 `render_signal_alert`）。
- 資料來源、延遲與錯誤不負責；客戶自行承擔投資決策。
- 是否涉及投顧／證券相關法規：**未查證，上線前請找專業人士核對**。

## 限制與沒驗證的地方

- 測試共 43 項，**皆為自寫**；Discord／Telegram／Webhook 全部以 mock 或本機假伺服器測，**未連過真實 Discord、Telegram**，slash command 實際同步、webhook 模式與 BotFather 流程未實測。
- 排程貼文採「嘗試過就標記已送」，部分對象失敗不會補送（見 `common/dispatch.py`）。
- 監控只做文字雜湊／價格正則比對，不執行 JavaScript，動態頁面抓不到；請遵守目標網站條款與 robots，監控網址只應來自設定檔，不要接受使用者輸入。
- 未實作 RSS 訂閱（可用監控或自行加 `feedparser`）；SQLite 適合小規模，沒有多程序鎖定設計。
- Telegram 群發建議上限：同一聊天室約每秒 1 則、群組每分鐘 20 則、整體約每秒 30 則；模板每則間隔 0.05 秒，大量訂閱者時請自行調整。
- slash command 不需要 Message Content intent 是依官方文件描述推論，未逐字查證。

## 官方來源（查詢日期 2026-12-06）
- Discord Webhook／Embed／Message：https://docs.discord.com/developers/resources/webhook 、https://docs.discord.com/developers/resources/message
- Discord Rate limits：https://docs.discord.com/developers/topics/rate-limits
- Discord Gateway intents：https://docs.discord.com/developers/topics/gateway
- Discord OAuth2：https://docs.discord.com/developers/topics/oauth2
- discord.py tasks：https://discordpy.readthedocs.io/en/stable/ext/tasks/index.html
- Telegram Bot FAQ（群發限制）：https://core.telegram.org/bots/faq
- Telegram Bot API（setWebhook）：https://core.telegram.org/bots/api#setwebhook
- Telegram 教學（/newbot）：https://core.telegram.org/bots/tutorial
- python-telegram-bot：https://docs.python-telegram-bot.org/
- 被封鎖時 API 回傳 Forbidden 的官方說明：未查證，上線前請核對。

## 授權
MIT，見 [LICENSE](LICENSE)。

---

# English

## What it is
A reusable Python template for small notification bots: subscriptions, scheduled announcements, and website/price change alerts for **Discord** and **Telegram**. It does not include customer-support Q&A.

## Demo
`python scripts/demo.py` runs everything against **fictional data** and a local fake web server; "sending" is printed to the terminal. Output is saved in `docs/demo-output.txt`.

## Features
- `common/`: SQLite subscription store, message templates, schedule picking (daily HH:MM / interval / one-shot, last-sent persisted), page/price monitor with diff detection, JSON jobs config.
- `discord_bot/`: discord.py slash commands (`/ping /subscribe /unsubscribe /status`), `tasks.loop` jobs, and a webhook-only sender (no bot needed; `@everyone` pings are disabled, 429 `retry_after` handled).
- `telegram_bot/`: python-telegram-bot v21 async; `/start /help /subscribe` (inline keyboard) `/status`; JobQueue jobs; polling or webhook (verified with `secret_token`); admin commands restricted to a private-chat allowlist; blocked users are unsubscribed automatically.

## Run
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && pytest -q
cp .env.example .env && cp jobs.example.json jobs.json   # fill in your own tokens
python -m discord_bot | python -m telegram_bot | python -m discord_bot.webhook "hello"
```
Discord: use only default intents (do not enable Message Content), invite with scopes `bot` + `applications.commands` and minimal permissions. Telegram: create the bot via BotFather `/newbot`. See the Chinese section for details and official sources.

## Deploy
No deployment config is provided and the template has **never been deployed**. Run it under systemd/a container on a VPS with a persistent volume for the SQLite file; Telegram webhook mode needs public HTTPS.

## Limitations
- 43 tests, all written by the author. Everything external is mocked or run against a local fake server; **real Discord/Telegram were never contacted**.
- Scheduled posts are marked as sent after the first attempt (no retry for partially failed recipients).
- The monitor compares static HTML text only (no JavaScript); respect target sites' terms. No RSS support. SQLite is meant for small scale.
- Financial-signal bots: notification only, no profit guarantee; legal/regulatory requirements were not verified.

## License
MIT.
