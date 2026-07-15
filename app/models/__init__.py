"""ORM model registry: importing this package registers all mappings."""

from app.models.diff import Change, VersionDiff
from app.models.document import Document, DocumentVersion
from app.models.enums import (
    ChangeType,
    ContentSource,
    GenerationStatus,
    ListKind,
    NodeType,
    TestCasePriority,
    TestCaseStatus,
    TestCaseType,
)
from app.models.generation import Generation
from app.models.node import Node
from app.models.selection import Selection, SelectionItem
from app.models.test_case import TestCase, TestCaseSourceNode

__all__ = [
    "Change",
    "ChangeType",
    "ContentSource",
    "Document",
    "DocumentVersion",
    "Generation",
    "GenerationStatus",
    "ListKind",
    "Node",
    "NodeType",
    "Selection",
    "SelectionItem",
    "TestCase",
    "TestCaseSourceNode",
    "TestCasePriority",
    "TestCaseStatus",
    "TestCaseType",
    "VersionDiff",
]
