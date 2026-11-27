"""FastAPI entrypoint — the MCP host.

App factory with injectable dependencies (Settings / LLMProvider / MCPGateway /
ChatRepository) so tests can wire fakes without monkeypatching module globals.

Run (docker):  uvicorn api.main:app --host 0.0.0.0 --port 8000
Run (local):   uvicorn api.main:app --env-file ../.env --reload --port 8000
               (override MCP_FLEET_URL / MCP_BOOKING_URL to localhost first)
LLM:           Google Gemini API (free plan) via api/llm.py::GeminiProvider
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.agent import ChatAgent
from api.config import Settings
from api.llm import GeminiProvider, LLMProvider, UnconfiguredLLMProvider
from api.mcp_gateway import MCPGateway
from api.repository import ChatRepository
from api.routers import chat, health, sessions
from common.db import close_pool, get_pool
from common.log import setup_logging

PROMPT_PATH = Path(__file__).parent / "prompts" / "system.md"


def load_system_prompt(path: Path = PROMPT_PATH) -> str:
    """Load the versioned system prompt with today's Bali date injected.

    WITA is a fixed UTC+8 offset (Indonesia has no DST) — a plain timedelta
    keeps this dependency-free and correct on any host.
    """
    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date().isoformat()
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
        await get_pool(resolved.app_dsn)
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
        yield
        await close_pool()
        await app.state.llm.aclose()

    app = FastAPI(title="EasyChat API — Easy Rent Bali", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # public demo API; no PII, no cookies
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(sessions.router)
    return app


app = create_app()
