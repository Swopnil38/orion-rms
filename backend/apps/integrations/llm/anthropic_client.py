"""Live adapter for the Anthropic Claude API (INT-06), using the official ``anthropic`` SDK.

Only constructed when ``INTEGRATIONS_MODE=live`` and ``ANTHROPIC_API_KEY`` is set. Opts into
server-side refusal fallbacks (``fallbacks="default"``) so a policy decline is retried on the
recommended model inside the same call instead of surfacing as an empty answer.
"""

from __future__ import annotations

import logging
from typing import Any

import anthropic

from .base import LLMError, LLMResponse, LLMTimeout, Usage

logger = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Block types never echoed back: the fallback marker is an audit-only block.
_DROP = {"fallback"}


class AnthropicClient:
    def __init__(self, *, api_key: str, model: str, timeout: float = 30.0) -> None:
        self.model = model
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=1)

    def create(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        system: str,
        max_tokens: int,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": messages,
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }
        if tools:
            kwargs["tools"] = tools
        try:
            response = self._client.beta.messages.create(**kwargs)
        except anthropic.APITimeoutError as exc:
            raise LLMTimeout("The assistant service timed out.") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("The assistant service is busy.") from exc
        except anthropic.APIStatusError as exc:
            logger.warning("anthropic api error", extra={"status": exc.status_code})
            raise LLMError("The assistant service returned an error.") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("The assistant service is unreachable.") from exc
        content = [
            block.model_dump(mode="json", exclude_none=True)
            for block in response.content
            if block.type not in _DROP
        ]
        return LLMResponse.from_blocks(
            content,
            stop_reason=str(response.stop_reason or "end_turn"),
            usage=Usage(
                input_tokens=int(response.usage.input_tokens or 0),
                output_tokens=int(response.usage.output_tokens or 0),
            ),
            model=str(response.model),
        )
