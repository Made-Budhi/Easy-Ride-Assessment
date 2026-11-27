"""Test doubles for the LLM provider and the MCP gateway (used by agent + API tests)."""

from __future__ import annotations

import uuid

from api.agent import ChatAgent
from api.llm import LLMProvider, LLMResponse
from api.mcp_gateway import INJECTED_ARGS, DispatchResult, MCPTool


class FakeLLM(LLMProvider):
    """Scripted provider: pops one LLMResponse per complete() call."""

    def __init__(self, script: list[LLMResponse]):
        self.script = list(script)
        self.calls: list[dict] = []

    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        if not self.script:
            raise AssertionError("FakeLLM script exhausted — agent made more LLM calls than scripted")
        return self.script.pop(0)


class FailingLLM(LLMProvider):
    """Simulates an LLM outage (transport error)."""

    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        from api.llm import LLMError

        raise LLMError("simulated LLM outage")


class FakeGateway:
    """In-process gateway returning canned tool payloads (records dispatches)."""

    def __init__(self, results: dict[str, dict] | None = None):
        self.results = results or {}
        self.dispatched: list[tuple[str, dict, uuid.UUID]] = []
        self._tools = [
            MCPTool(
                server="fleet",
                name="search_available_cars",
                prefixed_name="fleet__search_available_cars",
                description="search cars",
                input_schema={"type": "object", "properties": {}},
            ),
            MCPTool(
                server="booking",
                name="create_booking",
                prefixed_name="booking__create_booking",
                description="create booking",
                input_schema={"type": "object", "properties": {}},
            ),
        ]

    async def tool_definitions(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.prefixed_name,
                    "description": t.description,
                    "parameters": t.input_schema,
                },
            }
            for t in self._tools
        ]

    async def dispatch(self, prefixed_name, arguments, session_id) -> DispatchResult:
        call_args = dict(arguments or {})
        tool = next((t for t in self._tools if t.prefixed_name == prefixed_name), None)
        if tool is not None and tool.name in INJECTED_ARGS:
            # mirror the real gateway: session_id is host-injected (same source of truth)
            call_args[INJECTED_ARGS[tool.name]] = str(session_id)
        self.dispatched.append((prefixed_name, call_args, session_id))
        payload = self.results.get(prefixed_name, {"ok": True})
        return DispatchResult(payload=payload, duration_ms=1, ok="error" not in payload)

    async def ping(self) -> dict[str, bool]:
        return {"fleet": True, "booking": True}


def tool_call(id_: str, name: str, **arguments) -> LLMResponse:
    """Shorthand: an LLMResponse that makes exactly one tool call."""
    from api.llm import ToolCall

    return LLMResponse(content=None, tool_calls=[ToolCall(id=id_, name=name, arguments=arguments)])


SEARCH_RESULT = {
    "days": 4,
    "count": 1,
    "cars": [
        {
            "id": "toyota-avanza-2022",
            "make": "Toyota",
            "model": "Avanza",
            "year": 2022,
            "transmission": "auto",
            "seats": 7,
            "daily_rate_idr": 200000,
            "home_location_code": "KUTA_HUB",
            "description": "Bali's classic family MPV.",
            "image_emoji": "🚐",
            "estimated_total_idr": 800000,
        }
    ],
}

BOOKING_RESULT = {
    "booking_code": "ERB-7K3Q9Z",
    "status": "confirmed",
    "car": {"id": "toyota-avanza-2022", "make": "Toyota", "model": "Avanza"},
    "pickup_date": "2026-12-20",
    "return_date": "2026-12-24",
    "days": 4,
    "pickup_location": {"code": "KUTA_HUB", "name": "Kuta Hub", "delivery_fee_idr": 0},
    "extras": [],
    "quote": {
        "currency": "IDR",
        "lines": [{"label": "Toyota Avanza rental × 4 day(s)", "amount_idr": 800000}],
        "total_idr": 800000,
    },
    "total_idr": 800000,
    "created_at": "2026-11-28T10:00:00+00:00",
    "cancelled_at": None,
}


def make_agent(script: list[LLMResponse], gateway: FakeGateway) -> ChatAgent:
    return ChatAgent(llm=FakeLLM(script), gateway=gateway, system_prompt="test prompt", max_rounds=3)
