"""In-house ledger API (FIN-06): chart of accounts, journal entries, period locks and reports.

Reads need ``accounting.view``; posting (manual entries, reversals, posting a day) needs
``accounting.post``; the chart and period locks need ``accounting.manage``.
"""

from __future__ import annotations

from dataclasses import asdict, fields
from datetime import date
from typing import Any
from uuid import UUID

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.permissions import ACCOUNTING_MANAGE, ACCOUNTING_POST, ACCOUNTING_VIEW
from apps.core import errors
from apps.core.api.base import LocationAPIView
from apps.core.time import business_day

from .. import ledger_exports as exports
from .. import ledger_selectors as sel
from .. import ledger_services as ledger
from ..models import EntrySource
from . import ledger_serializers as s

CSV = OpenApiParameter("export", str, enum=["csv"], required=False)


def _date(request: Request, name: str, default: date) -> date:
    raw = request.query_params.get(name)
    if not raw:
        return default
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise errors.ValidationError(fields={name: ["Use YYYY-MM-DD."]}) from None


def _int(request: Request, name: str, default: int, *, low: int, high: int) -> int:
    raw = request.query_params.get(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise errors.ValidationError(fields={name: ["Enter a whole number."]}) from None
    return max(low, min(high, value))


def _csv(body: str, filename: str) -> HttpResponse:
    response = HttpResponse(body, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "no-store"
    return response


def _account_row(a: Any) -> dict[str, Any]:
    return {
        "id": a.id,
        "code": a.code,
        "name": a.name,
        "type": a.type,
        "system_key": a.system_key,
        "is_active": a.is_active,
    }


def _entry_detail(location: Any, entry: Any) -> dict[str, Any]:
    done = sel.reversal_of(entry)
    lines = [
        {
            "id": ln.id,
            "account_id": ln.account_id,
            "account_code": ln.account.code,
            "account_name": ln.account.name,
            "debit": int(ln.debit),
            "credit": int(ln.credit),
            "memo": ln.memo,
        }
        for ln in sel.entry_lines(entry)
    ]
    return {
        **s.entry_row(entry, location.currency, is_reversed=done is not None),
        "line_count": len(lines),
        "reversed_by_id": done.id if done else None,
        "lines": lines,
    }


class LedgerAccountsView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW, "post": ACCOUNTING_MANAGE}
    idempotency_required = True

    @extend_schema(
        parameters=[OpenApiParameter("include_inactive", bool, required=False)],
        responses=s.LedgerAccountSerializer(many=True),
        operation_id="ledger_accounts_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        """The chart of accounts (created from the restaurant default on first use)."""
        ledger.ensure_chart(organization=self.organization)
        inactive = request.query_params.get("include_inactive", "true").lower() != "false"
        rows = [_account_row(a) for a in sel.accounts(self.organization, include_inactive=inactive)]
        return Response(s.LedgerAccountSerializer(rows, many=True).data)

    @extend_schema(
        request=s.LedgerAccountCreateSerializer,
        responses={201: s.LedgerAccountSerializer},
        operation_id="ledger_accounts_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.LedgerAccountCreateSerializer)
        account = ledger.create_account(
            organization=self.organization,
            code=data["code"],
            name=data["name"],
            type=data["type"],
            system_key=data.get("system_key", ""),
            actor=self.actor,
        )
        return Response(
            s.LedgerAccountSerializer(_account_row(account)).data, status=status.HTTP_201_CREATED
        )


class LedgerAccountDetailView(LocationAPIView):
    required_permissions = {"patch": ACCOUNTING_MANAGE}
    idempotency_required = True

    @extend_schema(
        request=s.LedgerAccountPatchSerializer,
        responses=s.LedgerAccountSerializer,
        operation_id="ledger_accounts_update",
    )
    def patch(self, request: Request, location_id: str, account_id: UUID) -> Response:
        data = self.validated(s.LedgerAccountPatchSerializer, partial=True)
        account = sel.get_account(self.organization, account_id)
        if "name" in data:
            account = ledger.rename_account(account=account, name=data["name"], actor=self.actor)
        if "is_active" in data:
            account = ledger.set_account_active(
                account=account, active=data["is_active"], actor=self.actor
            )
        return Response(s.LedgerAccountSerializer(_account_row(account)).data)


class LedgerEntriesView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW, "post": ACCOUNTING_POST}
    idempotency_required = True

    @extend_schema(
        parameters=[
            OpenApiParameter("start", OpenApiTypes.DATE, required=False),
            OpenApiParameter("end", OpenApiTypes.DATE, required=False),
            OpenApiParameter("source", str, enum=EntrySource.values, required=False),
            OpenApiParameter("page", int, required=False),
            OpenApiParameter("page_size", int, required=False),
        ],
        responses=s.LedgerEntryPageSerializer,
        operation_id="ledger_entries_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        source = request.query_params.get("source") or None
        if source is not None and source not in EntrySource.values:
            raise errors.ValidationError(fields={"source": ["Unknown source."]})
        start = request.query_params.get("start")
        end = request.query_params.get("end")
        qs = sel.entries(
            self.location,
            start=_date(request, "start", date.min) if start else None,
            end=_date(request, "end", date.max) if end else None,
            source=source,
        )
        page = _int(request, "page", 1, low=1, high=100_000)
        size = _int(request, "page_size", 50, low=1, high=sel.MAX_PAGE_SIZE)
        count = qs.count()
        items = list(qs[(page - 1) * size : page * size])
        reversed_ids = sel.reversed_entry_ids(self.location, [e.id for e in items])
        results = [
            s.entry_row(e, self.location.currency, is_reversed=e.id in reversed_ids) for e in items
        ]
        return Response(
            s.LedgerEntryPageSerializer(
                {"count": count, "page": page, "page_size": size, "results": results}
            ).data
        )

    @extend_schema(
        request=s.LedgerManualEntryWriteSerializer,
        responses={201: s.LedgerEntryDetailSerializer},
        operation_id="ledger_entries_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.LedgerManualEntryWriteSerializer)
        entry = ledger.post_manual_entry(
            location=self.location,
            entry_date=data["entry_date"],
            lines=[
                {
                    "account_id": str(ln["account_id"]),
                    "debit": ln["debit"],
                    "credit": ln["credit"],
                    "memo": ln.get("memo", ""),
                }
                for ln in data["lines"]
            ],
            memo=data["memo"],
            reference=data.get("reference") or None,
            actor=self.actor,
        )
        return Response(
            s.LedgerEntryDetailSerializer(_entry_detail(self.location, entry)).data,
            status=status.HTTP_201_CREATED,
        )


class LedgerEntryDetailView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(responses=s.LedgerEntryDetailSerializer, operation_id="ledger_entries_get")
    def get(self, request: Request, location_id: str, entry_id: UUID) -> Response:
        entry = sel.get_entry(self.location, entry_id)
        return Response(s.LedgerEntryDetailSerializer(_entry_detail(self.location, entry)).data)


class LedgerEntryReverseView(LocationAPIView):
    required_permissions = {"post": ACCOUNTING_POST}
    idempotency_required = True

    @extend_schema(
        request=s.LedgerReverseWriteSerializer,
        responses={201: s.LedgerEntryDetailSerializer},
        operation_id="ledger_entries_reverse",
    )
    def post(self, request: Request, location_id: str, entry_id: UUID) -> Response:
        data = self.validated(s.LedgerReverseWriteSerializer)
        entry = sel.get_entry(self.location, entry_id)
        reversal = ledger.reverse_entry(
            entry=entry, actor=self.actor, memo=data["memo"], entry_date=data.get("entry_date")
        )
        return Response(
            s.LedgerEntryDetailSerializer(_entry_detail(self.location, reversal)).data,
            status=status.HTTP_201_CREATED,
        )


class LedgerPostDayView(LocationAPIView):
    required_permissions = {"post": ACCOUNTING_POST}
    idempotency_required = True

    @extend_schema(
        request=s.LedgerPostDayWriteSerializer,
        responses=s.LedgerPostDaySerializer,
        operation_id="ledger_post_day",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.LedgerPostDayWriteSerializer)
        entry = ledger.post_day(location=self.location, day=data["business_day"], actor=self.actor)
        row = (
            s.entry_row(
                entry, self.location.currency, is_reversed=sel.reversal_of(entry) is not None
            )
            if entry
            else None
        )
        return Response(
            s.LedgerPostDaySerializer(
                {"business_day": data["business_day"], "posted": entry is not None, "entry": row}
            ).data
        )


class LedgerPeriodView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(responses=s.LedgerPeriodSerializer, operation_id="ledger_period_get")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.LedgerPeriodSerializer({"locked_through": sel.locked_through(self.location)}).data
        )


class LedgerPeriodLockView(LocationAPIView):
    required_permissions = {"post": ACCOUNTING_MANAGE}
    idempotency_required = True

    @extend_schema(
        request=s.LedgerLockWriteSerializer,
        responses=s.LedgerPeriodSerializer,
        operation_id="ledger_period_lock",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.LedgerLockWriteSerializer)
        lock = ledger.lock_period(location=self.location, through=data["through"], actor=self.actor)
        return Response(s.LedgerPeriodSerializer({"locked_through": lock.locked_through}).data)


class LedgerPeriodUnlockView(LocationAPIView):
    required_permissions = {"post": ACCOUNTING_MANAGE}
    idempotency_required = True

    @extend_schema(
        request=s.LedgerUnlockWriteSerializer,
        responses=s.LedgerPeriodSerializer,
        operation_id="ledger_period_unlock",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.LedgerUnlockWriteSerializer)
        lock = ledger.unlock_period(
            location=self.location, through=data.get("through"), actor=self.actor
        )
        return Response(
            s.LedgerPeriodSerializer({"locked_through": lock.locked_through if lock else None}).data
        )


# --- Reports -------------------------------------------------------------------------------------


class LedgerTrialBalanceView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("as_of", OpenApiTypes.DATE, required=False), CSV],
        responses={200: s.LedgerTrialBalanceSerializer, (200, "text/csv"): OpenApiTypes.STR},
        operation_id="ledger_trial_balance",
    )
    def get(self, request: Request, location_id: str) -> Response | HttpResponse:
        today = business_day(self.location, timezone.now())
        as_of = _date(request, "as_of", today)
        report = sel.trial_balance([self.location], as_of)
        if request.query_params.get("export") == "csv":
            return _csv(exports.trial_balance_csv(report), f"trial-balance-{as_of}.csv")
        return Response(
            s.LedgerTrialBalanceSerializer(asdict(report) | {"balanced": report.balanced}).data
        )


class LedgerProfitLossView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(
        parameters=[
            OpenApiParameter("start", OpenApiTypes.DATE, required=False),
            OpenApiParameter("end", OpenApiTypes.DATE, required=False),
            CSV,
        ],
        responses={200: s.LedgerProfitLossSerializer, (200, "text/csv"): OpenApiTypes.STR},
        operation_id="ledger_profit_loss",
    )
    def get(self, request: Request, location_id: str) -> Response | HttpResponse:
        today = business_day(self.location, timezone.now())
        end = _date(request, "end", today)
        start = _date(request, "start", end.replace(day=1))
        report = sel.profit_loss([self.location], start, end)
        if request.query_params.get("export") == "csv":
            return _csv(exports.profit_loss_csv(report), f"profit-loss-{start}-{end}.csv")
        return Response(s.LedgerProfitLossSerializer(asdict(report)).data)


class LedgerBalanceSheetView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("as_of", OpenApiTypes.DATE, required=False), CSV],
        responses={200: s.LedgerBalanceSheetSerializer, (200, "text/csv"): OpenApiTypes.STR},
        operation_id="ledger_balance_sheet",
    )
    def get(self, request: Request, location_id: str) -> Response | HttpResponse:
        today = business_day(self.location, timezone.now())
        as_of = _date(request, "as_of", today)
        report = sel.balance_sheet([self.location], as_of)
        if request.query_params.get("export") == "csv":
            return _csv(exports.balance_sheet_csv(report), f"balance-sheet-{as_of}.csv")
        return Response(s.LedgerBalanceSheetSerializer(asdict(report)).data)


class LedgerGeneralLedgerView(LocationAPIView):
    required_permissions = {"get": ACCOUNTING_VIEW}

    @extend_schema(
        parameters=[
            OpenApiParameter("account", OpenApiTypes.UUID, required=True),
            OpenApiParameter("start", OpenApiTypes.DATE, required=False),
            OpenApiParameter("end", OpenApiTypes.DATE, required=False),
            OpenApiParameter("page", int, required=False),
            OpenApiParameter("page_size", int, required=False),
            CSV,
        ],
        responses={200: s.LedgerGeneralLedgerSerializer, (200, "text/csv"): OpenApiTypes.STR},
        operation_id="ledger_general_ledger",
    )
    def get(self, request: Request, location_id: str) -> Response | HttpResponse:
        raw = request.query_params.get("account")
        if not raw:
            raise errors.ValidationError(fields={"account": ["Pick an account."]})
        account = sel.get_account(self.organization, raw)
        today = business_day(self.location, timezone.now())
        end = _date(request, "end", today)
        start = _date(request, "start", end.replace(day=1))
        if request.query_params.get("export") == "csv":
            report = sel.general_ledger(
                [self.location], account, start, end, page=1, page_size=sel.MAX_EXPORT_ROWS
            )
            if report.count > sel.MAX_EXPORT_ROWS:
                raise errors.ValidationError(
                    fields={"start": ["Too many rows to export. Pick a shorter period."]}
                )
            return _csv(
                exports.general_ledger_csv(report),
                f"general-ledger-{account.code}-{start}-{end}.csv",
            )
        report = sel.general_ledger(
            [self.location],
            account,
            start,
            end,
            page=_int(request, "page", 1, low=1, high=100_000),
            page_size=_int(request, "page_size", 50, low=1, high=sel.MAX_PAGE_SIZE),
        )
        payload = {f.name: getattr(report, f.name) for f in fields(report)}
        payload["account"] = _account_row(report.account)
        payload["rows"] = [asdict(r) for r in report.rows]
        return Response(s.LedgerGeneralLedgerSerializer(payload).data)
