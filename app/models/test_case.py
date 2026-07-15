"""TestCase ORM model — generated QA cases traced to selection + source nodes.

Traceability model (aligned with the assignment):
  * A case belongs to a :class:`Generation`, which belongs to a
    :class:`Selection`, which is version-pinned by construction — so every
    case permanently resolves to the exact node text it was generated from.
  * ``source_nodes`` (link rows) record which of the selection's nodes the
    LLM attributed this specific case to, each with a frozen content-hash
    and breadcrumb snapshot.
  * ``status``/``stale_reason`` are a *materialised* staleness flag updated
    when newer versions are ingested (cheap hash-presence check). The
    authoritative, explainable verdict is computed at retrieval time by the
    staleness service, which walks the stored diff chain.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import TestCasePriority, TestCaseStatus, TestCaseType
from app.models.generation import Generation
from app.utils.ids import new_id


class TestCase(TimestampMixin, Base):
    __tablename__ = "test_cases"
    __table_args__ = (
        UniqueConstraint("document_id", "external_key", name="uq_tc_external_key"),
        Index("ix_tc_doc_status", "document_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    generation_id: Mapped[str] = mapped_column(
        ForeignKey("generations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    selection_id: Mapped[str] = mapped_column(
        ForeignKey("selections.id", ondelete="CASCADE"), index=True, nullable=False
    )
    external_key: Mapped[str] = mapped_column(String(20), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)

    #: Version the selection (and therefore this case) was generated against.
    origin_version_id: Mapped[str] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # --- content ------------------------------------------------------------
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    preconditions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    steps: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    expected_result: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[TestCasePriority] = mapped_column(String(10), nullable=False)
    case_type: Mapped[TestCaseType] = mapped_column(String(15), nullable=False)

    # --- lifecycle (materialised staleness flag) ------------------------------
    status: Mapped[TestCaseStatus] = mapped_column(
        String(10), nullable=False, default=TestCaseStatus.ACTIVE, index=True
    )
    stale_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Version the materialised flag was last evaluated against.
    checked_against_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("document_versions.id", ondelete="SET NULL"), nullable=True
    )
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    generation: Mapped[Generation] = relationship(back_populates="test_cases")
    source_nodes: Mapped[list["TestCaseSourceNode"]] = relationship(
        back_populates="test_case", cascade="all, delete-orphan"
    )


class TestCaseSourceNode(Base):
    """Link row: one source node a test case was generated from.

    Kept as a real table (not a JSON array) so "fetch test cases by node ID"
    is a plain indexed join, and each link carries its own frozen snapshot.
    """

    __tablename__ = "test_case_source_nodes"
    __table_args__ = (
        UniqueConstraint("test_case_id", "node_id", name="uq_tcsn_pair"),
        Index("ix_tcsn_node", "node_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    test_case_id: Mapped[str] = mapped_column(
        ForeignKey("test_cases.id", ondelete="CASCADE"), index=True, nullable=False
    )
    node_id: Mapped[str] = mapped_column(
        ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    content_hash_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    section_path_snapshot: Mapped[str | None] = mapped_column(String(500), nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)

    test_case: Mapped[TestCase] = relationship(back_populates="source_nodes")
