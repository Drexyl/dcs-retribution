"""Checks applied to every connection before it reaches a route."""

from __future__ import annotations

import ipaddress
import json
from collections.abc import Callable
from enum import Enum
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .settings import ServerSettings

MAX_BODY_BYTES = 256 * 1024
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
#: Used by overlay networks such as Tailscale. Not reachable from the internet, but
#: Python doesn't count it as private.
SHARED_ADDRESS_SPACE = ipaddress.ip_network("100.64.0.0/10")

# Map tiles come from Esri. Leaflet and milsymbol need inline styles and data: images.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob: https://*.arcgisonline.com https://*.arcgis.com",
        "connect-src 'self' ws: wss: https://*.arcgisonline.com https://*.arcgis.com",
        "font-src 'self' data:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)


class ListenerKind(Enum):
    #: The private localhost connection used by the Qt window and this PC's browsers.
    DESKTOP = "desktop"
    LAN = "lan"
    INTERNET = "internet"


def is_desktop_listener(connection: HTTPConnection) -> bool:
    return connection.scope.get("reckoning.listener") is ListenerKind.DESKTOP


def is_local_network_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if isinstance(ip, ipaddress.IPv4Address) and ip in SHARED_ADDRESS_SPACE:
        return True
    return ip.is_private or ip.is_loopback or ip.is_link_local


def _hostname(host_header: str) -> str | None:
    try:
        return urlsplit(f"//{host_header}").hostname
    except ValueError:
        return None


class ListenerGuard:
    """Wraps the shared app once for each way of reaching it."""

    def __init__(
        self,
        app: ASGIApp,
        kind: ListenerKind,
        domain: Callable[[], str | None] = lambda: None,
    ) -> None:
        self.app = app
        self.kind = kind
        self.domain = domain

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        scope["reckoning.listener"] = self.kind
        problem = self._problem(scope)
        if problem is not None:
            await self._refuse(scope, receive, send, *problem)
            return
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > MAX_BODY_BYTES:
                    # Looks like the client hung up, so nothing more is buffered.
                    return {"type": "http.disconnect"}
            return message

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                self._add_headers(scope, MutableHeaders(scope=message))
            await send(message)

        await self.app(scope, limited_receive, send_with_headers)

    def _problem(self, scope: Scope) -> tuple[int, str] | None:
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        hostname = _hostname(host)

        if self.kind is ListenerKind.DESKTOP:
            # Stops a website pointing its own name at this PC (DNS rebinding).
            if hostname not in LOOPBACK_HOSTS:
                return 400, "Unknown host."
        elif self.kind is ListenerKind.LAN:
            client = scope.get("client")
            if client is None or not is_local_network_address(client[0]):
                return 403, "Only available on the local network."
        else:
            domain = self.domain()
            if domain is not None and hostname != domain.lower():
                return 400, "Unknown host."

        if scope["type"] == "websocket" or scope["method"] not in SAFE_METHODS:
            origin = headers.get("origin")
            if origin is not None and not self._same_origin(origin, host, scope):
                return 403, "Cross-site request refused."

        length = headers.get("content-length")
        if length is not None and (
            not length.isdigit() or int(length) > MAX_BODY_BYTES
        ):
            return 413, "Request too large."
        return None

    @staticmethod
    def _same_origin(origin: str, host: str, scope: Scope) -> bool:
        if (
            ServerSettings.get().cors_allow_debug_server
            and origin == "http://localhost:3000"
        ):
            return True
        secure = scope.get("scheme") in ("https", "wss")
        return origin.lower() == f"{'https' if secure else 'http'}://{host}".lower()

    @staticmethod
    def _add_headers(scope: Scope, headers: MutableHeaders) -> None:
        headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        headers["X-Content-Type-Options"] = "nosniff"
        headers["X-Frame-Options"] = "DENY"
        headers["Referrer-Policy"] = "same-origin"
        if scope["path"].startswith("/api"):
            headers["Cache-Control"] = "no-store"

    @staticmethod
    async def _refuse(
        scope: Scope, receive: Receive, send: Send, code: int, detail: str
    ) -> None:
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1008, "reason": detail})
            return
        body = json.dumps({"detail": detail}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": code,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"connection", b"close"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
