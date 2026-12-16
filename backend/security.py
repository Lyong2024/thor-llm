"""Request hardening: HTTPS detection, CSRF checks, security headers, auth throttling."""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from urllib.parse import urlsplit

from fastapi import Request

_APP_CSP = (
    "default-src 'self'; "
    "base-uri 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "media-src 'self' blob:; "
    "worker-src 'self' blob:; "
    "manifest-src 'self'"
)
_DOCS_CSP = (
    "default-src 'self'; "
    "base-uri 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://cdn.jsdelivr.net; "
    "font-src 'self' data: https://cdn.jsdelivr.net; "
    "connect-src 'self'"
)
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
_PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


def _env_flag(name: str) -> bool | None:
    value = os.environ.get(name, "").strip().lower()
    if value in {"1", "true", "on", "yes"}:
        return True
    if value in {"0", "false", "off", "no"}:
        return False
    return None


def trust_proxy_headers() -> bool:
    return _env_flag("THOR_TRUST_PROXY") is True


def is_https(request: Request) -> bool:
    """Whether the browser reached the backend over TLS (directly or via trusted proxy)."""
    forced = _env_flag("THOR_COOKIE_SECURE")
    if forced is not None:
        return forced
    if request.url.scheme.lower() == "https":
        return True
    if trust_proxy_headers():
        proto = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
        return proto == "https"
    return False


def _same_origin(request: Request, value: str) -> bool:
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return False
    host = request.headers.get("host", "").strip().lower()
    if not host or parts.netloc.lower() != host:
        return False
    expected_scheme = "https" if is_https(request) else "http"
    return parts.scheme.lower() == expected_scheme


def csrf_allowed(request: Request) -> bool:
    """Reject cross-site cookie-authenticated writes to /api/ui/*."""
    if request.method.upper() in _SAFE_METHODS:
        return True
    path = request.url.path
    if not (path == "/api/ui" or path.startswith("/api/ui/")):
        return True
    sec_fetch = request.headers.get("sec-fetch-site", "").strip().lower()
    if sec_fetch == "cross-site":
        return False
    origin = request.headers.get("origin", "").strip()
    if origin:
        if origin.lower() == "null":
            return False
        return _same_origin(request, origin)
    referer = request.headers.get("referer", "").strip()
    if referer:
        return _same_origin(request, referer)
    if sec_fetch and sec_fetch not in {"same-origin", "none"}:
        return False
    return True


def apply_security_headers(request: Request, response) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", _PERMISSIONS_POLICY)
    if "content-security-policy" not in response.headers:
        path = request.url.path
        response.headers["Content-Security-Policy"] = (
            _DOCS_CSP if path == "/docs" else _APP_CSP
        )
    if is_https(request):
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    path = request.url.path
    if (
        (path == "/api/ui" or path.startswith("/api/ui/"))
        and "cache-control" not in response.headers
    ):
        response.headers["Cache-Control"] = "no-store"


class RateLimiter:
    """Sliding-window in-process limiter for authentication failures."""

    def __init__(self, max_events: int, window_seconds: float) -> None:
        self._max = max_events
        self._window = window_seconds
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float] | None:
        events = self._events.get(key)
        if events is None:
            return None
        cutoff = now - self._window
        while events and events[0] <= cutoff:
            events.popleft()
        if not events:
            self._events.pop(key, None)
            return None
        return events

    def retry_after(self, key: str) -> int:
        now = time.monotonic()
        with self._lock:
            events = self._prune(key, now)
            if events is None or len(events) < self._max:
                return 0
            return max(1, int(self._window - (now - events[0])) + 1)

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            events = self._prune(key, now)
            if events is None:
                events = deque()
                self._events[key] = events
            events.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


LOGIN_LIMITER = RateLimiter(max_events=10, window_seconds=300)
LOGIN_IP_LIMITER = RateLimiter(max_events=30, window_seconds=300)
PASSWORD_LIMITER = RateLimiter(max_events=10, window_seconds=300)
SIGNUP_LIMITER = RateLimiter(max_events=60, window_seconds=60)


def client_ip(request: Request) -> str:
    if trust_proxy_headers():
        forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else "unknown"
