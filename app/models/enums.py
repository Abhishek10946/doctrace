"""Shared enumerations persisted as strings in the relational schema."""

from __future__ import annotations

from enum import Enum


class NodeType(str, Enum):
    """Structural node types recovered from a parsed document."""

    TITLE = "title"
    SECTION = "section"
    SUBSECTION = "subsection"
    PARAGRAPH = "paragraph"
    LIST = "list"
    LIST_ITEM = "list_item"
    TABLE = "table"
    FIGURE = "figure"
    CAPTION = "caption"

    @classmethod
    def heading_types(cls) -> set["NodeType"]:
        return {cls.TITLE, cls.SECTION, cls.SUBSECTION}


class ListKind(str, Enum):
    BULLET = "bullet"
    NUMBERED = "numbered"


class ContentSource(str, Enum):
    NATIVE = "native"
    OCR = "ocr"


class ChangeType(str, Enum):
    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"
    MOVED = "moved"
    UNCHANGED = "unchanged"


class TestCaseStatus(str, Enum):
    ACTIVE = "active"
    STALE = "stale"          # source node modified; case needs review
    ORPHANED = "orphaned"    # source node removed in a newer version
    RETIRED = "retired"      # manually withdrawn


class TestCasePriority(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class TestCaseType(str, Enum):
    FUNCTIONAL = "functional"
    SAFETY = "safety"
    NEGATIVE = "negative"
    BOUNDARY = "boundary"
    OTHER = "other"


class GenerationStatus(str, Enum):
    COMPLETED = "completed"
    PARTIAL = "partial"      # some nodes generated, some failed
    FAILED = "failed"
