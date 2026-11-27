"""LLM access behind a small interface (Dependency Inversion).

The agent depends only on ``LLMProvider``; ``OpenRouterProvider`` implements it
with OpenRouter's OpenAI-compatible chat-completions API (tool calling). A
local Ollama server (also OpenAI-compatible) can be swapped in purely via env
config — no agent changes.
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import httpx

log = logging.getLogger("api.llm")


class LLMError(RuntimeError):
    """Raised for any LLM transport/protocol failure."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall]
    finish_reason: str | None = None


class LLMProvider(ABC):
    @abstractmethod
    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse: ...

    async def aclose(self) -> None:  # optional resource cleanup
        return None


def parse_chat_completion(payload: dict[str, Any]) -> LLMResponse:
    """Parse an OpenAI-compatible chat.completion payload (pure → unit-tested)."""
    choices = payload.get("choices") or []
    if not choices:
        raise LLMError(f"unexpected LLM payload (no choices): {str(payload)[:300]}")
    message = choices[0].get("message") or {}
    calls: list[ToolCall] = []
    for raw in message.get("tool_calls") or []:
        fn = raw.get("function") or {}
        args_raw = fn.get("arguments") or "{}"
        try:
            args = json.loads(args_raw) if isinstance(args_raw, str) else dict(args_raw)
        except json.JSONDecodeError:
            log.warning("tool call with unparsable arguments: %r", args_raw)
            args = {}
        calls.append(
            ToolCall(
                id=raw.get("id") or f"call_{len(calls)}",
                name=fn.get("name") or "",
                arguments=args if isinstance(args, dict) else {},
            )
        )
    content = message.get("content")
    if isinstance(content, list):  # some providers return content blocks
        content = "".join(
            block.get("text", "") for block in content if isinstance(block, dict)
        )
    return LLMResponse(
        content=content if isinstance(content, str) else None,
        tool_calls=calls,
        finish_reason=choices[0].get("finish_reason"),
    )


class UnconfiguredLLMProvider(LLMProvider):
    """Stand-in used when OPENROUTER_API_KEY is missing.

    Keeps the whole stack runnable (health, MCP tools, chat sessions) and
    gives chat users a clear, actionable message instead of crashing the
    service at startup. /health reports ``llm_configured: false``.
    """

    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        return LLMResponse(
            content=(
                "⚠️ The AI engine isn't configured yet on this server "
                "(OPENROUTER_API_KEY is missing).\n\n"
                "Fix: create a key at https://openrouter.ai/settings/keys, put it in .env, "
                "then restart the stack (`make up`). Everything else — fleet catalog, "
                "bookings, chat sessions — is running fine."
            ),
            tool_calls=[],
            finish_reason="unconfigured",
        )


class OpenRouterProvider(LLMProvider):
    def __init__(self, api_key: str, base_url: str, model: str, timeout_s: float = 30.0):
        if not api_key:
            raise LLMError(
                "OPENROUTER_API_KEY is not set — create one at https://openrouter.ai/settings/keys "
                "and put it in .env (see .env.example)"
            )
        self._model = model
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "HTTP-Referer": "https://github.com/easy-rent-bali/easychat",
                "X-Title": "EasyChat — Easy Rent Bali",
            },
            timeout=timeout_s,
        )

    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 900,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        try:
            resp = await self._client.post("/chat/completions", json=payload)
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        if resp.status_code != 200:
            raise LLMError(f"LLM HTTP {resp.status_code}: {resp.text[:300]}")
        return parse_chat_completion(resp.json())

    async def aclose(self) -> None:
        await self._client.aclose()
