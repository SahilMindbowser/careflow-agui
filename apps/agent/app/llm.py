"""LLM adapter over OpenRouter (OpenAI-compatible, streaming, tool calling)."""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol

import openai
from openai import AsyncOpenAI

from app.config import settings

log = logging.getLogger("careflow.llm")


class AgentError(Exception):
    """Carries an AG-UI RUN_ERROR code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class TextDelta:
    text: str


@dataclass
class ToolDelta:
    index: int
    id: str | None
    name: str | None
    args: str


LLMEvent = TextDelta | ToolDelta


class LLM(Protocol):
    def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[LLMEvent]: ...


def map_error(exc: Exception) -> AgentError:
    """Translate SDK errors into the documented RUN_ERROR codes."""
    if isinstance(exc, openai.APITimeoutError):
        return AgentError("LLM_TIMEOUT", "The model did not respond in time.")
    if isinstance(exc, openai.APIConnectionError):
        return AgentError("LLM_UNAVAILABLE", "Could not reach OpenRouter.")
    if isinstance(exc, openai.APIStatusError):
        msg = str(getattr(exc, "message", exc))
        if exc.status_code in (400, 404) and "tool" in msg.lower():
            return AgentError(
                "MODEL_NO_TOOL_SUPPORT",
                f"Model '{settings.openrouter_model}' does not support tool calling. "
                "Set OPENROUTER_MODEL to a tool-capable model.",
            )
        if exc.status_code in (401, 403):
            return AgentError("LLM_UNAVAILABLE", "OpenRouter rejected the API key.")
        if exc.status_code == 429:
            return AgentError(
                "LLM_UNAVAILABLE", "OpenRouter rate limit reached. Try again shortly."
            )
        return AgentError("LLM_UNAVAILABLE", f"OpenRouter error {exc.status_code}: {msg[:200]}")
    if isinstance(exc, openai.APIError):
        return AgentError("LLM_UNAVAILABLE", f"OpenRouter stream error: {str(exc)[:200]}")
    return AgentError("LLM_UNAVAILABLE", f"Unexpected LLM failure: {type(exc).__name__}")


class OpenRouterLLM:
    def __init__(self, client: AsyncOpenAI | None = None) -> None:
        self.client = client or AsyncOpenAI(
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            max_retries=settings.llm_max_retries,
            timeout=openai.Timeout(settings.llm_timeout_s, connect=10.0),
            default_headers={"X-Title": "CareFlow"},
        )

    async def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[LLMEvent]:
        try:
            resp: Any = await self.client.chat.completions.create(
                model=settings.openrouter_model,
                messages=messages,  # type: ignore[arg-type]
                tools=tools,  # type: ignore[arg-type]
                stream=True,
            )
            async for chunk in resp:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta.content:
                    yield TextDelta(delta.content)
                for tc in delta.tool_calls or []:
                    fn = tc.function
                    yield ToolDelta(
                        tc.index, tc.id, fn.name if fn else None, (fn.arguments or "") if fn else ""
                    )
        except AgentError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise map_error(exc) from exc
