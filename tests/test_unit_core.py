"""Fast, dependency-light unit tests for the deterministic core pieces."""

from __future__ import annotations

import pytest

from app.llm.output_parser import (
    constrain_source_ids,
    extract_json_array,
    parse_test_cases,
)
from app.models.enums import NodeType
from app.utils.text import (
    collapse_ws,
    fix_extracted_chars,
    normalize_for_hash,
    truncate,
)
from app.utils.ids import render_tc_key, slugify
from app.versioning.hasher import node_content_hash


# --- text utils --------------------------------------------------------------

def test_fix_extracted_chars_ligatures_and_hyphen():
    assert fix_extracted_chars("Cu\ufb00 \ufb01ts CT\u2011200") == "Cuff fits CT-200"


def test_collapse_ws():
    assert collapse_ws("  a\n  b\t c ") == "a b c"


def test_normalize_for_hash_is_stable_across_whitespace_and_case():
    a = normalize_for_hash("The  Quick   Brown\nFox")
    b = normalize_for_hash("the quick brown fox")
    assert a == b


def test_truncate_adds_ellipsis():
    out = truncate("x" * 50, 10)
    assert len(out) <= 11 and out.endswith("…")


# --- ids ---------------------------------------------------------------------

def test_render_tc_key_zero_padded():
    assert render_tc_key(1) == "TC-0001"
    assert render_tc_key(4242) == "TC-4242"


def test_slugify_collapses_and_lowercases():
    assert slugify("CT-200  Manual!! v2") == "ct-200-manual-v2"


# --- content hashing ---------------------------------------------------------

def test_hash_ignores_cosmetic_whitespace_but_not_content():
    h1 = node_content_hash(NodeType.PARAGRAPH, "inflates to 180 mmHg")
    h2 = node_content_hash(NodeType.PARAGRAPH, "inflates   to 180 mmHg")
    h3 = node_content_hash(NodeType.PARAGRAPH, "inflates to 30 mmHg")
    assert h1 == h2
    assert h1 != h3


def test_hash_is_type_scoped():
    assert node_content_hash(NodeType.PARAGRAPH, "same") != node_content_hash(
        NodeType.TABLE, "same"
    )


# --- LLM output parsing ------------------------------------------------------

VALID = """[
  {"title": "Check overpressure venting behaviour",
   "preconditions": [],
   "steps": ["Raise pressure above 299 mmHg", "Observe deflation"],
   "expected_result": "Device vents within 2 seconds",
   "priority": "high", "case_type": "safety",
   "source_node_ids": ["n1"]}
]"""


def test_parse_valid_array():
    drafts = parse_test_cases(VALID)
    assert len(drafts) == 1
    assert drafts[0].case_type.value == "safety"


def test_parse_tolerates_markdown_fences_and_prose():
    noisy = "Here you go:\n```json\n" + VALID + "\n```\nHope that helps!"
    drafts = parse_test_cases(noisy)
    assert len(drafts) == 1


def test_extract_json_array_ignores_brackets_in_strings():
    text = '[{"title": "has ] bracket", "steps": ["a"], "expected_result": "ok", ' \
           '"priority": "low", "case_type": "functional"}]'
    extracted = extract_json_array(text)
    assert extracted.endswith("]")
    assert "has ] bracket" in extracted


def test_parse_rejects_empty_array():
    from app.core.exceptions import LLMOutputError

    with pytest.raises(LLMOutputError):
        parse_test_cases("[]")


def test_parse_rejects_bad_enum():
    from app.core.exceptions import LLMOutputError

    bad = VALID.replace('"priority": "high"', '"priority": "URGENT"')
    with pytest.raises(LLMOutputError):
        parse_test_cases(bad)


def test_case_type_aliases_normalise():
    aliased = VALID.replace('"case_type": "safety"', '"case_type": "Regression"')
    drafts = parse_test_cases(aliased)
    assert drafts[0].case_type.value == "functional"


def test_constrain_source_ids_drops_unknowns_and_defaults():
    drafts = parse_test_cases(
        VALID.replace('["n1"]', '["n1", "bogus"]')
    )
    notes = constrain_source_ids(drafts, ["n1", "n2"])
    assert drafts[0].source_node_ids == ["n1"]
    assert any("bogus" in note for note in notes)

    drafts2 = parse_test_cases(VALID.replace('["n1"]', '["nope"]'))
    notes2 = constrain_source_ids(drafts2, ["n1", "n2"])
    assert set(drafts2[0].source_node_ids) == {"n1", "n2"}
    assert any("defaulted" in note for note in notes2)
