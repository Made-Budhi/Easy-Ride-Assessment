"""LLM access behind a small interface (Dependency Inversion).

The agent depends only on ``LLMProvider``; ``GeminiProvider`` implements it with
Google's **Gemini API** (``models/{model}:generateContent`` — the free plan works).
A different provider can be swapped in without touching the agent loop.

Wire-format notes (why this file is non-trivial):
- The agent's *internal* message format is OpenAI-style (system / user / assistant
  / tool with ``tool_calls``) — the de-facto lingua franca. ``GeminiProvider``
  translates to Gemini's native schema: ``systemInstruction``, ``contents`` with
  ``functionCall`` / ``functionResponse`` parts, ``tools[].functionDeclarations``.
- Gemini matches tool results to calls **by name** (there are no call ids), so the
  agent tags each tool message with ``name`` (see api/agent.py).
- Tool parameter schemas must fit Gemini's restricted JSON-Schema subset: FastMCP
  emits Pydantic optionals as ``{"anyOf": [X, {"type": "null"}]}`` and adds keys
  like ``default``/``additionalProperties`` that Gemini rejects —
  ``sanitize_gemini_schema`` maps everything onto the supported subset.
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


# ------------------------------------------------------------- Gemini ---

_SANITIZE_KEYS = {
    "type",
    "format",
    "description",
    "nullable",
    "enum",
    "items",
    "properties",
    "required",
    "minimum",
    "maximum",
    "anyOf",
    "propertyOrdering",
}


def sanitize_gemini_schema(node: Any) -> Any:
    """Map a JSON-Schema/FastMCP parameter schema onto Gemini's Schema subset.

    - ``{"anyOf": [X, {"type": "null"}]}`` (Pydantic optionals) → ``X`` plus
      ``nullable: true`` — Gemini's type enum has no "null";
    - keys outside Gemini's Schema (``default``, ``additionalProperties``, ``title``,
      ``exclusiveMinimum``, …) are dropped instead of rejected with HTTP 400;
    - ``properties`` / ``items`` / ``anyOf`` are sanitized recursively;
    - empty ``properties`` objects are removed.
    """
    if not isinstance(node, dict):
        return node
    node = _unwrap_optional(node)
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key not in _SANITIZE_KEYS:
            continue
        if key == "properties":
            props = {name: sanitize_gemini_schema(sub) for name, sub in (value or {}).items()}
            if props:
                out[key] = props
        elif key == "items":
            out[key] = sanitize_gemini_schema(value)
        elif key == "anyOf" and isinstance(value, list):
            out[key] = [sanitize_gemini_schema(branch) for branch in value]
        else:
            out[key] = value
    return out


def _unwrap_optional(node: dict[str, Any]) -> dict[str, Any]:
    """Collapse ``anyOf: [X, null]`` into ``X`` with ``nullable: true``."""
    any_of = node.get("anyOf")
    if not (isinstance(any_of, list) and any_of):
        return dict(node)
    non_null = [b for b in any_of if not (isinstance(b, dict) and b.get("type") == "null")]
    if len(non_null) != 1:
        return dict(node)  # genuine union — keep as anyOf (supported by current Gemini)
    merged = dict(non_null[0])
    merged["nullable"] = True
    if node.get("description") and not merged.get("description"):
        merged["description"] = node["description"]
    return merged


def build_gemini_payload(
    messages: list[dict],
    tools: list[dict],
    *,
    thinking_budget: int | None = None,
) -> dict[str, Any]:
    """Translate the agent's internal OpenAI-style messages into Gemini's
    ``generateContent`` request body (pure → unit-tested)."""
    payload: dict[str, Any] = {
        "contents": [],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 900},
    }
    if thinking_budget is not None:
        payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": thinking_budget}

    system_chunks: list[str] = []
    for message in messages:
        role = message.get("role")
        if role == "system":
            if message.get("content"):
                system_chunks.append(message["content"])
        elif role == "user":
            payload["contents"].append(
                {"role": "user", "parts": [{"text": message.get("content") or ""}]}
            )
        elif role == "assistant":
            parts: list[dict[str, Any]] = []
            if message.get("content"):
                parts.append({"text": message["content"]})
            for call in message.get("tool_calls") or []:
                function = call.get("function") or {}
                raw_args = function.get("arguments")
                if isinstance(raw_args, str):
                    try:
                        args = json.loads(raw_args or "{}")
                    except json.JSONDecodeError:
                        args = {}
                else:
                    args = dict(raw_args or {})
                parts.append({"functionCall": {"name": function.get("name") or "", "args": args}})
            if parts:
                payload["contents"].append({"role": "model", "parts": parts})
        elif role == "tool":
            raw = message.get("content")
            if isinstance(raw, str):
                try:
                    response_obj: Any = json.loads(raw or "null")
                except json.JSONDecodeError:
                    response_obj = raw
            else:
                response_obj = raw
            if not isinstance(response_obj, dict):
                response_obj = {"result": response_obj}  # functionResponse must be an OBJECT
            # Gemini has no tool-call ids — results are matched by function name
            name = message.get("name") or message.get("tool_call_id") or "tool"
            payload["contents"].append(
                {
                    "role": "user",
                    "parts": [{"functionResponse": {"name": name, "response": response_obj}}],
                }
            )
    if system_chunks:
        payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_chunks)}]}

    # Gemini prefers user/model alternation: merge consecutive same-role contents
    merged: list[dict[str, Any]] = []
    for content in payload["contents"]:
        if merged and merged[-1]["role"] == content["role"]:
            merged[-1]["parts"].extend(content["parts"])
        else:
            merged.append(content)
    payload["contents"] = merged

    if tools:
        declarations = []
        for tool in tools:
            function = tool.get("function") or {}
            declarations.append(
                {
                    "name": function.get("name") or "",
                    "description": function.get("description") or "",
                    "parameters": sanitize_gemini_schema(function.get("parameters") or {"type": "object"}),
                }
            )
        payload["tools"] = [{"functionDeclarations": declarations}]
    return payload


def parse_gemini_response(payload: dict[str, Any]) -> LLMResponse:
    """Parse a ``generateContent`` response (pure → unit-tested)."""
    feedback = payload.get("promptFeedback") or {}
    if feedback.get("blockReason"):
        raise LLMError(f"prompt blocked by safety filters: {feedback['blockReason']}")
    candidates = payload.get("candidates") or []
    if not candidates:
        raise LLMError(f"unexpected Gemini payload (no candidates): {str(payload)[:300]}")
    candidate = candidates[0]
    parts = (candidate.get("content") or {}).get("parts") or []
    text_chunks: list[str] = []
    calls: list[ToolCall] = []
    for part in parts:
        text = part.get("text")
        if text:
            text_chunks.append(text)
        call = part.get("functionCall")
        if call:
            args = call.get("args")
            calls.append(
                ToolCall(
                    id=f"call_{len(calls)}",
                    name=call.get("name") or "",
                    arguments=args if isinstance(args, dict) else {},
                )
            )
    return LLMResponse(
        content="".join(text_chunks) or None,
        tool_calls=calls,
        finish_reason=candidate.get("finishReason"),
    )


class GeminiProvider(LLMProvider):
    """Google Gemini API — the free plan is enough for this demo."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout_s: float = 30.0,
        thinking_budget: int | None = 0,
    ):
        if not api_key:
            raise LLMError(
                "GEMINI_API_KEY is not set — create a free key at "
                "https://aistudio.google.com/apikey and put it in .env (see .env.example)"
            )
        self._model = model
        self._thinking_budget = thinking_budget
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"x-goog-api-key": api_key},
            timeout=timeout_s,
        )

    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        payload = build_gemini_payload(messages, tools, thinking_budget=self._thinking_budget)
        try:
            resp = await self._client.post(f"/models/{self._model}:generateContent", json=payload)
        except httpx.HTTPError as exc:
            raise LLMError(f"Gemini request failed: {exc}") from exc
        if resp.status_code != 200:
            raise LLMError(f"Gemini HTTP {resp.status_code}: {resp.text[:300]}")
        return parse_gemini_response(resp.json())

    async def aclose(self) -> None:
        await self._client.aclose()


class UnconfiguredLLMProvider(LLMProvider):
    """Stand-in used when GEMINI_API_KEY is missing.

    Keeps the whole stack runnable (health, MCP tools, chat sessions) and gives
    chat users a clear, actionable message instead of crashing the service at
    startup. /health reports ``llm_configured: false``.
    """

    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        return LLMResponse(
            content=(
                "⚠️ The AI engine isn't configured yet on this server "
                "(GEMINI_API_KEY is missing).\n\n"
                "Fix: create a free key at https://aistudio.google.com/apikey, put it in "
                ".env, then restart the stack (`make up`). Everything else — fleet "
                "catalog, bookings, chat sessions — is running fine."
            ),
            tool_calls=[],
            finish_reason="unconfigured",
        )
