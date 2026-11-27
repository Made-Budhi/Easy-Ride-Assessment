# EasyChat developer commands (works in Git Bash / WSL / macOS / Linux)
# On Windows use Git Bash:  make up  |  make test  |  make logs  ...

COMPOSE ?= docker compose
PY ?= backend/.venv/Scripts/python.exe        # Windows venv layout (git bash)
PY_UNIX ?= backend/.venv/bin/python            # POSIX venv layout

# exported so backend tests find the dockerized Postgres on the right host port
export POSTGRES_HOST_PORT ?= 5432

.PHONY: help up down reset-db logs build seed test test-unit lint smoke app fmt

help:
	@echo "make up        - build & start the whole stack (postgres, seed, 2x MCP, api)"
	@echo "make down      - stop the stack"
	@echo "make reset-db  - stop and wipe the database volume, then start fresh"
	@echo "make logs      - tail logs for api + both MCP servers"
	@echo "make seed      - (re)run the idempotent seed"
	@echo "make test      - run all backend tests (unit always; integration if DB reachable)"
	@echo "make test-unit - run only unit tests (no DB needed)"
	@echo "make lint      - ruff lint the backend"
	@echo "make smoke     - MCP smoke test: list tools on both servers"
	@echo "make app       - start the Expo dev server (QR code for Expo Go)"

up:
	$(COMPOSE) up -d --build
	@echo ""
	@echo "API      -> http://localhost:8000  (health: /health)"
	@echo "MCP A    -> http://localhost:8001/mcp"
	@echo "MCP B    -> http://localhost:8002/mcp"
	@echo "Expo app -> make app   (then scan QR with Expo Go)"

down:
	$(COMPOSE) down

reset-db:
	$(COMPOSE) down -v
	$(COMPOSE) up -d --build

logs:
	$(COMPOSE) logs -f backend mcp-fleet mcp-booking

build:
	$(COMPOSE) build

seed:
	$(COMPOSE) run --rm seed

test:
	cd backend && $(PY) -m pytest -q

test-unit:
	cd backend && $(PY) -m pytest -q tests/unit

lint:
	cd backend && $(PY) -m ruff check .

smoke:
	cd backend && $(PY) ../scripts/smoke_mcp.py http://localhost:8001/mcp http://localhost:8002/mcp

app:
	cd app && npx expo start
