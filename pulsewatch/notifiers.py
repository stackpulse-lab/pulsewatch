"""Alert delivery adapters (Feishu / DingTalk / WeCom / email / log).

All adapters expose ``send(text) -> Delivery`` and never raise for a delivery
failure: the caller records the result in the ``alerts`` table. Webhook URLs
contain credentials, so every surfaced target and error message is masked.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence

from .db import Store
from .engine import AlertEvent

log = logging.getLogger("pulsewatch.notify")

# (url, body_bytes, timeout) -> (status, body_text)
Opener = Callable[[str, bytes, float], "tuple[int, str]"]


@dataclass
class Delivery:
    channel: str
    ok: bool
    target_masked: str
    error: Optional[str] = None


def mask_url(url: str) -> str:
    """Keep scheme + host, hide path/query where tokens live."""
    try:
        parts = urllib.parse.urlsplit(url or "")
    except ValueError:
        return "***"
    if not parts.scheme or not parts.netloc:
        return "***"
    return f"{parts.scheme}://{parts.netloc}/***"


def mask_email(address: str) -> str:
    local, _, domain = (address or "").partition("@")
    if not domain:
        return "***"
    keep = local[:1] if local else ""
    return f"{keep}***@{domain}"


def _urllib_post(url: str, data: bytes, timeout: float = 5.0) -> "tuple[int, str]":
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return int(response.status), response.read(65536).decode("utf-8", "replace")


class Notifier:
    channel = "unknown"

    def send(self, text: str, subject: Optional[str] = None) -> Delivery:  # pragma: no cover
        raise NotImplementedError

    def _target(self) -> str:
        return self.channel


class WebhookNotifier(Notifier):
    """Shared JSON POST logic; subclasses only define the payload shape."""

    channel = "webhook"
    timeout = 5.0

    def __init__(self, url: str, opener: Optional[Opener] = None, timeout: float = 5.0):
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            raise ValueError("webhook url must start with http:// or https://")
        self.url = url
        self.opener = opener or _urllib_post
        self.timeout = timeout

    def build_payload(self, text: str) -> Dict[str, Any]:  # pragma: no cover - interface
        raise NotImplementedError

    def endpoint(self) -> str:
        return self.url

    def _target(self) -> str:
        return mask_url(self.url)

    def send(self, text: str, subject: Optional[str] = None) -> Delivery:
        payload = self.build_payload(text)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            status, response_text = self.opener(self.endpoint(), body, self.timeout)
        except Exception as exc:  # network, TLS, timeout
            # Never echo the URL (it embeds the token); exception text may too.
            return Delivery(self.channel, False, self._target(), type(exc).__name__)
        if not 200 <= int(status) < 300:
            return Delivery(self.channel, False, self._target(), f"http_status_{status}")
        problem = _business_error(response_text)
        if problem:
            return Delivery(self.channel, False, self._target(), problem)
        return Delivery(self.channel, True, self._target())


def _business_error(response_text: str) -> Optional[str]:
    """Feishu/DingTalk/WeCom return errcode/code 0 on success."""
    try:
        data = json.loads(response_text) if response_text else {}
    except ValueError:
        return None  # non-JSON success body: treat HTTP 2xx as success
    if not isinstance(data, dict):
        return None
    for key in ("errcode", "code", "StatusCode"):
        if key in data:
            try:
                code = int(data[key])
            except (TypeError, ValueError):
                continue
            if code != 0:
                message = str(data.get("errmsg") or data.get("msg") or data.get("StatusMessage") or "")
                return f"{key}_{code}" + (f": {message[:120]}" if message else "")
    return None


def _append_signature(url: str, timestamp: str, sign: str) -> str:
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}timestamp={timestamp}&sign={sign}"


def feishu_sign(timestamp: str, secret: str) -> str:
    """Feishu custom-bot HMAC-SHA256: key = timestamp + "\\n" + secret, empty body."""
    key = f"{timestamp}\n{secret}".encode("utf-8")
    return base64.b64encode(hmac.new(key, b"", hashlib.sha256).digest()).decode("ascii")


def dingtalk_sign(timestamp: str, secret: str) -> str:
    """DingTalk custom-bot HMAC-SHA256: key = secret, body = timestamp + "\\n" + secret."""
    string_to_sign = f"{timestamp}\n{secret}".encode("utf-8")
    return base64.b64encode(
        hmac.new(secret.encode("utf-8"), string_to_sign, hashlib.sha256).digest()
    ).decode("ascii")


class FeishuNotifier(WebhookNotifier):
    channel = "feishu"

    def __init__(
        self,
        url: str,
        secret: Optional[str] = None,
        opener: Optional[Opener] = None,
        timeout: float = 5.0,
        clock: Callable[[], float] = time.time,
    ):
        super().__init__(url, opener=opener, timeout=timeout)
        self.secret = secret
        self.clock = clock

    def endpoint(self) -> str:
        if not self.secret:
            return self.url
        timestamp = str(int(self.clock()))
        sign = urllib.parse.quote_plus(feishu_sign(timestamp, self.secret))
        return _append_signature(self.url, timestamp, sign)

    def build_payload(self, text: str) -> Dict[str, Any]:
        return {"msg_type": "text", "content": {"text": text}}


class WeComNotifier(WebhookNotifier):
    channel = "wecom"

    def build_payload(self, text: str) -> Dict[str, Any]:
        return {"msgtype": "text", "text": {"content": text}}


class DingTalkNotifier(WebhookNotifier):
    channel = "dingtalk"

    def __init__(
        self,
        url: str,
        secret: Optional[str] = None,
        opener: Optional[Opener] = None,
        timeout: float = 5.0,
        clock: Callable[[], float] = time.time,
    ):
        super().__init__(url, opener=opener, timeout=timeout)
        self.secret = secret
        self.clock = clock

    def endpoint(self) -> str:
        if not self.secret:
            return self.url
        timestamp = str(int(self.clock() * 1000))
        sign = urllib.parse.quote_plus(dingtalk_sign(timestamp, self.secret))
        return _append_signature(self.url, timestamp, sign)

    def build_payload(self, text: str) -> Dict[str, Any]:
        return {"msgtype": "text", "text": {"content": text}}


class EmailNotifier(Notifier):
    """Bridge to the host's existing mail sender (no SMTP code here).

    ``send_text(subject, body)`` must raise on failure; exceptions are captured
    as a failed delivery instead of propagating.
    """

    channel = "email"

    def __init__(self, to: str, send_text: Callable[[str, str], Any]):
        if not to or "@" not in to:
            raise ValueError("a valid email address is required")
        self.to = to
        self.send_text = send_text

    def _target(self) -> str:
        return mask_email(self.to)

    def send(self, text: str, subject: Optional[str] = None) -> Delivery:
        subject = subject or (text.splitlines()[0] if text else "[PulseWatch] alert")
        try:
            self.send_text(subject, text)
        except Exception as exc:
            return Delivery(self.channel, False, self._target(), type(exc).__name__)
        return Delivery(self.channel, True, self._target())


class LogNotifier(Notifier):
    """Always-available fallback so an unconfigured account still has a trail."""

    channel = "log"

    def __init__(self, sink: Optional[Callable[[str], None]] = None):
        self.sink = sink or log.warning

    def send(self, text: str, subject: Optional[str] = None) -> Delivery:
        try:
            self.sink(text)
        except Exception as exc:
            return Delivery(self.channel, False, "log", type(exc).__name__)
        return Delivery(self.channel, True, "log")


class NotifierRegistry:
    """Per-user channel resolution; step 2 will load these from SQLite."""

    def __init__(self) -> None:
        self._by_user: Dict[int, List[Notifier]] = {}
        self._default: List[Notifier] = [LogNotifier()]

    def set(self, user_id: int, notifiers: Sequence[Notifier]) -> None:
        self._by_user[int(user_id)] = list(notifiers)

    def get(self, user_id: int) -> List[Notifier]:
        return list(self._by_user.get(int(user_id), self._default))


def dispatch(
    store: Store,
    event: AlertEvent,
    notifiers: Sequence[Notifier],
    now: Optional[int] = None,
) -> List[Delivery]:
    """Send one event to all channels and persist every delivery result."""
    ts = int(now if now is not None else event.ts)
    text = event.render_text()
    deliveries: List[Delivery] = []
    for notifier in notifiers:
        delivery = notifier.send(text, subject=event.subject())
        store.add_alert(
            event.monitor_id,
            event.kind,
            delivery.channel,
            delivery.ok,
            delivery.error,
            delivery.target_masked,
            ts=ts,
        )
        deliveries.append(delivery)
    return deliveries
