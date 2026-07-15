"""Identifier helpers.

UUID4 strings are used as primary keys everywhere so identifiers stay
portable across SQLite, MongoDB, and JSON document-store payloads.
"""

from __future__ import annotations

import re
import uuid

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def new_id() -> str:
    """Return a new UUID4 primary key as a string."""
    return str(uuid.uuid4())


def slugify(value: str, *, max_length: int = 64) -> str:
    """Turn an arbitrary name into a URL/file safe slug.

    Args:
        value: Human readable name, e.g. ``"Widget 3000 Manual"``.
        max_length: Hard cap on the slug length.

    Returns:
        A lowercase, dash-separated slug, e.g. ``"widget-3000-manual"``.
    """
    slug = _SLUG_RE.sub("-", value.strip().lower()).strip("-")
    return slug[:max_length] or "document"


def render_tc_key(sequence: int) -> str:
    """Render a per-document test case sequence as a stable external key."""
    return f"TC-{sequence:04d}"
