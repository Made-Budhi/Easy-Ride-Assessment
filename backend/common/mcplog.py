"""Shared MCP call logging vocabulary — used by the host gateway (api/) AND
by both MCP servers (via the FastMCP middleware below).

The goal: every MCP tool call reads like a sentence in the logs, e.g.

    ▶ fleet__search_available_cars → MCP A (Fleet Catalog) · searching available
      cars 2026-12-22 → 2026-12-23 (2 days) · filters: min_seats=7
    ◀ fleet__search_available_cars ← MCP A (Fleet Catalog) · OK · 66 ms ·
      2 days · 3 car(s): 🚐 Toyota Avanza 2022 @ IDR 350,000/day (est. 700,000); …

Lines start with ▶ (call), ◀ (success) and ✖ (failure) — ``common/log.py``
highlights them when the stream is a TTY.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from fastmcp.server.middleware import Middleware

SERVER_LABELS = {
    "fleet": "MCP A (Fleet Catalog)",
    "booking": "MCP B (Booking)",
}
UNKNOWN_LABEL = "MCP (?)"

_SUMMARY_CAP = 300       # keep one log line a log line
_LIST_PREVIEW = 5        # cars / extras / locations listed before "+N more"


# ----------------------------------------------------------- formatting ---

def _idr(value: Any) -> str:
    try:
        return f"IDR {int(value):,}"
    except (TypeError, ValueError):
        return f"IDR {value}"


def _short(value: Any, limit: int = 60) -> str:
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _bare_name(prefixed: str) -> str:
    return prefixed.split("__", 1)[-1] if "__" in prefixed else prefixed


def _server_label(server: str | None) -> str:
    return SERVER_LABELS.get(server or "", UNKNOWN_LABEL)


def _days_between(args: dict[str, Any]) -> int | None:
    """Window length in days when the args carry parseable ISO dates."""
    try:
        from datetime import date

        pickup = date.fromisoformat(str(args["pickup_date"]))
        ret = date.fromisoformat(str(args["return_date"]))
        days = (ret - pickup).days
        return days if days > 0 else None
    except (KeyError, TypeError, ValueError):
        return None


def render_args(args: dict[str, Any]) -> str:
    """Fallback rendering: ``key=value`` for every non-empty argument."""
    return ", ".join(f"{k}={_short(json.dumps(v) if isinstance(v, (dict, list)) else v)}" for k, v in args.items())


# ------------------------------------------------- intent descriptions ---

def describe_tool_args(prefixed_name: str, args: dict[str, Any] | None) -> str:
    """Human-readable *intent* of a tool call: what the LLM asked MCP to do.

    This is the 'calling MCP A to search for available cars from 22 dec to
    23 dec' line — per-tool phrasing, fallback to key=value rendering.
    """
    args = args or {}
    name = _bare_name(prefixed_name)

    if name == "search_available_cars":
        intent = (
            f"searching available cars {args.get('pickup_date', '?')} → "
            f"{args.get('return_date', '?')}"
        )
        days = _days_between(args)
        if days:
            intent += f" ({days} day{'s' if days != 1 else ''})"
        filters = [
            f"min_seats={args[k]}" for k in ("min_seats",) if args.get(k) is not None
        ] + [
            f"transmission={args[k]}" for k in ("transmission",) if args.get(k)
        ] + [
            f"max_daily_rate={_idr(args[k])}" for k in ("max_daily_rate_idr",) if args.get(k) is not None
        ] + [
            f"location={args[k]}" for k in ("location_code",) if args.get(k)
        ]
        return intent + (f" · filters: {', '.join(filters)}" if filters else "")

    if name == "get_car_details":
        return f"fetching details for car '{args.get('car_id', '?')}'"
    if name == "get_extras_catalog":
        return "fetching the extras catalog (add-on pricing)"
    if name == "get_pickup_locations":
        return "fetching pickup locations and delivery fees"
    if name == "create_booking":
        extras = args.get("extra_ids") or []
        intent = (
            f"creating booking: car '{args.get('car_id', '?')}' "
            f"{args.get('pickup_date', '?')} → {args.get('return_date', '?')}"
        )
        days = _days_between(args)
        if days:
            intent += f" ({days} day{'s' if days != 1 else ''})"
        intent += f" · pickup at {args.get('pickup_location_code', '?')}"
        intent += f" · extras={list(extras)}" if extras else " · no extras"
        return intent
    if name == "get_booking":
        return f"looking up booking {args.get('booking_code', '?')}"
    if name == "cancel_booking":
        return f"cancelling booking {args.get('booking_code', '?')}"
    if name == "get_session_bookings":
        return "listing bookings created in this chat session"
    return f"calling tool {prefixed_name} ({render_args(args)})" if args else f"calling tool {prefixed_name}"


# ------------------------------------------------- output descriptions ---

def summarize_tool_payload(prefixed_name: str, payload: dict[str, Any] | None) -> str:
    """Human-readable *output* of a tool call: what MCP sent back.

    This is the 'display the output' half — a compact but concrete rendering
    (counts, names, prices, booking codes), not the raw JSON dump.
    """
    if payload is None:
        return "(no payload)"
    name = _bare_name(prefixed_name)

    error = payload.get("error")
    if isinstance(error, dict):
        return f"ERROR[{error.get('type', 'unknown')}] {error.get('message', '(no message)')}"

    if name == "search_available_cars":
        cars = payload.get("cars") or []
        days = payload.get("days")
        head = f"{days} day(s)" if days is not None else "? day(s)"
        if not cars:
            return f"{head} · no cars available"
        previews = []
        for car in cars[:_LIST_PREVIEW]:
            rate = car.get("daily_rate_idr")
            est = car.get("estimated_total_idr")
            preview = (
                f"{car.get('image_emoji', '')} {car.get('make', '?')} {car.get('model', '?')} "
                f"{car.get('year', '?')} @ {_idr(rate)}/day"
            )
            if est is not None:
                preview += f" (est. {_idr(est)})"
            previews.append(preview.strip())
        more = f"; …+{len(cars) - _LIST_PREVIEW} more" if len(cars) > _LIST_PREVIEW else ""
        return f"{head} · {payload.get('count', len(cars))} car(s) available: {'; '.join(previews)}{more}"

    if name == "get_car_details":
        car = payload.get("car") or {}
        if not car:
            return "(no car data)"
        return (
            f"{car.get('image_emoji', '')} {car.get('make', '?')} {car.get('model', '?')} "
            f"{car.get('year', '?')} · {car.get('transmission', '?')} · {car.get('seats', '?')} seats · "
            f"{_idr(car.get('daily_rate_idr'))}/day · home {car.get('home_location_code', '?')}"
        ).strip()

    if name == "get_extras_catalog":
        extras = payload.get("extras") or []
        if not extras:
            return "no extras in catalog"
        previews = [
            f"{e.get('name', '?')} ({e.get('price_type', '?')} {_idr(e.get('price_idr'))})"
            for e in extras[:_LIST_PREVIEW]
        ]
        more = f"; …+{len(extras) - _LIST_PREVIEW} more" if len(extras) > _LIST_PREVIEW else ""
        return f"{len(extras)} extra(s): {'; '.join(previews)}{more}"

    if name == "get_pickup_locations":
        locations = payload.get("locations") or []
        if not locations:
            return "no locations in catalog"
        previews = [
            f"{loc.get('code', '?')} ({loc.get('name', '?')}, fee {_idr(loc.get('delivery_fee_idr'))})"
            for loc in locations[:_LIST_PREVIEW]
        ]
        more = f"; …+{len(locations) - _LIST_PREVIEW} more" if len(locations) > _LIST_PREVIEW else ""
        return f"{len(locations)} location(s): {'; '.join(previews)}{more}"

    if name in ("create_booking", "get_booking", "cancel_booking"):
        code = payload.get("booking_code")
        if not code:
            return f"unrecognised booking payload ({render_args(payload)})"
        car = payload.get("car") or {}
        car_label = f"{car.get('make', '?')} {car.get('model', '?')}".strip()
        pickup = payload.get("pickup_date", "?")
        ret = payload.get("return_date", "?")
        days = payload.get("days")
        location = (payload.get("pickup_location") or {}).get("code", "?")
        extras = [e.get("extra_id", "?") for e in payload.get("extras") or []]
        status = payload.get("status", "?")
        out = (
            f"{status} · {code} · {car_label} · {pickup} → {ret}"
            + (f" ({days} day(s))" if days is not None else "")
            + f" @ {location}"
        )
        if extras:
            out += f" · extras: {', '.join(extras)}"
        if payload.get("total_idr") is not None:
            out += f" · total {_idr(payload['total_idr'])}"
        if payload.get("note"):
            out += f" · note: {_short(payload['note'])}"
        return out

    if name == "get_session_bookings":
        bookings = payload.get("bookings") or []
        if not bookings:
            return "no bookings in this session"
        previews = [
            f"{b.get('booking_code', '?')} ({b.get('status', '?')}, {b.get('car', '?')}, "
            f"{b.get('pickup_date', '?')} → {b.get('return_date', '?')}, {_idr(b.get('total_idr'))})"
            for b in bookings[:_LIST_PREVIEW]
        ]
        more = f"; …+{len(bookings) - _LIST_PREVIEW} more" if len(bookings) > _LIST_PREVIEW else ""
        return f"{len(bookings)} booking(s): {'; '.join(previews)}{more}"

    return _short(json.dumps(payload, default=str), _SUMMARY_CAP) or "(empty payload)"


# ---------------------------------------------------- result normalization ---

def normalize_result(result: Any) -> dict[str, Any]:
    """Normalize a FastMCP ``CallToolResult``/``ToolResult`` into a plain dict."""
    data = getattr(result, "data", None)
    if isinstance(data, dict):
        return data
    if data is not None and hasattr(data, "model_dump"):
        return data.model_dump(mode="json")
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        return structured
    blocks = getattr(result, "content", None) or []
    raw = "\n".join(getattr(block, "text", "") or "" for block in blocks).strip()
    if raw:
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        except json.JSONDecodeError:
            return {"result": raw}
    return {}


# ------------------------------------------- server-side middleware ---

class ToolCallLoggingMiddleware(Middleware):
    """FastMCP middleware: log every tool call ON THE MCP SERVER SIDE.

    Complements the host gateway's ▶/◀ lines — `make logs` shows both ends of
    every MCP conversation (API container + MCP container).
    """

    def __init__(self, server_label: str, logger: logging.Logger):
        self._label = server_label
        self._log = logger

    async def on_call_tool(self, context: Any, call_next: Any) -> Any:
        tool_name = getattr(getattr(context, "message", None), "name", "?")
        args = getattr(getattr(context, "message", None), "arguments", None) or {}
        intent = describe_tool_args(tool_name, args)
        self._log.info("▶ %s · %s · args=%s", self._label, intent, render_args(args) or "{}")
        started = time.perf_counter()
        try:
            result = await call_next(context)
        except Exception as exc:
            self._log.exception(
                "✖ %s · %s · FAILED in %d ms · %s: %s",
                self._label, intent, _ms(started), type(exc).__name__, exc,
            )
            raise
        duration = _ms(started)
        payload = normalize_result(result)
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            self._log.warning(
                "◀ %s · %s · %d ms · ERROR[%s] %s",
                self._label, intent, duration,
                payload["error"].get("type", "unknown"),
                _short(payload["error"].get("message", ""), 200),
            )
        else:
            self._log.info(
                "◀ %s · %s · %d ms · %s",
                self._label, intent, duration, _short(summarize_tool_payload(tool_name, payload), _SUMMARY_CAP),
            )
        return result


def _ms(started: float) -> int:
    return max(1, round((time.perf_counter() - started) * 1000))
