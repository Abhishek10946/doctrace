"""FastAPI dependency providers (composition root).

All construction of engines, stores, clients, and services happens here, so
swapping implementations (mock LLM ↔ Anthropic, JSON ↔ Mongo store) is a
configuration change, and tests override a single seam via
``app.dependency_overrides``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import LLMProvider, Settings, get_settings
from app.db.document_store import DocumentStore, build_document_store
from app.db.session import get_db
from app.llm.anthropic_client import AnthropicClient
from app.llm.client import LLMClient
from app.llm.generator import TestCaseGenerator
from app.llm.groq_client import GroqClient
from app.llm.mock_client import MockLLMClient
from app.ocr.tesseract_engine import TesseractOCREngine
from app.parser.pdf_parser import PDFParser
from app.services.diffs import DiffService
from app.services.documents import DocumentService
from app.services.generations import GenerationService
from app.services.ingestion import IngestionService
from app.services.search import SearchService
from app.services.selections import SelectionService
from app.services.staleness import StalenessService
from app.services.storage import FileStorage
from app.services.test_cases import TestCaseService

_store_cache: dict[int, DocumentStore] = {}
_ocr_engine: TesseractOCREngine | None = None


def get_document_store(
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentStore:
    key = id(settings)
    if key not in _store_cache:
        _store_cache[key] = build_document_store(settings)
    return _store_cache[key]


def reset_dependency_caches() -> None:
    """Test hook: drop memoised singletons."""
    _store_cache.clear()
    global _ocr_engine
    _ocr_engine = None


def get_ocr_engine() -> TesseractOCREngine:
    global _ocr_engine
    if _ocr_engine is None:
        _ocr_engine = TesseractOCREngine()
    return _ocr_engine


def get_parser(
    settings: Annotated[Settings, Depends(get_settings)],
    ocr: Annotated[TesseractOCREngine, Depends(get_ocr_engine)],
) -> PDFParser:
    return PDFParser(settings, ocr_engine=ocr)


def get_llm_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> LLMClient:
    if settings.llm_provider is LLMProvider.ANTHROPIC:
        return AnthropicClient(settings)
    if settings.llm_provider is LLMProvider.GROQ:
        return GroqClient(settings)
    return MockLLMClient()


def get_generator(
    client: Annotated[LLMClient, Depends(get_llm_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TestCaseGenerator:
    return TestCaseGenerator(client, settings)


# --- Service providers -------------------------------------------------------

DB = Annotated[Session, Depends(get_db)]
Config = Annotated[Settings, Depends(get_settings)]
Store = Annotated[DocumentStore, Depends(get_document_store)]


def get_ingestion_service(
    db: DB, settings: Config, store: Store,
    parser: Annotated[PDFParser, Depends(get_parser)],
) -> IngestionService:
    return IngestionService(db, settings, store, parser, FileStorage(settings))


def get_document_service(db: DB) -> DocumentService:
    return DocumentService(db)


def get_diff_service(db: DB, settings: Config, store: Store) -> DiffService:
    return DiffService(db, settings, store)


def get_generation_service(
    db: DB, settings: Config, store: Store,
    generator: Annotated[TestCaseGenerator, Depends(get_generator)],
) -> GenerationService:
    return GenerationService(db, settings, store, generator)


def get_selection_service(db: DB, settings: Config) -> SelectionService:
    return SelectionService(db, settings)


def get_staleness_service(db: DB, settings: Config, store: Store) -> StalenessService:
    return StalenessService(db, settings, store)


def get_test_case_service(
    db: DB, settings: Config, store: Store
) -> TestCaseService:
    return TestCaseService(db, settings, store)


def get_search_service(db: DB) -> SearchService:
    return SearchService(db)
