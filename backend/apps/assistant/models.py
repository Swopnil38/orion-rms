"""ORION Assistant conversations and their audit trail (AI-ASSIST-01, Architecture §7.6).

Messages and tool calls are append-only: what the assistant saw, said and looked up is kept
as it happened. Usage is a per-organization monthly token counter for the budget guardrail.
"""

from django.db import models

from apps.core.models import AppendOnlyModel, LocationModel, TenantModel


class Conversation(LocationModel):
    user = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=200, blank=True)

    class Meta:
        indexes = [models.Index(fields=["location", "user", "created_at"])]


class MessageRole(models.TextChoices):
    USER = "user", "User"
    ASSISTANT = "assistant", "Assistant"
    TOOL = "tool", "Tool results"  # sent to the model as a user turn of tool_result blocks


class AssistantMessage(AppendOnlyModel, LocationModel):
    conversation = models.ForeignKey(Conversation, on_delete=models.PROTECT, related_name="+")
    role = models.CharField(max_length=10, choices=MessageRole.choices)
    # The content blocks exactly as sent to / received from the model (replayed on later turns).
    content = models.JSONField(default=list)
    text = models.TextField(blank=True)  # the readable part, for the chat panel
    model = models.CharField(max_length=64, blank=True)
    stop_reason = models.CharField(max_length=32, blank=True)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    # Assistant texts we wrote ourselves (budget, timeout) are never sent back to the model.
    synthetic = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["conversation", "created_at"])]


class ToolCall(AppendOnlyModel, LocationModel):
    message = models.ForeignKey(AssistantMessage, on_delete=models.PROTECT, related_name="+")
    conversation = models.ForeignKey(Conversation, on_delete=models.PROTECT, related_name="+")
    tool_use_id = models.CharField(max_length=80)
    name = models.CharField(max_length=64)
    input = models.JSONField(default=dict)
    output = models.JSONField(default=dict)  # summary with guest identity redacted
    error = models.CharField(max_length=300, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)

    class Meta:
        indexes = [models.Index(fields=["conversation", "created_at"])]


class AssistantUsage(TenantModel):
    """Tokens used by an organization in one calendar month (UTC), for the budget."""

    month = models.DateField()  # first day of the month
    tokens_in = models.BigIntegerField(default=0)
    tokens_out = models.BigIntegerField(default=0)
    requests = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "month"], name="assistantusage_unique")
        ]
