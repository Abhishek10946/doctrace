"""Decides when a page needs OCR and performs page rasterisation."""

from __future__ import annotations

from typing import Any

from app.core.logging import get_logger
from app.ocr.engine import OCREngine

logger = get_logger("ocr.detector")


def needs_ocr(page: Any, min_native_chars: int) -> bool:
    """A page needs OCR when it carries images but no usable text layer."""
    native_chars = len(page.get_text("text").strip())
    if native_chars >= min_native_chars:
        return False
    try:
        has_images = bool(page.get_images(full=False))
    except Exception:  # noqa: BLE001 - defensive around fitz internals
        has_images = False
    return has_images


def ocr_page(page: Any, engine: OCREngine, *, dpi: int, language: str) -> str:
    """Rasterise ``page`` at ``dpi`` and run it through the OCR engine."""
    import fitz  # PyMuPDF
    from PIL import Image

    zoom = dpi / 72.0
    pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    text = engine.image_to_text(image, language=language)
    logger.info("OCR page %d: %d chars extracted", page.number + 1, len(text.strip()))
    return text
