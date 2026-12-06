"""雙語支援：語言檔載入、語言偵測、每位使用者的語言偏好。

新增語言：在 common/locales/ 放 <代碼>.json（key 需與 zh_TW.json 完全一致），
並把代碼加進 SUPPORTED。缺 key 時退回預設語言，再退回 key 本身，不會丟例外。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .config import get_env

LOCALES_DIR = Path(__file__).parent / "locales"
SUPPORTED: tuple[str, ...] = ("zh_TW", "en")
FALLBACK = "zh_TW"

_CJK = re.compile(r"[㐀-鿿]")
_LATIN = re.compile(r"[A-Za-z]")


@lru_cache(maxsize=None)
def _load(lang: str) -> dict[str, str]:
    return json.loads((LOCALES_DIR / f"{lang}.json").read_text(encoding="utf-8"))


def normalize_lang(code: str | None) -> str | None:
    """把 'zh-TW'、'zh_CN'、'en-US'、'EN' 等對應到支援的語言；不支援回 None。"""
    if not code:
        return None
    c = code.strip().lower().replace("-", "_")
    if c.startswith("zh"):
        return "zh_TW"
    if c.startswith("en"):
        return "en"
    return None


def detect_lang(text: str | None) -> str | None:
    """含中文字 -> zh_TW；只有英文字母 -> en；空字串、純 emoji／數字 -> None。"""
    if not text:
        return None
    if _CJK.search(text):
        return "zh_TW"
    if _LATIN.search(text):
        return "en"
    return None


def t(lang: str | None, key: str, **kw: object) -> str:
    """取文案：指定語言 -> 預設語言 -> key 本身。格式化失敗時回傳未格式化的原文。"""
    for code in (lang, FALLBACK):
        if code in SUPPORTED:
            text = _load(code).get(key)
            if text is not None:
                try:
                    return text.format(**kw)
                except (KeyError, IndexError, ValueError):
                    return text
    return key


@dataclass(frozen=True)
class I18n:
    """店家設定：default_lang 為預設語言；autodetect=False 時固定只用 default_lang。"""

    default_lang: str = FALLBACK
    autodetect: bool = True

    @classmethod
    def from_env(cls) -> "I18n":
        default = normalize_lang(get_env("BOT_LANG_DEFAULT", FALLBACK)) or FALLBACK
        auto = get_env("BOT_LANG_AUTODETECT", "true").lower() not in ("0", "false", "no", "off")
        return cls(default, auto)

    def resolve(self, store, platform: str, user_id: str | int, text: str | None = None,
                locale: str | None = None) -> str:
        """決定回覆語言：關閉自動偵測 -> 固定預設；使用者明確選過 -> 用它；否則看這句話／平台語系／上次紀錄。"""
        if not self.autodetect:
            return self.default_lang
        pref = store.get_lang_pref(platform, user_id)
        if pref and pref[1]:
            return pref[0]
        lang = detect_lang(text) or normalize_lang(locale) or (pref[0] if pref else None)
        if lang is None:
            return self.default_lang
        if not pref or pref[0] != lang:
            store.set_lang_pref(platform, user_id, lang, explicit=False)
        return lang

    def switch(self, store, platform: str, user_id: str | int, lang: str) -> str:
        """使用者明確切換；固定單一語言時不改偏好，回傳「無法切換」的說明。"""
        if not self.autodetect:
            return t(self.default_lang, "lang.locked")
        store.set_lang_pref(platform, user_id, lang, explicit=True)
        return t(lang, "lang.switched")
