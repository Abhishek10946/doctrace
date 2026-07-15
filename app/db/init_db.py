"""Database bootstrap.

For this service we create tables directly from metadata at startup, which
keeps local/dev/test environments zero-friction. The models are Alembic
compatible; introducing migrations is an isolated production-hardening step
(documented in docs/ARCHITECTURE.md) and does not affect any call sites.
"""

from __future__ import annotations

from app.core.logging import get_logger
from app.db.base import Base
from app.db.session import get_engine

logger = get_logger("db.init")


def init_db() -> None:
    """Create all tables that do not yet exist."""
    # Import models for their side effect of registering with Base.metadata.
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=get_engine())
    logger.info("Database schema ensured (%d tables)", len(Base.metadata.tables))
