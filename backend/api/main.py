"""FastAPI entrypoint — the MCP host.

App factory with injectable dependencies (Settings / LLMProvider / MCPGateway /
ChatRepository) so tests can wire fakes without monkeypatching module globals.

Run (docker):  uvicorn api.main:app --host 0.0.0.0 --port 8000
Run (local):   uvicorn api.main:app --env-file ../.env --reload --port 8000
               (override MCP_FLEET_URL / MCP_BOOKING_URL to localhost first)
LLM:           Google Gemini API (free plan) via api/llm.py::GeminiProvider

Logging: setup_logging() runs first in the lifespan (millisecond timestamps,
TTY colors, per-request ``req=`` correlation — see common/log.py). The HTTP
middleware below assigns a short request id to every call, so the chat
router, agent loop, LLM client and MCP gateway lines of one request all
share the same ``req=ab12cd34`` suffix.
"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from api.agent import ChatAgent
from api.config import Settings
from api.llm import GeminiProvider, LLMProvider, UnconfiguredLLMProvider
from api.mcp_gateway import MCPGateway
from api.repository import ChatRepository
from api.routers import chat, health, sessions
from common.db import close_pool, get_pool
from common.log import request_id, setup_logging

log = logging.getLogger("api.main")

PROMPT_PATH = Path(__file__).parent / "prompts" / "system.md"


def load_system_prompt(path: Path = PROMPT_PATH) -> str:
    """Load the versioned system prompt with today's Bali date injected.

    WITA is a fixed UTC+8 offset (Indonesia has no DST) — a plain timedelta
    keeps this dependency-free and correct on any host.
    """
    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date().isoformat()
    log.debug("system prompt loaded from %s (today=%s in Bali)", path.name, today)
    return path.read_text(encoding="utf-8").replace("{today}", today)


def create_app(
    *,
    settings: Settings | None = None,
    llm: LLMProvider | None = None,
    gateway: MCPGateway | None = None,
    repo: ChatRepository | None = None,
) -> FastAPI:
    """App factory. Dependencies resolve from env in the lifespan unless injected."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        resolved = settings or Settings.from_env()
        setup_logging(resolved.log_level)
        started = time.perf_counter()
        log.info(
            "backend starting · llm=%s model=%s thinking_budget=%s · mcp_fleet=%s · mcp_booking=%s · "
            "history_limit=%d · max_llm_rounds=%d · turn_timeout=%.0fs · log_level=%s",
            "gemini (api key set)" if resolved.gemini_api_key else "UNCONFIGURED (no api key)",
            resolved.gemini_model,
            "model default" if resolved.gemini_thinking_budget is None else resolved.gemini_thinking_budget,
            resolved.mcp_fleet_url,
            resolved.mcp_booking_url,
            resolved.history_limit,
            resolved.max_llm_rounds,
            resolved.turn_timeout_s,
            resolved.log_level.upper(),
        )
        await get_pool(resolved.app_dsn)  # logs the DB role it connects as
        app.state.settings = resolved
        app.state.repo = repo or ChatRepository(resolved.app_dsn)
        app.state.gateway = gateway or MCPGateway(resolved.mcp_fleet_url, resolved.mcp_booking_url)
        app.state.llm = llm or (
            GeminiProvider(
                resolved.gemini_api_key,
                resolved.gemini_base_url,
                resolved.gemini_model,
                thinking_budget=resolved.gemini_thinking_budget,
            )
            if resolved.gemini_api_key
            else UnconfiguredLLMProvider()  # degrade gracefully; /health shows llm_configured=false
        )
        app.state.agent = ChatAgent(
            app.state.llm, app.state.gateway, load_system_prompt(), resolved.max_llm_rounds
        )
        await app.state.gateway.get_tools()  # warm discovery; tolerant if MCPs still booting
        log.info(
            "startup complete in %.0f ms · %d MCP tool(s) exposed to the LLM",
            (time.perf_counter() - started) * 1000, len(app.state.gateway._tools),
        )
        yield
        log.info("backend shutting down — closing DB pool and LLM client")
        await close_pool()
        await app.state.llm.aclose()
        log.info("shutdown complete")

    app = FastAPI(title="EasyChat API — Easy Rent Bali", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # public demo API; no PII, no cookies
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        """One structured line per HTTP request + ``req=`` correlation id.

        The id lives in a ContextVar so every log line emitted while serving
        this request (chat router → agent → LLM → MCP gateway) carries it.
        /health is polled every 10 s by Docker — logged at DEBUG to stay quiet.
        """
        req = uuid.uuid4().hex[:8]
        token = request_id.set(req)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            log.exception(
                "unhandled exception · %s %s → 500 · %d ms",
                request.method, request.url.path, _ms(started),
            )
            request_id.reset(token)
            raise
        duration = _ms(started)
        if request.url.path == "/health":
            log.debug(
                "%s %s → %d · %d ms", request.method, request.url.path, response.status_code, duration
            )
        else:
            log.info(
                "%s %s → %d · %d ms", request.method, request.url.path, response.status_code, duration
            )
        request_id.reset(token)
        return response

    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(sessions.router)
    return app


def _ms(started: float) -> int:
    return max(1, round((time.perf_counter() - started) * 1000))


app = create_app()
