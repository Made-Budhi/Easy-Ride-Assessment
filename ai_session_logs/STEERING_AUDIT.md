# AI Steering Audit — EasyChat (Option A)

The whole project was built with an AI coding agent (ZCode, model GLM) from the PRD in
`docs/PRD.md`. This file documents **concrete instances where the AI produced flawed or
risky output and how the candidate steered it**, as required by the assessment's AI-first
policy. Raw session transcripts: see `ai_session_logs/README.md`.

## 1. Missing LLM API key crashed the whole backend
**What happened:** the first `docker compose up` (before any API key existed) died at
startup — the AI had made the LLM provider raise `LLMError("…API_KEY is not set")` inside
the app lifespan, so with no key the API container crash-looped and even `/health` was
unreachable.

**Steering:** "the API should run degraded without a key, not die." The AI introduced
`UnconfiguredLLMProvider` (chat replies with setup instructions) and `/health` now reports
`llm_configured: false` while DB + both MCP servers stay fully usable. This graceful mode
ended up covering the provider pivot too (§7). Evidence:
`backend/api/llm.py`, `backend/api/main.py`, `backend/api/routers/health.py`.

## 2. Host port collision with a local PostgreSQL service
**What happened:** integration tests kept "not reaching" the database. Diagnosis showed the
machine runs a local Windows `postgres.exe` bound to `5432`; host connections landed on
*that* server (same role name, different password) instead of the dockerized one. The AI's
first instinct — printed in its reasoning — was to debug credentials.

**Steering:** "don't touch the machine's own Postgres; publish the container elsewhere."
The AI made the host port configurable (`POSTGRES_HOST_PORT`, default 5432; 5433 locally
via git-ignored `.env`), updated tests and the Makefile to follow the same variable.
Evidence: `docker-compose.yml`, `Makefile`, `backend/tests/conftest.py`.

## 3. Event-loop-bound connection pool broke the test suite
**What happened:** MCP integration tests failed with `RuntimeError: Event loop is closed`.
Root cause: the AI's shared DB pool helper cached a single `asyncpg.Pool` globally, but
asyncpg pools are bound to the event loop that created them — pytest creates a fresh loop
per test, so the helper tried to close a pool on a dead loop.

**Steering:** "make the pool lifecycle loop-aware, and never let cleanup break the caller."
The AI reworked `common/db.py`: a pool whose loop is gone is abandoned, not closed; closing
a pool from a foreign loop is best-effort with `try/except`. Suite stabilized at 48/48
across three consecutive runs. Evidence: `backend/common/db.py`.

## 4. Booking-code retry would have aborted its own transaction
**What happened (caught in self-review before tests):** the AI's first `create_booking`
implementation retried a colliding booking code with `continue` inside the same SQL
transaction. In PostgreSQL, after any error a transaction is aborted — the retry would have
failed with `25P02 InFailedSqlTransaction`.

**Steering:** "allocate the code collision-safely." The AI switched the insert to
`ON CONFLICT (code) DO NOTHING RETURNING …` (a collision returns no row instead of raising,
so the transaction stays healthy) while keeping the `EXCLUDE` constraint violation as the
only abort path — which is exactly the double-booking race signal. Evidence:
`backend/mcp_booking/repo.py`.

## 5. Redundant "airport delivery" extra would double-bill
**What happened:** the PRD (also AI-drafted) listed an "Airport delivery — flat Rp 100.000"
**extra** while locations already carried per-location `delivery_fee_idr` (DPS = 100k).
The AI implemented both mechanically at first, which would bill airport delivery twice.

**Steering:** "delivery is a location fee, not an add-on." The AI dropped the extra, kept
four real extras (driver, child seat, surf rack, fuel prepay), and the quote engine charges
the delivery fee exactly once from `fleet.locations`. Evidence: `backend/db/seed.py`,
`backend/mcp_booking/quote.py`.

## 6. Architecture call: MCP client in the app vs. on the server
**What happened:** the PRD offered "Expo app connects directly to MCP servers" as an
option, and early drafts leaned toward it for novelty.

**Steering:** the candidate chose **FastAPI as the MCP host** — mobile MCP client libraries
are immature, and secrets (DB roles, LLM key) must stay server-side. To keep the MCP work
*visible*, the AI renders per-message MCP tool chips (`fleet.…` / `booking.…` with duration) so the
two-way flow is demonstrable in the UI, and every call is persisted as an audit trace.
Evidence: `backend/api/mcp_gateway.py`, `app/src/components/ToolChips.tsx`.

## 7. Mid-build pivot: OpenRouter → Gemini API (free plan)
**What happened:** after the OpenRouter integration was complete and tested (OpenAI-style
`tools` / `tool_calls` / role-`tool` messages), the candidate pivoted the LLM to the
**Gemini API free plan**.

**Why the steering held up:** the DIP boundary (`LLMProvider`) meant the swap touched one
file plus config — but Gemini's schema is genuinely different, and the AI mapped it
properly rather than faking it:
- system prompt → `systemInstruction`; calls arrive as `functionCall` parts; results go
  back as `functionResponse` matched **by name** (Gemini has no call ids) — the agent now
  tags tool messages with `name`;
- FastMCP's Pydantic optionals (`int | None`) emit `{"anyOf": [X, {"type":"null"}]}` which
  Gemini rejects → `sanitize_gemini_schema` unwraps optionals to `nullable: true` and
  drops unsupported keys (`default`, `additionalProperties`, `title`) — unit-tested;
- `GEMINI_THINKING_BUDGET=0` avoids 2.5-flash "thinking" latency on the free tier.
Evidence: `backend/api/llm.py`, `backend/tests/unit/test_gemini_schema.py`,
`docs/PRD.md` (v1.1).

## 8. Live E2E against the real Gemini API (v1.1 follow-up)
When the key was attached, three free-tier realities surfaced — each steered:
1. **`gemini-2.5-flash` is sunset for new keys** (HTTP 404 "no longer available to new
   users"). The AI switched the default to the **`gemini-flash-latest` alias**, which
   survives future per-version sunsets.
2. **Free-plan congestion** returns 503 "high demand" and silent transport hangs. The AI
   added retries on the primary model, then **failover to `gemini-flash-lite-latest`**
   (a separate capacity pool, called without `thinkingConfig` — lite models reject it,
   verified live), plus a shorter per-attempt timeout so failover starts fast.
3. **`thoughtSignature`**: first the AI echoed it *inside* the `functionCall` object →
   HTTP 400 "unknown name"; moving it to the **part level (sibling of functionCall)**
   fixed multi-round tool conversations. It also learned the first round can succeed and
   the second fail, so the agent now returns partial results (trace + cards) instead of
   discarding them.
End-to-end proof: the golden dialog (search → quote → book → cancel) ran live through the
UI; booking `ERB-V4XK5N` persisted (`confirmed`, DPS airport, Rp 900.000) and a later
cancel persisted (`cancelled`).

## 9. Smaller steering notes
- **FlatList over FlashList**: the PRD suggested FlashList; for a small chat list the AI
  justified plain `FlatList` (fewer moving parts, no extra native dep) — accepted.
- **Session lookups without PII**: "fully anonymous" was chosen over the guest+identity
  flow; the AI designed session-scoped booking lookup (`get_session_bookings`) so a lost
  code is recoverable *without* storing any personal data.
- **Test double honesty**: the first `FakeGateway` didn't mirror the real gateway's
  `session_id` injection, so the injection test failed meaningfully; the fake now imports
  the same `INJECTED_ARGS` map as production code (single source of truth).
- **Candidate UX steering (v1.1.1)**: drop emoji everywhere (UI + system prompt), switch
  to a deliberately neutral light theme (white canvas, gray bubbles, one conventional
  blue), balanced quick-prompt chips (fixed 36 px height, centered text, calmer spacing),
  and proper keyboard avoidance on mobile (`KeyboardAvoidingView` `height` behavior on
  Android + explicit `softwareKeyboardLayoutMode: resize`; `padding` on iOS).

## Raw logs
`ai_session_logs/README.md` explains how to obtain the full verifiable transcripts of the
build session(s).
