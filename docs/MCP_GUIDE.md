# MCP Guide — EasyChat's two MCP servers

Both servers are built **from scratch with [FastMCP](https://gofastmcp.com)** (Python) and
speak **MCP over Streamable HTTP**. The FastAPI backend is the MCP host/client; any other
MCP client can connect to them too (snippet below).

| Server | URL | DB role | Can |
|---|---|---|---|
| **MCP A — easyrent-fleet-catalog** | `http://localhost:8001/mcp` | `catalog_ro` | SELECT `fleet.*`, SELECT `booking.bookings` (availability only) |
| **MCP B — easyrent-booking** | `http://localhost:8002/mcp` | `booking_rw` | ALL `booking.*`, SELECT `fleet.*` |

Read side and write side are separated at the protocol level **and** at the database-role
level — neither server can do the other's job even if its code were wrong.

Run standalone: `python -m mcp_fleet.server` / `python -m mcp_booking.server`
(env: `DATABASE_URL_CATALOG` / `DATABASE_URL_BOOKING`, ports `MCP_FLEET_PORT`/`MCP_BOOKING_PORT`).

---

## MCP A — Fleet Catalog (read-only)

### `search_available_cars`
Cars with **no booking overlapping** the half-open `[pickup_date, return_date)` window.

| Param | Type | Notes |
|---|---|---|
| `pickup_date` | str `YYYY-MM-DD` | Bali local |
| `return_date` | str `YYYY-MM-DD` | must be after pickup |
| `min_seats` | int? | e.g. 7 for a family MPV |
| `transmission` | `"auto" \| "manual"`? | |
| `max_daily_rate_idr` | int? | budget cap on the daily rate |
| `location_code` | str? | e.g. `KUTA_HUB` |

Returns `{days, count, cars:[{id, make, model, year, transmission, seats, daily_rate_idr,
home_location_code, description, image_emoji, estimated_total_idr}]}` — the estimate is
rental-only (extras & delivery fees not included).

```jsonc
// call
{"pickup_date": "2026-12-20", "return_date": "2026-12-24", "min_seats": 7, "transmission": "auto"}
// reply (abridged)
{"days": 4, "count": 3, "cars": [{"id": "toyota-avanza-2022", "daily_rate_idr": 200000,
  "estimated_total_idr": 800000, "image_emoji": "🚐", "...": "..."}]}
```

Errors are structured, never exceptions: `{"error": {"type": "invalid_dates", "message": …}}`.

### `get_car_details`
`{car_id}` → `{car:{…}}` or `{"error":{"type":"car_not_found", …}}`.

### `get_extras_catalog`
`{}` → `{extras:[{id, name, description, price_type: "per_day"|"flat", price_idr}]}`.
Seeded: `driver` (150k/day), `child_seat` (50k/day), `surf_rack` (75k/day), `fuel_prepay` (200k flat).

### `get_pickup_locations`
`{}` → `{locations:[{code, name, delivery_fee_idr, notes}]}`.
Seeded: `KUTA_HUB` (free), `DPS_AIRPORT` (100k), `SEMINYAK`/`CANGGU`/`SANUR` (50k), `UBUD` (75k).

---

## MCP B — Booking (write / persist)

> The host injects `session_id` on `create_booking` and `get_session_bookings`; it is
> stripped from the schema the LLM receives. The model cannot forge it.

### `create_booking`
```jsonc
{"car_id": "mitsubishi-xpander-2023", "pickup_date": "2026-12-20",
 "return_date": "2026-12-24", "pickup_location_code": "KUTA_HUB",
 "extra_ids": ["driver"]}
```
Returns the full booking: `booking_code` (`ERB-XXXXXX`), `status: "confirmed"`, car, dates,
`days`, `pickup_location`, `extras[]` (price snapshots), itemized `quote{lines[], total_idr}`.

Guarantees:
1. **Re-validation**: availability is re-checked inside the insert transaction — an
   overlapping booking yields `{"error":{"type":"car_unavailable",
   "conflicting_booking_code":"ERB-…"}}`; the LLM is told to offer alternatives.
2. **Constraint backstop**: a Postgres `EXCLUDE USING gist (car_id WITH =,
   daterange(pickup_date, return_date, '[)') WITH &&) WHERE (status <> 'cancelled')`
   makes a double-booking physically impossible, even under a race.
3. **Persisted quote snapshot**: computed here (rate × days + per-day/flat extras +
   location delivery fee) and stored as JSONB on the row.
4. Structured errors for `car_not_found`, `location_not_found`, `extra_not_found`,
   `invalid_dates`.

### `get_booking`
`{booking_code}` → full booking with status and quote, or `booking_not_found`.

### `cancel_booking`
`{booking_code}` → sets `status='cancelled'`, frees the dates, **idempotent** (cancelling
twice returns the booking plus `note: "This booking was already cancelled."`).

### `get_session_bookings`
`{}` (+ injected `session_id`) → bookings created by this chat session — recovery when a
guest loses their code. Session ids are random UUIDs: **no PII is ever stored**.

---

## Connecting from any MCP client

Any MCP client that speaks Streamable HTTP can attach to both servers, e.g.:

```jsonc
// .mcp.json / client config
{
  "mcpServers": {
    "easyrent-fleet-catalog": {"type": "http", "url": "http://localhost:8001/mcp"},
    "easyrent-booking":       {"type": "http", "url": "http://localhost:8002/mcp"}
  }
}
```

Smoke-check both from a shell: `make smoke` (lists tools on each server).

## Adding a tool

1. Add a Pydantic-annotated async function in `mcp_fleet/server.py` or
   `mcp_booking/server.py` with `@mcp.tool` and a precise docstring (that docstring *is*
   the LLM's instruction).
2. Write the query in the server's `repo.py` — respect its DB role's grants.
3. Add tests (in-memory `Client(mcp)` against the real DB), then `make test`.
