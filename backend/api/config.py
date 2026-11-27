"""Environment-driven settings (12-factor: config via env, secrets never in code)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name} (see .env.example)")
    return value


@dataclass(frozen=True)
class Settings:
    app_dsn: str
    mcp_fleet_url: str
    mcp_booking_url: str
    openrouter_api_key: str
    openrouter_base_url: str
    openrouter_model: str
    log_level: str = "INFO"
    history_limit: int = 20        # prior messages replayed to the LLM
    max_llm_rounds: int = 6        # hard cap on LLM round-trips per user turn
    turn_timeout_s: float = 45.0   # hard cap on a whole agent turn

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            app_dsn=_require("DATABASE_URL_APP"),
            mcp_fleet_url=os.getenv("MCP_FLEET_URL", "http://localhost:8001/mcp"),
            mcp_booking_url=os.getenv("MCP_BOOKING_URL", "http://localhost:8002/mcp"),
            openrouter_api_key=os.getenv("OPENROUTER_API_KEY", ""),
            openrouter_base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
            openrouter_model=os.getenv("OPENROUTER_MODEL", "google/gemini-2.5-flash"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        )
