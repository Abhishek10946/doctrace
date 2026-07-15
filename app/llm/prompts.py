"""Prompt construction for selection-based test-case generation.

Prompt version is recorded on every Generation row and participates in the
input fingerprint — changing wording here bumps ``PROMPT_VERSION`` so
duplicate detection never conflates outputs of different prompts.

Design notes:
  * The selection's nodes are concatenated with explicit ``[NODE:<id>]``
    markers; the model must attribute each test case to the marker ids it
    used (``source_node_ids``), giving per-case traceability even for
    multi-node selections. Attribution is validated server-side and falls
    back to "all selection nodes" if the model gets it wrong.
  * Output contract is a bare JSON array — no prose, no fences. The parser
    tolerates fences anyway (models love them), but asking narrowly
    measurably reduces malformed responses.
"""

from __future__ import annotations

PROMPT_VERSION = "v2"

SYSTEM_PROMPT = """You are a senior QA engineer for medical devices. You write precise, \
executable test cases from technical documentation. You respond ONLY with a \
JSON array — no prose, no markdown fences, no explanations."""

_SCHEMA_BLOCK = """Each array element must be an object with exactly these fields:
- "title": short imperative summary (5-120 chars)
- "preconditions": array of strings (may be empty)
- "steps": array of 2-8 concrete, numbered-order action strings
- "expected_result": single string describing the verifiable outcome
- "priority": one of "high" | "medium" | "low"
- "case_type": one of "functional" | "safety" | "negative" | "boundary" | "other"
- "source_node_ids": array of the [NODE:...] ids this case was derived from

Rules:
- Generate between {min_cases} and {max_cases} test cases total.
- Every step must be executable by a tester without guessing values: use the
  exact thresholds, timings, codes and units from the source text.
- Cover distinct behaviours; do not produce near-duplicate cases.
- Prefer "safety" case_type where the source describes protective behaviour.
- source_node_ids must only contain ids that appear as [NODE:...] markers."""


def build_generation_prompt(
    content: str, *, min_cases: int, max_cases: int
) -> str:
    """User prompt for one selection's combined content."""
    schema = _SCHEMA_BLOCK.format(min_cases=min_cases, max_cases=max_cases)
    return (
        "Generate QA test cases for the following excerpts from a medical "
        "device manual. Excerpts are delimited by [NODE:<id>] markers; the "
        "text after each marker (until the next marker) belongs to that "
        f"node.\n\n{schema}\n\nSOURCE EXCERPTS:\n\n{content}\n\n"
        "Respond with the JSON array only."
    )


def build_repair_prompt(previous_output: str, error_message: str) -> str:
    """Follow-up prompt when the previous response failed validation."""
    return (
        "Your previous response failed validation and was rejected.\n\n"
        f"VALIDATION ERROR:\n{error_message}\n\n"
        f"YOUR PREVIOUS RESPONSE:\n{previous_output[:3000]}\n\n"
        "Return the corrected JSON array only — same schema and rules as "
        "before, no prose, no markdown fences."
    )
