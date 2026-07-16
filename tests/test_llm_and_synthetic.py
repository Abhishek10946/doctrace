"""LLM repair-loop behaviour and synthetic-PDF parsing (no real data needed)."""

from __future__ import annotations

import json

import pytest

from app.core.config import get_settings
from app.core.exceptions import LLMOutputError
from app.llm.client import LLMResponse
from app.llm.generator import TestCaseGenerator as _Generator


class _ScriptedClient:
    """Returns a queued sequence of raw strings, one per complete() call."""

    provider_name = "scripted"
    model = "scripted-1"

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def complete(self, system: str, user: str) -> LLMResponse:
        self.calls += 1
        payload = self._responses.pop(0)
        return LLMResponse(text=payload, model=self.model)


_GOOD = json.dumps([
    {"title": "Verify overpressure deflation timing",
     "preconditions": [], "steps": ["Raise pressure", "Observe"],
     "expected_result": "Vents within 2s", "priority": "high",
     "case_type": "safety", "source_node_ids": ["n1"]},
    {"title": "Reject motion artifact reading",
     "preconditions": [], "steps": ["Move during read"],
     "expected_result": "Displays E2", "priority": "medium",
     "case_type": "negative", "source_node_ids": ["n1"]},
    {"title": "Confirm low battery abort",
     "preconditions": [], "steps": ["Deplete battery"],
     "expected_result": "Displays E4", "priority": "low",
     "case_type": "functional", "source_node_ids": ["n2"]},
])


def test_generator_happy_path(settings):
    gen = _Generator(_ScriptedClient([_GOOD]), get_settings())
    outcome = gen.generate_for_selection("[NODE:n1] a\n\n[NODE:n2] b", ["n1", "n2"])
    assert len(outcome.drafts) == 3
    assert outcome.attempts == 1


def test_generator_repairs_malformed_then_succeeds(settings):
    client = _ScriptedClient(["not json at all", _GOOD])
    gen = _Generator(client, get_settings())
    outcome = gen.generate_for_selection("[NODE:n1] a", ["n1", "n2"])
    assert len(outcome.drafts) == 3
    assert client.calls == 2
    assert any("repaired" in w for w in outcome.warnings)


def test_generator_raises_when_repair_also_fails(settings):
    client = _ScriptedClient(["garbage", "still garbage"])
    gen = _Generator(client, get_settings())
    with pytest.raises(LLMOutputError):
        gen.generate_for_selection("[NODE:n1] a", ["n1"])


def test_mock_client_emits_valid_marked_output():
    from app.llm.mock_client import MockLLMClient
    from app.llm.output_parser import parse_test_cases

    resp = MockLLMClient().complete("sys", "[NODE:abc] text\n\n[NODE:def] more")
    drafts = parse_test_cases(resp.text)
    assert 3 <= len(drafts) <= 5
    ids = {i for d in drafts for i in d.source_node_ids}
    assert ids <= {"abc", "def"}


# --- synthetic PDF parsing ---------------------------------------------------

def test_synthetic_manual_parses_hierarchy(parser, sample_pdfs):
    parsed = parser.parse(sample_pdfs["v1"])
    assert parsed.title and "HX-300" in parsed.title
    labels = {n.label for n in parsed.all_nodes() if n.label}
    assert {"1", "2", "2.1", "3"} <= labels
    # A ruled specifications table should be detected.
    from app.models.enums import NodeType
    assert any(n.type is NodeType.TABLE for n in parsed.all_nodes())


def test_synthetic_ocr_fallback(settings, sample_pdfs):
    """Image-only page falls back to OCR when tesseract is available."""
    import shutil

    if shutil.which("tesseract") is None:
        pytest.skip("tesseract binary not installed")
    from app.ocr.tesseract_engine import TesseractOCREngine
    from app.parser.pdf_parser import PDFParser

    parser = PDFParser(get_settings(), ocr_engine=TesseractOCREngine())
    parsed = parser.parse(sample_pdfs["scanned"])
    text = " ".join(n.text for n in parsed.all_nodes()).upper()
    assert parsed.ocr_pages  # at least one page went through OCR
    assert "SHUTDOWN" in text or "E-STOP" in text or "EMERGENCY" in text
