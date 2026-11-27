"""Session endpoints: reload history, start a fresh (anonymous) session."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request

from api.schemas import MessageOut, ResetResponse

router = APIRouter(prefix="/api/v1/session", tags=["sessions"])


@router.get("/{session_id}/messages", response_model=list[MessageOut])
async def list_messages(session_id: UUID, request: Request) -> list[MessageOut]:
    """Full message history (incl. tool traces and cards) for one session."""
    messages = await request.app.state.repo.list_messages(session_id)
    return [MessageOut(**message) for message in messages]


@router.post("/{session_id}/reset", response_model=ResetResponse)
async def reset_session(session_id: UUID, request: Request) -> ResetResponse:
    """Start a new chat session. The old one is kept (it holds booking links)."""
    new_session_id = await request.app.state.repo.ensure_session(None)
    return ResetResponse(session_id=new_session_id)
