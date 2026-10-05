from __future__ import annotations

import base64
from typing import Any

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import permissions as perms
from apps.core import errors
from apps.core.access import SIGNED_PARTNER
from apps.core.api.base import LocationAPIView

from .. import selectors, services
from ..models import Printer
from . import serializers as s

USE = perms.PRINT_USE
MANAGE = perms.PRINT_MANAGE


def _printer_body(printer: Printer, *, queued: int = 0, token: str | None = None) -> dict[str, Any]:
    printer.queued = queued  # type: ignore[attr-defined]
    if token is not None:
        printer.bridge_token = token  # type: ignore[attr-defined]
        return dict(s.PrinterWithTokenSerializer(printer).data)
    return dict(s.PrinterSerializer(printer).data)


def _dedupe_key(request: Request) -> str:
    return request.headers.get("Idempotency-Key", "")[:120]


# --- Manager and POS endpoints (location scoped) -------------------------------------------------


class PrinterListView(LocationAPIView):
    required_permissions = {"get": USE, "post": MANAGE}
    idempotency_exempt = True  # the create response carries the one-time bridge token

    @extend_schema(responses=s.PrinterSerializer(many=True), operation_id="print_printers_list")
    def get(self, request: Request, location_id: str) -> Response:
        depths = selectors.queue_depths(self.location)
        return Response(
            [
                _printer_body(p, queued=depths.get(p.id, 0))
                for p in selectors.printers(self.location)
            ]
        )

    @extend_schema(
        request=s.PrinterCreateSerializer,
        responses={201: s.PrinterWithTokenSerializer},
        operation_id="print_printers_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.PrinterCreateSerializer)
        printer, token = services.create_printer(
            location=self.location, data=data, actor=self.actor
        )
        return Response(_printer_body(printer, token=token), status=status.HTTP_201_CREATED)


class PrinterDetailView(LocationAPIView):
    required_permissions = {"patch": MANAGE}

    @extend_schema(
        request=s.PrinterUpdateSerializer,
        responses=s.PrinterSerializer,
        operation_id="print_printers_update",
    )
    def patch(self, request: Request, location_id: str, printer_id: str) -> Response:
        printer = selectors.get_printer(self.location, printer_id)
        data = self.validated(s.PrinterUpdateSerializer, partial=True)
        printer = services.update_printer(printer=printer, data=data, actor=self.actor)
        return Response(_printer_body(printer))


class PrinterTokenView(LocationAPIView):
    """Rotate the bridge token. The old one stops working immediately."""

    required_permissions = {"post": MANAGE}
    idempotency_exempt = True

    @extend_schema(
        request=None,
        responses=s.PrinterWithTokenSerializer,
        operation_id="print_printers_rotate_token",
    )
    def post(self, request: Request, location_id: str, printer_id: str) -> Response:
        printer = selectors.get_printer(self.location, printer_id)
        printer, token = services.rotate_token(printer=printer, actor=self.actor)
        return Response(_printer_body(printer, token=token))


class PrinterTestView(LocationAPIView):
    required_permissions = {"post": USE}

    @extend_schema(
        request=None,
        responses={201: s.PrintJobSerializer},
        operation_id="print_printers_test",
    )
    def post(self, request: Request, location_id: str, printer_id: str) -> Response:
        printer = selectors.get_printer(self.location, printer_id)
        job = services.enqueue_test(printer=printer, actor=self.actor)
        return Response(s.PrintJobSerializer(job).data, status=status.HTTP_201_CREATED)


class JobListView(LocationAPIView):
    required_permissions = {"get": USE}

    @extend_schema(
        parameters=[
            OpenApiParameter("status", str, required=False),
            OpenApiParameter("printer_id", str, required=False),
        ],
        responses=s.PrintJobSerializer(many=True),
        operation_id="print_jobs_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.jobs(
            self.location,
            status=request.query_params.get("status"),
            printer_id=request.query_params.get("printer_id") or None,
        )
        return Response(s.PrintJobSerializer(rows[:100], many=True).data)


class JobRetryView(LocationAPIView):
    required_permissions = {"post": MANAGE}

    @extend_schema(request=None, responses=s.PrintJobSerializer, operation_id="print_jobs_retry")
    def post(self, request: Request, location_id: str, job_id: str) -> Response:
        job = selectors.get_job(self.location, job_id)
        job = services.retry_job(job=job, actor=self.actor)
        return Response(s.PrintJobSerializer(job).data)


class JobBrowserClaimView(LocationAPIView):
    """Lease a job to the browser that queued it so it can print over the printer's HTTP API."""

    required_permissions = {"post": USE}
    idempotency_exempt = True

    @extend_schema(
        request=None, responses=s.BrowserJobSerializer, operation_id="print_jobs_browser_claim"
    )
    def post(self, request: Request, location_id: str, job_id: str) -> Response:
        job = services.claim_for_browser(location=self.location, job_id=job_id)
        printer = job.printer
        return Response(
            {
                "id": str(job.id),
                "kind": job.kind,
                "driver": printer.driver,
                "host": printer.host,
                "use_https": printer.use_https,
                "width": printer.width,
                "escpos_b64": base64.b64encode(bytes(job.data)).decode(),
            }
        )


class JobBrowserResultView(LocationAPIView):
    required_permissions = {"post": USE}
    idempotency_exempt = True

    @extend_schema(
        request=s.BrowserResultSerializer,
        responses=s.PrintJobSerializer,
        operation_id="print_jobs_browser_result",
    )
    def post(self, request: Request, location_id: str, job_id: str) -> Response:
        data = self.validated(s.BrowserResultSerializer)
        job = services.report_browser_result(
            location=self.location, job_id=job_id, ok=data["ok"], error=data["error"]
        )
        return Response(s.PrintJobSerializer(job).data)


class PrintReceiptView(LocationAPIView):
    required_permissions = {"post": USE}
    idempotency_required = True

    @extend_schema(
        request=s.PrintReceiptSerializer,
        responses={201: s.PrintJobSerializer},
        operation_id="print_receipts_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.PrintReceiptSerializer)
        job = services.enqueue_receipt(
            location=self.location,
            check_id=data["check_id"],
            printer_id=data["printer_id"],
            open_drawer=data["open_drawer"],
            dedupe_key=_dedupe_key(request),
            actor=self.actor,
        )
        return Response(s.PrintJobSerializer(job).data, status=status.HTTP_201_CREATED)


class PrintChitView(LocationAPIView):
    required_permissions = {"post": USE}
    idempotency_required = True

    @extend_schema(
        request=s.PrintChitSerializer,
        responses={201: s.PrintJobSerializer},
        operation_id="print_chits_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.PrintChitSerializer)
        job = services.enqueue_chit(
            location=self.location,
            ticket_id=data["ticket_id"],
            printer_id=data["printer_id"],
            dedupe_key=_dedupe_key(request),
            actor=self.actor,
        )
        return Response(s.PrintJobSerializer(job).data, status=status.HTTP_201_CREATED)


# --- The bridge (tenant-less URLs; the printer's bearer token is the credential) -----------------


def unauthorized() -> Response:
    """One answer for a missing, malformed, unknown, rotated or switched-off token."""
    return Response(
        errors.error_body("invalid_signature", "Invalid bridge token."),
        status=status.HTTP_401_UNAUTHORIZED,
    )


class BridgeView(APIView):
    """Permission marker ``SIGNED_PARTNER``: no session, no CSRF. Each method authenticates the
    ``Authorization: Bearer ob_...`` token of exactly one printer and touches only its jobs."""

    authentication_classes: list[type] = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "print_bridge"

    def printer(self, request: Request) -> Printer | None:
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return None
        return selectors.printer_by_token(token.strip())


class BridgeJobsView(BridgeView):
    required_permissions = {"get": SIGNED_PARTNER}

    @extend_schema(
        parameters=[OpenApiParameter("limit", int, required=False)],
        responses=s.BridgeJobsSerializer,
        operation_id="print_bridge_jobs",
    )
    def get(self, request: Request) -> Response:
        printer = self.printer(request)
        if printer is None:
            return unauthorized()
        try:
            limit = int(request.query_params.get("limit", 5))
        except ValueError:
            limit = 5
        jobs = services.claim_jobs(printer=printer, limit=limit)
        return Response(
            {
                "jobs": [
                    {
                        "id": str(j.id),
                        "kind": j.kind,
                        "escpos_b64": base64.b64encode(bytes(j.data)).decode(),
                        "attempt": j.attempts,
                    }
                    for j in jobs
                ]
            }
        )


class BridgeResultView(BridgeView):
    required_permissions = {"post": SIGNED_PARTNER}

    @extend_schema(
        request=s.BridgeResultSerializer,
        responses=s.BridgeAckSerializer,
        operation_id="print_bridge_result",
    )
    def post(self, request: Request, job_id: str) -> Response:
        printer = self.printer(request)
        if printer is None:
            return unauthorized()
        serializer = s.BridgeResultSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        job = services.report_result(
            printer=printer, job_id=job_id, ok=data["ok"], error=data["error"]
        )
        return Response({"status": job.status})
