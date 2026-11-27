#!/bin/bash
# Runs once on first container boot (docker-entrypoint-initdb.d) as $POSTGRES_USER.
# Creates the least-privilege roles used by each service — docs/PRD.md §8.1:
#   fleet_owner -> writes fleet.* (seed only)   catalog_ro -> SELECT fleet.* + booking.bookings
#   booking_rw  -> ALL booking.* + SELECT fleet app_rw     -> ALL app.* (chat persistence)
# No single role can do everything: MCP A cannot write, MCP B cannot mutate fleet data.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE EXTENSION IF NOT EXISTS btree_gist;

    CREATE ROLE fleet_owner LOGIN PASSWORD '${FLEET_OWNER_PASSWORD:-fleet_owner_pw}';
    CREATE ROLE catalog_ro  LOGIN PASSWORD '${CATALOG_RO_PASSWORD:-catalog_ro_pw}';
    CREATE ROLE booking_rw  LOGIN PASSWORD '${BOOKING_RW_PASSWORD:-booking_rw_pw}';
    CREATE ROLE app_rw      LOGIN PASSWORD '${APP_RW_PASSWORD:-app_rw_pw}';
EOSQL

echo "01-roles.sh: roles created."
