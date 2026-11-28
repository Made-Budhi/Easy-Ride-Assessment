"""GET /health — liveness plus dependency report (DB + both MCP servers).

This doubles as a demo tool: it visibly proves MCP A and MCP B are connected
before running the two-way flow.

Logging: Docker's healthcheck polls this every 10 s, so healthy checks are
DEBUG (invisible at INFO); a degraded report is INFO so it stands out.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request

from api.llm import UnconfiguredLLMProvider
from api.schemas import HealthResponse

log = logging.getLogger("api.health")

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    state = request.app.state
    db_ok = await state.repo.ping()
    mcp = await state.gateway.ping()
    llm_configured = not isinstance(state.llm, UnconfiguredLLMProvider)
    all_ok = db_ok and mcp.get("fleet", False) and mcp.get("booking", False) and llm_configured
    report = HealthResponse(
        status="ok" if all_ok else "degraded",
        db=db_ok,
        mcp_fleet=mcp.get("fleet", False),
        mcp_booking=mcp.get("booking", False),
        llm_configured=llm_configured,
        model=state.settings.gemini_model,
    )
    components = (
        f"db={'up' if report.db else 'DOWN'} · "
        f"mcp_fleet={'up' if report.mcp_fleet else 'DOWN'} · "
        f"mcp_booking={'up' if report.mcp_booking else 'DOWN'} · "
        f"llm={'configured' if report.llm_configured else 'NOT CONFIGURED'} · "
        f"model={report.model}"
    )
    if all_ok:
        log.debug("health check · ok · %s", components)
    else:
        log.warning("health check · DEGRADED · %s", components)
    return report
