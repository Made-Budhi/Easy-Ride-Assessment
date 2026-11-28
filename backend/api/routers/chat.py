"""POST /api/v1/chat — the main agent endpoint.

Flow: persist user message → run the bounded agent loop (LLM ⇄ MCP) →
persist assistant message with its MCP trace + cards → respond.
The whole turn is wrapped in a hard timeout (Settings.turn_timeout_s).

Every stage is logged (INFO) with the session id and a message preview;
the per-request `req=` suffix (see common/log.py) ties all lines of one
HTTP call together across the agent/LLM/MCP loggers.
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Request

from api.agent import TurnResult
from api.llm import LLMError
from api.schemas import ChatRequest, ChatResponse

log = logging.getLogger("api.chat")

router = APIRouter(prefix="/api/v1", tags=["chat"])

_GENERIC_FAILURE = "Sorry — something went wrong on our side. Please try again in a moment."

_PREVIEW_CHARS = 160


def _preview(text: str) -> str:
    collapsed = " ".join(text.split())
    return collapsed if len(collapsed) <= _PREVIEW_CHARS else collapsed[: _PREVIEW_CHARS - 1] + "…"


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request) -> ChatResponse:
    state = request.app.state
    log.info(
        "chat request · msg=%r (%d chars) · client session hint=%s",
        _preview(body.message), len(body.message), body.session_id,
    )
    session_id = await state.repo.ensure_session(body.session_id)
    history = await state.repo.get_history(session_id, state.settings.history_limit)
    await state.repo.add_message(session_id, "user", body.message, [], [])

    try:
        turn = await asyncio.wait_for(
            state.agent.run_turn(session_id, history, body.message),
            timeout=state.settings.turn_timeout_s,
        )
    except asyncio.TimeoutError:
        log.warning(
            "agent turn timed out after %.0f s (session=%s, msg=%r)",
            state.settings.turn_timeout_s, session_id, _preview(body.message),
        )
        turn = TurnResult(
            reply="Sorry, that lookup took too long. Could you try again?", trace=[], cards=[]
        )
    except LLMError as exc:
        log.error("LLM failure (session=%s, msg=%r): %s", session_id, _preview(body.message), exc)
        turn = TurnResult(reply=_GENERIC_FAILURE, trace=[], cards=[])

    await state.repo.add_message(session_id, "assistant", turn.reply, turn.trace, turn.cards)
    log.info(
        "chat response · session=%s · reply=%r · %d MCP trace(s) · %d card(s) · persisted to history",
        session_id, _preview(turn.reply), len(turn.trace), len(turn.cards),
    )
    return ChatResponse(
        session_id=session_id, reply=turn.reply, tool_trace=turn.trace, cards=turn.cards
    )
