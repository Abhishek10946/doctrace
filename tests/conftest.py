"""Shared pytest fixtures: isolated env, temp storage, seeded client."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

import pytest

REAL_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
REAL_V1 = REAL_DATA_DIR / "ct200_manual.pdf"
REAL_V2 = REAL_DATA_DIR / "ct200_manual_v2.pdf"

requires_real_pdf = pytest.mark.skipif(
    not (REAL_V1.exists() and REAL_V2.exists()),
    reason="CT-200 sample PDFs not present under data/",
)


def _reset_all_caches() -> None:
    from app.api.deps import reset_dependency_caches
    from app.core.config import reset_settings_cache
    from app.db.session import dispose_engine

    reset_settings_cache()
    dispose_engine()
    reset_dependency_caches()


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Fresh Settings pointing at an isolated tmp data dir, mock LLM."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path/'test.db'}")
    monkeypatch.setenv("JSON_STORE_DIR", str(tmp_path / "docstore"))
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    _reset_all_caches()
    from app.core.config import get_settings

    s = get_settings()
    s.ensure_directories()
    yield s
    _reset_all_caches()


@pytest.fixture
def db(settings) -> Iterator:
    """A session bound to initialised schema."""
    from app.db.init_db import init_db
    from app.db.session import session_scope

    init_db()
    with session_scope() as session:
        yield session


@pytest.fixture
def store(settings):
    from app.db.document_store import build_document_store

    return build_document_store(settings)


@pytest.fixture
def client(settings) -> Iterator:
    """TestClient with lifespan run (schema created, deps wired)."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def parser(settings):
    from app.parser.pdf_parser import PDFParser

    return PDFParser(settings, ocr_engine=None)


@pytest.fixture(scope="session")
def sample_pdfs(tmp_path_factory) -> dict[str, Path]:
    """Generate synthetic HX-300 manuals once per session."""
    out = tmp_path_factory.mktemp("samples")
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.generate_sample_pdf import (
        build_manual,
        build_scanned_page,
    )

    v1, v2, scan = out / "v1.pdf", out / "v2.pdf", out / "scan.pdf"
    build_manual(v1, revision=1)
    build_manual(v2, revision=2)
    build_scanned_page(scan)
    return {"v1": v1, "v2": v2, "scanned": scan}


def ingest_pdf(client, path: Path, *, name: str, document_id: str | None = None):
    """Helper: create/get a document and upload a version via the API."""
    if document_id is None:
        doc = client.post("/api/v1/documents", json={"name": name}).json()
        document_id = doc["id"]
    with path.open("rb") as handle:
        response = client.post(
            f"/api/v1/documents/{document_id}/versions",
            files={"file": (path.name, handle, "application/pdf")},
        )
    return document_id, response
