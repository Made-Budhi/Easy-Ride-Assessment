"""Uniform structured logging for all backend services (API + both MCP servers).

Design:
- one line per event on stdout: ``<ts> LEVEL logger | message [req=…]`` —
  plain text so `docker compose logs` / `make logs` stay greppable;
- millisecond timestamps (MCP calls are fast — seconds hide the story);
- ANSI colors **only when the stream is a TTY** (never in log files /
  docker JSON logs; ``NO_COLOR`` forces off): MCP call lines are highlighted
  by their leading marker — ▶ call start (cyan), ◀ success (green),
  ✖ failure (red) — so the agent ⇄ MCP conversation is visible at a glance;
- a per-request correlation suffix (``req=ab12cd34``) via a ContextVar, set by
  the API's logging middleware (api/main.py) — every log line emitted while
  serving one chat turn (agent, LLM, MCP gateway) carries the same id;
- third-party chatter that would duplicate our structured lines is dialled
  down: ``httpx``/``httpcore`` log every HTTP request at INFO (each MCP call
  would otherwise print twice) and ``uvicorn.access`` is replaced by the
  API's own request middleware line.
"""

from __future__ import annotations

import logging
import os
import sys
from contextvars import ContextVar

# Per-request correlation id (short hex). Empty outside request handling —
# the suffix simply disappears from the format for startup/health/log lines.
request_id: ContextVar[str] = ContextVar("request_id", default="")

_FMT = "%(asctime)s.%(msecs)03d %(levelname)-7s %(name)s | %(message)s%(req)s"

_LEVEL_COLORS = {
    "DEBUG": "90",      # grey
    "WARNING": "33",    # yellow
    "ERROR": "31",      # red
    "CRITICAL": "1;31", # bold red
}

# Whole-line highlight for the MCP call markers (see common/mcplog.py).
_MARKER_COLORS = {"▶": "96", "◀": "92", "✖": "91"}  # cyan / green / red


class _RequestFilter(logging.Filter):
    """Attach the active request id (or nothing) to every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        req = request_id.get()
        record.req = f" [req={req}]" if req else ""
        return True


class _HighlightFormatter(logging.Formatter):
    """Colorize by level; MCP call lines (▶/◀/✖) get their marker color."""

    def __init__(self, fmt: str, use_color: bool):
        super().__init__(fmt=fmt, datefmt="%Y-%m-%d %H:%M:%S")
        self._use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        if not self._use_color:
            return text
        color = _MARKER_COLORS.get(record.getMessage()[:1]) or _LEVEL_COLORS.get(
            record.levelname, ""
        )
        return f"\x1b[{color}m{text}\x1b[0m" if color else text


def setup_logging(level: str = "INFO") -> None:
    """(Re)configure the root logger. Safe to call again (replaces handlers)."""
    use_color = sys.stdout.isatty() and not os.getenv("NO_COLOR", "")
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(_RequestFilter())
    handler.setFormatter(_HighlightFormatter(_FMT, use_color))

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # keep our structured lines the single source of truth
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    for name in (
        "httpx",     # would log every MCP HTTP round-trip twice
        "httpcore",
        "mcp",       # SDK protocol chatter (session ids, CallToolRequest, …)
        "docket",    # fastmcp background-task worker banner
    ):
        logging.getLogger(name).setLevel(logging.WARNING)
