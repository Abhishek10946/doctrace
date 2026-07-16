"""Generation service: selection → LLM → validated, traced test cases.

Duplicate-submission policy lives here (see :class:`app.models.Generation`
docstring for the rationale): identical inputs return the prior completed
generation with ``reused=True``; ``force=true`` deliberately re-runs.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import LLMOutputError
from app.core.logging import get_logger
from app.db.document_store import DocumentStore, generation_raw_key, table_key
from app.llm.generator import TestCaseGenerator
from app.llm.prompts import PROMPT_VERSION
from app.models import (
    Generation,
    GenerationStatus,
    Node,
    NodeType,
    Selection,
    TestCase,
    TestCaseStatus,
    TestCaseSourceNode,
)
from app.parser.tables import rows_as_markdown
from app.repositories.documents import DocumentRepository, VersionRepository
from app.repositories.generations import GenerationRepository
from app.repositories.nodes import NodeRepository
from app.repositories.selections import SelectionRepository
from app.repositories.test_cases import TestCaseRepository
from app.utils.ids import render_tc_key
from app.utils.text import truncate

logger = get_logger("services.generations")

_MAX_NODE_CHARS = 4000


class GenerationService:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        store: DocumentStore,
        generator: TestCaseGenerator,
    ) -> None:
        self.db = db
        self.settings = settings
        self.store = store
        self.generator = generator
        self.documents = DocumentRepository(db)
        self.versions = VersionRepository(db)
        self.nodes = NodeRepository(db)
        self.selections = SelectionRepository(db)
        self.generations = GenerationRepository(db)
        self.test_cases = TestCaseRepository(db)

    # --- public API -----------------------------------------------------------

    def generate_for_selection(
        self,
        selection_id: str,
        *,
        force: bool = False,
        min_cases: int = 3,
        max_cases: int = 5,
    ) -> tuple[Generation, bool]:
        """Run (or reuse) a generation for a selection.

        Returns ``(generation, reused)``.
        """
        selection = self.selections.get(selection_id)
        nodes = {
            n.id: n for n in self.nodes.by_ids([i.node_id for i in selection.items])
        }
        fingerprint = self._fingerprint(selection, min_cases, max_cases)

        if not force:
            existing = self.generations.by_fingerprint(selection.id, fingerprint)
            if existing is not None:
                logger.info(
                    "Reusing generation %s for selection %s (fingerprint hit)",
                    existing.id, selection.id,
                )
                return existing, True

        content = self._build_content(selection, nodes)
        generation = Generation(
            document_id=selection.document_id,
            version_id=selection.version_id,
            selection_id=selection.id,
            provider=self.generator.client.provider_name,
            model=self.generator.client.model,
            prompt_version=PROMPT_VERSION,
            params={"min_cases": min_cases, "max_cases": max_cases, "force": force},
            input_fingerprint=fingerprint,
            status=GenerationStatus.FAILED,  # flipped on success
        )

        try:
            outcome = self.generator.generate_for_selection(
                content,
                [item.node_id for item in selection.items],
                min_cases=min_cases,
                max_cases=max_cases,
            )
        except LLMOutputError as exc:
            generation.error = exc.message
            generation.attempts = self.settings.llm_repair_attempts + 1
            self.generations.add(generation)
            self.db.flush()
            logger.error(
                "Generation failed permanently for selection %s: %s",
                selection.id, exc.message,
            )
            exc.detail = {"generation_id": generation.id}
            raise

        generation.status = GenerationStatus.COMPLETED
        generation.produced_cases = len(outcome.drafts)
        generation.duration_ms = outcome.duration_ms
        generation.attempts = outcome.attempts
        self.generations.add(generation)

        document = self.documents.get(selection.document_id)
        sequences = self.documents.reserve_tc_sequences(
            document, len(outcome.drafts)
        )
        for sequence, draft in zip(sequences, outcome.drafts):
            case = TestCase(
                document_id=document.id,
                generation_id=generation.id,
                selection_id=selection.id,
                external_key=render_tc_key(sequence),
                sequence=sequence,
                origin_version_id=selection.version_id,
                title=draft.title,
                preconditions=draft.preconditions,
                steps=draft.steps,
                expected_result=draft.expected_result,
                priority=draft.priority,
                case_type=draft.case_type,
                status=TestCaseStatus.ACTIVE,
                checked_against_version_id=selection.version_id,
            )
            self.db.add(case)
            self.db.flush()
            for node_id in draft.source_node_ids:
                node = nodes.get(node_id)
                self.db.add(
                    TestCaseSourceNode(
                        test_case_id=case.id,
                        node_id=node_id,
                        content_hash_snapshot=(
                            node.content_hash if node else ""
                        ),
                        section_path_snapshot=(
                            self._section_path(node) if node else None
                        ),
                        excerpt=truncate(node.text, 240) if node else None,
                    )
                )
        self.db.flush()

        raw_key = generation_raw_key(generation.id)
        self.store.put(
            raw_key,
            {
                "generation_id": generation.id,
                "selection_id": selection.id,
                "prompt_version": PROMPT_VERSION,
                "warnings": outcome.warnings,
                "exchanges": outcome.exchanges,
            },
        )
        generation.raw_store_key = raw_key
        self.db.flush()
        logger.info(
            "Generation %s completed: %d cases for selection %r",
            generation.id, generation.produced_cases, selection.name,
        )
        return generation, False

    # --- internals -------------------------------------------------------------

    def _fingerprint(
        self, selection: Selection, min_cases: int, max_cases: int
    ) -> str:
        """Hash of everything that determines the LLM input."""
        material = json.dumps(
            {
                "content_hashes": sorted(
                    item.content_hash_snapshot for item in selection.items
                ),
                "prompt_version": PROMPT_VERSION,
                "provider": self.generator.client.provider_name,
                "model": self.generator.client.model,
                "min_cases": min_cases,
                "max_cases": max_cases,
            },
            sort_keys=True,
        )
        return hashlib.sha256(material.encode()).hexdigest()

    def _build_content(self, selection: Selection, nodes: dict[str, Node]) -> str:
        """Marker-delimited combined content, tables rendered as markdown."""
        blocks: list[str] = []
        for item in selection.items:
            node = nodes.get(item.node_id)
            if node is None:  # pinned node hard-deleted: defensive
                continue
            body = node.text
            if NodeType(node.node_type) is NodeType.TABLE:
                payload = self.store.get(table_key(node.version_id, node.id))
                if payload and payload.get("rows"):
                    body = rows_as_markdown(payload["rows"])
            crumb = item.section_path_snapshot or ""
            blocks.append(
                f"[NODE:{node.id}]\n"
                + (f"(Section: {crumb})\n" if crumb else "")
                + truncate(body, _MAX_NODE_CHARS)
            )
        return "\n\n".join(blocks)

    @staticmethod
    def _section_path(node: Node) -> str | None:
        from app.services.adapters import section_path_of

        return section_path_of(node) or None
