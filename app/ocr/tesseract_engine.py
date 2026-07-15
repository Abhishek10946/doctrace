"""Tesseract-backed OCR engine (via ``pytesseract``)."""

from __future__ import annotations

import shutil
from typing import Any

from app.core.exceptions import OCRUnavailableError
from app.core.logging import get_logger

logger = get_logger("ocr.tesseract")


class TesseractOCREngine:
    """OCR engine delegating to the system ``tesseract`` binary."""

    def __init__(self) -> None:
        self._binary = shutil.which("tesseract")

    def is_available(self) -> bool:
        """True when both the binary and the pytesseract binding exist."""
        if self._binary is None:
            return False
        try:
            import pytesseract  # noqa: F401
        except ImportError:  # pragma: no cover - dependency pinned in image
            return False
        return True

    def image_to_text(self, image: Any, language: str = "eng") -> str:
        """Run Tesseract over a PIL image and return raw text.

        Raises:
            OCRUnavailableError: If the binary/binding is missing or the
                invocation itself fails.
        """
        if not self.is_available():
            raise OCRUnavailableError(
                "Tesseract OCR is not installed. Install the 'tesseract-ocr' "
                "system package or disable OCR via OCR_ENABLED=false."
            )
        import pytesseract

        try:
            return pytesseract.image_to_string(image, lang=language)
        except Exception as exc:  # noqa: BLE001 - surface as service error
            raise OCRUnavailableError(f"Tesseract invocation failed: {exc}") from exc
