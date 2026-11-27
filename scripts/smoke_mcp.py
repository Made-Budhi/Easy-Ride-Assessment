#!/usr/bin/env python3
"""Smoke-test both MCP servers over Streamable HTTP: connect + list_tools.

    python scripts/smoke_mcp.py [fleet_url] [booking_url]
"""

from __future__ import annotations

import asyncio
import sys

from fastmcp import Client


async def probe(name: str, url: str) -> int:
    try:
        async with Client(url) as client:
            tools = await client.list_tools()
            names = [t.name for t in tools]
            print(f"{name}: OK  -> {len(tools)} tools: {names}")
            return 0
    except Exception as exc:
        print(f"{name}: FAIL -> {exc}")
        return 1


async def main(urls: list[str]) -> None:
    rc = 0
    for name, url in zip(("MCP A (fleet)  ", "MCP B (booking)"), urls):
        rc |= await probe(name, url)
    sys.exit(rc)


if __name__ == "__main__":
    targets = sys.argv[1:] or ["http://localhost:8001/mcp", "http://localhost:8002/mcp"]
    asyncio.run(main(targets))
