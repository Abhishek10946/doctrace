"""Original-file storage for uploaded PDFs."""

from __future__ import annotations

from pathlib import Path
from typing import BinaryIO

from app.core.config import Settings
from app.utils.files import save_stream
from app.utils.ids import new_id


class FileStorage:
    """Persists uploaded PDFs under ``data/uploads/{document_id}/``."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def save_pdf(self, document_id: str, stream: BinaryIO) -> tuple[Path, str, int]:
        """Save an upload stream; returns ``(path, sha256, size_bytes)``."""
        destination = self._settings.uploads_dir / document_id / f"{new_id()}.pdf"
        sha256, size = save_stream(
            stream, destination, max_bytes=self._settings.max_upload_mb * 1024 * 1024
        )
        return destination, sha256, size
