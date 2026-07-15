"""Selection ORM models — named, version-pinned node sets.

A Selection is the unit of test-case generation: the user names a set of
node IDs from ONE specific document version. Because nodes are immutable
per version, a selection permanently resolves to the exact text it was
created against — re-ingesting the document later can never change what a
selection points at (the assignment's "version-pinned" requirement).

Each item also snapshots the node's ``content_hash`` and section breadcrumb
at creation time. This is deliberately redundant (nodes are immutable) but
makes staleness explanations self-contained and guards the invariant with
an explicit record rather than an assumption.
"""

from __future__ import annotations

from sqlalchemy import ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.utils.ids import new_id


class Selection(TimestampMixin, Base):
    __tablename__ = "selections"
    __table_args__ = (
        UniqueConstraint("document_id", "name", name="uq_selection_doc_name"),
        Index("ix_selection_version", "version_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version_id: Mapped[str] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)

    items: Mapped[list["SelectionItem"]] = relationship(
        back_populates="selection",
        cascade="all, delete-orphan",
        order_by="SelectionItem.position",
    )


class SelectionItem(Base):
    __tablename__ = "selection_items"
    __table_args__ = (
        UniqueConstraint("selection_id", "node_id", name="uq_selection_node"),
        Index("ix_selection_item_node", "node_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    selection_id: Mapped[str] = mapped_column(
        ForeignKey("selections.id", ondelete="CASCADE"), index=True, nullable=False
    )
    node_id: Mapped[str] = mapped_column(
        ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_hash_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    section_path_snapshot: Mapped[str | None] = mapped_column(String(500), nullable=True)

    selection: Mapped[Selection] = relationship(back_populates="items")
