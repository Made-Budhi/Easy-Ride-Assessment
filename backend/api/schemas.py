"""HTTP contracts (request/response models) for the EasyChat API."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    session_id: UUID | None = Field(
        default=None, description="Chat session id; omit to start a new anonymous session"
    )
    message: str = Field(min_length=1, max_length=4000)


class ToolTraceItem(BaseModel):
    """One MCP tool call made while producing a reply — feeds the UI chips
    and doubles as the assessment's visible two-way MCP flow."""

    server: str = Field(description="MCP server: 'fleet' (MCP A) or 'booking' (MCP B)")
    tool: str
    duration_ms: int
    ok: bool
    error: str | None = None


class ChatResponse(BaseModel):
    session_id: UUID
    reply: str
    tool_trace: list[ToolTraceItem] = []
    cards: list[dict[str, Any]] = []


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    tool_trace: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    created_at: datetime


class ResetResponse(BaseModel):
    session_id: UUID = Field(description="New session id — store it and use it for /chat")


class HealthResponse(BaseModel):
    status: str = Field(description="'ok' or 'degraded'")
    db: bool
    mcp_fleet: bool
    mcp_booking: bool
    llm_configured: bool = Field(description="False when OPENROUTER_API_KEY is missing")
    model: str
