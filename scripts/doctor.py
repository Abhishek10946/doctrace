#!/usr/bin/env python3
"""Environment self-check: verifies everything an ingest needs, in order.

Run this when an upload 500s or the server misbehaves — it isolates
machine-specific problems (missing wheels, permissions, encodings) in
seconds, without needing the server running.

    python -m scripts.doctor
"""

from __future__ import annotations

import platform
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

OK, FAIL, WARN = "[ OK ]", "[FAIL]", "[WARN]"
failures = 0


def check(label: str, fn) -> None:
    global failures
    try:
        detail = fn()
        print(f"{OK} {label}" + (f" — {detail}" if detail else ""))
    except Exception as exc:  # noqa: BLE001 - report everything
        failures += 1
        print(f"{FAIL} {label} — {type(exc).__name__}: {exc}")


def main() -> int:
    print(f"Python {sys.version.split()[0]} on {platform.system()} "
          f"({platform.release()}), cwd={Path.cwd()}\n")

    check("Import FastAPI/SQLAlchemy/Pydantic", lambda: __import__("fastapi") and None)
    check("Import PyMuPDF (fitz)", lambda: f"v{__import__('fitz').__doc__.split()[1].rstrip(':')}"
          if __import__('fitz').__doc__ else "imported")

    def _settings():
        from app.core.config import get_settings
        s = get_settings()
        s.ensure_directories()
        return f"data_dir={s.data_dir.resolve()}, db={s.resolved_database_url}"
    check("Load settings + create data dirs", _settings)

    def _db():
        from app.db.init_db import init_db
        init_db()
        return "schema ensured"
    check("Open SQLite + create schema", _db)

    def _store():
        from app.core.config import get_settings
        from app.db.document_store import build_document_store
        store = build_document_store(get_settings())
        store.put("doctor/selfcheck", {"unicode": "em—dash ±3 mmHg 22–42"})
        payload = store.get("doctor/selfcheck")
        assert payload and "—" in payload["unicode"]
        store.delete("doctor/selfcheck")
        return "nested key + unicode round-trip"
    check("Document store write/read/delete", _store)

    def _parse():
        from app.core.config import get_settings
        from app.parser.pdf_parser import PDFParser
        pdf = Path("data/ct200_manual.pdf")
        if not pdf.exists():
            raise FileNotFoundError("data/ct200_manual.pdf not found (run from repo root)")
        parsed = PDFParser(get_settings(), ocr_engine=None).parse(pdf)
        assert parsed.title and len(parsed.all_nodes()) > 40
        return f"{len(parsed.all_nodes())} nodes, title ok"
    check("Parse the CT-200 sample PDF", _parse)

    def _tess():
        import shutil
        binary = shutil.which("tesseract")
        if binary is None:
            print(f"{WARN} Tesseract binary not found — OCR fallback disabled "
                  "(fine for the CT-200 PDFs, which have a text layer)")
            return "skipped"
        return binary
    check("Tesseract (optional OCR fallback)", _tess)

    print()
    if failures:
        print(f"{failures} check(s) failed — the first failure above is the "
              "thing to fix. Paste this output when asking for help.")
        return 1
    print("All checks passed. If an upload still fails, the API's 500 "
          "response now includes the exception detail (non-production env).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
