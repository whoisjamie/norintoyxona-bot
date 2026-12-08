"""FastAPI application serving the Mini App and the admin dashboard.

Runs as a separate process from the bot but shares its code and database.
This process must never poll Telegram or start a scheduler — the bot container
owns both. It only ever *sends* messages, which is conflict-free.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from src.api.config import ApiSettings, get_settings
from src.services.booking_service import (
    BookingConflictError,
    InvalidBookingTransitionError,
)
from src.services.waitlist_service import WaitlistError

logger = logging.getLogger(__name__)

# Uzbek messages, so the frontends can show `detail` directly without needing
# their own mapping for the cases users actually hit.
CONFLICT_DATE_TAKEN = "Kechirasiz, bu sana hozirgina band qilindi. Iltimos, boshqa sana tanlang."


def _json_error(status_code: int, detail: str, code: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail, "code": code})


def register_exception_handlers(app: FastAPI) -> None:
    """One place mapping domain errors to HTTP, so routers stay try/except-free."""

    @app.exception_handler(BookingConflictError)
    async def _booking_conflict(_: Request, exc: BookingConflictError) -> JSONResponse:
        return _json_error(status.HTTP_409_CONFLICT, CONFLICT_DATE_TAKEN, "date_taken")

    @app.exception_handler(IntegrityError)
    async def _integrity_error(_: Request, exc: IntegrityError) -> JSONResponse:
        # The partial unique index `uq_bookings_active_venue_date` is the real
        # guard against two clients confirming the same date simultaneously.
        # A web client makes that race far likelier than the chat flow did.
        if "uq_bookings_active_venue_date" in str(exc.orig):
            return _json_error(status.HTTP_409_CONFLICT, CONFLICT_DATE_TAKEN, "date_taken")
        logger.exception("Unhandled database integrity error")
        return _json_error(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Ichki xatolik yuz berdi.",
            "internal_error",
        )

    @app.exception_handler(InvalidBookingTransitionError)
    async def _invalid_transition(
        _: Request, exc: InvalidBookingTransitionError
    ) -> JSONResponse:
        return _json_error(status.HTTP_409_CONFLICT, str(exc), "invalid_transition")

    @app.exception_handler(WaitlistError)
    async def _waitlist_error(_: Request, exc: WaitlistError) -> JSONResponse:
        return _json_error(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc), "waitlist_error")

    @app.exception_handler(ValueError)
    async def _value_error(_: Request, exc: ValueError) -> JSONResponse:
        # BookingService raises ValueError for its own validation rules
        # (amount bounds, note length, past dates).
        return _json_error(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc), "validation_error")


def configure_logging(debug: bool) -> None:
    """Attach a handler to the root logger.

    uvicorn only configures its own loggers, so without this every
    `logger.exception` in this package would be silently discarded.
    """
    if logging.getLogger().handlers:
        return
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.debug)

    if settings.is_jwt_secret_insecure and not settings.debug:
        raise RuntimeError(
            "JWT_SECRET is still the placeholder value. Generate a real one with "
            "`openssl rand -hex 32` before running outside local development."
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        settings.media_cache_dir.mkdir(parents=True, exist_ok=True)
        yield
        from src.api.services.notify import close_bot

        await close_bot()

    app = FastAPI(
        title="Norintoyxona API",
        version="1.0.0",
        docs_url="/docs" if settings.debug else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.debug else None,
        lifespan=lifespan,
    )

    if settings.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.allowed_origins,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
            # Auth travels in the Authorization header, never in cookies, so
            # credentialed requests are unnecessary.
            allow_credentials=False,
            max_age=600,
        )
    else:
        logger.warning("CORS_ORIGINS is empty — browsers will not be able to call this API.")

    register_exception_handlers(app)

    from src.api.routers import admin, bookings, media, public, waitlist

    app.include_router(public.router, prefix="/api/v1", tags=["public"])
    app.include_router(bookings.router, prefix="/api/v1", tags=["bookings"])
    app.include_router(waitlist.router, prefix="/api/v1", tags=["waitlist"])
    app.include_router(media.router, prefix="/api/v1", tags=["media"])
    app.include_router(admin.router, prefix="/api/v1", tags=["admin"])

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


# No module-level `app`: building it at import time would run config validation
# during test collection. Serve with uvicorn's factory mode instead:
#   uvicorn src.api.main:create_app --factory --host 0.0.0.0 --port 8000
