"""Website and price change monitoring utilities."""

from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
import threading
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Callable
from urllib.parse import urljoin, urlparse

import httpx

from .storage import SubscriptionStore


class _TextExtractor(HTMLParser):
    """Extract visible text from HTML, optionally scoped to an element id."""

    def __init__(self, target_id: str | None = None) -> None:
        super().__init__()
        self._target_id = target_id
        self._capture_depth = 0 if target_id else 1
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        if tag_lower in ("script", "style"):
            self._skip_depth += 1
            return
        if self._target_id:
            attr_dict = dict(attrs)
            if self._capture_depth > 0:
                self._capture_depth += 1
            elif attr_dict.get("id") == self._target_id:
                self._capture_depth = 1

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._target_id and self._capture_depth > 0:
            self._capture_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and self._capture_depth > 0:
            cleaned = data.strip()
            if cleaned:
                self._chunks.append(cleaned)

    def get_text(self) -> str:
        return " ".join(self._chunks)


def extract_text(html: str, element_id: str | None = None) -> str:
    """Extract normalized visible text from HTML (whole page or a specific element id)."""
    parser = _TextExtractor(target_id=element_id)
    parser.feed(html)
    parser.close()
    return re.sub(r"\s+", " ", parser.get_text()).strip()


def extract_price(text: str, pattern: str = r"(?:NT\$|\$)\s*([0-9][0-9,]*(?:\.[0-9]+)?)") -> float | None:
    """Extract the first numeric price matching `pattern` from text or HTML."""
    match = re.search(pattern, text)
    if not match:
        return None
    raw_num = match.group(1).replace(",", "")
    return float(raw_num)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class MonitorConfig:
    """Configuration for a single website or price monitor."""

    monitor_id: str
    label: str
    url: str
    topic: str = "site-updates"
    element_id: str | None = None
    price_pattern: str | None = None
    max_price: float | None = None


@dataclass(frozen=True)
class MonitorDiff:
    """Result of comparing a newly fetched page against the previous snapshot."""

    monitor_id: str
    label: str
    url: str
    changed: bool
    is_initial: bool
    old_value: str | None
    new_value: str | None
    old_hash: str | None
    new_hash: str
    threshold_triggered: bool = False


MAX_BYTES = 2_000_000  # 單頁大小上限，避免被超大回應拖垮
MAX_REDIRECTS = 3
MAX_SECONDS = 30.0  # 單次抓取總時間上限（timeout 只管每次讀取，擋不住慢速滴送）


# is_global 沒涵蓋的 IPv6 舊式區段：IPv4-compatible（::/96）與 site-local（fec0::/10）
_EXTRA_NON_PUBLIC = tuple(ipaddress.ip_network(n) for n in ("::/96", "fec0::/10"))


def _is_public_ip(ip: str) -> bool:
    """公開位址才放行；NAT64（64:ff9b::/96）與 IPv4-mapped 內嵌的 IPv4 也要是公開的。"""
    addr = ipaddress.ip_address(ip)
    if not addr.is_global or any(addr in n for n in _EXTRA_NON_PUBLIC):
        return False
    if isinstance(addr, ipaddress.IPv6Address):
        embedded = addr.ipv4_mapped or (
            ipaddress.IPv4Address(addr.packed[-4:]) if addr in ipaddress.ip_network("64:ff9b::/96") else None)
        if embedded is not None and not embedded.is_global:
            return False
    return True


def _check_public_http_url(url: str) -> None:
    """只允許 http(s)，且主機解析後都必須是公開 IP（擋 localhost／內網／雲端 metadata）。"""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("監控網址必須是 http(s)")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise ValueError(f"解析不到網址主機：{u.hostname}") from exc
    for info in infos:
        if not _is_public_ip(info[4][0]):
            raise ValueError(f"監控網址指向非公開位址（{u.hostname}），已拒絕")


class PageMonitor:
    """Fetches a public web page, detects diffs against SQLite snapshots, and notifies."""

    def __init__(
        self,
        store: SubscriptionStore,
        fetcher: Callable[[str], str] | None = None,
        timeout: float = 15.0,
        allow_private: bool = False,
    ) -> None:
        """allow_private 只給本機假伺服器測試／demo 用；正式使用請保持 False。

        檢查與連線各解析一次 DNS，所以連線後會再核對實際對端 IP（擋 DNS rebinding）；
        此時請求已送出但回應不會被讀取。若要接受不可信網址，仍建議在出口防火牆限制內網。
        """
        self._store = store
        self._fetcher = fetcher
        self._timeout = timeout
        self._allow_private = allow_private

    def fetch_html(self, url: str) -> str:
        if self._fetcher is not None:
            return self._fetcher(url)
        headers = {"User-Agent": "chat-bots-monitor/0.1"}
        deadline = time.monotonic() + MAX_SECONDS
        # 看門狗：標頭階段被慢速滴送時，httpx 的每次讀取 timeout 擋不住，所以到時直接關閉連線
        with httpx.Client(timeout=self._timeout, follow_redirects=False) as client:
            watchdog = threading.Timer(MAX_SECONDS, client.close)
            watchdog.daemon = True
            watchdog.start()
            try:
                return self._fetch(client, url, headers, deadline)
            except (httpx.HTTPError, RuntimeError) as exc:
                if time.monotonic() >= deadline:
                    raise ValueError(f"頁面讀取超過 {MAX_SECONDS:g} 秒，已放棄") from exc
                raise
            finally:
                watchdog.cancel()

    def _fetch(self, client: httpx.Client, url: str, headers: dict, deadline: float) -> str:
        for _ in range(MAX_REDIRECTS + 1):
            if self._allow_private:
                if not url.lower().startswith(("http://", "https://")):
                    raise ValueError("監控網址必須是 http(s)")
            else:
                _check_public_http_url(url)
            with client.stream("GET", url, headers=headers) as r:
                if not self._allow_private:
                    self._check_peer(r)
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])  # 每一跳都重新驗證
                    continue
                r.raise_for_status()
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if time.monotonic() > deadline:
                        raise ValueError(f"頁面讀取超過 {MAX_SECONDS:g} 秒，已放棄")
                    if len(body) > MAX_BYTES:
                        raise ValueError(f"頁面超過 {MAX_BYTES // 1_000_000} MB 上限，已放棄")
                return body.decode(r.encoding or "utf-8", errors="replace")
        raise ValueError("轉址次數過多")

    @staticmethod
    def _check_peer(response: httpx.Response) -> None:
        """核對實際連上的 IP 是公開位址；拿不到就拒絕（寧可失敗也不放行）。"""
        stream = response.extensions.get("network_stream")
        peer = stream.get_extra_info("server_addr") if stream is not None else None
        if not peer or not _is_public_ip(peer[0]):
            raise ValueError("連線的實際位址不是公開 IP，已拒絕")

    def check(self, config: MonitorConfig) -> MonitorDiff:
        """Fetch the target URL, compare with stored snapshot, and persist the new snapshot."""
        html = self.fetch_html(config.url)
        extracted = extract_text(html, element_id=config.element_id)
        observed_value: str = extracted
        threshold_triggered = False

        if config.price_pattern is not None:
            price = extract_price(extracted, pattern=config.price_pattern)
            if price is not None:
                observed_value = f"{price:g}"
                if config.max_price is not None and price <= config.max_price:
                    threshold_triggered = True

        new_hash = _sha256_text(observed_value)
        previous = self._store.get_monitor_snapshot(config.monitor_id)
        if previous is not None and previous.url != config.url:
            previous = None  # 同 id 換了網址：視為新目標，不拿舊頁面比對

        self._store.save_monitor_snapshot(
            monitor_id=config.monitor_id,
            url=config.url,
            content_hash=new_hash,
            extracted_value=observed_value,
        )

        if previous is None:
            return MonitorDiff(
                monitor_id=config.monitor_id,
                label=config.label,
                url=config.url,
                changed=False,
                is_initial=True,
                old_value=None,
                new_value=observed_value,
                old_hash=None,
                new_hash=new_hash,
                threshold_triggered=threshold_triggered,
            )

        changed = previous.content_hash != new_hash
        return MonitorDiff(
            monitor_id=config.monitor_id,
            label=config.label,
            url=config.url,
            changed=changed,
            is_initial=False,
            old_value=previous.extracted_value,
            new_value=observed_value,
            old_hash=previous.content_hash,
            new_hash=new_hash,
            threshold_triggered=threshold_triggered and changed,
        )

    def check_and_notify(
        self,
        config: MonitorConfig,
        notifier: Callable[[MonitorDiff], None],
        *,
        notify_on_initial: bool = False,
    ) -> MonitorDiff:
        """Run `check` and invoke `notifier(diff)` when a relevant change is detected."""
        diff = self.check(config)
        should_notify = diff.changed or (notify_on_initial and diff.is_initial)
        if config.max_price is not None and config.price_pattern is not None:
            should_notify = diff.threshold_triggered or (
                notify_on_initial and diff.is_initial and diff.threshold_triggered
            )
        if should_notify:
            notifier(diff)
        return diff
