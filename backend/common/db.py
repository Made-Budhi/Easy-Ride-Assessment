"""Async PostgreSQL access helpers shared by all backend services.

Each service process owns exactly one connection pool, created lazily from its
own least-privilege DSN (roles are enforced at the database level — see
docs/PRD.md §8.1). JSON/JSONB columns are transparently decoded to Python
objects via per-connection type codecs.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import asyncpg

log = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None
_pool_dsn: str | None = None


def _json_encode(value: Any) -> str:
    return json.dumps(value, default=str)


def _json_decode(value: str | None) -> Any:
    return json.loads(value) if value is not None else None


async def _setup_connection(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=_json_encode, decoder=_json_decode, schema="pg_catalog")
    await conn.set_type_codec("json", encoder=_json_encode, decoder=_json_decode, schema="pg_catalog")


async def get_pool(dsn: str) -> asyncpg.Pool:
    """Return the process-wide pool, (re)creating it on first use or DSN change."""
    global _pool, _pool_dsn
    if _pool is None or _pool_dsn != dsn:
        if _pool is not None:
            await _pool.close()
        log.info("opening connection pool (role=%s)", _role_name(dsn))
        _pool = await asyncpg.create_pool(dsn, min_size=1, max_size=8, init=_setup_connection)
        _pool_dsn = dsn
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def _role_name(dsn: str) -> str:
    try:
        return dsn.split("://", 1)[1].split(":", 1)[0]
    except IndexError:
        return "unknown"
