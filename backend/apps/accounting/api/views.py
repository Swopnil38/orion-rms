from __future__ import annotations

from datetime import date
from typing import Any

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.permissions import ACCOUNTING_MANAGE, ACCOUNTING_SYNC, ACCOUNTING_VIEW
from apps.core import errors
from apps.core.api.base import LocationAPIView
from apps.core.time import business_day

from .. import selectors, services
from . import serializers as s


def _day(raw: str | None, field: str, default: date) -> date:
    if not raw:
        return default
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise errors.ValidationError(fields={field: ["Use YYYY-MM-DD."]}) from None


def _connection_row(conn: Any) -> dict[str, Any]:
    if conn is None:
        return {
            "connected": False,
            "provider": "",
            "tenant_id": "",
            "needs_reauth": False,
            "connected_at": None,
        }
    return {
        "connected": True,
        "provider": conn.provider,
        "tenant_id": conn.tenant_id,
        "needs_reauth": conn.needs_reauth,
        "connected_at": conn.connected_at,
    }


class ConnectionView(LocationAPIView):
    required_permissions = {
        "get": ACCOUNTING_VIEW,
        "post": ACCOUNTING_MANAGE,
        "delete": ACCOUNTING_MANAGE,
    }
    idempotency_exempt = True

    @extend_schema(responses=s.ConnectionSerializer, operation_id="accounting_connection_get")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.ConnectionSerializer(_connection_row(selectors.connection(self.organization))).data
        )

    @extend_schema(
        request=s.ConnectWriteSerializer,
        responses=s.ConnectionSerializer,
        operation_id="accounting_connection_connect",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.ConnectWriteSerializer)
        conn = services.connect(
            organization=self.organization,
            provider=data["provider"],
            code=data["code"],
            state=data["state"],
            tenant_id=data["tenant_id"],
            actor=self.actor,
        )
        return Response(s.ConnectionSerializer(_connection_row(conn)).data)

    @extend_schema(responses={204: None}, operation_id="accounting_connection_disconnect")
    def delete(self, request: Request, location_id: str) -> Response:
        services.disconnect(organization=self.organization, actor=self.actor)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AuthorizeUrlView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_MANAGE}

    @extend_schema(
        parameters=[OpenApiParameter("provider", str, required=True, enum=["qbo", "xero"])],
        responses=s.AuthorizeUrlSerializer,
        operation_id="accounting_authorize_url",
    )
    def get(self, request: Request, location_id: str) -> Response:
        url, state = services.authorize_url(
            organization=self.organization, provider=request.query_params.get("provider", "")
        )
        return Response({"url": url, "state": state})


class AccountsView(LocationAPIView):
    """The connected chart of accounts, for the mapping screen."""

    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(
        responses=s.ExternalAccountSerializer(many=True), operation_id="accounting_accounts"
    )
    def get(self, request: Request, location_id: str) -> Response:
        accounts = services.chart_of_accounts(organization=self.organization)
        rows = [{"id": a.id, "code": a.code, "name": a.name, "type": a.type} for a in accounts]
        return Response(s.ExternalAccountSerializer(rows, many=True).data)


class MappingView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW, "put": ACCOUNTING_MANAGE}

    def _rows(self) -> list[dict[str, Any]]:
        mapped = selectors.mappings(self.organization)
        return [
            {
                "key": key,
                "title": label,
                "account_id": mapped[key].account_id if key in mapped else "",
                "account_name": mapped[key].account_name if key in mapped else "",
            }
            for key, label in selectors.mappable_keys(self.organization)
        ]

    @extend_schema(
        responses=s.MappingRowSerializer(many=True), operation_id="accounting_mapping_get"
    )
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.MappingRowSerializer(self._rows(), many=True).data)

    @extend_schema(
        request=s.MappingWriteSerializer,
        responses=s.MappingRowSerializer(many=True),
        operation_id="accounting_mapping_put",
    )
    def put(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.MappingWriteSerializer)
        services.save_mapping(
            organization=self.organization, entries=data["entries"], actor=self.actor
        )
        return Response(s.MappingRowSerializer(self._rows(), many=True).data)


class JournalPreviewView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("business_day", OpenApiTypes.DATE, required=False)],
        responses=s.JournalPreviewSerializer,
        operation_id="accounting_journal_preview",
    )
    def get(self, request: Request, location_id: str) -> Response:
        today = business_day(self.location, timezone.now())
        day = _day(request.query_params.get("business_day"), "business_day", today)
        built, unmapped = services.preview(location=self.location, day=day)
        mapped = selectors.mappings(self.organization)
        lines = []
        for ln in built.lines:
            account = selectors.resolve_account(ln.key, mapped)
            lines.append(
                {
                    "key": ln.key,
                    "description": ln.description,
                    "debit": ln.debit,
                    "credit": ln.credit,
                    "account_name": account.account_name if account else "",
                }
            )
        return Response(
            s.JournalPreviewSerializer(
                {
                    "business_day": day,
                    "currency": built.currency,
                    "lines": lines,
                    "debit_total": built.debit_total,
                    "credit_total": built.credit_total,
                    "unmapped_keys": unmapped,
                    "summary": built.summary,
                }
            ).data
        )


class SyncListView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW, "post": ACCOUNTING_SYNC}
    idempotency_required = True

    @extend_schema(responses=s.SyncSerializer(many=True), operation_id="accounting_syncs_list")
    def get(self, request: Request, location_id: str) -> Response:
        rows = [s.sync_row(x) for x in selectors.syncs(self.location)[:100]]
        return Response(s.SyncSerializer(rows, many=True).data)

    @extend_schema(
        request=s.SyncWriteSerializer,
        responses=s.SyncSerializer,
        operation_id="accounting_syncs_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.SyncWriteSerializer)
        sync = services.sync_day(
            location=self.location, day=data["business_day"], actor=self.actor, force=True
        )
        return Response(s.SyncSerializer(s.sync_row(sync)).data)


class SyncDetailView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(responses=s.SyncDetailSerializer, operation_id="accounting_syncs_get")
    def get(self, request: Request, location_id: str, sync_id: str) -> Response:
        sync = selectors.get_sync(self.location, sync_id)
        row = {
            **s.sync_row(sync),
            "lines": sync.lines,
            "summary": sync.summary,
            "log": list(selectors.log_for(sync)),
        }
        return Response(s.SyncDetailSerializer(row).data)


class SyncRetryView(LocationAPIView):
    required_permissions = {"post": ACCOUNTING_SYNC}
    idempotency_required = True

    @extend_schema(request=None, responses=s.SyncSerializer, operation_id="accounting_syncs_retry")
    def post(self, request: Request, location_id: str, sync_id: str) -> Response:
        sync = selectors.get_sync(self.location, sync_id)
        done = services.retry_sync(sync=sync, actor=self.actor)
        return Response(s.SyncSerializer(s.sync_row(done)).data)


class ReconciliationView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(
        parameters=[
            OpenApiParameter("start", OpenApiTypes.DATE, required=False),
            OpenApiParameter("end", OpenApiTypes.DATE, required=False),
        ],
        responses=s.ReconRowSerializer(many=True),
        operation_id="accounting_reconciliation",
    )
    def get(self, request: Request, location_id: str) -> Response:
        today = business_day(self.location, timezone.now())
        end = _day(request.query_params.get("end"), "end", today)
        start = _day(request.query_params.get("start"), "start", end.replace(day=1))
        rows = selectors.reconciliation(self.location, start, end)
        return Response(
            s.ReconRowSerializer(
                [
                    {
                        "business_day": r.business_day,
                        "status": r.status,
                        "matched": r.matched,
                        "external_id": r.external_id,
                        "orion": r.orion,
                        "synced": r.synced,
                        "variance": r.variance,
                    }
                    for r in rows
                ],
                many=True,
            ).data
        )
