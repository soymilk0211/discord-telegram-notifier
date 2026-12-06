"""規則式意圖辨識：整句比對（不分大小寫、容忍空白／標點／客套話），不做子字串猜測。

只有「整句就是一個指令」才算命中，所以 "I want to subscribe my cousin to a newsletter" 這類
一般聊天句不會被誤判；辨識不了就回 None，交給雙語提示（或可選的 LLM 備援）。
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

from .templates import DEFAULT_TOPICS

# 意圖白名單；LLM 備援也只能回這些（見 llm_fallback.py）
INTENTS: tuple[str, ...] = ("subscribe", "unsubscribe", "status", "help", "lang_en", "lang_zh")

_PATTERNS: dict[str, tuple[str, ...]] = {
    "subscribe": (r"subscribe( me)?", r"sub", r"follow", r"topics?", r"menu", r"訂閱(通知|主題)?", r"主題", r"選單"),
    "unsubscribe": (
        r"unsubscribe( me)?", r"unsub", r"stop( notifications?| alerts?| messages?)?",
        r"cancel (my )?subscriptions?", r"opt out", r"取消訂閱", r"退訂", r"停止通知", r"取消通知",
    ),
    "status": (
        r"status", r"(my )?subscriptions?", r"my topics?", r"what am i subscribed to",
        r"(我的)?訂閱(狀態|清單|列表)?", r"狀態", r"我訂了什麼",
    ),
    "help": (r"help", r"start", r"hi", r"hello", r"hey", r"commands?", r"\?", r"說明", r"幫助", r"指令", r"你好", r"哈囉", r"怎麼用"),
    "lang_en": (r"english", r"en", r"in english", r"switch to english", r"(切換|換)?(成)?英文", r"英語"),
    "lang_zh": (
        r"chinese", r"zh", r"中文", r"繁體中文", r"in chinese", r"switch to chinese",
        r"(切換|換)?(成)?中文", r"國語",
    ),
}
_COMPILED = {k: [re.compile(p) for p in v] for k, v in _PATTERNS.items()}
_TOPIC_CMD = re.compile(r"(?P<verb>subscribe|unsubscribe|follow|訂閱|取消訂閱|退訂)\s*(to\s+)?(?P<topic>[a-z\-]+(?: [a-z\-]+)?)")
_PRE = re.compile(r"^(please |pls |can you |could you |i want to |i would like to |i'd like to |i wanna |請問|請|我要|我想要|我想|幫我)+")
_POST = re.compile(r"( please| pls| thanks| thank you| now| for me|謝謝|一下|吧|嗎)+$")
_NOISE = re.compile(r"[^\w\s\-?]|_", re.UNICODE)


class Match(NamedTuple):
    intent: str
    topic: str | None = None


def normalize(text: str) -> str:
    s = unicodedata.normalize("NFKC", text or "").lower()
    s = _NOISE.sub(" ", s)
    s = " ".join(s.split())
    for _ in range(2):  # 客套話可能前後疊加
        s = _POST.sub("", _PRE.sub("", s)).strip()
    return s


def match_intent(text: str | None) -> Match | None:
    if not text or len(text) > 80:  # 指令都很短；長句一律當聊天
        return None
    s = normalize(text)
    if not s:
        return None
    tm = _TOPIC_CMD.fullmatch(s)
    if tm:
        topic = tm["topic"].replace(" ", "-")
        if topic in DEFAULT_TOPICS:
            verb = tm["verb"]
            return Match("unsubscribe" if verb in ("unsubscribe", "取消訂閱", "退訂") else "subscribe", topic)
    for intent, pats in _COMPILED.items():
        if any(p.fullmatch(s) for p in pats):
            return Match(intent)
    return None
