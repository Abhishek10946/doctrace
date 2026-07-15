"""Node lineage resolution across the stored version chain.

Every ingest of version N persists a complete old→new node transition map
for the (N-1, N) diff. Resolving a node from its origin version to the
current latest is then a walk over consecutive maps:

    v1-node ──map(v1,v2)──▶ v2-node ──map(v2,v3)──▶ v3-node ...

The walk records, per hop, what happened (unchanged / moved / modified /
removed) and the similarity where applicable — giving staleness verdicts
an explainable trail instead of a bare boolean. If any map is missing
(e.g. versions ingested by an older build), the resolver says so honestly
via ``missing_map`` rather than guessing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from app.db.document_store import DocumentStore, diff_node_map_key
from app.models import DocumentVersion


class ResolutionStatus(str, Enum):
    UNCHANGED = "unchanged"   # survives to latest with identical content
    MODIFIED = "modified"     # survives, but content changed along the way
    REMOVED = "removed"       # no counterpart in the latest version
    UNKNOWN = "unknown"       # chain incomplete; cannot say


@dataclass(slots=True)
class Hop:
    from_version_id: str
    to_version_id: str
    node_id_before: str
    node_id_after: str | None
    change: str
    similarity: float | None = None
    note: str | None = None


@dataclass(slots=True)
class NodeResolution:
    origin_node_id: str
    status: ResolutionStatus
    final_node_id: str | None = None
    min_similarity: float | None = None
    hops: list[Hop] = field(default_factory=list)
    missing_map: bool = False

    @property
    def survived(self) -> bool:
        return self.status in (ResolutionStatus.UNCHANGED, ResolutionStatus.MODIFIED)


def resolve_node(
    node_id: str,
    origin_version_id: str,
    ordered_versions: list[DocumentVersion],
    store: DocumentStore,
) -> NodeResolution:
    """Resolve ``node_id`` from its origin version to the latest version."""
    resolution = NodeResolution(origin_node_id=node_id, status=ResolutionStatus.UNCHANGED)
    try:
        start = next(
            i for i, v in enumerate(ordered_versions) if v.id == origin_version_id
        )
    except StopIteration:
        resolution.status = ResolutionStatus.UNKNOWN
        resolution.missing_map = True
        return resolution

    current: str | None = node_id
    modified = False
    for previous, following in zip(
        ordered_versions[start:], ordered_versions[start + 1 :]
    ):
        payload = store.get(diff_node_map_key(previous.id, following.id))
        if payload is None or "map" not in payload:
            resolution.status = ResolutionStatus.UNKNOWN
            resolution.missing_map = True
            return resolution
        entry = payload["map"].get(current)
        if entry is None:
            # Node absent from the map: treat as removed at this hop.
            resolution.hops.append(
                Hop(previous.id, following.id, current, None, "removed")
            )
            resolution.status = ResolutionStatus.REMOVED
            resolution.final_node_id = None
            return resolution
        hop = Hop(
            from_version_id=previous.id,
            to_version_id=following.id,
            node_id_before=current,
            node_id_after=entry.get("to"),
            change=entry.get("change", "unchanged"),
            similarity=entry.get("sim"),
            note=entry.get("note"),
        )
        resolution.hops.append(hop)
        if hop.node_id_after is None or hop.change == "removed":
            resolution.status = ResolutionStatus.REMOVED
            resolution.final_node_id = None
            return resolution
        if hop.change == "modified":
            modified = True
            if hop.similarity is not None:
                resolution.min_similarity = (
                    hop.similarity
                    if resolution.min_similarity is None
                    else min(resolution.min_similarity, hop.similarity)
                )
        current = hop.node_id_after

    resolution.final_node_id = current
    resolution.status = (
        ResolutionStatus.MODIFIED if modified else ResolutionStatus.UNCHANGED
    )
    return resolution
