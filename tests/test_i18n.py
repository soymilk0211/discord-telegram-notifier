import json
import re
from pathlib import Path

import pytest

from common import I18n, detect_lang, match_intent, t
from common.i18n import LOCALES_DIR, SUPPORTED, normalize_lang
from common.templates import render_announcement, render_status_summary
from datetime import datetime


def _keys(lang):
    return json.loads((LOCALES_DIR / f"{lang}.json").read_text(encoding="utf-8"))


def test_locale_keys_aligned_and_placeholders_match():
    zh, en = _keys("zh_TW"), _keys("en")
    assert set(zh) == set(en)
    for k in zh:  # 兩種語言的 {placeholder} 也要一致，否則 format 會缺值
        assert set(re.findall(r"{(\w+)}", zh[k])) == set(re.findall(r"{(\w+)}", en[k])), k


def test_every_supported_language_has_a_file():
    for code in SUPPORTED:
        assert (LOCALES_DIR / f"{code}.json").is_file()


def test_no_hardcoded_cjk_in_bot_code():
    cjk = re.compile(r"[㐀-鿿]")
    root = Path(__file__).resolve().parent.parent
    # 意圖關鍵字、註解與 docstring 本來就含中文；只檢查「reply_text(...)」這類直接送出字串的呼叫
    for f in (root / "telegram_bot/handlers.py", root / "discord_bot/handlers.py", root / "discord_bot/bot.py"):
        for line in f.read_text(encoding="utf-8").splitlines():
            code = line.split("#")[0]
            if re.search(r"(reply_text|send_message)\(", code) or re.match(r"\s*return f?[\"']", code):
                assert not cjk.search(code), f"{f.name}: {line.strip()}"


def test_t_fallbacks():
    assert t("en", "common.ping") == "pong"
    assert t("fr", "tg.no_permission") == t("zh_TW", "tg.no_permission")  # 不支援的語言 -> 預設
    assert t("en", "no.such.key") == "no.such.key"  # 缺 key 不丟例外
    assert t("en", "common.subscribed") == "Subscribed to \"{topic}\""  # 缺參數不丟例外


@pytest.mark.parametrize("text,expect", [
    ("我要訂閱", "zh_TW"), ("subscribe", "en"), ("訂閱 daily", "zh_TW"), ("hello 你好", "zh_TW"),
    ("", None), ("   ", None), (None, None), ("😀👍", None), ("12345", None), ("hi 😀", "en"),
])
def test_detect_lang(text, expect):
    assert detect_lang(text) == expect


def test_normalize_lang():
    assert normalize_lang("zh-TW") == "zh_TW" and normalize_lang("zh-CN") == "zh_TW"
    assert normalize_lang("en-US") == "en" and normalize_lang("fr") is None and normalize_lang(None) is None


def test_preference_memory_and_explicit_switch(store):
    cfg = I18n()
    assert cfg.resolve(store, "telegram", 1, "hello") == "en"
    assert cfg.resolve(store, "telegram", 1, "😀") == "en"            # 偵測不到 -> 沿用上次
    assert cfg.resolve(store, "telegram", 1, "你好") == "zh_TW"       # 自動偵測跟著最近一句
    cfg.switch(store, "telegram", 1, "en")
    assert cfg.resolve(store, "telegram", 1, "你好") == "en"          # 明確選過就不再被覆蓋
    assert cfg.resolve(store, "telegram", 2, "你好") == "zh_TW"       # 每位使用者各自記
    assert cfg.resolve(store, "discord", 1, None, "zh-TW") == "zh_TW"


def test_locale_used_when_text_has_no_language(store):
    assert I18n().resolve(store, "telegram", 9, "👍", "en-US") == "en"
    assert I18n().resolve(store, "telegram", 10, "👍", None) == "zh_TW"  # 都沒有 -> 預設


def test_autodetect_off_fixes_language(store):
    cfg = I18n(default_lang="en", autodetect=False)
    assert cfg.resolve(store, "telegram", 1, "你好", "zh-TW") == "en"
    assert cfg.switch(store, "telegram", 1, "zh_TW") == t("en", "lang.locked")
    assert store.get_lang_pref("telegram", 1) is None


def test_from_env(monkeypatch):
    monkeypatch.setenv("BOT_LANG_DEFAULT", "en-US")
    monkeypatch.setenv("BOT_LANG_AUTODETECT", "false")
    assert I18n.from_env() == I18n("en", False)
    monkeypatch.setenv("BOT_LANG_DEFAULT", "klingon")
    monkeypatch.delenv("BOT_LANG_AUTODETECT")
    assert I18n.from_env() == I18n("zh_TW", True)


def test_templates_follow_language():
    ts = datetime(2026, 12, 6, 9, 5)
    assert "[公告]" in render_announcement("a", "b", ts) and "2026-12-06 09:05" in render_announcement("a", "b", ts)
    en = render_announcement("a", "b", ts, lang="en")
    assert "[Announcement]" in en and "Dec 06, 2026 09:05" in en
    assert "尚未訂閱" in render_status_summary("telegram", "1", [])
    assert "no subscriptions" in render_status_summary("telegram", "1", [], lang="en")


@pytest.mark.parametrize("text,intent,topic", [
    ("subscribe", "subscribe", None), ("  SUBSCRIBE  ", "subscribe", None), ("Subscribe!", "subscribe", None),
    ("Please subscribe", "subscribe", None), ("subscribe daily", "subscribe", "daily"),
    ("Subscribe to Price Alert", "subscribe", "price-alert"), ("訂閱", "subscribe", None),
    ("我要訂閱 daily", "subscribe", "daily"), ("menu", "subscribe", None),
    ("unsubscribe", "unsubscribe", None), ("UNSUBSCRIBE daily", "unsubscribe", "daily"),
    ("stop", "unsubscribe", None), ("取消訂閱", "unsubscribe", None), ("退訂 daily", "unsubscribe", "daily"),
    ("status", "status", None), ("My Subscriptions", "status", None), ("my subscription", "status", None),
    ("狀態", "status", None), ("我的訂閱", "status", None),
    ("help", "help", None), ("Hi", "help", None), ("?", "help", None), ("說明", "help", None),
    ("English", "lang_en", None), ("english please", "lang_en", None), ("中文", "lang_zh", None),
    ("切換中文", "lang_zh", None), ("訂閱\n", "subscribe", None),
])
def test_intent_variants(text, intent, topic):
    m = match_intent(text)
    assert m and (m.intent, m.topic) == (intent, topic)


@pytest.mark.parametrize("text", [
    "", "   ", None, "cancel", "thanks a lot", "I want to subscribe my cousin to a newsletter",
    "how do I stop my neighbour's dog barking", "help me find a plumber", "今天天氣不錯",
    "subscribe to nothing-real", "😀", "x" * 500, "訂閱了但是沒收到",
])
def test_chat_sentences_not_misjudged(text):
    assert match_intent(text) is None
