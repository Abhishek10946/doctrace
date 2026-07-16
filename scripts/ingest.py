#!/usr/bin/env python3
"""CLI ingestion: run the full pipeline on a PDF without starting the server.

Usage:
    python -m scripts.ingest path/to/manual.pdf --name "CT-200 Manual" [--label v1] [--force]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.deps import get_ocr_engine  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.logging import configure_logging  # noqa: E402
from app.db.document_store import build_document_store  # noqa: E402
from app.db.init_db import init_db  # noqa: E402
from app.db.session import session_scope  # noqa: E402
from app.parser.pdf_parser import PDFParser  # noqa: E402
from app.services.ingestion import IngestionService  # noqa: E402
from app.services.storage import FileStorage  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest a PDF into DocTrace")
    parser.add_argument("pdf", type=Path, help="Path to the PDF file")
    parser.add_argument("--name", help="Document name (default: file stem)")
    parser.add_argument("--document-id", help="Existing document id to version")
    parser.add_argument("--label", help="Version label, e.g. 'Rev B'")
    parser.add_argument("--force", action="store_true", help="Allow duplicate content")
    args = parser.parse_args()

    if not args.pdf.is_file():
        print(f"error: no such file: {args.pdf}", file=sys.stderr)
        return 2

    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    settings.ensure_directories()
    init_db()
    store = build_document_store(settings)

    with session_scope() as db:
        service = IngestionService(
            db, settings, store,
            PDFParser(settings, ocr_engine=get_ocr_engine()),
            FileStorage(settings),
        )
        with args.pdf.open("rb") as stream:
            outcome = service.ingest(
                stream=stream,
                file_name=args.pdf.name,
                document_id=args.document_id,
                document_name=args.name,
                label=args.label,
                force=args.force,
            )
        print(json.dumps(
            {
                "document_id": outcome.document.id,
                "document_slug": outcome.document.slug,
                "version_id": outcome.version.id,
                "version_number": outcome.version.version_number,
                "title": outcome.title,
                "node_counts": outcome.node_counts,
                "diff_summary": outcome.diff_summary,
                "reconciliation": outcome.reconciliation,
                "warnings": outcome.warnings,
            },
            indent=2,
        ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
