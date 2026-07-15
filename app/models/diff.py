"""VersionDiff and Change ORM models — persisted comparison results."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import ChangeType, NodeType
from app.utils.ids import new_id


class VersionDiff(TimestampMixin, Base):
    """A computed structural comparison between two versions of a document."""

    __tablename__ = "version_diffs"
    __table_args__ = (
        UniqueConstraint("from_version_id", "to_version_id", name="uq_diff_pair"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    from_version_id: Mapped[str] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False
    )
    to_version_id: Mapped[str] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False
    )
    #: Aggregate counters: {"added": n, "removed": n, "modified": n, ...}.
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    changes: Mapped[list["Change"]] = relationship(
        back_populates="diff", cascade="all, delete-orphan"
    )


class Change(Base):
    """A single node-level change within a :class:`VersionDiff`.

    ``unchanged`` matches are aggregated in the diff summary only; a row is
    stored for every added / removed / modified / moved node.
    """

    __tablename__ = "changes"
    __table_args__ = (Index("ix_changes_diff_type", "diff_id", "change_type"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    diff_id: Mapped[str] = mapped_column(
        ForeignKey("version_diffs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    change_type: Mapped[ChangeType] = mapped_column(String(12), nullable=False)
    node_type: Mapped[NodeType] = mapped_column(String(20), nullable=False)
    old_node_id: Mapped[str | None] = mapped_column(
        ForeignKey("nodes.id", ondelete="SET NULL"), index=True, nullable=True
    )
    new_node_id: Mapped[str | None] = mapped_column(
        ForeignKey("nodes.id", ondelete="SET NULL"), index=True, nullable=True
    )
    #: Breadcrumb of the node in the *new* version (old for removals).
    section_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    similarity: Mapped[float | None] = mapped_column(Float, nullable=True)
    #: Human-readable evidence: text excerpts / unified diff snippet / move info.
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    diff: Mapped[VersionDiff] = relationship(back_populates="changes")
