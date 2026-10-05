"""Scriptable in-memory LLM for tests and local development (INT-06).

Queue canned responses with ``script(...)`` (``text(...)``, ``tool_use(...)`` or an exception to
raise). With nothing queued it answers with a deterministic text, so the assistant works
locally without an API key. Every request is recorded in ``calls`` for assertions.
"""

from __future__ import annotations

import itertools
import re
from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .base import LLMResponse, Usage

FAKE_MODEL = "fake-llm"
DEFAULT_REPLY = (
    "ORION Assistant is running in offline demo mode, so I can't analyse your question yet. "
    "Connect the Claude API to get real answers."
)
DRAFT_REPLY = (
    "I drafted that shift for you. It is waiting for your approval below and in Alerts; "
    "nothing has changed in the schedule yet."
)
_ids = itertools.count(1)
_DRAFT_SHIFT_ASK = re.compile(r"\bdraft\b.*\bshift\b", re.IGNORECASE | re.DOTALL)
_ISO_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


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


def _blocks(message: dict[str, Any]) -> list[dict[str, Any]]:
    content = message.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content or [] if isinstance(b, dict)]


def demo_reply(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
    """What the offline assistant says with nothing scripted.

    One canned skill so the draft-and-approve flow can be shown (and driven end to end) without an
    API key: asking it to "draft a shift" (optionally naming a date as YYYY-MM-DD, default next
    Monday) calls ``draft_shift_change`` for an open server shift 17:00-22:00, then says it is
    waiting for approval. Every other question gets the offline notice."""
    last = _blocks(messages[-1]) if messages else []
    results = [b for b in last if b.get("type") == "tool_result"]
    if results:
        if any('"draft_id"' in str(b.get("content", "")) for b in results):
            return text(DRAFT_REPLY)
        return text(DEFAULT_REPLY)
    asked = " ".join(str(b.get("text", "")) for b in last if b.get("type") == "text")
    if _DRAFT_SHIFT_ASK.search(asked) and any(t.get("name") == "draft_shift_change" for t in tools):
        match = _ISO_DATE.search(asked)
        if match:
            day = date.fromisoformat(match.group(1))
        else:
            today = date.today()
            day = today + timedelta(days=7 - today.weekday())
        return tool_use(
            "draft_shift_change",
            {
                "role": "server",
                "starts_at": f"{day.isoformat()}T17:00:00",
                "ends_at": f"{day.isoformat()}T22:00:00",
                "reason": "Requested in chat.",
            },
            preface="Drafting that shift for you.",
        )
    return text(DEFAULT_REPLY)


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
            return demo_reply(messages, tools)
        nxt = self.queue.popleft()
        if isinstance(nxt, Exception):
            raise nxt
        return nxt
