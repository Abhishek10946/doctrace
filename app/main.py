"""DocTrace application factory and global error handling."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging, get_logger
from app.db.init_db import init_db

logger = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    settings.ensure_directories()
    init_db()
    logger.info(
        "DocTrace started (env=%s, store=%s, llm=%s)",
        settings.app_env, settings.doc_store_backend.value, settings.llm_provider.value,
    )
    yield
    from app.db.session import dispose_engine

    dispose_engine()
    logger.info("DocTrace stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="DocTrace",
        description=(
            "Technical-manual intelligence: PDF structure extraction, version "
            "diffing, LLM test-case generation with full traceability."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": exc.to_payload()})

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed.",
                    "detail": exc.errors(),
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        detail = None
        if settings.app_env.lower() != "production":
            # Surface the real cause outside production so failures are
            # debuggable from the client (the full traceback is in the logs).
            import traceback

            frames = traceback.extract_tb(exc.__traceback__)
            app_frames = [f for f in frames if "doctrace" in f.filename.replace("\\", "/")
                          or f"{__package__ or 'app'}" in f.filename] or frames
            last = app_frames[-1] if app_frames else None
            detail = {
                "exception": f"{type(exc).__name__}: {exc}",
                "at": f"{last.filename}:{last.lineno} in {last.name}" if last else None,
            }
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "An unexpected error occurred.",
                    "detail": detail,
                }
            },
        )

    return app


app = create_app()
