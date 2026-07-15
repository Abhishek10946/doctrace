"""Filesystem helpers for streamed, hash-verified file persistence."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import BinaryIO

from app.core.exceptions import ValidationAppError

_CHUNK = 1024 * 1024
PDF_MAGIC = b"%PDF"


def ensure_dir(path: Path) -> Path:
    """Create ``path`` (and parents) if missing; return it for chaining."""
    path.mkdir(parents=True, exist_ok=True)
    return path


def sha256_of_file(path: Path) -> str:
    """Stream-compute the SHA-256 of a file on disk."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def save_stream(stream: BinaryIO, destination: Path, *, max_bytes: int) -> tuple[str, int]:
    """Persist an upload stream to ``destination`` while hashing it.

    Args:
        stream: Readable binary stream (e.g. ``UploadFile.file``).
        destination: Target path; parent directories are created.
        max_bytes: Hard size cap; exceeding it raises ``ValidationAppError``.

    Returns:
        Tuple of ``(sha256_hex, size_bytes)``.

    Raises:
        ValidationAppError: If the stream is empty, oversized, or not a PDF.
    """
    ensure_dir(destination.parent)
    digest = hashlib.sha256()
    size = 0
    first = b""
    with destination.open("wb") as out:
        while True:
            chunk = stream.read(_CHUNK)
            if not chunk:
                break
            if not first:
                first = chunk[:8]
            size += len(chunk)
            if size > max_bytes:
                out.close()
                destination.unlink(missing_ok=True)
                raise ValidationAppError(
                    f"Upload exceeds the {max_bytes // (1024 * 1024)} MB limit."
                )
            digest.update(chunk)
            out.write(chunk)
    if size == 0:
        destination.unlink(missing_ok=True)
        raise ValidationAppError("Uploaded file is empty.")
    if not first.startswith(PDF_MAGIC):
        destination.unlink(missing_ok=True)
        raise ValidationAppError("Uploaded file is not a valid PDF (missing %PDF header).")
    return digest.hexdigest(), size
