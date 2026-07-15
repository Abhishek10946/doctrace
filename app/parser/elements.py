"""Intermediate representations produced by the layout parser.

The PDF parser emits a flat, reading-ordered stream of :class:`Element`
objects per document; the hierarchy builder then folds that stream into a
:class:`NodeDraft` tree ready for persistence. Keeping these as plain
dataclasses decouples parsing from storage concerns.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

from app.models.enums import ContentSource, ListKind, NodeType

_eid_counter = itertools.count(1)


@dataclass(slots=True)
class Line:
    """A physical text line with aggregated span styling."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass(slots=True)
class Element:
    """A classified layout element in reading order."""

    type: NodeType
    text: str
    page: int
    eid: int = field(default_factory=lambda: next(_eid_counter))
    level: int | None = None
    label: str | None = None
    list_kind: ListKind | None = None
    items: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    bbox: tuple[float, float, float, float] | None = None
    size: float | None = None
    bold: bool = False
    source: ContentSource = ContentSource.NATIVE
    attached_eid: int | None = None  # captions -> target figure/table
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class NodeDraft:
    """A tree node ready to be persisted as a ``Node`` row."""

    type: NodeType
    text: str
    page_start: int
    page_end: int
    level: int | None = None
    label: str | None = None
    source: ContentSource = ContentSource.NATIVE
    meta: dict[str, Any] = field(default_factory=dict)
    children: list["NodeDraft"] = field(default_factory=list)
    #: Table cell grid, persisted to the document store (not the SQL row).
    rows: list[list[str]] | None = None

    def walk(self) -> list["NodeDraft"]:
        """Depth-first flatten of this subtree (self first)."""
        out: list[NodeDraft] = [self]
        for child in self.children:
            out.extend(child.walk())
        return out


@dataclass(slots=True)
class ParsedDocument:
    """Complete parse output for one PDF file."""

    roots: list[NodeDraft]
    page_count: int
    ocr_pages: list[int]
    title: str | None
    font_profile: dict[str, Any]
    warnings: list[str] = field(default_factory=list)

    def all_nodes(self) -> list[NodeDraft]:
        out: list[NodeDraft] = []
        for root in self.roots:
            out.extend(root.walk())
        return out
