"""Logging configuration.

Provides a single :func:`configure_logging` entry point invoked at process
start, plus a :func:`get_logger` helper so modules never touch the stdlib
root logger directly. Supports plain text (development) and single-line
JSON (production aggregation) output.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

_APP_LOGGER_NAME = "doctrace"


class JsonFormatter(logging.Formatter):
    """Minimal dependency-free JSON log formatter."""

    def format(self, record: logging.LogRecord) -> str:  # noqa: D102
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        for key in ("document_id", "version_id", "generation_id", "request_id"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, ensure_ascii=False)


def _safe_stdout():
    """Make stdout tolerant of unencodable characters, without wrapping it.

    Windows consoles often default to cp1252; logging a line containing an
    em-dash or ± (both appear in the CT-200 manual) would otherwise raise
    UnicodeEncodeError inside the handler. ``reconfigure`` mutates the
    existing stream in place — constructing a new TextIOWrapper here would
    take ownership of the buffer and close it on GC, breaking pytest's
    capture and any other stdout consumer.
    """
    stream = sys.stdout
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(errors="replace")
        except (ValueError, OSError):  # pragma: no cover - exotic streams
            pass
    return stream


def configure_logging(level: str = "INFO", json_output: bool = False) -> None:
    """Configure the application logger hierarchy.

    Args:
        level: Root level name, e.g. ``"INFO"`` or ``"DEBUG"``.
        json_output: When ``True`` emit one JSON object per line.
    """
    handler = logging.StreamHandler(_safe_stdout())
    if json_output:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )

    app_logger = logging.getLogger(_APP_LOGGER_NAME)
    app_logger.setLevel(level)
    app_logger.handlers.clear()
    app_logger.addHandler(handler)
    app_logger.propagate = False

    # Keep noisy third-party loggers at WARNING unless debugging.
    for noisy in ("httpx", "pymongo", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the application namespace."""
    return logging.getLogger(f"{_APP_LOGGER_NAME}.{name}")
