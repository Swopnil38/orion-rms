"""Card payment gateway (INT-01). ``fake`` approves instantly; ``live`` calls Stripe.

Only Stripe tokens and IDs pass through here: never card numbers, CVV or track data.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

TIMEOUT = 10
SIGNATURE_TOLERANCE_SECONDS = 300
FAKE_DECLINE_READER = "fake-reader-decline"


@dataclass(frozen=True)
class Intent:
    id: str
    status: str  # succeeded | processing | requires_payment_method | canceled
    card_brand: str = ""
    card_last4: str = ""
    failure_code: str = ""
    failure_message: str = ""
    client_secret: str = ""  # Payment Element intents only (guest-facing, never logged)


@dataclass(frozen=True)
class RefundResult:
    id: str
    status: str  # succeeded | pending | failed


class PaymentGateway(Protocol):
    def create_intent(
        self, *, amount: int, currency: str, idempotency_key: str, metadata: dict[str, str]
    ) -> Intent: ...

    def process_on_reader(self, *, intent_id: str, reader_id: str) -> Intent: ...

    def cancel_intent(self, *, intent_id: str) -> Intent: ...

    def refund(self, *, intent_id: str, amount: int, idempotency_key: str) -> RefundResult: ...

    def connection_token(self, *, location_ref: str) -> str: ...

    # Online card payments through the Stripe Payment Element (FOH-05 deposits, FOH-06 pay).
    def create_online_intent(
        self,
        *,
        amount: int,
        currency: str,
        idempotency_key: str,
        metadata: dict[str, str],
        manual_capture: bool = False,
    ) -> Intent:
        """A PaymentIntent for the Payment Element. ``manual_capture`` authorizes only (a hold)."""
        ...

    def retrieve_intent(self, *, intent_id: str) -> Intent: ...

    def capture_intent(self, *, intent_id: str, amount: int, idempotency_key: str) -> Intent: ...

    def parse_webhook(self, *, payload: bytes, signature: str) -> dict[str, Any]:
        """Verify the signature and return the event. Raises ValueError when invalid."""
        ...


def sign(payload: bytes, secret: str, timestamp: int | None = None) -> str:
    """A ``Stripe-Signature`` header value for ``payload`` (used by tests and the fake)."""
    ts = timestamp if timestamp is not None else int(time.time())
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def verify(payload: bytes, header: str, secret: str, *, now: float | None = None) -> dict[str, Any]:
    parts: dict[str, list[str]] = {}
    for item in header.split(","):
        key, _, value = item.partition("=")
        parts.setdefault(key.strip(), []).append(value.strip())
    try:
        ts = int(parts["t"][0])
    except (KeyError, ValueError):
        raise ValueError("missing timestamp") from None
    if abs((now if now is not None else time.time()) - ts) > SIGNATURE_TOLERANCE_SECONDS:
        raise ValueError("timestamp outside tolerance")
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, v) for v in parts.get("v1", [])):
        raise ValueError("bad signature")
    event: dict[str, Any] = json.loads(payload)
    return event


@dataclass
class FakeGateway:
    """Approves every card except on the ``fake-reader-decline`` reader. Records calls."""

    secret: str
    intents: dict[str, dict[str, Any]] = field(default_factory=dict)
    refunds: list[dict[str, Any]] = field(default_factory=list)

    def create_intent(
        self, *, amount: int, currency: str, idempotency_key: str, metadata: dict[str, str]
    ) -> Intent:
        intent_id = f"pi_fake_{idempotency_key.replace('-', '')[:24]}"
        self.intents.setdefault(
            intent_id, {"amount": amount, "currency": currency, "status": "requires_payment_method"}
        )
        return Intent(id=intent_id, status=self.intents[intent_id]["status"])

    def process_on_reader(self, *, intent_id: str, reader_id: str) -> Intent:
        if reader_id == FAKE_DECLINE_READER:
            return Intent(
                id=intent_id,
                status="requires_payment_method",
                failure_code="card_declined",
                failure_message="The card was declined.",
            )
        self.intents[intent_id]["status"] = "succeeded"
        return Intent(id=intent_id, status="succeeded", card_brand="visa", card_last4="4242")

    def cancel_intent(self, *, intent_id: str) -> Intent:
        if intent_id in self.intents:
            self.intents[intent_id]["status"] = "canceled"
        return Intent(id=intent_id, status="canceled")

    def refund(self, *, intent_id: str, amount: int, idempotency_key: str) -> RefundResult:
        for r in self.refunds:
            if r["key"] == idempotency_key:
                return RefundResult(id=r["id"], status="succeeded")
        refund_id = f"re_fake_{len(self.refunds) + 1}"
        self.refunds.append(
            {"id": refund_id, "intent": intent_id, "amount": amount, "key": idempotency_key}
        )
        return RefundResult(id=refund_id, status="succeeded")

    def connection_token(self, *, location_ref: str) -> str:
        return f"pst_fake_{location_ref[:12]}"

    def create_online_intent(
        self,
        *,
        amount: int,
        currency: str,
        idempotency_key: str,
        metadata: dict[str, str],
        manual_capture: bool = False,
    ) -> Intent:
        intent_id = f"pi_fake_{idempotency_key.replace('-', '')[:24]}"
        self.intents.setdefault(
            intent_id,
            {
                "amount": amount,
                "currency": currency,
                "status": "requires_payment_method",
                "manual": manual_capture,
                "metadata": metadata,
            },
        )
        return Intent(
            id=intent_id,
            status=self.intents[intent_id]["status"],
            client_secret=f"{intent_id}_secret_fake",
        )

    def complete_in_browser(self, intent_id: str, *, approve: bool = True) -> None:
        """Test helper: what the guest's Payment Element confirmation does to the intent."""
        row = self.intents[intent_id]
        if not approve:
            row["status"] = "requires_payment_method"
            row["declined"] = True
        else:
            row["status"] = "requires_capture" if row.get("manual") else "succeeded"

    def retrieve_intent(self, *, intent_id: str) -> Intent:
        row = self.intents.get(intent_id)
        if row is None:
            return Intent(id=intent_id, status="canceled")
        done = row["status"] in ("succeeded", "requires_capture")
        return Intent(
            id=intent_id,
            status=row["status"],
            card_brand="visa" if done else "",
            card_last4="4242" if done else "",
            failure_code="card_declined" if row.get("declined") else "",
            failure_message="The card was declined." if row.get("declined") else "",
        )

    def capture_intent(self, *, intent_id: str, amount: int, idempotency_key: str) -> Intent:
        row = self.intents[intent_id]
        if row["status"] == "requires_capture":
            row["status"] = "succeeded"
            row["captured"] = amount
        return Intent(id=intent_id, status=row["status"])

    def parse_webhook(self, *, payload: bytes, signature: str) -> dict[str, Any]:
        return verify(payload, signature, self.secret)


class StripeGateway:
    base = "https://api.stripe.com/v1"

    def __init__(self, secret_key: str, webhook_secret: str) -> None:
        self.secret_key = secret_key
        self.webhook_secret = webhook_secret

    def _post(self, path: str, data: dict[str, Any], key: str | None = None) -> dict[str, Any]:
        headers = {"Idempotency-Key": key} if key else {}
        response = httpx.post(
            f"{self.base}{path}",
            data=data,
            headers=headers,
            auth=(self.secret_key, ""),
            timeout=TIMEOUT,
        )
        body: dict[str, Any] = response.json()
        if response.status_code >= 500:
            response.raise_for_status()
        return body

    @staticmethod
    def _intent(body: dict[str, Any]) -> Intent:
        if "error" in body:
            err = body["error"]
            return Intent(
                id=str(err.get("payment_intent", {}).get("id", "")),
                status="requires_payment_method",
                failure_code=str(err.get("decline_code") or err.get("code") or "error"),
                failure_message=str(err.get("message", "")),
            )
        card = (
            (body.get("latest_charge") or {}) if isinstance(body.get("latest_charge"), dict) else {}
        )
        details = (card.get("payment_method_details") or {}).get("card_present") or {}
        return Intent(
            id=str(body["id"]),
            status=str(body.get("status", "processing")),
            card_brand=str(details.get("brand", "")),
            card_last4=str(details.get("last4", "")),
        )

    def create_intent(
        self, *, amount: int, currency: str, idempotency_key: str, metadata: dict[str, str]
    ) -> Intent:
        data: dict[str, Any] = {
            "amount": amount,
            "currency": currency.lower(),
            "payment_method_types[]": "card_present",
            "capture_method": "automatic",
        }
        data.update({f"metadata[{k}]": v for k, v in metadata.items()})
        return self._intent(self._post("/payment_intents", data, idempotency_key))

    def process_on_reader(self, *, intent_id: str, reader_id: str) -> Intent:
        body = self._post(
            f"/terminal/readers/{reader_id}/process_payment_intent",
            {"payment_intent": intent_id},
        )
        if "error" in body:
            return self._intent(body)
        return Intent(id=intent_id, status="processing")  # the result arrives by webhook

    def cancel_intent(self, *, intent_id: str) -> Intent:
        return self._intent(self._post(f"/payment_intents/{intent_id}/cancel", {}))

    def refund(self, *, intent_id: str, amount: int, idempotency_key: str) -> RefundResult:
        body = self._post(
            "/refunds", {"payment_intent": intent_id, "amount": amount}, idempotency_key
        )
        if "error" in body:
            return RefundResult(id="", status="failed")
        return RefundResult(id=str(body["id"]), status=str(body.get("status", "pending")))

    def connection_token(self, *, location_ref: str) -> str:
        body = self._post("/terminal/connection_tokens", {})
        return str(body["secret"])

    def create_online_intent(
        self,
        *,
        amount: int,
        currency: str,
        idempotency_key: str,
        metadata: dict[str, str],
        manual_capture: bool = False,
    ) -> Intent:
        data: dict[str, Any] = {
            "amount": amount,
            "currency": currency.lower(),
            "automatic_payment_methods[enabled]": "true",
            "capture_method": "manual" if manual_capture else "automatic",
        }
        data.update({f"metadata[{k}]": v for k, v in metadata.items()})
        body = self._post("/payment_intents", data, idempotency_key)
        intent = self._intent(body)
        if "error" in body:
            return intent
        return Intent(
            id=intent.id, status=intent.status, client_secret=str(body.get("client_secret", ""))
        )

    def retrieve_intent(self, *, intent_id: str) -> Intent:
        response = httpx.get(
            f"{self.base}/payment_intents/{intent_id}",
            params={"expand[]": "latest_charge"},
            auth=(self.secret_key, ""),
            timeout=TIMEOUT,
        )
        body: dict[str, Any] = response.json()
        if response.status_code >= 500:
            response.raise_for_status()
        intent = self._intent(body)
        error = body.get("last_payment_error") or {}
        if "error" not in body and error:
            return Intent(
                id=intent.id,
                status=intent.status,
                failure_code=str(error.get("decline_code") or error.get("code") or ""),
                failure_message=str(error.get("message", "")),
            )
        return intent

    def capture_intent(self, *, intent_id: str, amount: int, idempotency_key: str) -> Intent:
        body = self._post(
            f"/payment_intents/{intent_id}/capture",
            {"amount_to_capture": amount},
            idempotency_key,
        )
        return self._intent(body)

    def parse_webhook(self, *, payload: bytes, signature: str) -> dict[str, Any]:
        return verify(payload, signature, self.webhook_secret)
