"""How the bridge reaches a physical printer: raw bytes to a network socket (port 9100).

``FakeTransport`` records what would have been printed; tests and local development use it, so
no test ever opens a socket.
"""

from __future__ import annotations

import socket
from typing import Protocol


class PrinterError(Exception):
    """The printer could not be reached or did not accept the data."""


class PrinterTransport(Protocol):
    def send(self, data: bytes) -> None: ...


class TcpTransport:
    def __init__(self, host: str, port: int = 9100, *, timeout: float = 5.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout

    def send(self, data: bytes) -> None:
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
                sock.sendall(data)
        except OSError as exc:
            raise PrinterError(f"{self.host}:{self.port}: {exc}") from exc


class FakeTransport:
    def __init__(self, *, fail: bool = False) -> None:
        self.sent: list[bytes] = []
        self.fail = fail

    def send(self, data: bytes) -> None:
        if self.fail:
            raise PrinterError("fake printer is offline")
        self.sent.append(data)
