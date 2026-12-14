"""Hardened zero-dependency HTTP server for PulseWatch.

Binds strictly to 127.0.0.1:8787 by default behind Caddy/Cloudflare.
"""

from __future__ import annotations

import argparse
import collections
import html
import http.cookies
import json
import logging
import os
from pathlib import Path
import re
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from . import __version__
from .croncheck import evaluate_schedule
from .db import (
    LicenseError,
    MonitorPaused,
    NotFoundError,
    QuotaExceeded,
    Store,
    ValidationError,
)
from .engine import AlertEvent, HeartbeatEngine
from .notifiers import (
    DingTalkNotifier,
    FeishuNotifier,
    LogNotifier,
    Notifier,
    WeComNotifier,
    dispatch,
    mask_url,
)
from .ui import SEO_ROUTES, render_page

log = logging.getLogger("pulsewatch.web")

MAX_BODY_BYTES = 16384
SESSION_COOKIE = "pw_session"
PING_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SANDBOX_PREFIX = "try_"
SANDBOX_TTL_SECONDS = 24 * 3600
SANDBOX_MAX_ITEMS = 512

FAVICON_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    b'<rect width="64" height="64" rx="12" fill="#181b20"/>'
    b'<rect x="4" y="4" width="56" height="56" rx="9" fill="none" stroke="#2e343e" stroke-width="1.5"/>'
    b'<polyline points="9,34 20,34 25,18 32,47 38,26 43,34 54,34" fill="none" stroke="#e8523a" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'
    b'<circle cx="51" cy="14" r="4.5" fill="#22c55e"/>'
    b'</svg>'
)
SECURITY_TXT = (
    b"Contact: https://github.com/stackpulse-lab/pulsewatch/security/advisories\n"
    b"Canonical: https://hook.kogasa.xyz/.well-known/security.txt\n"
    b"Preferred-Languages: zh, en\n"
    b"Expires: 2027-12-31T23:59:59.000Z\n"
)
OG_PNG_PATH = Path(__file__).resolve().parent / "assets" / "og.png"
ALLOWED_WEBHOOK_HOSTS = {
    "feishu": {"open.feishu.cn", "open.larksuite.com"},
    "wecom": {"qyapi.weixin.qq.com"},
    "dingtalk": {"oapi.dingtalk.com"},
}
BADGE_COLORS = {
    "up": "#22c55e",
    "new": "#38bdf8",
    "late": "#f59e0b",
    "down": "#ef4444",
    "paused": "#64748b",
    "unknown": "#475569",
}


def validate_webhook_url(kind: str, url: str) -> str:
    """Strict SSRF guard: HTTPS only + official Feishu/WeCom/DingTalk hosts."""
    url = (url or "").strip()
    allowed = ALLOWED_WEBHOOK_HOSTS.get(kind)
    if not allowed:
        raise ValidationError("unsupported channel kind")
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https":
        raise ValidationError("webhook URL must use https://")
    host = (parts.hostname or "").lower()
    if host not in allowed:
        raise ValidationError(f"webhook host not allowlisted for {kind}: allowed={sorted(allowed)}")
    if parts.port not in (None, 443):
        raise ValidationError("webhook URL must use default HTTPS port 443")
    if not parts.path or parts.path == "/":
        raise ValidationError("webhook URL path missing")
    return url


def render_badge_svg(label: str, state: str) -> str:
    color = BADGE_COLORS.get(state, BADGE_COLORS["unknown"])
    safe_label = html.escape(label[:28])
    safe_state = html.escape(state.upper())
    w1 = max(72, len(safe_label) * 7 + 16)
    w2 = max(56, len(safe_state) * 8 + 16)
    total = w1 + w2
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="20" role="img" aria-label="{safe_label}: {safe_state}">'
        f'<rect width="{w1}" height="20" rx="3" fill="#1e293b"/>'
        f'<rect x="{w1}" width="{w2}" height="20" rx="3" fill="{color}"/>'
        f'<rect x="{w1}" width="4" height="20" fill="{color}"/>'
        f'<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,sans-serif" font-size="11">'
        f'<text x="{w1/2:.1f}" y="14">{safe_label}</text>'
        f'<text x="{w1 + w2/2:.1f}" y="14" font-weight="bold">{safe_state}</text>'
        f"</g></svg>"
    )


class RateLimiter:
    """Bounded in-memory sliding-window rate limiter per IP + bucket."""

    def __init__(self, max_keys: int = 4096) -> None:
        self._lock = threading.Lock()
        self._hits: Dict[str, Deque[float]] = {}
        self._max_keys = max_keys

    def allow(self, key: str, limit: int, window_s: float, now: Optional[float] = None) -> bool:
        ts = now if now is not None else time.monotonic()
        cutoff = ts - window_s
        with self._lock:
            if len(self._hits) > self._max_keys and key not in self._hits:
                self._hits.clear()
            dq = self._hits.setdefault(key, collections.deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                return False
            dq.append(ts)
            return True


class PulseWatchApp:
    """Thread-safe application state shared by HTTP handlers and watchdog."""

    def __init__(
        self,
        db_path: str = ":memory:",
        base_url: str = "https://hook.kogasa.xyz",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.store = Store(db_path)
        self.base_url = base_url.rstrip("/")
        self.engine = HeartbeatEngine(self.store, base_url=self.base_url, clock=clock)
        self.lock = threading.RLock()
        self.limiter = RateLimiter()
        self.started_at = time.time()
        self._sandboxes: Dict[str, Dict[str, Any]] = {}
        self._pages = {r: render_page(self.base_url, __version__, r).encode("utf-8") for r in SEO_ROUTES}


    def _prune_sandboxes(self, now_ts: int) -> None:
        expired = [k for k, v in self._sandboxes.items() if v["expires_ts"] <= now_ts]
        for k in expired:
            self._sandboxes.pop(k, None)
        while len(self._sandboxes) >= SANDBOX_MAX_ITEMS:
            oldest = min(self._sandboxes.items(), key=lambda kv: kv[1]["created_ts"])[0]
            self._sandboxes.pop(oldest, None)

    def create_sandbox(self) -> Dict[str, Any]:
        now_ts = self.engine.now()
        with self.lock:
            self._prune_sandboxes(now_ts)
            token = SANDBOX_PREFIX + secrets.token_urlsafe(12).replace("-", "").replace("_", "")[:16]
            expires_ts = now_ts + SANDBOX_TTL_SECONDS
            rec: Dict[str, Any] = {
                "token": token,
                "created_ts": now_ts,
                "expires_ts": expires_ts,
                "ping_count": 0,
                "last_ping_ts": None,
                "last_ua": "",
                "last_ip": "",
            }
            self._sandboxes[token] = rec
        ping_url = f"{self.base_url}/ping/{token}"
        return {
            "ok": True,
            "token": token,
            "status": "waiting",
            "ping_url": ping_url,
            "curl_cmd": f"curl -fsS -m 10 {ping_url}",
            "created_ts": now_ts,
            "expires_ts": expires_ts,
            "ping_count": 0,
            "last_ping_ts": None,
        }

    def get_sandbox(self, token: str) -> Optional[Dict[str, Any]]:
        now_ts = self.engine.now()
        with self.lock:
            rec = self._sandboxes.get(token)
            if not rec or rec["expires_ts"] <= now_ts:
                self._sandboxes.pop(token, None)
                return None
            ping_url = f"{self.base_url}/ping/{token}"
            return {
                "ok": True,
                "token": token,
                "status": "up" if rec["ping_count"] > 0 else "waiting",
                "ping_url": ping_url,
                "curl_cmd": f"curl -fsS -m 10 {ping_url}",
                "created_ts": rec["created_ts"],
                "expires_ts": rec["expires_ts"],
                "ping_count": rec["ping_count"],
                "last_ping_ts": rec["last_ping_ts"],
                "last_ua": rec["last_ua"],
            }

    def ping_sandbox(self, token: str, source_ip: str = "", user_agent: str = "") -> Optional[Dict[str, Any]]:
        now_ts = self.engine.now()
        with self.lock:
            rec = self._sandboxes.get(token)
            if not rec or rec["expires_ts"] <= now_ts:
                self._sandboxes.pop(token, None)
                return None
            rec["ping_count"] += 1
            rec["last_ping_ts"] = now_ts
            rec["last_ip"] = (source_ip or "")[:64]
            rec["last_ua"] = (user_agent or "")[:80]
            return {
                "ok": True,
                "status": "up",
                "sandbox": True,
                "ping_count": rec["ping_count"],
                "last_ping_ts": now_ts,
            }

    def build_notifiers(self, user_id: int) -> List[Notifier]:
        channels = self.store.list_channels(user_id)
        out: List[Notifier] = []
        for ch in channels:
            kind, url = ch["kind"], ch["target_url"]
            try:
                validate_webhook_url(kind, url)
                if kind == "feishu":
                    out.append(FeishuNotifier(url))
                elif kind == "wecom":
                    out.append(WeComNotifier(url))
                elif kind == "dingtalk":
                    out.append(DingTalkNotifier(url, secret=ch.get("secret")))
            except Exception:
                continue
        if not out:
            out.append(LogNotifier())
        return out

    def dispatch_event(self, event: AlertEvent) -> None:
        with self.lock:
            notifiers = self.build_notifiers(event.user_id)
        dispatch(self.store, event, notifiers)

    def run_watchdog_once(self) -> int:
        with self.lock:
            events = self.engine.check()
        for ev in events:
            try:
                self.dispatch_event(ev)
            except Exception as exc:
                log.warning("watchdog dispatch error: %r", exc)
        return len(events)

    def close(self) -> None:
        with self.lock:
            self.store.close()


def _make_handler(app: PulseWatchApp):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"PulseWatch/{__version__}"
        sys_version = ""

        def log_message(self, fmt: str, *args: Any) -> None:
            log.info("%s - %s", self._client_ip(), fmt % args)

        def _client_ip(self) -> str:
            peer = self.client_address[0] if self.client_address else "0.0.0.0"
            if peer in ("127.0.0.1", "::1"):
                cf_ip = (self.headers.get("CF-Connecting-IP") or "").strip()
                if cf_ip:
                    return cf_ip[:64]
                xff = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
                if xff:
                    return xff[:64]
            return peer

        def _send_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'",
            )

        def _send_json(self, code: int, payload: Dict[str, Any], extra_headers: Optional[List[Tuple[str, str]]] = None) -> None:
            raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()
            for k, v in extra_headers or []:
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)

        def _send_bytes(self, code: int, ctype: str, raw: bytes, cache: str = "no-cache") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", cache)
            self._send_security_headers()
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)

        def _read_json(self) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[int, str]]]:
            cl = self.headers.get("Content-Length")
            try:
                length = int(cl) if cl is not None else 0
            except ValueError:
                return None, (400, "invalid Content-Length")
            if length < 0 or length > MAX_BODY_BYTES:
                return None, (413, f"request body exceeds {MAX_BODY_BYTES} bytes")
            if length == 0:
                return {}, None
            raw = self.rfile.read(length)
            try:
                obj = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None, (400, "invalid JSON payload")
            if not isinstance(obj, dict):
                return None, (400, "JSON body must be an object")
            return obj, None

        def _session_token(self) -> str:
            auth = (self.headers.get("Authorization") or "").strip()
            if auth.lower().startswith("bearer "):
                return auth[7:].strip()
            raw_cookie = self.headers.get("Cookie") or ""
            if raw_cookie:
                jar = http.cookies.SimpleCookie()
                try:
                    jar.load(raw_cookie)
                except http.cookies.CookieError:
                    return ""
                morsel = jar.get(SESSION_COOKIE)
                if morsel:
                    return morsel.value.strip()
            return ""

        def _current_user(self) -> Optional[Dict[str, Any]]:
            token = self._session_token()
            if not token:
                return None
            with app.lock:
                return app.store.get_user_by_session(token)

        def _cookie_header(self, token: str, clear: bool = False) -> Tuple[str, str]:
            secure = "; Secure" if app.base_url.startswith("https://") else ""
            if clear:
                return ("Set-Cookie", f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0{secure}")
            return ("Set-Cookie", f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000{secure}")

        def _rate_check(self, bucket: str, limit: int, window_s: float) -> bool:
            key = f"{bucket}:{self._client_ip()}"
            if not app.limiter.allow(key, limit, window_s):
                self._send_json(429, {"ok": False, "error": "rate limit exceeded; slow down"})
                return False
            return True

        def do_HEAD(self) -> None:
            self.do_GET()

        def do_GET(self) -> None:
            path = urllib.parse.urlsplit(self.path).path
            if path == "/index.html":
                path = "/"
            if path in app._pages:
                self._send_bytes(200, "text/html; charset=utf-8", app._pages[path], cache="public, max-age=60")
                return
            if path == "/healthz":
                self._send_json(200, {"ok": True, "version": __version__, "uptime_s": int(time.time() - app.started_at)})
                return
            if path == "/robots.txt":
                robots = (
                    "User-agent: *\n"
                    "Allow: /\n"
                    "Disallow: /api/\n"
                    "Disallow: /ping/\n"
                    f"Sitemap: {app.base_url}/sitemap.xml\n"
                ).encode("utf-8")
                self._send_bytes(200, "text/plain; charset=utf-8", robots, cache="public, max-age=3600")
                return
            if path == "/sitemap.xml":
                urls_xml = "\n".join(
                    f'  <url><loc>{html.escape(app.base_url)}{r}</loc><changefreq>weekly</changefreq><priority>{"1.0" if r == "/" else "0.8"}</priority></url>'
                    for r in SEO_ROUTES
                )
                sitemap = (
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                    f"{urls_xml}\n"
                    "</urlset>\n"
                ).encode("utf-8")
                self._send_bytes(200, "application/xml; charset=utf-8", sitemap, cache="public, max-age=3600")
                return
            if path == "/favicon.svg" or path == "/favicon.ico":
                self._send_bytes(200, "image/svg+xml; charset=utf-8", FAVICON_SVG, cache="public, max-age=86400")
                return
            if path == "/og.png":
                if OG_PNG_PATH.exists():
                    self._send_bytes(200, "image/png", OG_PNG_PATH.read_bytes(), cache="public, max-age=86400")
                else:
                    self._send_json(404, {"ok": False, "error": "og image not found"})
                return
            if path in ("/.well-known/security.txt", "/security.txt"):
                self._send_bytes(200, "text/plain; charset=utf-8", SECURITY_TXT, cache="public, max-age=86400")
                return
            if path.startswith("/ping/"):
                self._handle_ping(path[len("/ping/"):])
                return
            if path.startswith("/badge/") and path.endswith(".svg"):
                self._handle_badge(path[len("/badge/"):-4])
                return
            if path == "/api/dashboard":
                if not self._rate_check("api", 60, 60):
                    return
                self._handle_dashboard()
                return
            if path.startswith("/api/sandbox/"):
                if not self._rate_check("sandbox_poll", 120, 60):
                    return
                tok = path[len("/api/sandbox/"):]
                if not tok.startswith(SANDBOX_PREFIX) or not PING_TOKEN_RE.match(tok):
                    return self._send_json(404, {"ok": False, "error": "sandbox not found or expired"})
                info = app.get_sandbox(tok)
                if not info:
                    return self._send_json(404, {"ok": False, "error": "sandbox not found or expired"})
                return self._send_json(200, info)
            self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:
            path = urllib.parse.urlsplit(self.path).path
            if path.startswith("/ping/"):
                self._handle_ping(path[len("/ping/"):])
                return
            if path == "/api/sandbox":
                if not self._rate_check("sandbox_create", 10, 3600):
                    return
                return self._send_json(201, app.create_sandbox())
            if path == "/api/cron-check":
                if not self._rate_check("cron", 30, 60):
                    return
                body, err = self._read_json()
                if err:
                    return self._send_json(err[0], {"ok": False, "error": err[1]})
                res = evaluate_schedule(
                    str(body.get("expr", "")),
                    kind=str(body.get("kind", "cron")),
                    tz_name=str(body.get("tz", "Asia/Shanghai")),
                    count=body.get("count", 5),
                )
                return self._send_json(200 if res.get("ok") else 400, res)
            if path == "/api/workspaces":
                if not self._rate_check("register", 5, 3600):
                    return
                body, err = self._read_json()
                if err:
                    return self._send_json(err[0], {"ok": False, "error": err[1]})
                try:
                    with app.lock:
                        user = app.store.create_user(str(body.get("email", "")))
                        key = app.store.create_session(user["id"])
                except ValidationError as exc:
                    return self._send_json(400, {"ok": False, "error": str(exc)})
                return self._send_json(201, {"ok": True, "email": user["email"], "workspace_key": key}, extra_headers=[self._cookie_header(key)])
            if path == "/api/login":
                if not self._rate_check("login", 20, 60):
                    return
                body, err = self._read_json()
                if err:
                    return self._send_json(err[0], {"ok": False, "error": err[1]})
                key = str(body.get("workspace_key", "")).strip()
                with app.lock:
                    user = app.store.get_user_by_session(key)
                if not user:
                    return self._send_json(401, {"ok": False, "error": "invalid workspace key"})
                return self._send_json(200, {"ok": True, "email": user["email"]}, extra_headers=[self._cookie_header(key)])
            if path == "/api/logout":
                return self._send_json(200, {"ok": True}, extra_headers=[self._cookie_header("", clear=True)])

            if not self._rate_check("api", 60, 60):
                return
            user = self._current_user()
            if not user:
                return self._send_json(401, {"ok": False, "error": "authentication required"})
            body, err = self._read_json()
            if err:
                return self._send_json(err[0], {"ok": False, "error": err[1]})

            if path == "/api/monitors":
                try:
                    period = int(body.get("period_seconds", 3600))
                    grace = int(body.get("grace_seconds", 300))
                except (TypeError, ValueError):
                    return self._send_json(400, {"ok": False, "error": "period_seconds and grace_seconds must be integers"})
                try:
                    with app.lock:
                        mon = app.engine.create_monitor(user["id"], str(body.get("name", "")), period, grace)
                except QuotaExceeded as exc:
                    # Structured payload so the console can render an upgrade CTA
                    # instead of a dead-end error at the free-tier limit.
                    return self._send_json(
                        402,
                        {
                            "ok": False,
                            "error": str(exc),
                            "code": "quota_exceeded",
                            "upgrade_url": "https://afdian.com/a/stackpulse-lab",
                        },
                    )
                except ValidationError as exc:
                    return self._send_json(400, {"ok": False, "error": str(exc)})
                return self._send_json(201, {"ok": True, "monitor": mon})

            m_pause = re.fullmatch(r"/api/monitors/(\d+)/pause", path)
            if m_pause:
                mid = int(m_pause.group(1))
                with app.lock:
                    try:
                        mon = app.store.get_monitor(mid)
                    except NotFoundError:
                        return self._send_json(404, {"ok": False, "error": "monitor not found"})
                    if int(mon["user_id"]) != int(user["id"]):
                        return self._send_json(404, {"ok": False, "error": "monitor not found"})
                    updated = app.engine.pause(mid, paused=bool(body.get("paused", True)))
                return self._send_json(200, {"ok": True, "monitor": updated})

            if path == "/api/channels":
                kind = str(body.get("kind", "")).strip()
                try:
                    url = validate_webhook_url(kind, str(body.get("target_url", "")))
                    secret = str(body.get("secret", "")).strip() or None
                    with app.lock:
                        if len(app.store.list_channels(user["id"])) >= 5:
                            return self._send_json(400, {"ok": False, "error": "maximum 5 channels per workspace"})
                        ch = app.store.add_channel(user["id"], kind, url, secret=secret)
                except ValidationError as exc:
                    return self._send_json(400, {"ok": False, "error": str(exc)})
                return self._send_json(201, {"ok": True, "channel": {"id": ch["id"], "kind": ch["kind"], "target_masked": mask_url(ch["target_url"])}})

            if path == "/api/license":
                key = str(body.get("key", "")).strip()
                try:
                    with app.lock:
                        updated_user = app.store.activate_license(user["id"], key)
                except (LicenseError, ValueError) as exc:
                    return self._send_json(400, {"ok": False, "error": str(exc)})
                return self._send_json(200, {"ok": True, "plan": updated_user["plan"], "expires_ts": updated_user["license_expires_ts"]})

            self._send_json(404, {"ok": False, "error": "not found"})

        def do_DELETE(self) -> None:
            path = urllib.parse.urlsplit(self.path).path
            if not self._rate_check("api", 60, 60):
                return
            user = self._current_user()
            if not user:
                return self._send_json(401, {"ok": False, "error": "authentication required"})

            m_mon = re.fullmatch(r"/api/monitors/(\d+)", path)
            if m_mon:
                mid = int(m_mon.group(1))
                with app.lock:
                    try:
                        mon = app.store.get_monitor(mid)
                    except NotFoundError:
                        return self._send_json(404, {"ok": False, "error": "monitor not found"})
                    if int(mon["user_id"]) != int(user["id"]):
                        return self._send_json(404, {"ok": False, "error": "monitor not found"})
                    app.store.delete_monitor(mid)
                return self._send_json(200, {"ok": True})

            m_ch = re.fullmatch(r"/api/channels/(\d+)", path)
            if m_ch:
                cid = int(m_ch.group(1))
                with app.lock:
                    deleted = app.store.delete_channel(user["id"], cid)
                if not deleted:
                    return self._send_json(404, {"ok": False, "error": "channel not found"})
                return self._send_json(200, {"ok": True})

            self._send_json(404, {"ok": False, "error": "not found"})

        def _handle_ping(self, token: str) -> None:
            if not self._rate_check("ping", 60, 60):
                return
            if not PING_TOKEN_RE.match(token):
                return self._send_json(404, {"ok": False, "error": "unknown monitor token"})
            if token.startswith(SANDBOX_PREFIX):
                sres = app.ping_sandbox(token, source_ip=self._client_ip(), user_agent=(self.headers.get("User-Agent") or "")[:120])
                if not sres:
                    return self._send_json(404, {"ok": False, "error": "sandbox token expired or unknown"})
                return self._send_json(200, sres)
            try:
                with app.lock:
                    res = app.engine.ping(token, source_ip=self._client_ip(), user_agent=(self.headers.get("User-Agent") or "")[:120])
            except NotFoundError:
                return self._send_json(404, {"ok": False, "error": "unknown monitor token"})
            except MonitorPaused:
                return self._send_json(409, {"ok": False, "error": "monitor is paused"})
            if res.get("event"):
                try:
                    app.dispatch_event(res["event"])
                except Exception as exc:
                    log.warning("recovery dispatch error: %r", exc)
            self._send_json(200, {"ok": True, "status": "up", "recovered": bool(res.get("recovered"))})

        def _handle_badge(self, token: str) -> None:
            if not self._rate_check("badge", 120, 60):
                return
            if not PING_TOKEN_RE.match(token):
                return self._send_bytes(404, "image/svg+xml; charset=utf-8", render_badge_svg("PulseWatch", "unknown").encode("utf-8"))
            with app.lock:
                mon = app.store.get_monitor_by_token(token)
                if not mon:
                    return self._send_bytes(404, "image/svg+xml; charset=utf-8", render_badge_svg("PulseWatch", "unknown").encode("utf-8"))
                dash = app.engine.dashboard(mon["user_id"])
            item = next((m for m in dash["monitors"] if m["token"] == token), None)
            state = item["state"] if item else "unknown"
            self._send_bytes(200, "image/svg+xml; charset=utf-8", render_badge_svg(mon["name"], state).encode("utf-8"), cache="no-cache, no-store, must-revalidate")

        def _handle_dashboard(self) -> None:
            user = self._current_user()
            if not user:
                return self._send_json(401, {"ok": False, "error": "authentication required"})
            with app.lock:
                dash = app.engine.dashboard(user["id"])
                channels = app.store.list_channels(user["id"])
                alerts = app.store.list_recent_alerts_for_user(user["id"], limit=20)
            for m in dash["monitors"]:
                ping_url = f"{app.base_url}/ping/{m['token']}"
                m["ping_url"] = ping_url
                m["badge_url"] = f"/badge/{m['token']}.svg"
                m["curl_cmd"] = f"curl -fsS -m 10 --retry 3 {ping_url}"
            self._send_json(
                200,
                {
                    "ok": True,
                    "email": user["email"],
                    "plan": dash["plan"],
                    "limit": dash["limit"],
                    "used": dash["used"],
                    "expires_ts": dash.get("expires_ts"),
                    "monitors": dash["monitors"],
                    "channels": [{"id": c["id"], "kind": c["kind"], "target_masked": mask_url(c["target_url"])} for c in channels],
                    "alerts": alerts,
                },
            )

    return Handler


def create_server(host: str = "127.0.0.1", port: int = 8787, db_path: str = ":memory:", base_url: str = "https://hook.kogasa.xyz") -> Tuple[ThreadingHTTPServer, PulseWatchApp]:
    app = PulseWatchApp(db_path=db_path, base_url=base_url)
    server = ThreadingHTTPServer((host, port), _make_handler(app))
    return server, app


def _watchdog_loop(app: PulseWatchApp, stop_event: threading.Event, interval_s: float) -> None:
    while not stop_event.wait(interval_s):
        try:
            app.run_watchdog_once()
        except Exception as exc:
            log.error("watchdog tick error: %r", exc)


def main(argv: Optional[List[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(prog="pulsewatch.web", description="PulseWatch HTTP server")
    ap.add_argument("--host", default=os.environ.get("PULSEWATCH_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PULSEWATCH_PORT", "8787")))
    ap.add_argument("--db", default=os.environ.get("PULSEWATCH_DB", "/var/lib/pulsewatch/pulsewatch.db"))
    ap.add_argument("--base-url", default=os.environ.get("PULSEWATCH_BASE_URL", "https://hook.kogasa.xyz"))
    ap.add_argument("--check-interval", type=float, default=30.0)
    args = ap.parse_args(argv)

    server, app = create_server(host=args.host, port=args.port, db_path=args.db, base_url=args.base_url)
    stop_event = threading.Event()
    t = threading.Thread(target=_watchdog_loop, args=(app, stop_event, args.check_interval), daemon=True)
    t.start()
    log.info("PulseWatch v%s listening on http://%s:%d (db=%s)", __version__, args.host, args.port, args.db)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        server.server_close()
        app.close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
