from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core import errors
from apps.core.access import AUTHENTICATED, WEBHOOK
from apps.integrations import registry

from .. import selectors, services
from .serializers import MarkReadResultSerializer, MarkReadSerializer, NotificationListSerializer


class NotificationListView(APIView):
    """The signed-in user's notification center (PLT-06): newest first, last 50."""

    required_permissions = {"get": AUTHENTICATED}

    @extend_schema(
        parameters=[OpenApiParameter("unread", bool, required=False)],
        responses=NotificationListSerializer,
        operation_id="notifications_list",
    )
    def get(self, request: Request) -> Response:
        unread_only = request.query_params.get("unread") in ("1", "true")
        rows = selectors.notifications_for(request.user, unread_only=unread_only)[:50]
        body = {"unread": selectors.unread_count(request.user), "results": rows}
        return Response(NotificationListSerializer(body).data)


class NotificationReadView(APIView):
    required_permissions = {"post": AUTHENTICATED}

    @extend_schema(
        request=MarkReadSerializer,
        responses=MarkReadResultSerializer,
        operation_id="notifications_mark_read",
    )
    def post(self, request: Request) -> Response:
        data = MarkReadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        updated = services.mark_read(
            user=request.user, notification_ids=data.validated_data.get("ids")
        )
        return Response({"updated": updated})


class InboundSmsWebhookView(APIView):
    """Inbound SMS from the provider (Twilio form post). Signature-verified."""

    required_permissions = {"post": WEBHOOK}
    authentication_classes: list[type] = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "webhook"

    @extend_schema(exclude=True)
    def post(self, request: Request) -> HttpResponse:
        params = {k: str(v) for k, v in request.POST.items()}
        signature = request.headers.get("X-Twilio-Signature", "")
        if not registry.sms().verify_inbound(
            url=request.build_absolute_uri(), params=params, signature=signature
        ):
            raise errors.PermissionDenied("Invalid signature.")
        services.handle_inbound_sms(from_number=params.get("From", ""), body=params.get("Body", ""))
        return HttpResponse("<Response></Response>", content_type="text/xml")
