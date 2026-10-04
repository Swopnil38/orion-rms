"""LLM adapters (INT-06): the Anthropic Claude client in ``live`` mode, the fake otherwise."""

from __future__ import annotations

import logging
from functools import cache

from django.conf import settings

from .base import LLMClient, LLMError, LLMResponse, LLMTimeout, ToolUse, Usage
from .fake import FakeLLM

logger = logging.getLogger(__name__)

__all__ = [
    "FakeLLM",
    "LLMClient",
    "LLMError",
    "LLMResponse",
    "LLMTimeout",
    "ToolUse",
    "Usage",
    "client",
    "fake_llm",
]


@cache
def _fake() -> FakeLLM:
    return FakeLLM()


def fake_llm() -> FakeLLM:
    """The in-memory LLM (tests and local only)."""
    return _fake()


def client() -> LLMClient:
    if settings.INTEGRATIONS_MODE == "live":
        if settings.ANTHROPIC_API_KEY:
            from .anthropic_client import AnthropicClient

            return AnthropicClient(
                api_key=settings.ANTHROPIC_API_KEY,
                model=settings.ANTHROPIC_MODEL,
                timeout=float(settings.ANTHROPIC_TIMEOUT_SECONDS),
            )
        logger.warning("ANTHROPIC_API_KEY is not set; the assistant uses the offline fake")
    return _fake()
