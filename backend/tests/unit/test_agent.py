"""Unit tests for the agent loop (fakes for LLM + MCP gateway — no network, no DB)."""

import json
import uuid

from api.agent import ChatAgent
from api.llm import LLMResponse
from tests.fakes import BOOKING_RESULT, SEARCH_RESULT, FakeGateway, FakeLLM, tool_call

SESSION = uuid.uuid4()


async def test_plain_reply_without_tools():
    agent = ChatAgent(
        FakeLLM([LLMResponse(content="Hello! How can I help?", tool_calls=[])]), FakeGateway(), "sys"
    )
    turn = await agent.run_turn(SESSION, [], "hi")
    assert turn.reply == "Hello! How can I help?"
    assert turn.trace == []
    assert turn.cards == []


async def test_tool_flow_builds_trace_cards_and_tool_message():
    gateway = FakeGateway({"fleet__search_available_cars": SEARCH_RESULT})
    llm = FakeLLM(
        [
            tool_call("c1", "fleet__search_available_cars", pickup_date="2026-12-20", return_date="2026-12-24"),
            LLMResponse(content="The Avanza is available!", tool_calls=[]),
        ]
    )
    turn = await ChatAgent(llm, gateway, "sys").run_turn(SESSION, [], "find cars")

    assert turn.reply == "The Avanza is available!"
    assert len(turn.trace) == 1
    chip = turn.trace[0]
    assert chip["server"] == "fleet"
    assert chip["tool"] == "search_available_cars"
    assert chip["ok"] is True
    assert chip["duration_ms"] >= 1
    assert turn.cards[0]["type"] == "car_results"

    # the follow-up LLM call received the tool result as a `tool` message
    tool_messages = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert len(tool_messages) == 1
    assert json.loads(tool_messages[0]["content"])["cars"][0]["id"] == "toyota-avanza-2022"


async def test_booking_flow_injects_session_id():
    gateway = FakeGateway({"booking__create_booking": BOOKING_RESULT})
    llm = FakeLLM(
        [
            tool_call(
                "b1",
                "booking__create_booking",
                car_id="toyota-avanza-2022",
                pickup_date="2026-12-20",
                return_date="2026-12-24",
                pickup_location_code="KUTA_HUB",
                extra_ids=[],
            ),
            LLMResponse(content="Booked!", tool_calls=[]),
        ]
    )
    turn = await ChatAgent(llm, gateway, "sys").run_turn(SESSION, [], "book it")

    assert turn.cards[0]["type"] == "booking_confirmation"
    name, args, dispatched_session = gateway.dispatched[0]
    assert name == "booking__create_booking"
    assert dispatched_session == SESSION
    assert args["session_id"] == str(SESSION)  # host-injected, LLM never supplies it


async def test_round_budget_exhausted_falls_back():
    gateway = FakeGateway({})
    script = [tool_call(f"c{i}", "fleet__search_available_cars") for i in range(6)]
    turn = await ChatAgent(FakeLLM(script), gateway, "sys", max_rounds=6).run_turn(SESSION, [], "find")
    assert "couldn't complete" in turn.reply
    assert len(turn.trace) == 6


async def test_error_payload_marks_trace_and_skips_cards():
    gateway = FakeGateway(
        {"fleet__search_available_cars": {"error": {"type": "invalid_dates", "message": "bad window"}}}
    )
    llm = FakeLLM(
        [
            tool_call("c1", "fleet__search_available_cars", pickup_date="nope", return_date="2026-12-24"),
            LLMResponse(content="Those dates look off.", tool_calls=[]),
        ]
    )
    turn = await ChatAgent(llm, gateway, "sys").run_turn(SESSION, [], "find")
    assert turn.trace[0]["ok"] is False
    assert turn.trace[0]["error"] == "bad window"
    assert turn.cards == []
    assert turn.reply == "Those dates look off."
