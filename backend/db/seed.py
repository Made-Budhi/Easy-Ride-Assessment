"""Idempotent seed: Bali-realistic fleet, extras and pickup locations.

Runs as a one-shot compose service using the fleet_owner role — the only
writer of the fleet schema, so even seeding respects least privilege.

    python -m db.seed
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

import asyncpg

log = logging.getLogger("db.seed")

LOCATIONS = [
    ("KUTA_HUB", "Kuta Hub", 0, "Main lot — walk-in friendly, open 08:00–21:00 WITA"),
    ("DPS_AIRPORT", "Ngurah Rai Airport (DPS)", 100000, "Meet & greet at arrivals; flight number appreciated"),
    ("SEMINYAK", "Seminyak", 50000, "Delivery to your hotel or villa"),
    ("CANGGU", "Canggu", 50000, "Delivery to your hotel or villa"),
    ("SANUR", "Sanur", 50000, "Delivery to your hotel or villa"),
    ("UBUD", "Ubud", 75000, "Delivery to your hotel or villa"),
]

EXTRAS = [
    ("driver", "Driver", "English-speaking driver, up to 10 hours/day", "per_day", 150000),
    ("child_seat", "Child seat", "Certified child seat, fits most cars", "per_day", 50000),
    ("surf_rack", "Surfboard rack", "Soft racks for up to 2 boards", "per_day", 75000),
    ("fuel_prepay", "Fuel prepay (full tank)", "Skip the petrol station — return the car empty", "flat", 200000),
]

CARS = [
    ("toyota-agya-2022", "Toyota", "Agya", 2022, "manual", 5, 140000, "SEMINYAK",
     "Light, cheap and cheerful — ideal for short hops.", "🚗"),
    ("honda-brio-2023", "Honda", "Brio", 2023, "auto", 5, 150000, "KUTA_HUB",
     "Nimble city car — Bali traffic's best friend.", "🚗"),
    ("toyota-avanza-2022", "Toyota", "Avanza", 2022, "auto", 7, 200000, "KUTA_HUB",
     "Bali's classic family MPV — reliable 7-seater.", "🚐"),
    ("daihatsu-xenia-2023", "Daihatsu", "Xenia", 2023, "auto", 7, 200000, "SANUR",
     "Avanza's twin — same practicality, fresh model year.", "🚐"),
    ("suzuki-ertiga-2022", "Suzuki", "Ertiga", 2022, "manual", 7, 225000, "CANGGU",
     "Spacious 7-seater, light steering, great value.", "🚐"),
    ("mitsubishi-xpander-2023", "Mitsubishi", "Xpander", 2023, "auto", 7, 250000, "KUTA_HUB",
     "Modern 7-seater with big boot — surfboards fit.", "🚐"),
    ("toyota-raize-2023", "Toyota", "Raize", 2023, "auto", 5, 275000, "SEMINYAK",
     "Turbo compact SUV — comfy for Ubud day trips.", "🚙"),
    ("toyota-innova-zenix-2023", "Toyota", "Innova Zenix", 2023, "auto", 7, 400000, "DPS_AIRPORT",
     "Premium MPV — the comfortable choice for long drives.", "🚐"),
    ("toyota-fortuner-2021", "Toyota", "Fortuner", 2021, "auto", 7, 700000, "UBUD",
     "4x4 SUV — take the road to Mount Batur with confidence.", "🚙"),
    ("toyota-hiace-prestel-2020", "Toyota", "Hiace Prestel", 2020, "auto", 11, 1200000, "DPS_AIRPORT",
     "Group transporter — airport runs for the whole crew.", "🚌"),
]

UPSERT_LOCATION = """
INSERT INTO fleet.locations (code, name, delivery_fee_idr, notes)
VALUES ($1, $2, $3, $4)
ON CONFLICT (code) DO UPDATE
SET name = EXCLUDED.name, delivery_fee_idr = EXCLUDED.delivery_fee_idr, notes = EXCLUDED.notes
"""

UPSERT_EXTRA = """
INSERT INTO fleet.extras (id, name, description, price_type, price_idr, active)
VALUES ($1, $2, $3, $4, $5, TRUE)
ON CONFLICT (id) DO UPDATE
SET name = EXCLUDED.name, description = EXCLUDED.description,
    price_type = EXCLUDED.price_type, price_idr = EXCLUDED.price_idr, active = TRUE
"""

UPSERT_CAR = """
INSERT INTO fleet.cars
    (id, make, model, year, transmission, seats, daily_rate_idr,
     home_location_code, description, image_emoji, active)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, TRUE)
ON CONFLICT (id) DO UPDATE
SET make = EXCLUDED.make, model = EXCLUDED.model, year = EXCLUDED.year,
    transmission = EXCLUDED.transmission, seats = EXCLUDED.seats,
    daily_rate_idr = EXCLUDED.daily_rate_idr,
    home_location_code = EXCLUDED.home_location_code,
    description = EXCLUDED.description, image_emoji = EXCLUDED.image_emoji,
    active = TRUE
"""


async def seed(dsn: str) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        async with conn.transaction():
            await conn.executemany(UPSERT_LOCATION, LOCATIONS)
            await conn.executemany(UPSERT_EXTRA, EXTRAS)
            await conn.executemany(UPSERT_CAR, CARS)
        log.info("seeded: %d locations, %d extras, %d cars", len(LOCATIONS), len(EXTRAS), len(CARS))
    finally:
        await conn.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(name)s | %(message)s")
    dsn = os.getenv("DATABASE_URL_FLEET_OWNER")
    if not dsn:
        log.error("DATABASE_URL_FLEET_OWNER is not set")
        sys.exit(1)
    try:
        asyncio.run(seed(dsn))
    except Exception:
        log.exception("seeding failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
