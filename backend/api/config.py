"""Environment-driven settings (12-factor: config via env, secrets never in code)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name} (see .env.example)")
    return value


def _optional_int(name: str, default: str | None = None) -> int | None:
    raw = os.getenv(name, default)
    if raw is None or raw.strip() == "":
        return None
    try:
        return int(raw)
    except ValueError:
        return None


@dataclass(frozen=True)
class Settings:
    app_dsn: str
    mcp_fleet_url: str
    mcp_booking_url: str
    gemini_api_key: str
    gemini_base_url: str
    gemini_model: str
    gemini_thinking_budget: int | None = 0  # 0 = no "thinking" (faster/cheaper); None = model default
    log_level: str = "INFO"
    history_limit: int = 20        # prior messages replayed to the LLM
    max_llm_rounds: int = 6        # hard cap on LLM round-trips per user turn
    turn_timeout_s: float = 90.0   # hard cap on a whole agent turn (free-tier retries + failover)

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            app_dsn=_require("DATABASE_URL_APP"),
            mcp_fleet_url=os.getenv("MCP_FLEET_URL", "http://localhost:8001/mcp"),
            mcp_booking_url=os.getenv("MCP_BOOKING_URL", "http://localhost:8002/mcp"),
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            gemini_base_url=os.getenv(
                "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
            ),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-flash-latest"),
            gemini_thinking_budget=_optional_int("GEMINI_THINKING_BUDGET", default="0"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        )
