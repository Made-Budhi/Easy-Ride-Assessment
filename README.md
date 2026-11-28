# EasyChat — Easy Rent Bali AI Booking Chatbot

A mobile-first AI chatbot for **Easy Rent Bali**, a car rental in Bali. Guests converse in
natural language (English or Bahasa Indonesia) to **search rental cars** and **book one** —
with extras (driver, child seat, surf rack) and an instant itemized quote — receiving an
anonymous confirmation code like `ERB-7K3Q9Z`.

Built for the **Easy Rent Bali Technical Assessment — Option A (Chatbot Expo + MCP)**.

> The LLM never touches the database directly. Every read goes through **MCP A (Fleet
> Catalog, read-only)** and every write through **MCP B (Booking, write)** — two MCP
> servers built from scratch with **FastMCP**, orchestrated by a FastAPI **MCP host**.

## Preview of the app

<img width="1080" height="6165" alt="Screenshot_20261128_110331_Expo Go" src="https://github.com/user-attachments/assets/41703066-9a25-4aed-838c-29f7863c997e" />


## Architecture

```mermaid
graph LR
    subgraph Phone
        A["Expo app (Expo Go)"]
    end
    subgraph "Docker Compose"
        B["FastAPI backend<br/>agent loop + MCP client"]
        C["MCP A: Fleet Catalog<br/>(FastMCP :8001, read-only)"]
        D["MCP B: Booking<br/>(FastMCP :8002, write)"]
        E[("PostgreSQL<br/>fleet / booking / app schemas")]
    end
    F["Gemini API<br/>(tool-calling LLM, free plan)"]

    A -- HTTPS --> B
    B -- "generateContent + functionDeclarations" --> F
    B -- "MCP Streamable HTTP" --> C
    B -- "MCP Streamable HTTP" --> D
    C -- "SELECT (catalog_ro)" --> E
    D -- "CRUD (booking_rw)" --> E
    B -- "chat history (app_rw)" --> E
```

**The two-way MCP flow** (the assessment's core requirement): one conversation performs
`fleet__search_available_cars` (query MCP A) and then `booking__create_booking` (persist
via MCP B). The mobile UI renders each MCP call as a small status chip — `fleet.search_available_cars · 66 ms` /
`booking.create_booking · 66 ms` — so the flow is visible in the demo, not just in logs.

## Quickstart

**Prereqs:** Docker Desktop, Node 18+, and a free **Gemini API key**
([Google AI Studio](https://aistudio.google.com/apikey) — the free plan is enough;
defaults to `gemini-2.5-flash`, changeable in `.env`).

```bash
cp .env.example .env          # then put your GEMINI_API_KEY in it
docker compose up -d --build  # postgres + seed + MCP A + MCP B + API
cd app && npx expo start      # scan the QR with Expo Go (or press w for web)
```

- API → http://localhost:8000 (`/health` shows DB + MCP A + MCP B + LLM status)
- MCP A → http://localhost:8001/mcp · MCP B → http://localhost:8002/mcp
- The chat works even without a key: it replies with setup instructions (`/health` shows
  `llm_configured: false`) — everything except the LLM leg runs.

**On a physical phone (Expo Go):** the app must know the backend's LAN address — the
emulator alias `10.0.2.2` does not work there. Create `app/.env`:

```
EXPO_PUBLIC_API_URL=http://<your-PC-LAN-IP>:8000    # ipconfig → IPv4 of your Wi-Fi adapter
```

Restart `npx expo start -c` and rescan the QR. If the phone still can't connect, allow
inbound port 8000 in Windows Firewall (run once, elevated):

```
netsh advfirewall firewall add rule name="EasyChat API 8000" dir=in action=allow protocol=TCP localport=8000
```

> **Port note:** if a local PostgreSQL already occupies 5432, set `POSTGRES_HOST_PORT=5433`
> in `.env` (the stack's internal networking is unaffected).

### Make targets

| Command | What it does |
|---|---|
| `make up` / `make down` | start / stop the whole stack |
| `make reset-db` | wipe the DB volume and re-init + re-seed |
| `make logs` | tail API + both MCP servers |
| `make test` | full backend suite (integration auto-runs when the DB is up) |
| `make test-unit` | unit tests only (no DB needed) |
| `make lint` | ruff over the backend |
| `make smoke` | MCP smoke test — list tools on both servers |
| `make app` | Expo dev server (QR for Expo Go) |

## Repo layout

```
├── app/                  # Expo (React Native, TypeScript) — the chat UI
├── backend/
│   ├── api/              # FastAPI MCP host: agent loop, Gemini client, sessions
│   │   └── prompts/      # versioned system prompt
│   ├── mcp_fleet/        # MCP A — Fleet Catalog (read-only, 4 tools)
│   ├── mcp_booking/      # MCP B — Booking (write, 4 tools, quote engine)
│   ├── common/           # loop-safe DB pool, date utils, logging
│   ├── db/               # init SQL (schemas + roles) + idempotent seed
│   └── tests/            # unit + integration + concurrency + API suites
├── docs/                 # PRD, MCP guide, demo script
├── ai_session_logs/      # AI-first policy evidence (steering audit + logs)
├── docker-compose.yml    # one image, three entrypoints
└── Makefile
```

## The two MCP servers (built from scratch)

Full tool contracts: **[docs/MCP_GUIDE.md](docs/MCP_GUIDE.md)**. Summary:

| Server | Role | Tools |
|---|---|---|
| **MCP A — Fleet Catalog** (`:8001/mcp`) | query | `search_available_cars`, `get_car_details`, `get_extras_catalog`, `get_pickup_locations` |
| **MCP B — Booking** (`:8002/mcp`) | modify / persist | `create_booking`, `get_booking`, `cancel_booking`, `get_session_bookings` |

Design guarantees:
- **Least privilege at the DB level**: MCP A connects as `catalog_ro` (SELECT-only, plus a
  narrow SELECT on `booking.bookings` for availability); MCP B as `booking_rw`. No single
  role can do everything.
- **No double-booking, ever**: availability is re-validated server-side on every
  `create_booking` (the LLM's earlier search is never trusted), and a Postgres
  `EXCLUDE USING gist (car_id, daterange …)` constraint is the race-proof backstop.
  The test suite proves 5 parallel creates → exactly 1 success + 4 graceful conflicts.
- **Persisted quotes**: the itemized quote (rental × days, extras, delivery fee) is
  computed in MCP B and stored on the booking.
- **Anonymous by design**: no names, emails or phones anywhere; bookings are identified by
  a random `ERB-XXXXXX` code plus the (opaque) chat session id, which the host injects —
  the LLM never sees or forges it.

## API (mobile-facing)

| Method & path | Purpose |
|---|---|
| `POST /api/v1/chat` | `{session_id?, message}` → `{session_id, reply, tool_trace[], cards[]}` |
| `GET /api/v1/session/{id}/messages` | full history incl. MCP traces & cards |
| `POST /api/v1/session/{id}/reset` | fresh anonymous session |
| `GET /health` | DB + MCP A + MCP B + LLM-configured report |

## Observability (logging)

Every backend hop narrates itself at INFO — watch it live with `make logs` (all three
containers side by side). MCP calls read like sentences, intent **and** output:

```
api.mcp     | ▶ fleet__search_available_cars → MCP A (Fleet Catalog) · searching available cars 2026-12-22 → 2026-12-23 (2 days) · session=…
api.mcp     | ◀ fleet__search_available_cars ← MCP A (Fleet Catalog) · OK · 66 ms · 2 day(s) · 3 car(s) available: 🚐 Toyota Avanza 2022 @ IDR 350,000/day (est. 700,000); …
mcp_fleet   | ▶ MCP A (Fleet Catalog) · searching available cars 2026-12-22 → 2026-12-23 (2 days) · args=…   ← server side
api.agent   | agent turn done · session=… · 2 LLM round(s) · 1 MCP call(s) (1 ok, 0 failed, 66 ms inside MCP) · reply=214 chars · 812 ms total
```

- **Markers**: `▶` call sent, `◀` result received, `✖` failure — color-highlighted on a TTY.
- **Correlation**: every line of one HTTP request shares a `req=ab12cd34` suffix.
- **Levels**: INFO tells the whole story (LLM rounds with model/latency/finish reason,
  each MCP call + summarized output, HTTP requests, health); `LOG_LEVEL=DEBUG` (.env)
  adds raw MCP payloads, DB persistence traces and per-request health pings.
- The MCP trace is also persisted per chat message (`app.chat_messages.tool_trace`)
  and shown as status chips in the app.

## Configuration

All config lives in `.env` (see `.env.example`): `GEMINI_API_KEY` (required for chat —
free plan works), `GEMINI_MODEL` (default `gemini-2.5-flash`), `GEMINI_THINKING_BUDGET`
(`0` = fast/cheap), `POSTGRES_*`, `POSTGRES_HOST_PORT`, `MCP_FLEET_URL` / `MCP_BOOKING_URL`,
and `EXPO_PUBLIC_API_URL` for the app (`http://10.0.2.2:8000` for the Android emulator,
`http://<LAN-IP>:8000` for a phone). The LLM sits behind a tiny `LLMProvider` interface —
swapping providers is one class, no agent changes.

## Testing

```bash
make test          # 48 tests: unit + MCP integration + concurrency + API
```

- Unit: date/overlap semantics, quote engine, booking codes, LLM payload parser, agent loop (fakes).
- Integration (auto-skipped when the DB is down): MCP tools via FastMCP in-memory clients
  against the real database — booking flows, structured errors, same-day turnover.
- Concurrency: 5 simultaneous `create_booking` calls for the same car/window → **exactly 1
  success, 4 graceful `car_unavailable` conflicts**.
- API: the two-way MCP flow over HTTP, history/cards persistence, LLM-outage fallback.

## Demo & assessment artifacts

- **Demo script** (what to type, what to show): [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)
- **MCP documentation**: [docs/MCP_GUIDE.md](docs/MCP_GUIDE.md)
- **PRD**: [docs/PRD.md](docs/PRD.md)
- **AI-first policy evidence**: [ai_session_logs/](ai_session_logs/) — steering audit of
  concrete AI mistakes and corrections, plus where the raw session transcripts live.

## Scope notes (intentional)

No payments, no accounts, no admin UI, no push notifications (PRD §3.2). Bookings are
demo-data reservations; the fleet is seeded, not connected to real operations.
