"""The LLM adapter contract (INT-06): one call, content blocks out, token usage counted.

Blocks keep the provider's wire shape (``content``) so the caller can replay an assistant turn
unchanged on the next request (tool loops and thinking blocks must be echoed as received).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class LLMError(Exception):
    """The provider failed or is unreachable. Callers fall back to a polite text."""


class LLMTimeout(LLMError):
    """The provider did not answer within the configured timeout."""


@dataclass(frozen=True)
class ToolUse:
    id: str
    name: str
    input: dict[str, Any]


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class LLMResponse:
    # Every content block as a JSON-able dict in the provider's wire shape, for replay.
    content: list[dict[str, Any]]
    stop_reason: str
    usage: Usage
    model: str
    text: str = ""
    tool_uses: list[ToolUse] = field(default_factory=list)

    @classmethod
    def from_blocks(
        cls, content: list[dict[str, Any]], *, stop_reason: str, usage: Usage, model: str
    ) -> LLMResponse:
        text = "\n".join(b["text"] for b in content if b.get("type") == "text" and b.get("text"))
        uses = [
            ToolUse(
                id=str(b["id"]),
                name=str(b["name"]),
                input=dict(b["input"]) if isinstance(b.get("input"), dict) else {},
            )
            for b in content
            if b.get("type") == "tool_use"
        ]
        return cls(content, stop_reason, usage, model, text=text, tool_uses=uses)


class LLMClient(Protocol):
    model: str

    def create(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        system: str,
        max_tokens: int,
    ) -> LLMResponse:
        """One request. Raises ``LLMTimeout`` / ``LLMError``; never returns partial state."""
        ...
