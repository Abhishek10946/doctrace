"""Application exception hierarchy.

Every error the service intentionally raises derives from :class:`AppError`,
carrying a machine-readable ``code`` and an HTTP ``status_code`` so the API
layer can translate failures into consistent JSON error envelopes without
leaking stack traces to clients.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base class for all expected application errors."""

    status_code: int = 500
    code: str = "internal_error"

    def __init__(self, message: str, *, detail: Any | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def to_payload(self) -> dict[str, Any]:
        """Serialise into the API error envelope."""
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.detail is not None:
            payload["detail"] = self.detail
        return payload


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class ValidationAppError(AppError):
    status_code = 422
    code = "validation_error"


class ParserError(AppError):
    status_code = 422
    code = "parser_error"


class OCRUnavailableError(AppError):
    status_code = 503
    code = "ocr_unavailable"


class DocumentStoreError(AppError):
    status_code = 503
    code = "document_store_error"


class LLMError(AppError):
    status_code = 502
    code = "llm_error"


class LLMOutputError(LLMError):
    """The LLM responded, but the payload failed schema validation."""

    code = "llm_output_error"
