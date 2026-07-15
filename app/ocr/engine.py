"""OCR engine abstraction.

The parser depends only on this protocol, keeping the OCR backend swappable
(Tesseract locally/in Docker; a cloud OCR service later) and letting tests
inject fakes without touching the pipeline.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class OCREngine(Protocol):
    """Contract for optical character recognition backends."""

    def is_available(self) -> bool:
        """Return ``True`` when the backend can actually run on this host."""
        ...

    def image_to_text(self, image: Any, language: str = "eng") -> str:
        """Extract plain text from a PIL image."""
        ...
