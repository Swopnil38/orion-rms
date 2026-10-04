"""Scriptable in-memory LLM for tests and local development (INT-06).

Queue canned responses with ``script(...)`` (``text(...)``, ``tool_use(...)`` or an exception to
raise). With nothing queued it answers with a deterministic text, so the assistant works
locally without an API key. Every request is recorded in ``calls`` for assertions.
"""

from __future__ import annotations

import itertools
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from .base import LLMResponse, Usage

FAKE_MODEL = "fake-llm"
DEFAULT_REPLY = (
    "ORION Assistant is running in offline demo mode, so I can't analyse your question yet. "
    "Connect the Claude API to get real answers."
)
_ids = itertools.count(1)


def text(body: str, *, input_tokens: int = 10, output_tokens: int = 10) -> LLMResponse:
    return LLMResponse.from_blocks(
        [{"type": "text", "text": body}],
        stop_reason="end_turn",
        usage=Usage(input_tokens, output_tokens),
        model=FAKE_MODEL,
    )


def tool_use(
    name: str,
    tool_input: dict[str, Any] | None = None,
    *,
    preface: str = "",
    input_tokens: int = 10,
    output_tokens: int = 10,
    also: list[tuple[str, dict[str, Any]]] | None = None,
) -> LLMResponse:
    """A turn that calls ``name`` (and optionally more tools in parallel via ``also``)."""
    blocks: list[dict[str, Any]] = [{"type": "text", "text": preface}] if preface else []
    for tool_name, args in [(name, tool_input or {}), *(also or [])]:
        blocks.append(
            {"type": "tool_use", "id": f"toolu_fake_{next(_ids)}", "name": tool_name, "input": args}
        )
    return LLMResponse.from_blocks(
        blocks,
        stop_reason="tool_use",
        usage=Usage(input_tokens, output_tokens),
        model=FAKE_MODEL,
    )


@dataclass
class FakeLLM:
    model: str = FAKE_MODEL
    queue: deque[LLMResponse | Exception] = field(default_factory=deque)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def script(self, *responses: LLMResponse | Exception) -> None:
        self.queue.extend(responses)

    def reset(self) -> None:
        self.queue.clear()
        self.calls.clear()

    def create(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        system: str,
        max_tokens: int,
    ) -> LLMResponse:
        # Copy: the caller keeps appending to its list after the call.
        self.calls.append(
            {
                "messages": list(messages),
                "tools": list(tools),
                "system": system,
                "max_tokens": max_tokens,
            }
        )
        if not self.queue:
            return text(DEFAULT_REPLY)
        nxt = self.queue.popleft()
        if isinstance(nxt, Exception):
            raise nxt
        return nxt
