from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from common import (
    MonitorConfig, PageMonitor, ScheduledPost, SubscriptionStore, dispatch_due_posts,
    extract_price, extract_text, notify_topic, parse_int_set, parse_jobs, pick_due_posts, run_monitors,
)

TPE = ZoneInfo("Asia/Taipei")


# ---- 訂閱 CRUD ----
def test_subscribe_idempotent_and_normalized(store):
    _, created = store.subscribe("Discord", 1, " Daily ")
    _, again = store.subscribe("discord", "1", "daily")
    assert created and not again
    assert store.count_subscriptions("discord") == 1


def test_unsubscribe_and_list(store):
    store.subscribe("telegram", 5, "daily")
    store.subscribe("telegram", 5, "price-alert")
    assert store.unsubscribe("telegram", 5, "daily")
    assert not store.unsubscribe("telegram", 5, "daily")
    assert [s.topic for s in store.list_subscriptions("telegram", 5)] == ["price-alert"]
    assert store.unsubscribe_all("telegram", 5) == 1


def test_subscribe_rejects_empty(store):
    with pytest.raises(ValueError):
        store.subscribe("discord", 1, "  ")


def test_sql_injection_string_is_just_data(store):
    store.subscribe("discord", 1, "x'; DROP TABLE subscriptions;--")
    assert store.count_subscriptions() == 1


def test_file_db_persists(tmp_path):
    p = tmp_path / "d" / "b.db"
    SubscriptionStore(p).subscribe("discord", 1, "daily")
    assert SubscriptionStore(p).count_subscriptions() == 1


def test_parse_int_set():
    assert parse_int_set("1, 2,,3") == {1, 2, 3}
    with pytest.raises(ValueError):
        parse_int_set("1,abc")


# ---- 排程挑選 ----
def _daily(**kw):
    return ScheduledPost("p", "daily", "t", "b", daily_hhmm="09:00", **kw)


def test_daily_before_and_after_time():
    assert not _daily().is_due(datetime(2026, 1, 1, 8, 59, tzinfo=TPE))
    assert _daily().is_due(datetime(2026, 1, 1, 9, 0, tzinfo=TPE))


def test_daily_not_twice_same_day_but_next_day():
    last = datetime(2026, 1, 1, 9, 0, tzinfo=TPE)
    assert not _daily(last_sent_at=last).is_due(datetime(2026, 1, 1, 15, 0, tzinfo=TPE))
    assert _daily(last_sent_at=last).is_due(datetime(2026, 1, 2, 9, 1, tzinfo=TPE))


def test_daily_uses_post_timezone_for_utc_input():
    # 01:00 UTC = 09:00 Taipei
    assert _daily().is_due(datetime(2026, 1, 1, 1, 0, tzinfo=timezone.utc))


def test_interval_and_oneshot_and_disabled():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=TPE)
    iv = ScheduledPost("i", "daily", "t", "b", interval_minutes=60, last_sent_at=now - timedelta(minutes=61))
    assert iv.is_due(now)
    iv.last_sent_at = now - timedelta(minutes=10)
    assert not iv.is_due(now)
    one = ScheduledPost("o", "daily", "t", "b", run_at=now - timedelta(minutes=1))
    assert one.is_due(now)
    one.last_sent_at = now
    assert not one.is_due(now)
    assert not ScheduledPost("d", "daily", "t", "b", interval_minutes=1, enabled=False).is_due(now)
    assert pick_due_posts([_daily(), one], now) == [pick_due_posts([_daily()], now)[0]]


# ---- 監控差異偵測（本機假頁面）----
def test_monitor_initial_change_nochange(store, fake_site):
    m = PageMonitor(store)
    cfg = MonitorConfig("m1", "頁面", fake_site["url"], element_id="price")
    d1 = m.check(cfg)
    assert d1.is_initial and not d1.changed
    assert not m.check(cfg).changed
    fake_site["html"] = "<p id='price'>NT$ 999</p>"
    d3 = m.check(cfg)
    assert d3.changed and d3.old_value == "NT$ 1,200" and d3.new_value == "NT$ 999"


def test_monitor_ignores_script_and_other_elements(store, fake_site):
    m = PageMonitor(store)
    cfg = MonitorConfig("m2", "x", fake_site["url"], element_id="price")
    m.check(cfg)
    fake_site["html"] = "<script>var t=1</script><p>ad</p><p id='price'>NT$ 1,200</p>"
    assert not m.check(cfg).changed


def test_price_threshold_only_when_crossing(store, fake_site):
    m = PageMonitor(store)
    cfg = MonitorConfig("m3", "商品", fake_site["url"], price_pattern=r"NT\$\s*([0-9,]+)", max_price=1000)
    got = []
    m.check_and_notify(cfg, got.append)  # 初次：1200，不通知
    fake_site["html"] = "<p>NT$ 1,100</p>"
    m.check_and_notify(cfg, got.append)  # 變動但沒低於門檻
    assert got == []
    fake_site["html"] = "<p>NT$ 950</p>"
    m.check_and_notify(cfg, got.append)
    assert len(got) == 1 and got[0].new_value == "950"


def test_extract_helpers():
    assert extract_price("特價 $1,299.5 元") == 1299.5
    assert extract_price("沒有價格") is None
    assert extract_text("<div><b>a</b>  <i>b</i></div>") == "a b"


def test_fetch_rejects_non_http(store):
    with pytest.raises(ValueError):
        PageMonitor(store).fetch_html("file:///etc/passwd")


# ---- 派送 ----
async def test_dispatch_marks_sent_and_survives_restart(store):
    store.subscribe("x", "a", "daily")
    store.subscribe("x", "b", "daily")
    sent = []

    async def send(t, text):
        if t == "a":
            raise RuntimeError("boom")
        sent.append(t)

    posts = [_daily()]
    now = datetime(2026, 1, 1, 9, 5, tzinfo=TPE)
    assert await dispatch_due_posts(store, "x", posts, now, send) == ["p"]
    assert sent == ["b"]  # a 失敗不影響 b
    # 模擬重啟：新的 post 物件，狀態從 DB 讀
    assert await dispatch_due_posts(store, "x", [_daily()], now + timedelta(minutes=1), send) == []


async def test_notify_topic_on_error_callback(store):
    store.subscribe("x", "a", "t")
    errs = []

    async def send(t, text):
        raise ValueError

    assert await notify_topic(store, "x", "t", "hi", send, lambda t, e: errs.append(t)) == (0, 1)
    assert errs == ["a"]


async def test_run_monitors_notifies_subscribers(store, fake_site):
    store.subscribe("x", "c1", "site-updates")
    got = []

    async def send(t, text):
        got.append((t, text))

    cfg = MonitorConfig("m", "公告頁", fake_site["url"])
    mon = PageMonitor(store)
    assert await run_monitors(store, "x", mon, [cfg], send) == []
    fake_site["html"] = "<p>new</p>"
    assert await run_monitors(store, "x", mon, [cfg], send) == ["m"]
    assert got[0][0] == "c1" and "公告頁" in got[0][1]


async def test_run_monitors_survives_fetch_failure(store):
    async def send(t, text):
        pass

    cfg = MonitorConfig("bad", "x", "http://127.0.0.1:1/")
    assert await run_monitors(store, "x", PageMonitor(store, timeout=1), [cfg], send) == []


# ---- 設定檔 ----
def test_parse_jobs_valid_and_invalid():
    posts, mons = parse_jobs({
        "posts": [{"id": "a", "title": "t", "body": "b", "daily_hhmm": "09:00"}],
        "monitors": [{"id": "m", "url": "https://example.com"}],
    })
    assert posts[0].post_id == "a" and mons[0].topic == "site-updates"
    for bad in (
        {"posts": [{"id": "a", "title": "t", "body": "b"}]},
        {"posts": [{"id": "a", "title": "t", "body": "b", "daily_hhmm": "25:00"}]},
        {"posts": [{"id": "a b", "title": "t", "body": "b", "daily_hhmm": "09:00"}]},
        {"monitors": [{"id": "m", "url": "file:///x"}]},
    ):
        with pytest.raises(ValueError):
            parse_jobs(bad)


def test_example_jobs_file_loads():
    from pathlib import Path
    from common import load_jobs
    posts, mons = load_jobs(Path(__file__).resolve().parent.parent / "jobs.example.json")
    assert posts and mons
