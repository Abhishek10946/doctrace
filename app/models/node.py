"""Node ORM model — one row per structural element of a parsed version."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.document import DocumentVersion
from app.models.enums import ContentSource, NodeType
from app.utils.ids import new_id


class Node(TimestampMixin, Base):
    """A structural element (heading, paragraph, list, table, figure...).

    Parent/child relationships reconstruct the document hierarchy;
    ``seq`` preserves global reading order and ``path`` is a materialised,
    sortable position (e.g. ``"0002.0003.0001"``) for cheap subtree queries.
    """

    __tablename__ = "nodes"
    __table_args__ = (
        Index("ix_nodes_version_type", "version_id", "node_type"),
        Index("ix_nodes_version_seq", "version_id", "seq"),
        Index("ix_nodes_content_hash", "content_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    version_id: Mapped[str] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("nodes.id", ondelete="CASCADE"), index=True, nullable=True
    )
    node_type: Mapped[NodeType] = mapped_column(String(20), nullable=False)
    #: Heading depth: 0 = document title, 1 = section, 2+ = subsection.
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    path: Mapped[str] = mapped_column(String(255), nullable=False)
    #: Printed numbering label such as ``"3.2"`` or ``"Appendix A"``.
    label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: Type-specific extras: bbox, list kind, table shape, caption linkage...
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    page_start: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source: Mapped[ContentSource] = mapped_column(
        String(10), nullable=False, default=ContentSource.NATIVE
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    version: Mapped[DocumentVersion] = relationship(back_populates="nodes")
    children: Mapped[list["Node"]] = relationship(
        back_populates="parent",
        cascade="all, delete-orphan",
        order_by="Node.seq",
    )
    parent: Mapped["Node | None"] = relationship(
        back_populates="children", remote_side="Node.id"
    )
