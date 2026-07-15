"""Deterministic offline LLM stub used in tests, CI, and keyless demos.

Reads the same ``[NODE:<id>]`` markers the real prompt carries and emits
schema-perfect JSON with plausible, content-aware cases — so the entire
generation pipeline (parsing, attribution validation, persistence,
staleness) is exercisable without network access or API keys.
"""

from __future__ import annotations

import hashlib
import json
import re

from app.llm.client import LLMResponse

_NODE_MARKER_RE = re.compile(r"\[NODE:([^\]\s]+)\]")


class MockLLMClient:
    provider_name = "mock"
    model = "mock-qa-writer-1"

    def complete(self, system: str, user: str) -> LLMResponse:
        node_ids = _NODE_MARKER_RE.findall(user) or ["unknown"]
        content_lower = user.lower()
        seed = hashlib.sha256(user.encode()).hexdigest()[:8]

        cases = [
            {
                "title": f"Verify documented behaviour holds ({seed}-1)",
                "preconditions": ["Device powered on and idle"],
                "steps": [
                    "Configure the device exactly as described in the source excerpt",
                    "Execute the primary behaviour the excerpt specifies",
                    "Record the observed output against the documented values",
                ],
                "expected_result": (
                    "Observed behaviour matches the source excerpt, including "
                    "all stated thresholds, timings and units"
                ),
                "priority": "high",
                "case_type": "functional",
                "source_node_ids": [node_ids[0]],
            },
            {
                "title": f"Reject out-of-range input at documented boundary ({seed}-2)",
                "preconditions": ["Device in measurement-ready state"],
                "steps": [
                    "Drive the input to the maximum value stated in the excerpt",
                    "Increase the input one increment beyond the stated maximum",
                    "Observe device response and any displayed code",
                ],
                "expected_result": (
                    "Device refuses or aborts per the documented boundary "
                    "behaviour instead of proceeding silently"
                ),
                "priority": "medium",
                "case_type": "boundary",
                "source_node_ids": [node_ids[len(node_ids) // 2]],
            },
            {
                "title": f"Confirm protective behaviour under fault ({seed}-3)",
                "preconditions": [],
                "steps": [
                    "Induce the fault condition referenced in the excerpt",
                    "Measure the device's protective response and its timing",
                ],
                "expected_result": (
                    "Protective action triggers within the documented time "
                    "and cannot be bypassed"
                ),
                "priority": "high",
                "case_type": "safety" if ("safety" in content_lower or "alarm" in content_lower or "overpressure" in content_lower) else "negative",
                "source_node_ids": [node_ids[-1]],
            },
        ]
        return LLMResponse(
            text=json.dumps(cases), model=self.model,
            input_tokens=len(user) // 4, output_tokens=200,
        )
