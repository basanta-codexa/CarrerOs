"""Local-only access guard, optional API token, and simple rate limiting.

CareerOS is single-user and has no multi-user login yet. By default the API
only answers loopback clients (plus in-process test clients); binding the
server to a LAN or public interface without configuring an API token will not
expose candidate data. Setting ``CAREEROS_API_TOKEN`` switches to shared-token
authentication and allows remote clients that present the token.
"""

import hmac
import time
from collections import defaultdict, deque
from threading import Lock

from app.config import Settings

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


def is_loopback(host: str | None) -> bool:
    if not host:
        return False
    if host in _LOOPBACK_HOSTS:
        return True
    return host.startswith("127.")


def _provided_token(headers: dict[str, str]) -> str | None:
    authorization = headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return headers.get("x-api-key")


class ApiAccessGuard:
    """ASGI middleware enforcing access and rate limits for /api paths."""

    def __init__(self, app, settings: Settings) -> None:
        self.app = app
        self._token = (
            settings.api_token.get_secret_value() if settings.api_token else None
        )
        self._limit = settings.rate_limit_per_minute
        self._window = 60.0
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api/"):
            await self.app(scope, receive, send)
            return

        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        if self._token:
            provided = _provided_token(headers)
            if provided is None or not hmac.compare_digest(provided, self._token):
                await _json_error(
                    send,
                    401,
                    "authentication required: send a valid bearer token",
                    extra_headers=[(b"www-authenticate", b"Bearer")],
                )
                return
        else:
            client = scope.get("client")
            host = client[0] if client else None
            if not is_loopback(host):
                await _json_error(
                    send,
                    403,
                    "API is restricted to localhost; set CAREEROS_API_TOKEN "
                    "before exposing the server to other machines",
                )
                return

        if self._limit > 0:
            client = scope.get("client")
            client_key = client[0] if client else "unknown"
            if not self._allow(client_key):
                await _json_error(send, 429, "rate limit exceeded; try again shortly")
                return

        await self.app(scope, receive, send)

    def _allow(self, client_key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[client_key]
            cutoff = now - self._window
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self._limit:
                return False
            hits.append(now)
            return True


async def _json_error(
    send,
    status: int,
    detail: str,
    *,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    import json

    body = json.dumps({"detail": detail}).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
        *(extra_headers or []),
    ]
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": headers,
        }
    )
    await send({"type": "http.response.body", "body": body})
