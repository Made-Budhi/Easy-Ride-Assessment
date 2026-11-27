# One image, three entrypoints (see docker-compose.yml commands):
#   uvicorn api.main:app ...      -> FastAPI backend (MCP host)
#   python -m mcp_fleet.server    -> MCP A: Fleet Catalog (read-only)
#   python -m mcp_booking.server  -> MCP B: Booking (write)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

EXPOSE 8000 8001 8002

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
