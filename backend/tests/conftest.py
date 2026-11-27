"""Shared test fixtures: env defaults + auto-skip of DB-dependent tests.

- Sensible env defaults (matching .env.example) so tests run against the local
  compose Postgres; real environment variables always win.
- Tests under tests/integration and tests/api auto-skip when PostgreSQL is not
  reachable, so `make test` stays green on a machine without the stack up.
- LLM / MCP-gateway fakes live in tests/fakes.py.
"""

from __future__ import annotations

import asyncio
import os

import pytest

_HOST = f"localhost:{os.getenv('POSTGRES_HOST_PORT', '5432')}"  # .env may map the stack to 5433
os.environ.setdefault("DATABASE_URL_APP", f"postgresql://app_rw:app_rw_pw@{_HOST}/easyrent")
os.environ.setdefault("DATABASE_URL_CATALOG", f"postgresql://catalog_ro:catalog_ro_pw@{_HOST}/easyrent")
os.environ.setdefault("DATABASE_URL_BOOKING", f"postgresql://booking_rw:booking_rw_pw@{_HOST}/easyrent")
os.environ.setdefault("OPENROUTER_API_KEY", "test-key")
os.environ.setdefault("MCP_FLEET_URL", "http://localhost:8001/mcp")
os.environ.setdefault("MCP_BOOKING_URL", "http://localhost:8002/mcp")


def _db_reachable() -> bool:
    try:
        import asyncpg

        async def probe() -> None:
            conn = await asyncpg.connect(os.environ["DATABASE_URL_BOOKING"], timeout=3)
            await conn.close()

        asyncio.run(probe())
        return True
    except Exception:
        return False


DB_AVAILABLE = _db_reachable()


def pytest_collection_modifyitems(config, items):
    if DB_AVAILABLE:
        return
    skip = pytest.mark.skip(reason="PostgreSQL not reachable — run `docker compose up -d postgres` first")
    for item in items:
        path = str(item.fspath).replace("\\", "/")
        if "/tests/integration/" in path or "/tests/api/" in path:
            item.add_marker(skip)
