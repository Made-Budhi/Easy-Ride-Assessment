"""API tests — the full HTTP surface with a real ChatRepository (app schema)
but faked LLM/MCP layers, proving routing, persistence and graceful failure."""

import os

import httpx
import pytest

from api.agent import ChatAgent
from api.config import Settings
from api.llm import LLMResponse
from api.main import create_app
from api.repository import ChatRepository
from tests.fakes import (
    BOOKING_RESULT,
    SEARCH_RESULT,
    FailingLLM,
    FakeGateway,
    FakeLLM,
    tool_call,
)

pytestmark = pytest.mark.integration


def build_app(script=None, results=None, llm=None):
    settings = Settings(
        app_dsn=os.environ["DATABASE_URL_APP"],
        mcp_fleet_url="http://fleet.invalid/mcp",
        mcp_booking_url="http://booking.invalid/mcp",
        openrouter_api_key="test-key",
        openrouter_base_url="http://llm.invalid",
        openrouter_model="test-model",
    )
    llm = llm or FakeLLM(script or [])
    gateway = FakeGateway(results)
    app = create_app(settings=settings, llm=llm, gateway=gateway, repo=ChatRepository(settings.app_dsn))
    # httpx ASGITransport does not run the lifespan — wire state explicitly
    app.state.settings = settings
    app.state.repo = ChatRepository(settings.app_dsn)
    app.state.gateway = gateway
    app.state.llm = llm
    app.state.agent = ChatAgent(llm, gateway, "test system prompt", max_rounds=3)
    return app


def client_for(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_chat_two_way_mcp_flow_with_traces_cards_and_history():
    script = [
        tool_call("t1", "fleet__search_available_cars", pickup_date="2026-12-20", return_date="2026-12-24"),
        LLMResponse(content="The Avanza is free those dates!", tool_calls=[]),
        tool_call(
            "t2",
            "booking__create_booking",
            car_id="toyota-avanza-2022",
            pickup_date="2026-12-20",
            return_date="2026-12-24",
            pickup_location_code="KUTA_HUB",
            extra_ids=[],
        ),
        LLMResponse(content="Booked! Your code is ERB-7K3Q9Z.", tool_calls=[]),
    ]
    results = {"fleet__search_available_cars": SEARCH_RESULT, "booking__create_booking": BOOKING_RESULT}
    app = build_app(script=script, results=results)
    async with client_for(app) as client:
        r1 = await client.post("/api/v1/chat", json={"message": "find me a 7-seater"})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["tool_trace"][0]["server"] == "fleet"
        assert d1["tool_trace"][0]["tool"] == "search_available_cars"
        assert d1["cards"][0]["type"] == "car_results"
        session_id = d1["session_id"]

        r2 = await client.post("/api/v1/chat", json={"session_id": session_id, "message": "book the Avanza"})
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["session_id"] == session_id
        assert d2["tool_trace"][0]["server"] == "booking"
        assert d2["cards"][0]["type"] == "booking_confirmation"
        assert d2["cards"][0]["booking"]["booking_code"].startswith("ERB-")

        history = (await client.get(f"/api/v1/session/{session_id}/messages")).json()
        assert len(history) == 4  # user, assistant, user, assistant
        assert history[0]["role"] == "user"
        assert history[1]["tool_trace"], "assistant trace persisted"
        assert history[3]["cards"], "assistant cards persisted"


async def test_chat_without_session_id_creates_new_session():
    app = build_app(script=[LLMResponse(content="Hi! Where to?", tool_calls=[])])
    async with client_for(app) as client:
        data = (await client.post("/api/v1/chat", json={"message": "hello"})).json()
    assert data["session_id"]
    assert data["tool_trace"] == []


async def test_reset_returns_fresh_session():
    app = build_app(script=[LLMResponse(content="ok", tool_calls=[]), LLMResponse(content="ok", tool_calls=[])])
    async with client_for(app) as client:
        first = (await client.post("/api/v1/chat", json={"message": "hello"})).json()
        reset = (await client.post(f"/api/v1/session/{first['session_id']}/reset")).json()
        assert reset["session_id"] != first["session_id"]
        second = (
            await client.post("/api/v1/chat", json={"session_id": reset["session_id"], "message": "fresh start"})
        ).json()
        assert second["session_id"] == reset["session_id"]


async def test_health_reports_dependencies():
    app = build_app()
    async with client_for(app) as client:
        data = (await client.get("/health")).json()
    assert data["status"] == "ok"
    assert data["db"] is True
    assert data["mcp_fleet"] is True and data["mcp_booking"] is True
    assert data["llm_configured"] is True  # build_app always injects a configured fake
    assert data["model"] == "test-model"


async def test_llm_outage_returns_graceful_reply():
    app = build_app(llm=FailingLLM())
    async with client_for(app) as client:
        resp = await client.post("/api/v1/chat", json={"message": "hello"})
    assert resp.status_code == 200
    assert "went wrong" in resp.json()["reply"]


async def test_empty_message_rejected():
    app = build_app(script=[])
    async with client_for(app) as client:
        resp = await client.post("/api/v1/chat", json={"message": ""})
    assert resp.status_code == 422
