# Demo script — the two-way MCP flow in ≤ 3 minutes

This doubles as the recording script for the submission video and as a manual test script.

## Setup (off-camera, ~2 min)

1. `cp .env.example .env` → paste your free `GEMINI_API_KEY` (https://aistudio.google.com/apikey), then `docker compose up -d --build`.
2. `curl http://localhost:8000/health` → expect `{"status":"ok", "db":true,
   "mcp_fleet":true, "mcp_booking":true, "llm_configured":true, ...}`.
3. `make app` → open in **Expo Go** (scan the QR) or press `w` for web.
   - Phone: the backend must be reachable — set `EXPO_PUBLIC_API_URL=http://<LAN-IP>:8000`
     when starting Expo, or deploy the stack to a VPS and point at it.
4. Have the terminal visible (picture-in-picture) — `make logs` shows every MCP call live.

## Recording (≈ 3 min)

| ⏱ | On screen | Do / say |
|---|---|---|
| 0:00 | `/health` output | "FastAPI host, two MCP servers, Postgres — all green." |
| 0:10 | Expo app, cold start | "No login, no forms. Bookings are anonymous — you get a code." |
| 0:20 | Chat | Type: **"Hi! I need a 7-seater in December, Dec 20 to 24, automatic."** |
| 0:35 | Reply + chip | Point at the chip: **fleet.search_available_cars · <ms>** — *"that was MCP A, read-only, querying real availability."* |
| 0:50 | Car cards | "Three options with daily rates and 4-day estimates." |
| 1:00 | Chat | Type: **"The Xpander looks good. Add a driver and airport delivery. How much?"** |
| 1:15 | Reply | "Itemized quote: rental 4×250k, driver 4×150k, delivery 100k — Rp 1.700.000 total." |
| 1:25 | Chat | Type: **"Yes, book it."** |
| 1:35 | Booking card | Point at the **booking.create_booking** chip — *"MCP B persisted it — watch the DB."* Show `docker compose exec postgres psql -U postgres -d easyrent -c 'SELECT code, status, total_idr FROM booking.bookings;'` |
| 1:55 | Card close-up | "Code ERB-XXXXXX — screenshot this. That's your only reference; there are no accounts." |
| 2:05 | Chat | Type: **"Actually, cancel it."** → confirm → cancelled card + freed dates. |
| 2:20 | Logs | Show the MCP calls in `make logs` — read side *and* write side in one conversation. |
| 2:35 | `docker compose ps` | "Five containers, one command. 48 backend tests green, including a 5-way parallel booking test: exactly one success, four graceful conflicts." |
| 2:50 | Repo | "PRD, MCP guide, steering audit, and raw AI session logs are in the repo." |

## Why chips matter

Every MCP call made for a reply is rendered under it as a status chip (`fleet.*` /
`booking.*` with duration, and `failed` marking on errors). The two-way MCP flow —
**query MCP A, persist via MCP B** — is visible right in the conversation, and the same
traces are persisted to `app.chat_messages` as an audit trail.

## Variants

- **Web demo** (no phone): `cd app && npx expo start` → press `w`.
- **VPS demo** (works from anywhere): copy `docker-compose.yml` + `backend/` to the VPS,
  `docker compose up -d --build`, point `EXPO_PUBLIC_API_URL` at `http://<vps-ip>:8000`.
