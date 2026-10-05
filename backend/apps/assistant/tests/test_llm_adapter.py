"""INT-06: the Claude adapter contract, the scriptable fake, and adapter selection.

The live adapter is exercised with the SDK call replaced; tests never touch the network.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from anthropic import APITimeoutError
from anthropic.types.beta import BetaMessage

from apps.integrations import llm
from apps.integrations.llm import fake as fake_llm
from apps.integrations.llm.anthropic_client import FALLBACK_BETA, AnthropicClient


def _message(**over: Any) -> BetaMessage:
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": [
            {"type": "text", "text": "Checking sales."},
            {
                "type": "tool_use",
                "id": "toolu_1",
                "name": "sales_summary",
                "input": {"start": "2026-10-01", "end": "2026-10-04"},
            },
        ],
        "stop_reason": "tool_use",
        "stop_sequence": None,
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }
    body.update(over)
    return BetaMessage.model_validate(body)


def test_int06_anthropic_adapter_maps_blocks_usage_and_sends_settings(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = AnthropicClient(api_key="sk-test-not-real", model="claude-sonnet-5-5", timeout=30)
    sent: dict[str, Any] = {}

    def create(**kwargs: Any) -> BetaMessage:
        sent.update(kwargs)
        return _message()

    monkeypatch.setattr(client._client.beta.messages, "create", create)
    response = client.create(
        messages=[{"role": "user", "content": "How were sales?"}],
        tools=[{"name": "sales_summary", "input_schema": {"type": "object"}}],
        system="You are ORION Assistant.",
        max_tokens=1000,
    )
    assert sent["model"] == "claude-sonnet-5-5"
    assert sent["betas"] == [FALLBACK_BETA] and sent["fallbacks"] == "default"
    assert sent["system"] == "You are ORION Assistant." and sent["max_tokens"] == 1000
    assert client._client.timeout == 30
    assert response.text == "Checking sales."
    assert response.tool_uses == [
        llm.ToolUse("toolu_1", "sales_summary", {"start": "2026-10-01", "end": "2026-10-04"})
    ]
    assert response.usage == llm.Usage(120, 30)
    assert response.stop_reason == "tool_use"
    # Blocks are kept in wire shape so the turn can be replayed unchanged.
    assert response.content[1] == {
        "type": "tool_use",
        "id": "toolu_1",
        "name": "sales_summary",
        "input": {"start": "2026-10-01", "end": "2026-10-04"},
    }


def test_int06_anthropic_adapter_turns_timeouts_into_llm_timeout(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = AnthropicClient(api_key="sk-test-not-real", model="claude-sonnet-5-5")

    def create(**kwargs: Any) -> BetaMessage:
        raise APITimeoutError(request=httpx.Request("POST", "https://api.anthropic.com"))

    monkeypatch.setattr(client._client.beta.messages, "create", create)
    with pytest.raises(llm.LLMTimeout):
        client.create(messages=[], tools=[], system="", max_tokens=10)


def test_int06_fake_is_scriptable_and_has_a_default_reply() -> None:
    fake = llm.FakeLLM()
    fake.script(fake_llm.tool_use("stock_levels", {"below_reorder_only": True}), RuntimeError("x"))
    first = fake.create(messages=[], tools=[], system="s", max_tokens=5)
    assert first.stop_reason == "tool_use"
    assert first.tool_uses[0].name == "stock_levels"
    with pytest.raises(RuntimeError):
        fake.create(messages=[], tools=[], system="s", max_tokens=5)
    default = fake.create(messages=[], tools=[], system="s", max_tokens=5)
    assert default.text == fake_llm.DEFAULT_REPLY and default.stop_reason == "end_turn"
    assert len(fake.calls) == 3


def test_int06_fake_demo_skill_drafts_a_shift_then_says_it_awaits_approval() -> None:
    fake = llm.FakeLLM()
    tools = [{"name": "draft_shift_change"}]
    ask = [
        {
            "role": "user",
            "content": [{"type": "text", "text": "Draft a server shift on 2027-03-01"}],
        }
    ]
    first = fake.create(messages=ask, tools=tools, system="s", max_tokens=5)
    assert first.tool_uses[0].name == "draft_shift_change"
    assert first.tool_uses[0].input["starts_at"] == "2027-03-01T17:00:00"
    done = [
        *ask,
        {"role": "user", "content": [{"type": "tool_result", "content": '{"draft_id":"x"}'}]},
    ]
    assert (
        fake.create(messages=done, tools=tools, system="s", max_tokens=5).text
        == fake_llm.DRAFT_REPLY
    )
    # Without the tool on offer (a user who may not schedule) the demo skill stays quiet.
    assert (
        fake.create(messages=ask, tools=[], system="s", max_tokens=5).text == fake_llm.DEFAULT_REPLY
    )


def test_int06_fake_is_used_in_tests_and_without_a_key(settings) -> None:  # type: ignore[no-untyped-def]
    assert isinstance(llm.client(), llm.FakeLLM)
    settings.INTEGRATIONS_MODE = "live"
    settings.ANTHROPIC_API_KEY = ""
    assert isinstance(llm.client(), llm.FakeLLM)
    settings.ANTHROPIC_API_KEY = "sk-test-not-real"
    settings.ANTHROPIC_MODEL = "claude-sonnet-5-5"
    live = llm.client()
    assert isinstance(live, AnthropicClient) and live.model == "claude-sonnet-5-5"
