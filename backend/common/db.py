"""Async PostgreSQL access helpers shared by all backend services.

Each service process owns exactly one connection pool, created lazily from its
own least-privilege DSN (roles are enforced at the database level — see
docs/PRD.md §8.1). JSON/JSONB columns are transparently decoded to Python
objects via per-connection type codecs.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import asyncpg

log = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None
_pool_dsn: str | None = None
_pool_loop: asyncio.AbstractEventLoop | None = None


def _json_encode(value: Any) -> str:
    return json.dumps(value, default=str)


def _json_decode(value: str | None) -> Any:
    return json.loads(value) if value is not None else None


async def _setup_connection(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=_json_encode, decoder=_json_decode, schema="pg_catalog")
    await conn.set_type_codec("json", encoder=_json_encode, decoder=_json_decode, schema="pg_catalog")


async def get_pool(dsn: str) -> asyncpg.Pool:
    """Return the process-wide pool, (re)creating it when the DSN or event loop changes.

    asyncpg pools are bound to the event loop they were created on. In each
    service there is exactly one loop (and one DSN), but tests create a fresh
    loop per test — so a pool from a closed loop is abandoned here instead of
    being closed on it (which would raise ``RuntimeError: Event loop is closed``).
    """
    global _pool, _pool_dsn, _pool_loop
    loop = asyncio.get_running_loop()
    if _pool is not None and (_pool_dsn != dsn or _pool_loop is not loop):
        stale, stale_loop = _pool, _pool_loop
        _pool = None
        if stale_loop is not None and not stale_loop.is_closed():
            try:
                await stale.close()
            except Exception:
                # closing a pool from a foreign loop can fail; its sockets die
                # with that loop anyway — never block the caller on cleanup
                log.debug("stale pool cleanup failed", exc_info=True)
    if _pool is None:
        log.info("opening connection pool (role=%s)", _role_name(dsn))
        _pool = await asyncpg.create_pool(dsn, min_size=1, max_size=8, init=_setup_connection)
        _pool_dsn = dsn
        _pool_loop = loop
    return _pool


async def close_pool() -> None:
    global _pool, _pool_dsn, _pool_loop
    if _pool is not None:
        if _pool_loop is not None and not _pool_loop.is_closed():
            await _pool.close()
        _pool = None
        _pool_dsn = None
        _pool_loop = None


def _role_name(dsn: str) -> str:
    try:
        return dsn.split("://", 1)[1].split(":", 1)[0]
    except IndexError:
        return "unknown"
