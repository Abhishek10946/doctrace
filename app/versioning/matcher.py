"""Cross-version node matching.

Given the node sets of two versions, produce a correspondence classifying
every node as UNCHANGED, MOVED, MODIFIED, ADDED, or REMOVED:

1. Exact stage — identical ``content_hash`` pairs (order-preserving for
   duplicates). Same section context ⇒ UNCHANGED; different ⇒ MOVED.
2. Fuzzy stage — remaining same-type nodes are paired greedily by text
   similarity (``difflib.SequenceMatcher``) above a threshold ⇒ MODIFIED.
   Candidates sharing a section breadcrumb or numbering label are boosted
   so a lightly edited step matches its true counterpart.
3. Leftovers — old-only ⇒ REMOVED, new-only ⇒ ADDED.

Complexity is bounded by bucketing fuzzy candidates per node type and
comparing only text of comparable length.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from app.models.enums import ChangeType, NodeType
from app.utils.text import normalize_for_hash


@dataclass(slots=True)
class MatchableNode:
    """Storage-agnostic view of a node used by the matcher."""

    id: str
    node_type: NodeType
    content_hash: str
    text: str
    label: str | None = None
    section_path: str = ""  # breadcrumb of ancestor headings
    seq: int = 0  # document order, used for reflow adjacency

    @property
    def norm_text(self) -> str:
        return normalize_for_hash(self.text)


@dataclass(slots=True)
class NodeMatch:
    """One matched (or unmatched) node pair with its classification."""

    change_type: ChangeType
    old: MatchableNode | None = None
    new: MatchableNode | None = None
    similarity: float | None = None
    note: str | None = None  # e.g. reflow merge/split annotations
    #: For reflow matches: the concatenated text of the two-node side,
    #: letting the diff engine show an honest whole-vs-whole comparison.
    merged_text: str | None = None


@dataclass(slots=True)
class MatchResult:
    matches: list[NodeMatch] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = defaultdict(int)
        for match in self.matches:
            if match.note and match.note.endswith("_secondary"):
                continue  # sibling rows of one logical reflow event
            out[match.change_type.value] += 1
        return dict(out)


_LENGTH_RATIO_GATE = 0.45
_CONTEXT_BONUS = 0.08
_MATCHABLE_TYPES = {
    NodeType.TITLE, NodeType.SECTION, NodeType.SUBSECTION, NodeType.PARAGRAPH,
    NodeType.LIST, NodeType.TABLE, NodeType.CAPTION, NodeType.FIGURE,
}


def _similarity(a: MatchableNode, b: MatchableNode) -> float:
    ta, tb = a.norm_text, b.norm_text
    if not ta or not tb:
        return 1.0 if ta == tb else 0.0
    shorter, longer = sorted((len(ta), len(tb)))
    if shorter / longer < _LENGTH_RATIO_GATE:
        return 0.0
    score = SequenceMatcher(None, ta, tb, autojunk=False).ratio()
    if a.section_path and a.section_path == b.section_path:
        score = min(1.0, score + _CONTEXT_BONUS)
    if a.label and a.label == b.label:
        score = min(1.0, score + _CONTEXT_BONUS)
    return score


def match_nodes(
    old_nodes: list[MatchableNode],
    new_nodes: list[MatchableNode],
    *,
    similarity_threshold: float = 0.55,
) -> MatchResult:
    """Match two node sets and classify every node.

    ``LIST_ITEM`` granularity is intentionally excluded: lists are matched
    as whole units (their text is the joined items), which keeps diffs
    readable and traceability stable.
    """
    result = MatchResult()
    old_pool = [n for n in old_nodes if n.node_type in _MATCHABLE_TYPES]
    new_pool = [n for n in new_nodes if n.node_type in _MATCHABLE_TYPES]

    # --- Stage 1: exact content-hash matches ------------------------------
    new_by_hash: dict[str, list[MatchableNode]] = defaultdict(list)
    for node in new_pool:
        new_by_hash[node.content_hash].append(node)

    unmatched_old: list[MatchableNode] = []
    matched_new_ids: set[str] = set()
    for old in old_pool:
        bucket = new_by_hash.get(old.content_hash)
        if bucket:
            new = bucket.pop(0)
            matched_new_ids.add(new.id)
            moved = old.section_path != new.section_path
            result.matches.append(
                NodeMatch(
                    change_type=ChangeType.MOVED if moved else ChangeType.UNCHANGED,
                    old=old, new=new, similarity=1.0,
                )
            )
        else:
            unmatched_old.append(old)
    unmatched_new = [n for n in new_pool if n.id not in matched_new_ids]

    # --- Stage 2: paragraph reflow (split/merge across page breaks) ----------
    # Pagination shifts between versions can split one logical paragraph
    # into two nodes (or vice versa) with identical prose. Detected BEFORE
    # fuzzy matching, otherwise the fuzzy stage pairs the whole with one
    # fragment and strands the other as a false ADDED/REMOVED — which would
    # falsely invalidate test cases traced to untouched content.
    unmatched_old, unmatched_new = _reflow_stage(
        result, unmatched_old, unmatched_new, similarity_threshold
    )

    # --- Stage 3: fuzzy matching within node type ----------------------------
    new_by_type: dict[NodeType, list[MatchableNode]] = defaultdict(list)
    for node in unmatched_new:
        new_by_type[node.node_type].append(node)

    still_old: list[MatchableNode] = []
    for old in unmatched_old:
        candidates = new_by_type.get(old.node_type, [])
        best_idx, best_score = -1, 0.0
        for idx, cand in enumerate(candidates):
            score = _similarity(old, cand)
            if score > best_score:
                best_idx, best_score = idx, score
        if best_idx >= 0 and best_score >= similarity_threshold:
            new = candidates.pop(best_idx)
            result.matches.append(
                NodeMatch(
                    change_type=ChangeType.MODIFIED,
                    old=old, new=new, similarity=round(best_score, 4),
                )
            )
        else:
            still_old.append(old)

    # --- Stage 4: leftovers -------------------------------------------------
    for old in still_old:
        result.matches.append(NodeMatch(change_type=ChangeType.REMOVED, old=old))
    for bucket in new_by_type.values():
        for new in bucket:
            result.matches.append(NodeMatch(change_type=ChangeType.ADDED, new=new))
    return result


def _adjacent_pairs(nodes: list[MatchableNode]) -> list[tuple[MatchableNode, MatchableNode]]:
    """Same-section paragraph pairs adjacent in document order."""
    ordered = sorted(nodes, key=lambda n: n.seq)
    return [
        (a, b)
        for a, b in zip(ordered, ordered[1:])
        if a.section_path == b.section_path and 0 < b.seq - a.seq <= 3
    ]


def _reflow_stage(
    result: MatchResult,
    old_pool: list[MatchableNode],
    new_pool: list[MatchableNode],
    threshold: float,
) -> tuple[list[MatchableNode], list[MatchableNode]]:
    """Detect one↔two paragraph reflow; mutate ``result`` with matches.

    Emission model: each reflow event produces one *primary* match carrying
    the verdict and a whole-vs-whole ``merged_text`` for honest diff
    rendering, plus one *secondary* match (note ``*_secondary``) so both
    physical nodes map somewhere — secondaries are excluded from summary
    counts and change listings but included in node-transition maps used by
    staleness resolution.

    Only PARAGRAPH nodes participate: headings/tables/lists never reflow
    this way, and constraining the search keeps it O(pairs × candidates)
    over what are already small leftover sets.
    """
    old_paras = [n for n in old_pool if n.node_type is NodeType.PARAGRAPH]
    new_paras = [n for n in new_pool if n.node_type is NodeType.PARAGRAPH]
    consumed_old: set[str] = set()
    consumed_new: set[str] = set()

    # Merge: two consecutive old paragraphs became one new paragraph.
    for a, b in _adjacent_pairs(old_paras):
        if a.id in consumed_old or b.id in consumed_old:
            continue
        concat_raw = f"{a.text} {b.text}"
        concat = normalize_for_hash(concat_raw)
        for new in new_paras:
            if new.id in consumed_new or new.section_path != a.section_path:
                continue
            if concat == new.norm_text:
                verdict, sim = ChangeType.UNCHANGED, 1.0
            else:
                sim = SequenceMatcher(None, concat, new.norm_text, autojunk=False).ratio()
                if sim < threshold:
                    continue
                verdict = ChangeType.MODIFIED
            result.matches.append(
                NodeMatch(
                    change_type=verdict, old=a, new=new,
                    similarity=round(sim, 4), note="reflow_merge",
                    merged_text=concat_raw,
                )
            )
            result.matches.append(
                NodeMatch(
                    change_type=verdict, old=b, new=new,
                    similarity=round(sim, 4), note="reflow_merge_secondary",
                )
            )
            consumed_old.update((a.id, b.id))
            consumed_new.add(new.id)
            break

    # Split: one old paragraph became two consecutive new paragraphs.
    for a, b in _adjacent_pairs([n for n in new_paras if n.id not in consumed_new]):
        if a.id in consumed_new or b.id in consumed_new:
            continue
        concat_raw = f"{a.text} {b.text}"
        concat = normalize_for_hash(concat_raw)
        for old in old_paras:
            if old.id in consumed_old or old.section_path != a.section_path:
                continue
            if concat == old.norm_text:
                verdict, sim = ChangeType.UNCHANGED, 1.0
            else:
                sim = SequenceMatcher(None, old.norm_text, concat, autojunk=False).ratio()
                if sim < threshold:
                    continue
                verdict = ChangeType.MODIFIED
            result.matches.append(
                NodeMatch(
                    change_type=verdict, old=old, new=a,
                    similarity=round(sim, 4), note="reflow_split",
                    merged_text=concat_raw,
                )
            )
            result.matches.append(
                NodeMatch(
                    change_type=verdict, new=b,
                    similarity=round(sim, 4), note="reflow_split_secondary",
                )
            )
            consumed_old.add(old.id)
            consumed_new.update((a.id, b.id))
            break

    remaining_old = [n for n in old_pool if n.id not in consumed_old]
    remaining_new = [n for n in new_pool if n.id not in consumed_new]
    return remaining_old, remaining_new
