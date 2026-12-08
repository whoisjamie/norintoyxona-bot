# Norin Toyxona

A Telegram booking system for a wedding venue. The bot handles date availability, reservations, pricing rules, and waitlists. A Telegram Mini App and a web admin panel use the same booking API.

## Run locally

Use Docker Compose and a development Telegram bot. Copy `.env.example` to `.env` and supply a development bot token and database settings. Start the bot, API, and backing services with:

```sh
docker compose up --build db redis bot api
```

For frontend development, configure each app using its `.env.example` and point it to a reachable development API. Telegram integration requires an HTTPS origin. The two frontend projects are `webapp/` and `admin-web/`.

## Project layout

- `src/services/booking_service.py` contains shared booking rules.
- `src/api` contains the FastAPI application.
- `alembic/` contains PostgreSQL migrations. The bot container runs migrations and scheduled jobs.
- `tests/` contains the Python tests. Use Python 3.12 and Poetry for local development.

This snapshot includes the Mini App and admin work that followed the bot-only VPS deployment.
