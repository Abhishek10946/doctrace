"""Irregularity tests against the REAL CT-200 manual (assignment-required).

These target the specific structural traps in the provided document; each
asserts a property that a "clean-looking but wrong" parser would violate.
Assertions run on the parsed draft tree (parent links are structural, so we
track parent during a walk rather than relying on persisted IDs).
"""

from __future__ import annotations

from app.models.enums import NodeType
from tests.conftest import REAL_V1, requires_real_pdf


def _with_parents(parsed):
    """Yield (node, parent) pairs over the whole draft forest."""
    pairs = []

    def walk(node, parent):
        pairs.append((node, parent))
        for child in node.children:
            walk(child, node)

    for root in parsed.roots:
        walk(root, None)
    return pairs


def _by_label(parsed):
    return {n.label: (n, p) for n, p in _with_parents(parsed) if n.label}


@requires_real_pdf
def test_duplicate_error_codes_heading_distinct_nodes_and_parents(parser):
    """"Error Codes" appears under 4.2 AND 7.1 — two nodes, two parents."""
    parsed = parser.parse(REAL_V1)
    labels = _by_label(parsed)
    assert "4.2" in labels and "7.1" in labels
    (n42, p42), (n71, p71) = labels["4.2"], labels["7.1"]
    assert "Error Codes" in n42.text and "Error Codes" in n71.text
    assert n42 is not n71
    assert p42 is not None and p42.label == "4"
    assert p71 is not None and p71.label == "7"


@requires_real_pdf
def test_out_of_order_3_4_before_3_3_preserved_under_section_3(parser):
    """§3.4 physically precedes §3.3 in the source; both parent to §3."""
    parsed = parser.parse(REAL_V1)
    ordered = [n.label for n, _ in _with_parents(parsed)
               if n.label and n.label.startswith("3.")]
    assert "3.4" in ordered and "3.3" in ordered
    assert ordered.index("3.4") < ordered.index("3.3")
    labels = _by_label(parsed)
    assert labels["3.4"][1].label == "3"
    assert labels["3.3"][1].label == "3"


@requires_real_pdf
def test_level_skip_2_1_1_1_parents_under_2_1(parser):
    """§2.1.1.1 skips 2.1.1 entirely; it must still hang under §2.1."""
    parsed = parser.parse(REAL_V1)
    labels = _by_label(parsed)
    assert "2.1.1.1" in labels
    assert "2.1" in labels
    assert "2.1.1" not in labels
    assert labels["2.1.1.1"][1].label == "2.1"


@requires_real_pdf
def test_numbered_classification_list_not_promoted_to_headings(parser):
    """The classification list (1..5) must stay a LIST, not become headings."""
    parsed = parser.parse(REAL_V1)
    nodes = [n for n, _ in _with_parents(parsed)]
    list_nodes = [n for n in nodes if n.type is NodeType.LIST]
    assert list_nodes, "classification list should be detected as a list"
    # The list text carries the five classification lines.
    joined = "\n".join(n.text for n in list_nodes)
    for keyword in ("Normal", "Elevated", "Hypertension", "Crisis"):
        assert keyword in joined
    heading_labels = [
        n.label for n in nodes if n.type in NodeType.heading_types() and n.label
    ]
    # Sections 1..8 legitimately carry integer labels; the trap is that the
    # classification list must NOT inflate them into duplicates. Each integer
    # section label appears exactly once (no "1" from both §1 and list item 1).
    for section in ("1", "2", "3", "4", "5"):
        assert heading_labels.count(section) == 1


@requires_real_pdf
def test_multiline_title_merged_into_single_node(parser):
    """The 3-line wrapped title becomes one TITLE node."""
    parsed = parser.parse(REAL_V1)
    assert parsed.title is not None
    assert "CardioTrack CT-200" in parsed.title
    assert "User Manual" in parsed.title
    titles = [n for n, _ in _with_parents(parsed) if n.type is NodeType.TITLE]
    assert len(titles) == 1


@requires_real_pdf
def test_single_root_and_expected_node_mix(parser):
    """Sanity: exactly one root (the title) and the expected counts."""
    parsed = parser.parse(REAL_V1)
    assert len(parsed.roots) == 1
    counts: dict[str, int] = {}
    for node, _ in _with_parents(parsed):
        counts[node.type.value] = counts.get(node.type.value, 0) + 1
    assert counts["title"] == 1
    assert counts["section"] == 8
    assert counts["table"] == 2
    assert counts["list"] == 1
