"""The print bridge client (INT-04): a small loop for a mini-PC on the restaurant network.

It polls ORION for the jobs of one printer, writes each job's ESC/POS bytes to the printer and
reports the result. It only makes outbound HTTPS calls, so the restaurant needs no inbound
port. Protocol: ``docs/print-bridge.md``. Run with::

    ORION_BRIDGE_URL=https://orion.example ORION_BRIDGE_TOKEN=ob_... \\
    ORION_PRINTER_HOST=192.168.1.50 python -m apps.integrations.printing.bridge

Run one process per printer (each printer has its own token).
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from .transport import PrinterError, PrinterTransport, TcpTransport

# (method, path, json body or None) -> (status, parsed json)
HttpCall = Callable[[str, str, dict[str, Any] | None], tuple[int, dict[str, Any]]]


def urllib_http(base_url: str, token: str, *, timeout: float = 10.0) -> HttpCall:
    def call(method: str, path: str, body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(  # noqa: S310 (operator-configured https URL)
            base_url.rstrip("/") + path,
            data=data,
            method=method,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            return exc.code, {}

    return call


class Bridge:
    def __init__(self, http: HttpCall, transport: PrinterTransport) -> None:
        self.http = http
        self.transport = transport

    def poll_once(self, *, limit: int = 5) -> int:
        """Fetch and print what is waiting. Returns how many jobs were handled; raises when the
        token is rejected so the operator notices."""
        status, body = self.http("GET", f"/api/v1/print-bridge/jobs?limit={limit}", None)
        if status in (401, 403):
            raise PermissionError("ORION rejected the bridge token (rotate it and restart).")
        if status != 200:
            return 0
        handled = 0
        for job in body.get("jobs", []):
            self.print_job(job)
            handled += 1
        return handled

    def print_job(self, job: dict[str, Any]) -> None:
        result: dict[str, Any]
        try:
            self.transport.send(base64.b64decode(job["escpos_b64"], validate=True))
            result = {"ok": True}
        except (PrinterError, binascii.Error, KeyError) as exc:
            result = {"ok": False, "error": str(exc)[:300]}
        self.http("POST", f"/api/v1/print-bridge/jobs/{job['id']}/result", result)


def main() -> None:  # pragma: no cover - process entry point
    url = os.environ["ORION_BRIDGE_URL"]
    token = os.environ["ORION_BRIDGE_TOKEN"]
    host = os.environ["ORION_PRINTER_HOST"]
    port = int(os.environ.get("ORION_PRINTER_PORT", "9100"))
    interval = float(os.environ.get("ORION_POLL_SECONDS", "2"))
    bridge = Bridge(urllib_http(url, token), TcpTransport(host, port))
    while True:
        try:
            if bridge.poll_once():
                continue
        except PermissionError as exc:
            sys.exit(str(exc))
        except OSError as exc:
            print(f"ORION unreachable: {exc}", file=sys.stderr)
        time.sleep(interval)


if __name__ == "__main__":  # pragma: no cover
    main()
