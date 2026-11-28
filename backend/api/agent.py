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
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from api.llm import LLMError, LLMProvider
from api.mcp_gateway import MCPGateway

log = logging.getLogger("api.agent")

MAX_TOOL_RESULT_CHARS = 8000  # keep the LLM context lean
_MSG_PREVIEW_CHARS = 160


def _preview(text: str | None) -> str:
    text = (text or "").strip().replace("\n", " ")
    return text if len(text) <= _MSG_PREVIEW_CHARS else text[: _MSG_PREVIEW_CHARS - 1] + "…"


@dataclass
class TurnResult:
    reply: str
    trace: list[dict[str, Any]] = field(default_factory=list)
    cards: list[dict[str, Any]] = field(default_factory=list)
    llm_rounds: int = 0
    duration_ms: int = 0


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
        started = time.perf_counter()
        messages: list[dict[str, Any]] = [{"role": "system", "content": self._system_prompt}]
        messages += [{"role": msg["role"], "content": msg["content"]} for msg in history]
        messages.append({"role": "user", "content": user_message})

        trace: list[dict[str, Any]] = []
        cards: list[dict[str, Any]] = []
        tools = await self._gateway.tool_definitions()
        reply: str | None = None
        rounds = 0
        log.info(
            "agent turn start · session=%s · msg=%r · history=%d message(s) · %d tool(s) available",
            session_id, _preview(user_message), len(history), len(tools),
        )

        for round_no in range(1, self._max_rounds + 1):
            rounds = round_no
            try:
                response = await self._llm.complete(messages, tools)
            except LLMError as exc:
                if trace or cards:
                    # work already done this turn (e.g. the fleet search) — return it
                    # with the trace instead of discarding the user-visible evidence
                    log.warning("LLM failed mid-turn after %d round(s) (%s) — returning partial result", round_no, exc)
                    reply = (
                        "I gathered some results but lost the connection while finishing "
                        "up — please try that last step again."
                    )
                    break
                raise

            if not response.tool_calls:
                reply = (response.content or "").strip()
                log.info(
                    "LLM round %d/%d · final reply · finish_reason=%s · %d chars",
                    round_no, self._max_rounds, response.finish_reason, len(reply),
                )
                break

            log.info(
                "LLM round %d/%d · requesting %d tool call(s): %s",
                round_no, self._max_rounds, len(response.tool_calls),
                ", ".join(
                    f"{c.name}({', '.join(c.arguments.keys()) or 'no args'})" for c in response.tool_calls
                ),
            )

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
                raw_length = len(json.dumps(result.payload))
                tool_content = json.dumps(result.payload)[:MAX_TOOL_RESULT_CHARS]
                log.debug(
                    "tool result fed back to LLM · %s · %d chars%s · %d card(s) derived so far",
                    call.name, len(tool_content),
                    " (truncated)" if raw_length > MAX_TOOL_RESULT_CHARS else "",
                    len(cards),
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        # Gemini matches functionResponses BY NAME (no ids) — the
                        # provider reads this field; OpenAI-style consumers ignore it
                        "name": call.name,
                        "content": tool_content,
                    }
                )

        if reply is None:  # round budget exhausted mid-tool-flow
            log.warning("round budget exhausted (%d rounds) for session %s", self._max_rounds, session_id)
            reply = "Sorry — I couldn't complete that lookup in time. Could you rephrase or try again?"
        if not reply:
            reply = "Sorry, I couldn't generate a response. Please try again."
        duration = _ms(started)
        mcp_ok = sum(1 for t in trace if t["ok"])
        mcp_ms = sum(t["duration_ms"] for t in trace)
        log.info(
            "agent turn done · session=%s · %d LLM round(s) · %d MCP call(s) "
            "(%d ok, %d failed, %d ms inside MCP) · reply=%d chars · %d ms total",
            session_id, rounds, len(trace), mcp_ok, len(trace) - mcp_ok, mcp_ms, len(reply), duration,
        )
        return TurnResult(
            reply=reply, trace=trace, cards=cards, llm_rounds=rounds, duration_ms=duration
        )


def _ms(started: float) -> int:
    return max(1, round((time.perf_counter() - started) * 1000))


def derive_cards(prefixed_tool_name: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Deterministically map successful MCP tool results to UI cards."""
    if prefixed_tool_name.endswith("search_available_cars") and isinstance(payload.get("cars"), list):
        return [{"type": "car_results", "days": payload.get("days"), "cars": payload["cars"]}]
    if prefixed_tool_name.endswith("create_booking") and payload.get("booking_code"):
        return [{"type": "booking_confirmation", "booking": payload}]
    if prefixed_tool_name.endswith(("get_booking", "cancel_booking")) and payload.get("booking_code"):
        return [{"type": "booking_status", "booking": payload}]
    return []
