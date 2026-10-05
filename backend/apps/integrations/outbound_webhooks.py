"""Outbound webhook delivery transport (INT-10). ``fake`` records requests; ``live`` posts via
httpx after refusing private network targets (SSRF)."""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

import httpx

TIMEOUT = 10.0


@dataclass(frozen=True)
class WebhookResponse:
    status_code: int
    body: str = ""


class WebhookTransportError(Exception):
    pass


class WebhookTransport(Protocol):
    def post(self, *, url: str, headers: dict[str, str], body: bytes) -> WebhookResponse:
        """POST ``body``. Raises ``WebhookTransportError`` when the target is unreachable."""
        ...


def is_public_host(host: str) -> bool:
    """True when every address ``host`` resolves to is a public one."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            return False
    return bool(infos)


class HttpxTransport:
    def post(self, *, url: str, headers: dict[str, str], body: bytes) -> WebhookResponse:
        host = urlsplit(url).hostname or ""
        if not is_public_host(host):
            raise WebhookTransportError("The target resolves to a non-public address.")
        try:
            r = httpx.post(
                url, content=body, headers=headers, timeout=TIMEOUT, follow_redirects=False
            )
        except httpx.HTTPError as exc:
            raise WebhookTransportError(type(exc).__name__) from exc
        return WebhookResponse(r.status_code, r.text[:500])


@dataclass
class SentWebhook:
    url: str
    headers: dict[str, str]
    body: bytes


@dataclass
class FakeWebhookTransport:
    """Records every delivery. ``respond`` maps a URL to the status to answer (default 200);
    ``unreachable`` lists URLs that raise a transport error."""

    sent: list[SentWebhook] = field(default_factory=list)
    respond: dict[str, int] = field(default_factory=dict)
    unreachable: set[str] = field(default_factory=set)

    def reset(self) -> None:
        self.sent.clear()
        self.respond.clear()
        self.unreachable.clear()

    def post(self, *, url: str, headers: dict[str, str], body: bytes) -> WebhookResponse:
        self.sent.append(SentWebhook(url, dict(headers), body))
        if url in self.unreachable:
            raise WebhookTransportError("connection refused")
        return WebhookResponse(self.respond.get(url, 200), "ok")
