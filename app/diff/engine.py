"""Version diff engine.

Wraps the node matcher and enriches each non-UNCHANGED match with
human-readable evidence: text excerpts for additions/removals, a compact
unified word-diff for modifications, and from→to breadcrumbs for moves.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Any

from app.models.enums import ChangeType
from app.versioning.matcher import MatchableNode, MatchResult, match_nodes
from app.utils.text import truncate

_MAX_DIFF_LINES = 14


@dataclass(slots=True)
class ChangeRecord:
    """One reportable change ready for persistence."""

    change_type: ChangeType
    node_type: str
    old_id: str | None
    new_id: str | None
    section_path: str | None
    similarity: float | None
    detail: dict[str, Any]


@dataclass(slots=True)
class DiffResult:
    summary: dict[str, int]
    changes: list[ChangeRecord] = field(default_factory=list)
    match_result: MatchResult | None = None


def _word_diff(old_text: str, new_text: str) -> list[str]:
    """Compact unified diff over word tokens (max ``_MAX_DIFF_LINES``)."""
    diff = difflib.unified_diff(
        old_text.split(), new_text.split(), lineterm="", n=2,
        fromfile="old", tofile="new",
    )
    lines = [line for line in diff if not line.startswith(("---", "+++", "@@"))]
    grouped: list[str] = []
    for line in lines:
        tag, word = line[:1], line[1:]
        if grouped and grouped[-1][:1] == tag:
            grouped[-1] += " " + word
        else:
            grouped.append(tag + word)
    if len(grouped) > _MAX_DIFF_LINES:
        grouped = grouped[:_MAX_DIFF_LINES] + ["~ ..."]
    return grouped


def compute_diff(
    old_nodes: list[MatchableNode],
    new_nodes: list[MatchableNode],
    *,
    similarity_threshold: float = 0.55,
) -> DiffResult:
    """Compare two versions' nodes into a summary plus change records."""
    match_result = match_nodes(
        old_nodes, new_nodes, similarity_threshold=similarity_threshold
    )
    changes: list[ChangeRecord] = []
    for match in match_result.matches:
        if match.change_type is ChangeType.UNCHANGED:
            continue
        if match.note and match.note.endswith("_secondary"):
            continue  # sibling row of a reflow event; primary carries the diff
        old, new = match.old, match.new
        anchor = new or old
        assert anchor is not None
        detail: dict[str, Any] = {}
        if match.change_type is ChangeType.ADDED and new:
            detail["excerpt"] = truncate(new.text)
        elif match.change_type is ChangeType.REMOVED and old:
            detail["excerpt"] = truncate(old.text)
        elif match.change_type is ChangeType.MODIFIED and old and new:
            old_text, new_text = old.text, new.text
            if match.note == "reflow_merge" and match.merged_text:
                old_text = match.merged_text
            elif match.note == "reflow_split" and match.merged_text:
                new_text = match.merged_text
            detail["old_excerpt"] = truncate(old_text, 160)
            detail["new_excerpt"] = truncate(new_text, 160)
            detail["word_diff"] = _word_diff(old_text, new_text)
        elif match.change_type is ChangeType.MOVED and old and new:
            detail["from_section"] = old.section_path
            detail["to_section"] = new.section_path
            detail["excerpt"] = truncate(new.text, 160)
        if match.note:
            detail["note"] = match.note
        changes.append(
            ChangeRecord(
                change_type=match.change_type,
                node_type=anchor.node_type.value,
                old_id=old.id if old else None,
                new_id=new.id if new else None,
                section_path=anchor.section_path or None,
                similarity=match.similarity,
                detail=detail,
            )
        )
    summary = match_result.counts()
    for key in ("added", "removed", "modified", "moved", "unchanged"):
        summary.setdefault(key, 0)
    return DiffResult(summary=summary, changes=changes, match_result=match_result)
