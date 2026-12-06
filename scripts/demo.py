"""一個指令跑完整 demo：python scripts/demo.py
全部資料皆為虛構；網站用本機假伺服器，推播用印出代替，不連任何真實服務。"""

import asyncio
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import (  # noqa: E402
    MonitorConfig, PageMonitor, ScheduledPost, SubscriptionStore, dispatch_due_posts, run_monitors,
)
from discord_bot import handlers as dh  # noqa: E402

PAGE = {"html": "<p id='p'>虛構商品 NT$ 1,200</p>"}


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        b = PAGE["html"].encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


async def main() -> None:
    srv = HTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/"
    store = SubscriptionStore(":memory:")

    async def send(target, text):
        print(f"  --> 送到 {target}:\n" + "\n".join("      " + ln for ln in text.splitlines()))

    print("== 1. 訂閱（Discord 頻道 1001 / Telegram chat 2002，皆虛構）")
    print("  ", dh.subscribe(store, 1001, "price-alert"))
    print("  ", dh.subscribe(store, 1001, "daily"))
    store.subscribe("telegram", 2002, "price-alert")
    print("  ", dh.status(store, 1001))

    print("== 2. 排程公告（每日 09:00，台北時間）")
    post = ScheduledPost("daily-hello", "daily", "每日公告", "這是虛構的公告內容。", daily_hhmm="09:00")
    t = datetime(2026, 1, 5, 9, 1, tzinfo=ZoneInfo("Asia/Taipei"))
    print("  09:01 到期的貼文：", await dispatch_due_posts(store, "discord", [post], t, send))
    print("  同一天再跑一次：", await dispatch_due_posts(store, "discord", [post], t, send))

    print("== 3. 價格監控（本機假頁面，門檻 NT$ 1,000）")
    cfg = MonitorConfig("demo-item", "虛構商品", url, topic="price-alert", price_pattern=r"NT\$\s*([0-9,]+)", max_price=1000)
    mon = PageMonitor(store, allow_private=True)
    for label, html in (("首次抓取 1200", None), ("降到 1100（未達門檻）", "<p>NT$ 1,100</p>"), ("降到 950（達門檻）", "<p>NT$ 950</p>")):
        if html:
            PAGE["html"] = html
        print(f"  [{label}]")
        if not await run_monitors(store, "discord", mon, [cfg], send):
            print("      （無通知）")
    srv.shutdown()


asyncio.run(main())
