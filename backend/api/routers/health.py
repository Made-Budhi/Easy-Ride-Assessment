"""GET /health — liveness plus dependency report (DB + both MCP servers).

This doubles as a demo tool: it visibly proves MCP A and MCP B are connected
before running the two-way flow.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from api.llm import UnconfiguredLLMProvider
from api.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    state = request.app.state
    db_ok = await state.repo.ping()
    mcp = await state.gateway.ping()
    llm_configured = not isinstance(state.llm, UnconfiguredLLMProvider)
    all_ok = db_ok and mcp.get("fleet", False) and mcp.get("booking", False) and llm_configured
    return HealthResponse(
        status="ok" if all_ok else "degraded",
        db=db_ok,
        mcp_fleet=mcp.get("fleet", False),
        mcp_booking=mcp.get("booking", False),
        llm_configured=llm_configured,
        model=state.settings.openrouter_model,
    )
