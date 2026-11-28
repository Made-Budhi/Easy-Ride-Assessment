"""Session endpoints: reload history, start a fresh (anonymous) session."""

from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Request

from api.schemas import MessageOut, ResetResponse

log = logging.getLogger("api.sessions")

router = APIRouter(prefix="/api/v1/session", tags=["sessions"])


@router.get("/{session_id}/messages", response_model=list[MessageOut])
async def list_messages(session_id: UUID, request: Request) -> list[MessageOut]:
    """Full message history (incl. tool traces and cards) for one session."""
    messages = await request.app.state.repo.list_messages(session_id)
    log.info(
        "history reload · session=%s · %d message(s) (%d with MCP traces)",
        session_id, len(messages), sum(1 for m in messages if m.get("tool_trace")),
    )
    return [MessageOut(**message) for message in messages]


@router.post("/{session_id}/reset", response_model=ResetResponse)
async def reset_session(session_id: UUID, request: Request) -> ResetResponse:
    """Start a new chat session. The old one is kept (it holds booking links)."""
    new_session_id = await request.app.state.repo.ensure_session(None)
    log.info("session reset · old=%s (kept, holds booking links) → new=%s", session_id, new_session_id)
    return ResetResponse(session_id=new_session_id)
