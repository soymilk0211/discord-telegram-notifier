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

## 快速開始（約 3 分鐘，不需任何帳號）

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q          # 171 項測試，不需網路與金鑰
python scripts/demo.py   # 看完整流程（本機假資料）
```

要接真實平台再做：`cp .env.example .env` 填 token → `python -m discord_bot` 或 `python -m telegram_bot`（設定步驟見下方）。

## 功能

- **common/**：SQLite 訂閱儲存、訊息模板、排程挑選（每日 HH:MM／間隔／一次性，記錄上次送出避免重啟重發）、網站／價格變動監控（抓公開頁面、比對、達門檻才通知）、JSON 設定載入（`jobs.example.json`）。
- **discord_bot/**：discord.py slash commands（`/ping` `/subscribe` `/unsubscribe` `/status` `/help` `/language`）、`tasks.loop` 定時貼文與監控、**Webhook 小工具**（只要 webhook URL，不需建 bot）。
- **telegram_bot/**：python-telegram-bot v21（async）：`/start` `/help` `/subscribe`（inline keyboard 切換主題）`/status` `/language`、私訊文字指令、JobQueue 排程推播與監控、polling／webhook 兩種模式、管理指令 `/broadcast` `/stats` 只允許白名單 chat_id（且須私訊）。被使用者封鎖的對象會自動移除訂閱。

## 雙語：中文／English

使用者用哪種語言，bot 就用哪種語言回覆；每個人的偏好會被記住。

```
你：訂閱
Bot：點選主題即可訂閱／取消：  [☐ daily] [☐ price-alert] …

You: Subscribe to daily
Bot: Subscribed to "daily"
```

- **Telegram 私訊直接打字也行**：`subscribe`、`My Subscriptions`、`UNSUBSCRIBE daily`、`訂閱`、`狀態`、`說明`、`English`、`中文`…不分大小寫、容忍空白與標點、「please／請」等客套話。必須是**整句就是指令**才算，一般聊天句子（如 "help me find a plumber"）不會被誤判。
- **切換語言**：輸入 `English`／`中文`、`/language`（可帶 `en`、`zh`），或點選單的語言按鈕；Discord 用 `/language`。明確選過後，自動偵測不再覆蓋。
- **預設與自動偵測**：`BOT_LANG_DEFAULT`（`zh_TW` 或 `en`）；`BOT_LANG_AUTODETECT=false` 則固定只用預設語言、不開放切換。自動偵測依序看：使用者選的語言 → 這句話（含中文字→中文、只有英文字母→英文）→ 平台提供的語系（Telegram `language_code`、Discord `locale`）→ 預設。
- **看不懂時**：回一句中文＋一句英文，附按鈕（訂閱／我的訂閱／說明／切換語言）。Discord 只有 slash command，沒有「看不懂」的情況，用 `/help` 查看指令。
- **文案都在 `common/locales/`**（`zh_TW.json`、`en.json`）。**新增語言**：複製 `en.json` 為 `<代碼>.json` 翻譯、把代碼加進 `common/i18n.py` 的 `SUPPORTED`，並在 `common/intents.py` 補該語言的指令詞。測試會檢查兩個語言檔 key 與參數完全一致；缺 key 時退回預設語言。
- 排程公告、價格與網站通知是**推播到頻道／聊天室**，沒有單一收件人語言，一律用 `BOT_LANG_DEFAULT`；日期格式依語言（中文 `2026-12-06 09:05`、英文 `Dec 06, 2026 09:05`，皆 24 小時制）。本模板不產生金額，價格文字照網頁原樣。

### 「聽不懂才問語言模型」（選配，預設關閉）

規則比對失敗時，才把訊息交給**你自己的** OpenAI 相容 API 做意圖分類。**預設關閉，不設定就不會有任何對外請求，費用由你自己的 API 帳號負擔。**

```bash
# .env
LLM_FALLBACK_ENABLED=true
LLM_BASE_URL=https://你的端點/v1
LLM_MODEL=你的模型名
LLM_API_KEY=你自己的金鑰
```

- 模型**只**回 `{"intent": ..., "lang": ...}`，意圖限 `subscribe／unsubscribe／status／help`；其他任何輸出（非 JSON、多餘欄位、白名單外）一律當作沒聽懂，退回雙語提示與按鈕，不會把模型原文秀給使用者。
- 模型**不能**回覆、答應、報價或執行動作：命中 `subscribe`／`unsubscribe` 也只是打開主題按鈕，使用者自己點才會變更訂閱。
- 防護：訊息只當資料（JSON 欄位）送出、固定 system prompt、字數上限（`LLM_MAX_INPUT_CHARS`）、請求逾時、每人每分鐘上限、不跟隨轉址、log 只記意圖與錯誤類型。
- 開啟卻缺 `LLM_BASE_URL`／`LLM_MODEL`／`LLM_API_KEY` 時，啟動會直接說明缺哪個。
- **未實測真實服務**：測試全用假 provider 與本機假伺服器。提示注入防護是結構上的（輸出白名單＋只開選單），不代表任何模型都不會被誤導成錯誤的白名單意圖。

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
3. polling 適合本機／VPS；webhook 需公開 https 網址與 `TELEGRAM_WEBHOOK_SECRET`（32–256 字元隨機字串，限 A-Z a-z 0-9 _ -；產生：`python3 -c "import secrets;print(secrets.token_urlsafe(32))"`），模板用 `secret_token` 驗證來源。Telegram webhook 支援埠 443、80、88、8443。

## 常見問題

| 狀況 | 怎麼辦 |
|---|---|
| 啟動就印「請先設定 …TOKEN」 | 還沒建 `.env`：`cp .env.example .env` 後填入 token。 |
| 「設定有誤：…jobs.json 不是合法的 JSON」 | 照訊息指的行數修；可對照 `jobs.example.json`。不需要排程時刪掉 `jobs.json` 即可。 |
| Discord slash 指令沒出現 | 開發時設 `DISCORD_GUILD_ID`（立即生效）；全域指令要等一段時間。 |
| Discord「被 Discord 拒絕」／Telegram「被 Telegram 拒絕」 | token 貼錯或已重設，重新取得。 |
| 監控回報「非公開位址，已拒絕」 | 內建防護：監控只允許公開網站。 |
| webhook 模式一啟動就退出 | 訊息會指出是網址（需 https、不含 ? #）或 secret（英數 _ -，32–256 字，不可沿用範例值）的問題。 |

## 怎麼部署

模板本身沒有部署設定，也**沒有實際部署過**。常見做法：VPS／雲端主機以 systemd 或容器常駐 `python -m ...`，`BOT_DB_PATH` 指到有持久化的磁碟（容器重啟後 SQLite 檔不能遺失）。Telegram 用 webhook 時需放在 HTTPS 反向代理後面。同一個 bot token 只能有一個程序在 polling。

## 金融訊號類需求：免責與責任界線建議（報價／合約時參考）
- 只做「通知」，不做交易、不下單、不保證獲利；訊息固定附上免責句（`common/templates.py` 的 `render_signal_alert`）。
- 資料來源、延遲與錯誤不負責；客戶自行承擔投資決策。
- 是否涉及投顧／證券相關法規：**未查證，上線前請找專業人士核對**。

## 限制與沒驗證的地方

- 測試共 257 項，**皆為自寫**；Discord／Telegram／Webhook 全部以 mock 或本機假伺服器測，**未連過真實 Discord、Telegram**，slash command 實際同步、webhook 模式與 BotFather 流程未實測。
- 價格門檻語意：價格在門檻**以下**時，每次數值變動都會通知（不是只在「跨越」那一次）；想只通知跨越，需改 `common/monitor.py`。
- 同一個資料庫請只跑**一個**程序：排程「已送出」與訂閱寫入沒有跨程序鎖，多程序同時跑可能重複推播。
- 監控防護：預設拒絕 localhost／內網／雲端 metadata 位址、每一跳轉址重新檢查（最多 3 次）、單頁上限 2 MB；連線後會再核對實際對端 IP（擋 DNS rebinding，但請求已送出、回應不讀取），所以網址仍只該來自你自己的設定檔。以上有單元測試，但**未對真實網站實測**。
- 排程貼文採「嘗試過就標記已送」，部分對象失敗不會補送（見 `common/dispatch.py`）。
- 監控只做文字雜湊／價格正則比對，不執行 JavaScript，動態頁面抓不到；請遵守目標網站條款與 robots，監控網址只應來自設定檔，不要接受使用者輸入。
- 未實作 RSS 訂閱（可用監控或自行加 `feedparser`）；SQLite 適合小規模，沒有多程序鎖定設計。
- Telegram 群發建議上限：同一聊天室約每秒 1 則、群組每分鐘 20 則、整體約每秒 30 則；模板每則間隔 0.05 秒，大量訂閱者時請自行調整。
- slash command 不需要 Message Content intent 是依官方文件描述推論，未逐字查證。

## 安全性

以下只列**實際做過、有自動化測試**的防護（`tests/test_security_*.py`），測試全部打本機假伺服器或 mock：

- **Telegram Webhook**：必須 https、必須設定 `TELEGRAM_WEBHOOK_SECRET`（32–256 字元隨機字串，含 `your` 的範例值一律拒絕），否則拒絕啟動；`.env.example` 的 secret 與管理員 id 皆留空，管理員 id 填回舊範例值也會拒絕；預設只監聽 `127.0.0.1`，請放在反向代理後面。
- **權限**：`/broadcast`、`/stats` 限白名單且只能在私訊；群組內只有群主／管理員能改訂閱與語言；按鈕資料一律白名單驗證。
- **機密不進日誌**：`httpx`／`httpcore` 日誌壓到 WARNING（避免 bot token 出現在請求網址日誌）；Discord Webhook 失敗的錯誤訊息不含網址 token。
- **網頁監控**：只允許 http(s)、拒絕內網／本機／雲端 metadata 位址（含 NAT64、IPv4-mapped）、每一跳轉址重驗、連線後核對實際對端 IP、單頁 2 MB 與 30 秒總時間上限（含回應標頭階段的慢速滴送，到時強制斷線）。
- **設定檔**：`jobs.json` 的時區、正則（長度上限 200 字）、網址載入時就驗證，壞設定會給明確錯誤，單一貼文失敗不會停掉整個排程。
- **Discord Webhook 網址**嚴格驗證；送出時 `allowed_mentions` 關閉，`@everyone` 不會真的提及人。
- **LLM 備援**（預設關閉）：只接受白名單 JSON、`LLM_BASE_URL` 必須是 https、不跟隨轉址、每位使用者與全域（`LLM_GLOBAL_RATE_LIMIT_PER_MIN`，預設 60）速率限制、逾時預設 3 秒；Bot 並行處理訊息，LLM 變慢不會卡住其他人的指令；模型輸出不會成為回覆文字。
- **資料檔**：SQLite 檔建立後權限設為 600（僅限檔案系統支援的環境）。

**沒做／沒驗證**：DNS rebinding 仍有「盲 GET」——請求會送達內網位址但回應不讀取，部署時請在出口防火牆擋私網；webhook 的請求本文大小由反向代理限制（建議 nginx `client_max_body_size 1m;`），程式本身未調降；沒有第三方滲透測試；未對真實 Discord、Telegram、LLM 服務與真實 DNS 測試；真實語言模型面對提示注入的實際行為未驗證（只用假模型測白名單）；被監控頁面的文字會原樣進通知（內容不可信，可能含釣魚連結）；`price_pattern` 只限制長度，不保證擋得住所有 ReDoS，且 `jobs.json` 應視為受信任的設定；SQLite 的記憶體模式只供測試。

*Security (English):* the protections above are covered by automated tests against local fake servers and mocks only. No third-party penetration test was done, and real Discord/Telegram/LLM services and real DNS were not exercised. Monitored page text is untrusted content.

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

## Bilingual (中文 / English)
The bot replies in the user's language and remembers each person's choice.
- **Plain text works in Telegram private chats**: `subscribe`, `My Subscriptions`, `UNSUBSCRIBE daily`, `status`, `help`, `English`, `中文`, … Case-insensitive, tolerant of spaces, punctuation and "please". Only a whole-message command matches, so ordinary chat ("help me find a plumber") is never misread.
- **Switching**: type `English` / `中文`, use `/language [en|zh]`, or tap the language button. Once a user picks a language, auto-detection no longer overrides it.
- **Config**: `BOT_LANG_DEFAULT` (`zh_TW` or `en`); `BOT_LANG_AUTODETECT=false` locks the bot to the default language. Auto-detection order: user's choice → this message → platform locale (Telegram `language_code`, Discord `locale`) → default.
- **Not understood**: one Chinese line plus one English line, with buttons. Discord only has slash commands, so use `/help`.
- **Copy lives in `common/locales/`**. To add a language: copy `en.json`, translate, add the code to `SUPPORTED` in `common/i18n.py`, and add command words in `common/intents.py`. A test checks that keys and placeholders match across languages; missing keys fall back to the default language.
- Scheduled and monitor notifications go to channels, so they use `BOT_LANG_DEFAULT`. Dates follow the language (24-hour clock in both). The template generates no currency amounts.

### Optional LLM fallback ("ask a model only when rules fail") — off by default
Set `LLM_FALLBACK_ENABLED=true` plus `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` for **your own** OpenAI-compatible account (you pay for usage). It runs only when keyword matching fails. The model returns strict JSON `{"intent","lang"}` with intent limited to `subscribe/unsubscribe/status/help`; anything else falls back to the bilingual hint. It cannot reply, promise, quote or change data: a matched intent just opens the topic buttons. Input length, timeout and per-user rate are limited; logs contain only intent and error type. Tested only with a fake provider and a local fake server — **no real API was called**.

## Run
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && pytest -q
cp .env.example .env && cp jobs.example.json jobs.json   # fill in your own tokens
python -m discord_bot                      # Discord bot
python -m telegram_bot                     # Telegram bot
python -m discord_bot.webhook "hello"      # webhook only
```
Discord: use only default intents (do not enable Message Content), invite with scopes `bot` + `applications.commands` and minimal permissions. Telegram: create the bot via BotFather `/newbot`. See the Chinese section for details and official sources.

## Deploy
No deployment config is provided and the template has **never been deployed**. Run it under systemd/a container on a VPS with a persistent volume for the SQLite file; Telegram webhook mode needs public HTTPS.

## Limitations
- 257 tests, all written by the author. Everything external is mocked or run against a local fake server; **real Discord/Telegram were never contacted**.
- Run only **one** process per database (no cross-process locking; duplicates possible). Price alerts fire on every change while the price is at/below the threshold, not only on the crossing.
- The monitor refuses localhost/private/metadata addresses, re-checks every redirect hop (max 3) and caps pages at 2 MB; it re-checks the actual peer IP after connecting (against DNS rebinding; the request is still sent, the response is discarded), so keep monitor URLs in your own config. Unit-tested only, never against real sites.
- Scheduled posts are marked as sent after the first attempt (no retry for partially failed recipients).
- The monitor compares static HTML text only (no JavaScript); respect target sites' terms. No RSS support. SQLite is meant for small scale.
- Financial-signal bots: notification only, no profit guarantee; legal/regulatory requirements were not verified.

## License
MIT.
