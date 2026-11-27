"""POST /api/v1/chat — the main agent endpoint.

Flow: persist user message → run the bounded agent loop (LLM ⇄ MCP) →
persist assistant message with its MCP trace + cards → respond.
The whole turn is wrapped in a hard timeout (Settings.turn_timeout_s).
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


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request) -> ChatResponse:
    state = request.app.state
    session_id = await state.repo.ensure_session(body.session_id)
    history = await state.repo.get_history(session_id, state.settings.history_limit)
    await state.repo.add_message(session_id, "user", body.message, [], [])

    try:
        turn = await asyncio.wait_for(
            state.agent.run_turn(session_id, history, body.message),
            timeout=state.settings.turn_timeout_s,
        )
    except asyncio.TimeoutError:
        log.warning("agent turn timed out (session=%s)", session_id)
        turn = TurnResult(
            reply="Sorry, that lookup took too long. Could you try again?", trace=[], cards=[]
        )
    except LLMError as exc:
        log.error("LLM failure (session=%s): %s", session_id, exc)
        turn = TurnResult(reply=_GENERIC_FAILURE, trace=[], cards=[])

    await state.repo.add_message(session_id, "assistant", turn.reply, turn.trace, turn.cards)
    return ChatResponse(
        session_id=session_id, reply=turn.reply, tool_trace=turn.trace, cards=turn.cards
    )
