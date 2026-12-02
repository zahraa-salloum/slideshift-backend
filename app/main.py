"""Application factory. `uvicorn app.main:app` runs the API."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import BodySizeLimit, request_context
from app.core.rate_limit import limiter
from app.db.session import create_engine, create_session_factory
from app.services.mailer import ConsoleMailer, Mailer


def create_app(settings: Settings | None = None, mailer: Mailer | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    if settings.is_production and mailer is None:
        raise RuntimeError("Configure a real mailer before running in production.")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings)
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        app.state.mailer = mailer or ConsoleMailer()
        # The published admin templates, so requests can name them (template_service.refresh).
        from app.services.template_service import refresh

        async with app.state.session_factory() as db:
            await refresh(db)
        yield
        await engine.dispose()

    show_docs = not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if show_docs else None,
        redoc_url="/redoc" if show_docs else None,
        openapi_url=f"{settings.api_prefix}/openapi.json" if show_docs else None,
    )

    app.state.settings = settings
    app.state.limiter = limiter
    register_error_handlers(app)

    # Order: the last added runs first.
    app.middleware("http")(request_context)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[str(settings.frontend_origin).rstrip("/")],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Requested-With", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(
        BodySizeLimit,
        max_bytes=settings.max_request_body_bytes,
        # Room for the multipart envelope around the largest allowed deck.
        larger={
            f"{settings.api_prefix}/decks": settings.max_upload_bytes + 1_048_576,
            "*/extract-style": settings.max_upload_bytes + 1_048_576,
            # A profile photo is at most 2 MB (app/services/account_service.py).
            f"{settings.api_prefix}/me/photo": 2 * 1024 * 1024 + 65_536,
        },
    )

    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
