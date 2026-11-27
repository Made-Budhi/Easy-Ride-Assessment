-- EasyChat schema: three logical domains, one PostgreSQL instance.
--   fleet   : catalog data (cars, extras, locations)          — read by MCP A
--   booking : bookings + extras snapshot                       — written by MCP B
--   app     : chat sessions & messages (MCP tool audit trail)  — written by the API
--
-- Tables are created by the bootstrap superuser; grants below enforce the
-- least-privilege model (see 01-roles.sh / docs/PRD.md §8.1).

CREATE SCHEMA fleet;
CREATE SCHEMA booking;
CREATE SCHEMA app;

-- ============================================================ fleet ====

CREATE TABLE fleet.locations (
    code              TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    delivery_fee_idr  INT  NOT NULL DEFAULT 0 CHECK (delivery_fee_idr >= 0),
    notes             TEXT NOT NULL DEFAULT ''
);

CREATE TABLE fleet.extras (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    price_type   TEXT NOT NULL CHECK (price_type IN ('per_day', 'flat')),
    price_idr    INT  NOT NULL CHECK (price_idr >= 0),
    active       BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE fleet.cars (
    id                 TEXT PRIMARY KEY,
    make               TEXT NOT NULL,
    model              TEXT NOT NULL,
    year               INT  NOT NULL,
    transmission       TEXT NOT NULL CHECK (transmission IN ('auto', 'manual')),
    seats              INT  NOT NULL CHECK (seats BETWEEN 2 AND 20),
    daily_rate_idr     INT  NOT NULL CHECK (daily_rate_idr > 0),
    home_location_code TEXT NOT NULL REFERENCES fleet.locations (code),
    description        TEXT NOT NULL DEFAULT '',
    image_emoji        TEXT NOT NULL DEFAULT '🚗',
    active             BOOLEAN NOT NULL DEFAULT TRUE
);

-- ========================================================= booking ====

CREATE TABLE booking.bookings (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code                 TEXT NOT NULL UNIQUE,                 -- ERB-XXXXXX, handed to the guest
    car_id               TEXT NOT NULL REFERENCES fleet.cars (id),
    session_id           UUID NOT NULL,                        -- opaque chat session (NO PII by design)
    pickup_date          DATE NOT NULL,
    return_date          DATE NOT NULL,
    pickup_location_code TEXT NOT NULL REFERENCES fleet.locations (code),
    status               TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'cancelled')),
    quote_breakdown      JSONB NOT NULL,                       -- itemized snapshot of what was quoted
    total_idr            INT  NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    cancelled_at         TIMESTAMPTZ,
    CONSTRAINT date_order CHECK (return_date > pickup_date)
);

-- FR-B2 (PRD §6.2): even a buggy caller cannot double-book a car.
-- Mirrors half-open [pickup, return) overlap; cancelled bookings free the dates.
ALTER TABLE booking.bookings
    ADD CONSTRAINT no_double_booking
    EXCLUDE USING gist (
        car_id WITH =,
        daterange(pickup_date, return_date, '[)') WITH &&
    ) WHERE (status <> 'cancelled');

CREATE TABLE booking.booking_extras (
    booking_id           UUID NOT NULL REFERENCES booking.bookings (id) ON DELETE CASCADE,
    extra_id             TEXT NOT NULL REFERENCES fleet.extras (id),
    price_idr_snapshot   INT  NOT NULL,   -- price at booking time, not current catalog price
    price_type_snapshot  TEXT NOT NULL,
    PRIMARY KEY (booking_id, extra_id)
);

CREATE INDEX idx_bookings_session ON booking.bookings (session_id);

-- ============================================================ app =====

CREATE TABLE app.chat_sessions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_active_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE app.chat_messages (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id  UUID NOT NULL REFERENCES app.chat_sessions (id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content     TEXT NOT NULL,
    tool_trace  JSONB NOT NULL DEFAULT '[]'::jsonb,  -- audit: every MCP call made for this turn
    cards       JSONB NOT NULL DEFAULT '[]'::jsonb,  -- structured UI payloads (car_results, booking_*)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_messages_session ON app.chat_messages (session_id, created_at);

-- ========================================================== grants ====
-- fleet: read-wide, write-restricted
GRANT USAGE ON SCHEMA fleet TO fleet_owner, catalog_ro, booking_rw;
GRANT SELECT ON ALL TABLES IN SCHEMA fleet TO catalog_ro, booking_rw;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA fleet TO fleet_owner;
ALTER DEFAULT PRIVILEGES IN SCHEMA fleet GRANT SELECT ON TABLES TO catalog_ro, booking_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA fleet GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO fleet_owner;

-- booking: MCP B owns it; MCP A may only READ bookings to compute availability
GRANT USAGE ON SCHEMA booking TO booking_rw, catalog_ro;
GRANT ALL ON ALL TABLES IN SCHEMA booking TO booking_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA booking GRANT ALL ON TABLES TO booking_rw;
GRANT SELECT ON booking.bookings TO catalog_ro;

-- app: only the FastAPI service
GRANT USAGE ON SCHEMA app TO app_rw;
GRANT ALL ON ALL TABLES IN SCHEMA app TO app_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA app GRANT ALL ON TABLES TO app_rw;
