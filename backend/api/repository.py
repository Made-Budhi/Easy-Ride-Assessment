"""Chat persistence (app schema, app_rw role) — sessions, messages, traces.

Every assistant message stores its MCP tool trace and UI cards, giving a
complete audit trail of what the agent did (PRD FR-S2).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from common.db import get_pool

log = logging.getLogger("api.repo")

_TOUCH_SESSION = (
    "INSERT INTO app.chat_sessions (id) VALUES ($1) "
    "ON CONFLICT (id) DO UPDATE SET last_active_at = now() "
    "RETURNING id"
)
_NEW_SESSION = "INSERT INTO app.chat_sessions DEFAULT VALUES RETURNING id"
_ADD_MESSAGE = (
    "INSERT INTO app.chat_messages (session_id, role, content, tool_trace, cards) "
    "VALUES ($1, $2, $3, $4, $5)"
)


class ChatRepository:
    def __init__(self, dsn: str):
        self._dsn = dsn

    async def ensure_session(self, session_id: uuid.UUID | None) -> uuid.UUID:
        """Reuse the client-generated session id, or mint a new one."""
        pool = await get_pool(self._dsn)
        row = (
            await pool.fetchrow(_TOUCH_SESSION, session_id)
            if session_id is not None
            else await pool.fetchrow(_NEW_SESSION)
        )
        log.debug(
            "ensure_session · %s (client hint=%s)",
            row["id"], session_id if session_id is not None else "none — minted fresh",
        )
        return row["id"]

    async def add_message(
        self,
        session_id: uuid.UUID,
        role: str,
        content: str,
        tool_trace: list[dict[str, Any]],
        cards: list[dict[str, Any]],
    ) -> None:
        pool = await get_pool(self._dsn)
        await pool.execute(_ADD_MESSAGE, session_id, role, content, tool_trace, cards)
        await pool.execute(
            "UPDATE app.chat_sessions SET last_active_at = now() WHERE id = $1", session_id
        )
        log.debug(
            "add_message · session=%s · role=%s · %d chars · %d tool trace(s) · %d card(s)",
            session_id, role, len(content), len(tool_trace), len(cards),
        )

    async def get_history(self, session_id: uuid.UUID, limit: int = 20) -> list[dict[str, Any]]:
        """Last ``limit`` messages in chronological order (role/content only)."""
        pool = await get_pool(self._dsn)
        rows = await pool.fetch(
            "SELECT role, content FROM app.chat_messages WHERE session_id = $1 "
            "ORDER BY created_at DESC LIMIT $2",
            session_id,
            limit,
        )
        log.debug("get_history · session=%s · replaying %d message(s) to the LLM", session_id, len(rows))
        return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]

    async def list_messages(self, session_id: uuid.UUID) -> list[dict[str, Any]]:
        pool = await get_pool(self._dsn)
        rows = await pool.fetch(
            "SELECT id, role, content, tool_trace, cards, created_at "
            "FROM app.chat_messages WHERE session_id = $1 ORDER BY created_at ASC",
            session_id,
        )
        log.debug("list_messages · session=%s · returning %d message(s)", session_id, len(rows))
        return [dict(row) for row in rows]

    async def ping(self) -> bool:
        try:
            pool = await get_pool(self._dsn)
            return await pool.fetchval("SELECT 1") == 1
        except Exception:
            log.warning("db ping failed", exc_info=True)
            return False
