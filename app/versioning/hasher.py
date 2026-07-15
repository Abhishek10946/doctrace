"""Stable content hashing for nodes.

Hashes are computed over normalised text (NFKC, lowercased, whitespace
collapsed) prefixed with the node type, so cosmetic layout differences do
not register as changes while a paragraph turning into a table does.
"""

from __future__ import annotations

import hashlib

from app.models.enums import NodeType
from app.utils.text import normalize_for_hash


def node_content_hash(node_type: NodeType, text: str) -> str:
    """Return the canonical SHA-256 content hash for a node."""
    payload = f"{node_type.value}\x1f{normalize_for_hash(text)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
