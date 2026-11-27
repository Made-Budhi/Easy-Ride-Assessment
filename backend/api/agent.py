"""The chat agent loop: system prompt + history → LLM ⇄ MCP tools → reply.

Design notes (PRD §5.3, §7.2):
- The LLM sees only host-prefixed tool names (``fleet__*``, ``booking__*``);
  the gateway strips prefixes and routes to the right MCP server.
- ``session_id`` is injected by the gateway on booking tools — the LLM never
  sees or forges it.
- Every MCP call is traced (server, tool, duration, ok) — those are the UI
  chips and the persisted audit trail.
- UI cards are derived deterministically from tool results, never from LLM
  prose: the app cannot be tricked into showing a booking that never happened.
- Hard caps: max LLM round-trips and a whole-turn timeout (enforced in the
  router via asyncio.wait_for).
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from api.llm import LLMError, LLMProvider
from api.mcp_gateway import MCPGateway

log = logging.getLogger("api.agent")

MAX_TOOL_RESULT_CHARS = 8000  # keep the LLM context lean


@dataclass
class TurnResult:
    reply: str
    trace: list[dict[str, Any]] = field(default_factory=list)
    cards: list[dict[str, Any]] = field(default_factory=list)


class ChatAgent:
    def __init__(self, llm: LLMProvider, gateway: MCPGateway, system_prompt: str, max_rounds: int = 6):
        self._llm = llm
        self._gateway = gateway
        self._system_prompt = system_prompt
        self._max_rounds = max_rounds

    async def run_turn(
        self,
        session_id: uuid.UUID,
        history: list[dict[str, str]],
        user_message: str,
    ) -> TurnResult:
        messages: list[dict[str, Any]] = [{"role": "system", "content": self._system_prompt}]
        messages += [{"role": msg["role"], "content": msg["content"]} for msg in history]
        messages.append({"role": "user", "content": user_message})

        trace: list[dict[str, Any]] = []
        cards: list[dict[str, Any]] = []
        tools = await self._gateway.tool_definitions()
        reply: str | None = None

        for _ in range(self._max_rounds):
            try:
                response = await self._llm.complete(messages, tools)
            except LLMError as exc:
                if trace or cards:
                    # work already done this turn (e.g. the fleet search) — return it
                    # with the trace instead of discarding the user-visible evidence
                    log.warning("LLM failed mid-turn (%s); returning partial result", exc)
                    reply = (
                        "I gathered some results but lost the connection while finishing "
                        "up — please try that last step again."
                    )
                    break
                raise

            if not response.tool_calls:
                reply = (response.content or "").strip()
                break

            messages.append(
                {
                    "role": "assistant",
                    "content": response.content or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments),
                                # Gemini 3: signature is echoed at the part level by the provider
                                "thought_signature": call.thought_signature,
                            },
                        }
                        for call in response.tool_calls
                    ],
                }
            )
            for call in response.tool_calls:
                result = await self._gateway.dispatch(call.name, call.arguments, session_id)
                trace.append(
                    {
                        "server": call.name.split("__", 1)[0],
                        "tool": call.name.split("__", 1)[-1],
                        "duration_ms": result.duration_ms,
                        "ok": result.ok,
                        "error": None if result.ok else result.payload.get("error", {}).get("message"),
                    }
                )
                cards.extend(derive_cards(call.name, result.payload))
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        # Gemini matches functionResponses BY NAME (no ids) — the
                        # provider reads this field; OpenAI-style consumers ignore it
                        "name": call.name,
                        "content": json.dumps(result.payload)[:MAX_TOOL_RESULT_CHARS],
                    }
                )

        if reply is None:  # round budget exhausted mid-tool-flow
            log.warning("round budget exhausted for session %s", session_id)
            reply = "Sorry — I couldn't complete that lookup in time. Could you rephrase or try again?"
        if not reply:
            reply = "Sorry, I couldn't generate a response. Please try again."
        return TurnResult(reply=reply, trace=trace, cards=cards)


def derive_cards(prefixed_tool_name: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Deterministically map successful MCP tool results to UI cards."""
    if prefixed_tool_name.endswith("search_available_cars") and isinstance(payload.get("cars"), list):
        return [{"type": "car_results", "days": payload.get("days"), "cars": payload["cars"]}]
    if prefixed_tool_name.endswith("create_booking") and payload.get("booking_code"):
        return [{"type": "booking_confirmation", "booking": payload}]
    if prefixed_tool_name.endswith(("get_booking", "cancel_booking")) and payload.get("booking_code"):
        return [{"type": "booking_status", "booking": payload}]
    return []
