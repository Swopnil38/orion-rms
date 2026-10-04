from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from django.http import StreamingHttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import renderers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts import permissions as perms
from apps.core.api.base import LocationAPIView
from apps.core.pagination import CursorPagination

from .. import selectors, services
from ..models import MessageRole
from . import serializers as s

USE = perms.ASSISTANT_USE


class EventStreamRenderer(renderers.BaseRenderer):
    """Lets clients ask for ``text/event-stream``; error bodies still render as JSON."""

    media_type = "text/event-stream"
    format = "event-stream"
    charset = "utf-8"

    def render(
        self, data: Any, accepted_media_type: Any = None, renderer_context: Any = None
    ) -> Any:
        return json.dumps(data, default=str).encode()


class AssistantBase(LocationAPIView):
    def conversation(self, conversation_id: str) -> Any:
        return selectors.get_conversation(self.location, self.actor, conversation_id)


def _tool_call(c: Any) -> dict[str, Any]:
    return {
        "id": c.id,
        "message_id": c.message_id,
        "name": c.name,
        "input": c.input,
        "error": c.error,
        "duration_ms": c.duration_ms,
        "created_at": c.created_at,
    }


def _reply(result: services.TurnResult) -> dict[str, Any]:
    return s.ReplySerializer(
        {
            "conversation_id": result.conversation.id,
            "message": result.reply,
            "tool_calls": [_tool_call(c) for c in result.tool_calls],
            "usage": {"tokens_in": result.tokens_in, "tokens_out": result.tokens_out},
        }
    ).data


class ConversationListView(AssistantBase):
    """AI-ASSIST-01: the asking user's own conversations at this location."""

    required_permissions = {"get": USE, "post": USE}
    pagination_class = CursorPagination

    @extend_schema(
        responses=s.ConversationPageSerializer, operation_id="assistant_conversations_list"
    )
    def get(self, request: Request, location_id: str) -> Response:
        qs = selectors.conversations(self.location, self.actor)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(s.ConversationSerializer(page, many=True).data)

    @extend_schema(
        request=s.ConversationCreateSerializer,
        responses={201: s.ConversationSerializer},
        operation_id="assistant_conversations_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.ConversationCreateSerializer)
        conversation = services.start_conversation(
            location=self.location, user=self.actor, title=data["title"]
        )
        return Response(s.ConversationSerializer(conversation).data, status=status.HTTP_201_CREATED)


class ConversationDetailView(AssistantBase):
    required_permissions = {"get": USE}

    @extend_schema(
        responses=s.ConversationDetailSerializer, operation_id="assistant_conversations_retrieve"
    )
    def get(self, request: Request, location_id: str, conversation_id: str) -> Response:
        conversation = self.conversation(conversation_id)
        shown = [
            m for m in selectors.messages(conversation) if m.role != MessageRole.TOOL and m.text
        ]
        data = {
            "id": conversation.id,
            "title": conversation.title,
            "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
            "messages": shown,
            "tool_calls": [_tool_call(c) for c in selectors.tool_calls(conversation)],
        }
        return Response(s.ConversationDetailSerializer(data).data)


class AskView(AssistantBase):
    """Ask a question; the assistant's reply comes back when the turn is complete."""

    required_permissions = {"post": USE}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "assistant"

    @extend_schema(
        request=s.AskSerializer,
        responses=s.ReplySerializer,
        operation_id="assistant_messages_create",
    )
    def post(self, request: Request, location_id: str, conversation_id: str) -> Response:
        conversation = self.conversation(conversation_id)
        data = self.validated(s.AskSerializer)
        result = services.respond(conversation=conversation, user=self.actor, text=data["text"])
        return Response(_reply(result))


class AskStreamView(AssistantBase):
    """Same as ``messages`` but streams Server-Sent Events: ``tool_call`` as each lookup
    finishes, then one ``reply`` with the same body as the JSON endpoint."""

    required_permissions = {"post": USE}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "assistant"
    renderer_classes = [renderers.JSONRenderer, EventStreamRenderer]

    @extend_schema(
        request=s.AskSerializer,
        responses={
            (200, "text/event-stream"): OpenApiResponse(
                response=OpenApiTypes.STR,
                description="SSE: `tool_call` events, then a final `reply` event.",
            )
        },
        operation_id="assistant_messages_stream",
    )
    def post(self, request: Request, location_id: str, conversation_id: str) -> Any:
        conversation = self.conversation(conversation_id)
        data = self.validated(s.AskSerializer)
        text = services.check_turn(conversation=conversation, user=self.actor, text=data["text"])
        actor = self.actor

        def events() -> Iterator[bytes]:
            for kind, value in services.respond_events(
                conversation=conversation, user=actor, text=text
            ):
                body = (
                    _reply(value)
                    if kind == "reply"
                    else s.ToolCallSerializer(_tool_call(value)).data
                )
                yield f"event: {kind}\ndata: {json.dumps(body, default=str)}\n\n".encode()

        response = StreamingHttpResponse(events(), content_type="text/event-stream")
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response
