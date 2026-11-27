"""MCP gateway — the single seam between the agent loop and the two MCP servers.

Responsibilities:
- discover tools from both servers (MCP ``list_tools``) and re-expose them to
  the LLM with stable ``fleet__`` / ``booking__`` prefixes, so the two-way MCP
  flow is legible in logs, traces and the chat UI;
- dispatch tool calls over Streamable HTTP and normalize results to plain
  dicts (FastMCP may return structured content, pydantic objects or text);
- inject the opaque chat ``session_id`` on booking tools — the LLM never sees
  or forges it (it is stripped from the schema the model receives).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

from fastmcp import Client

log = logging.getLogger("api.mcp")

INJECTED_ARGS = {"create_booking": "session_id", "get_session_bookings": "session_id"}
TOOL_CACHE_TTL_S = 30.0


@dataclass(frozen=True)
class MCPTool:
    server: str          # "fleet" (MCP A) | "booking" (MCP B)
    name: str            # raw tool name on the server
    prefixed_name: str   # host-prefixed name shown to the LLM
    description: str
    input_schema: dict


@dataclass(frozen=True)
class DispatchResult:
    payload: dict
    duration_ms: int
    ok: bool


class MCPGateway:
    def __init__(self, fleet_url: str, booking_url: str):
        self._urls = {"fleet": fleet_url, "booking": booking_url}
        self._tools: list[MCPTool] = []
        self._tools_cached_at = 0.0

    # ------------------------------------------------------ discovery ---
    async def _fetch_server_tools(self, server: str) -> list[MCPTool]:
        try:
            async with Client(self._urls[server]) as client:
                raw_tools = await client.list_tools()
        except Exception as exc:
            log.warning("list_tools failed for %s server: %s", server, exc)
            return []
        tools: list[MCPTool] = []
        for tool in raw_tools:
            schema = dict(tool.inputSchema or {})
            props = schema.get("properties")
            if isinstance(props, dict) and "session_id" in props:
                schema["properties"] = {k: v for k, v in props.items() if k != "session_id"}
                if isinstance(schema.get("required"), list):
                    schema["required"] = [r for r in schema["required"] if r != "session_id"]
            tools.append(
                MCPTool(
                    server=server,
                    name=tool.name,
                    prefixed_name=f"{server}__{tool.name}",
                    description=tool.description or "",
                    input_schema=schema,
                )
            )
        log.info("discovered %d tools on %s server", len(tools), server)
        return tools

    async def get_tools(self, force_refresh: bool = False) -> list[MCPTool]:
        now = time.monotonic()
        if force_refresh or not self._tools or now - self._tools_cached_at > TOOL_CACHE_TTL_S:
            fleet, booking = await asyncio.gather(
                self._fetch_server_tools("fleet"),
                self._fetch_server_tools("booking"),
            )
            tools = fleet + booking
            if tools:  # never shrink to empty on a transient outage
                self._tools = tools
                self._tools_cached_at = now
        return self._tools

    async def tool_definitions(self) -> list[dict]:
        """LLM-ready tool definitions (OpenAI-style `{"type": "function", …}` — the
        internal lingua franca; providers translate to their wire format, e.g.
        GeminiProvider maps these to `functionDeclarations`)."""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.prefixed_name,
                    "description": tool.description,
                    "parameters": tool.input_schema,
                },
            }
            for tool in await self.get_tools()
        ]

    # -------------------------------------------------------- dispatch ---
    async def dispatch(
        self, prefixed_name: str, arguments: dict[str, Any] | None, session_id: uuid.UUID
    ) -> DispatchResult:
        tool = await self._find_tool(prefixed_name)
        if tool is None:
            return DispatchResult(
                payload={"error": {"type": "unknown_tool", "message": f"Tool {prefixed_name!r} is not available."}},
                duration_ms=0,
                ok=False,
            )
        call_args = dict(arguments or {})
        injected = INJECTED_ARGS.get(tool.name)
        if injected:
            call_args[injected] = str(session_id)
        started = time.perf_counter()
        try:
            async with Client(self._urls[tool.server]) as client:
                result = await client.call_tool(tool.name, call_args)
            payload = _result_to_dict(result)
            return DispatchResult(payload=payload, duration_ms=_ms(started), ok="error" not in payload)
        except Exception as exc:
            log.warning("tool call %s failed: %s", prefixed_name, exc)
            return DispatchResult(
                payload={"error": {"type": "mcp_unavailable", "message": f"Tool {prefixed_name} failed: {exc}"}},
                duration_ms=_ms(started),
                ok=False,
            )

    async def ping(self) -> dict[str, bool]:
        async def _ping(server: str) -> bool:
            try:
                async with Client(self._urls[server]) as client:
                    await client.list_tools()
                return True
            except Exception:
                return False

        fleet, booking = await asyncio.gather(_ping("fleet"), _ping("booking"))
        return {"fleet": fleet, "booking": booking}

    async def _find_tool(self, prefixed_name: str) -> MCPTool | None:
        tools = await self.get_tools()
        for tool in tools:
            if tool.prefixed_name == prefixed_name:
                return tool
        # unknown to the cache — servers may have restarted; refresh once
        tools = await self.get_tools(force_refresh=True)
        return next((tool for tool in tools if tool.prefixed_name == prefixed_name), None)


def _ms(started: float) -> int:
    return max(1, round((time.perf_counter() - started) * 1000))


def _result_to_dict(result: Any) -> dict[str, Any]:
    """Normalize a FastMCP CallToolResult into a plain dict."""
    data = getattr(result, "data", None)
    if isinstance(data, dict):
        return data
    if data is not None and hasattr(data, "model_dump"):
        return data.model_dump(mode="json")
    blocks = getattr(result, "content", None) or []
    raw = "\n".join(getattr(block, "text", "") or "" for block in blocks).strip()
    if raw:
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        except json.JSONDecodeError:
            return {"result": raw}
    return {}
