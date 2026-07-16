"""Matcher unit tests: exact, fuzzy, and the reflow split/merge stage."""

from __future__ import annotations

from app.models.enums import ChangeType, NodeType
from app.versioning.hasher import node_content_hash
from app.versioning.matcher import MatchableNode, match_nodes


def mk(nid, text, *, ntype=NodeType.PARAGRAPH, label=None, section="S", seq=0):
    return MatchableNode(
        id=nid, node_type=ntype, content_hash=node_content_hash(ntype, text),
        text=text, label=label, section_path=section, seq=seq,
    )


def _verdict(result, old_id):
    for m in result.matches:
        if m.old and m.old.id == old_id and not (
            m.note and m.note.endswith("_secondary")
        ):
            return m
    return None


def test_exact_hash_unchanged():
    old = [mk("a", "identical text", seq=1)]
    new = [mk("A", "identical text", seq=1)]
    result = match_nodes(old, new)
    m = _verdict(result, "a")
    assert m.change_type is ChangeType.UNCHANGED
    assert m.new.id == "A"


def test_fuzzy_modified():
    old = [mk("a", "inflates in 40 mmHg increments up to maximum", seq=1)]
    new = [mk("A", "inflates in 30 mmHg increments up to maximum", seq=1)]
    result = match_nodes(old, new)
    m = _verdict(result, "a")
    assert m.change_type is ChangeType.MODIFIED
    assert m.similarity >= 0.9  # near-identical; MODIFIED not UNCHANGED


def test_added_and_removed():
    old = [mk("a", "totally unrelated alpha content here", seq=1)]
    new = [mk("A", "completely different beta material now", seq=1)]
    result = match_nodes(old, new)
    types = {m.change_type for m in result.matches}
    assert ChangeType.ADDED in types
    assert ChangeType.REMOVED in types


def test_reflow_split_one_old_to_two_new_unchanged():
    """One paragraph split across a page break must NOT show as add+remove."""
    whole = ("Deflation occurs in controlled steps of approximately 3 mmHg "
             "to capture oscillometric pulse data for the reading algorithm.")
    part1 = "Deflation occurs in controlled steps of approximately 3 mmHg"
    part2 = "to capture oscillometric pulse data for the reading algorithm."
    old = [mk("whole", whole, seq=1)]
    new = [mk("p1", part1, seq=1), mk("p2", part2, seq=2)]
    result = match_nodes(old, new)
    counts = result.counts()
    assert counts.get("added", 0) == 0
    assert counts.get("removed", 0) == 0
    m = _verdict(result, "whole")
    assert m.change_type is ChangeType.UNCHANGED
    assert m.note == "reflow_split"


def test_reflow_merge_two_old_to_one_new():
    part1 = "The device inflates the cuff to an initial target of 180 mmHg."
    part2 = "If the pulse is not detected the device inflates further."
    whole = part1 + " " + part2
    old = [mk("o1", part1, seq=1), mk("o2", part2, seq=2)]
    new = [mk("merged", whole, seq=1)]
    result = match_nodes(old, new)
    counts = result.counts()
    assert counts.get("added", 0) == 0
    assert counts.get("removed", 0) == 0
    m = _verdict(result, "o1")
    assert m.change_type is ChangeType.UNCHANGED
    assert m.note == "reflow_merge"


def test_moved_by_section_change():
    old = [mk("a", "same paragraph body kept intact", section="A", seq=1)]
    new = [mk("A", "same paragraph body kept intact", section="B", seq=1)]
    result = match_nodes(old, new)
    m = _verdict(result, "a")
    assert m.change_type in (ChangeType.MOVED, ChangeType.UNCHANGED)
