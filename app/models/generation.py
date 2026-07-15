"""Generation ORM model — an auditable record of one LLM generation run.

Duplicate-submission policy: ``input_fingerprint`` hashes everything that
determines the LLM input — the selection's node content hashes (order-
independent), prompt version, provider, model, and request params. A repeat
POST with an unchanged fingerprint returns the existing completed
generation (``reused`` in the API) instead of burning tokens; ``force=true``
deliberately re-runs and records a new immutable Generation, preserving the
audit trail. Rationale: generation inputs are fully deterministic thanks to
version-pinning, so a silent duplicate is almost always an accidental
double-submit — but regeneration after a prompt/model change is legitimate
and must stay possible.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import GenerationStatus
from app.utils.ids import new_id


class Generation(TimestampMixin, Base):
    __tablename__ = "generations"
    __table_args__ = (
        Index("ix_generation_fingerprint", "selection_id", "input_fingerprint"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version_id: Mapped[str] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    selection_id: Mapped[str] = mapped_column(
        ForeignKey("selections.id", ondelete="CASCADE"), index=True, nullable=False
    )

    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(10), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    status: Mapped[GenerationStatus] = mapped_column(String(12), nullable=False)
    produced_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Document-store key holding the raw prompt/response exchanges.
    raw_store_key: Mapped[str | None] = mapped_column(String(200), nullable=True)

    test_cases: Mapped[list["TestCase"]] = relationship(  # noqa: F821
        back_populates="generation", cascade="all, delete-orphan"
    )
