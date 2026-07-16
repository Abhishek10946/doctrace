"""Liveness and readiness probes."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import DB, Config, Store

router = APIRouter(tags=["health"])


@router.get("/health")
def liveness(settings: Config) -> dict[str, str]:
    """Process is up."""
    return {"status": "ok", "app": settings.app_name, "env": settings.app_env}


@router.get("/health/ready")
def readiness(db: DB, store: Store) -> dict[str, str]:
    """Process can serve traffic: database and document store respond."""
    db.execute(text("SELECT 1"))
    store.exists("healthcheck/probe")
    return {"status": "ready"}
