"""Selection engine: scores nodes for QA test-case worthiness.

Not every node deserves a test case — headings are context, decorative
figures are noise. The engine assigns each candidate a score from a
transparent, tunable rubric and returns the ranked shortlist with the
reasons behind every score, so generation runs are explainable.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.models.enums import ListKind, NodeType
from app.utils.text import contains_requirement_language

_TYPE_BASE_SCORES: dict[NodeType, float] = {
    NodeType.LIST: 0.60,
    NodeType.TABLE: 0.75,
    NodeType.PARAGRAPH: 0.30,
    NodeType.CAPTION: 0.10,
    NodeType.FIGURE: 0.05,
    NodeType.LIST_ITEM: 0.0,
    NodeType.TITLE: 0.0,
    NodeType.SECTION: 0.0,
    NodeType.SUBSECTION: 0.0,
}

_PROCEDURE_BONUS = 0.30          # numbered lists are usually procedures
_REQUIREMENT_BONUS = 0.30        # must/shall/warning... language
_SECTION_KEYWORDS = (
    "operation", "operating", "installation", "install", "maintenance",
    "safety", "troubleshooting", "configuration", "setup", "calibration",
    "procedure", "specifications",
)
_SECTION_BONUS = 0.15
_SHORT_TEXT_CHARS = 40
_SHORT_TEXT_FACTOR = 0.3


@dataclass(slots=True)
class SelectableNode:
    """Storage-agnostic node view consumed by the selection engine."""

    id: str
    node_type: NodeType
    text: str
    section_path: str = ""
    list_kind: ListKind | None = None
    n_items: int = 0


@dataclass(slots=True)
class SelectionCandidate:
    node: SelectableNode
    score: float
    reasons: list[str] = field(default_factory=list)


class SelectionEngine:
    """Scores and ranks nodes for test-case generation."""

    def __init__(self, *, min_score: float, max_nodes: int) -> None:
        self.min_score = min_score
        self.max_nodes = max_nodes

    def score(self, node: SelectableNode) -> SelectionCandidate:
        """Score a single node with a reason trail."""
        reasons: list[str] = []
        score = _TYPE_BASE_SCORES.get(node.node_type, 0.0)
        if score:
            reasons.append(f"base[{node.node_type.value}]={score:.2f}")

        if node.node_type is NodeType.LIST and node.list_kind is ListKind.NUMBERED:
            score += _PROCEDURE_BONUS
            reasons.append(f"numbered_procedure+{_PROCEDURE_BONUS:.2f}")

        if contains_requirement_language(node.text):
            score += _REQUIREMENT_BONUS
            reasons.append(f"requirement_language+{_REQUIREMENT_BONUS:.2f}")

        section = node.section_path.lower()
        if any(keyword in section for keyword in _SECTION_KEYWORDS):
            score += _SECTION_BONUS
            reasons.append(f"actionable_section+{_SECTION_BONUS:.2f}")

        if len(node.text.strip()) < _SHORT_TEXT_CHARS:
            score *= _SHORT_TEXT_FACTOR
            reasons.append(f"short_text*{_SHORT_TEXT_FACTOR}")

        return SelectionCandidate(node=node, score=round(min(score, 1.0), 4), reasons=reasons)

    def select(
        self,
        nodes: list[SelectableNode],
        *,
        min_score: float | None = None,
        max_nodes: int | None = None,
    ) -> list[SelectionCandidate]:
        """Rank all nodes and return those clearing the score bar."""
        threshold = self.min_score if min_score is None else min_score
        limit = self.max_nodes if max_nodes is None else max_nodes
        candidates = [self.score(node) for node in nodes]
        selected = [c for c in candidates if c.score >= threshold]
        selected.sort(key=lambda c: (-c.score, c.node.section_path, c.node.id))
        return selected[: max(0, limit)]
