"""MCP gateway — the single seam between the agent loop and the two MCP servers.

Responsibilities:
- discover tools from both servers (MCP ``list_tools``) and re-expose them to
  the LLM with stable ``fleet__`` / ``booking__`` prefixes, so the two-way MCP
  flow is legible in logs, traces and the chat UI;
- dispatch tool calls over Streamable HTTP and normalize results to plain
  dicts (FastMCP may return structured content, pydantic objects or text);
- inject the opaque chat ``session_id`` on booking tools — the LLM never sees
  or forges it (it is stripped from the schema the model receives).

Logging (see common/mcplog.py for the vocabulary): every dispatch logs three
things — the intent sentence before the call (▶), the summarized output after
it (◀), and business/transport failures (✖). The full raw payload is at DEBUG.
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

from common.mcplog import (
    SERVER_LABELS,
    describe_tool_args,
    normalize_result,
    summarize_tool_payload,
)

log = logging.getLogger("api.mcp")

INJECTED_ARGS = {"create_booking": "session_id", "get_session_bookings": "session_id"}
TOOL_CACHE_TTL_S = 30.0
PAYLOAD_DEBUG_CHARS = 2000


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
        label = SERVER_LABELS.get(server, server)
        url = self._urls[server]
        try:
            async with Client(url) as client:
                raw_tools = await client.list_tools()
        except Exception as exc:
            log.warning("✖ tool discovery failed on %s at %s · %s: %s", label, url, type(exc).__name__, exc)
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
        log.info(
            "discovered %d tool(s) on %s at %s: %s",
            len(tools), label, url, ", ".join(t.name for t in tools) or "(none)",
        )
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
        tools = await self.get_tools()
        log.debug(
            "exposing %d tool definition(s) to the LLM: %s",
            len(tools), ", ".join(t.prefixed_name for t in tools),
        )
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.prefixed_name,
                    "description": tool.description,
                    "parameters": tool.input_schema,
                },
            }
            for tool in tools
        ]

    # -------------------------------------------------------- dispatch ---
    async def dispatch(
        self, prefixed_name: str, arguments: dict[str, Any] | None, session_id: uuid.UUID
    ) -> DispatchResult:
        tool = await self._find_tool(prefixed_name)
        if tool is None:
            log.warning("✖ LLM requested unknown tool %r — rejecting without an MCP call", prefixed_name)
            return DispatchResult(
                payload={"error": {"type": "unknown_tool", "message": f"Tool {prefixed_name!r} is not available."}},
                duration_ms=0,
                ok=False,
            )
        label = SERVER_LABELS.get(tool.server, tool.server)
        call_args = dict(arguments or {})
        injected = INJECTED_ARGS.get(tool.name)
        if injected:
            call_args[injected] = str(session_id)
            log.debug(
                "host-injected %s=%s on %s (the LLM never sees or forges it)",
                injected, session_id, prefixed_name,
            )
        intent = describe_tool_args(prefixed_name, arguments)
        log.info("▶ %s → %s · %s · session=%s", prefixed_name, label, intent, session_id)
        started = time.perf_counter()
        try:
            async with Client(self._urls[tool.server]) as client:
                result = await client.call_tool(tool.name, call_args)
            payload = normalize_result(result)
            duration = _ms(started)
            summary = summarize_tool_payload(prefixed_name, payload)
            log.debug("raw payload from %s: %s", prefixed_name, json.dumps(payload, default=str)[:PAYLOAD_DEBUG_CHARS])
            if "error" in payload:
                # structured, LLM-consumable business error (e.g. car_unavailable)
                log.warning("◀ %s ← %s · ERROR · %d ms · %s", prefixed_name, label, duration, summary)
            else:
                log.info("◀ %s ← %s · OK · %d ms · %s", prefixed_name, label, duration, summary)
            return DispatchResult(payload=payload, duration_ms=duration, ok="error" not in payload)
        except Exception as exc:
            log.exception(
                "✖ %s ← %s · FAILED · %d ms · %s · %s: %s",
                prefixed_name, label, _ms(started), intent, type(exc).__name__, exc,
            )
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
        log.debug(
            "health ping · MCP A (fleet)=%s · MCP B (booking)=%s",
            "up" if fleet else "DOWN", "up" if booking else "DOWN",
        )
        return {"fleet": fleet, "booking": booking}

    async def _find_tool(self, prefixed_name: str) -> MCPTool | None:
        tools = await self.get_tools()
        for tool in tools:
            if tool.prefixed_name == prefixed_name:
                return tool
        # unknown to the cache — servers may have restarted; refresh once
        log.debug("tool %r not in cache — forcing re-discovery", prefixed_name)
        tools = await self.get_tools(force_refresh=True)
        return next((tool for tool in tools if tool.prefixed_name == prefixed_name), None)


def _ms(started: float) -> int:
    return max(1, round((time.perf_counter() - started) * 1000))
