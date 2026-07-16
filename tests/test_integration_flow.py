"""End-to-end integration tests over the real CT-200 v1→v2 flow."""

from __future__ import annotations

from tests.conftest import REAL_V1, REAL_V2, ingest_pdf, requires_real_pdf


def _sec4_selection_ids(client, version_id):
    nodes = client.get(
        f"/api/v1/versions/{version_id}/nodes", params={"size": 100}
    ).json()["items"]
    sec4 = [
        n for n in nodes
        if "4 Alarms" in (n.get("meta") or {}).get("section_path", "")
    ]
    return [n["id"] for n in sec4 if n["node_type"] in ("paragraph", "table")], nodes


@requires_real_pdf
def test_document_crud_and_duplicate_guard(client):
    doc_id, resp = ingest_pdf(client, REAL_V1, name="CT-200 Manual")
    assert resp.status_code == 201

    # Re-uploading identical bytes without force is a 409 conflict.
    with REAL_V1.open("rb") as f:
        dup = client.post(
            f"/api/v1/documents/{doc_id}/versions",
            files={"file": ("ct200_manual.pdf", f, "application/pdf")},
        )
    assert dup.status_code == 409

    # force=true allows it through as a new version.
    with REAL_V1.open("rb") as f:
        forced = client.post(
            f"/api/v1/documents/{doc_id}/versions",
            params={"force": "true"},
            files={"file": ("ct200_manual.pdf", f, "application/pdf")},
        )
    assert forced.status_code == 201


@requires_real_pdf
def test_full_versioning_and_staleness_flow(client):
    doc_id, resp = ingest_pdf(client, REAL_V1, name="CT-200 Manual")
    v1 = resp.json()["version"]
    v1_id = v1["id"]
    assert "CardioTrack CT-200" in v1["title"]

    # Sections endpoint returns section headings.
    sections = client.get(f"/api/v1/documents/{doc_id}/sections").json()
    section_labels = [s["label"] for s in sections if s["label"]]
    assert section_labels == ["1", "2", "3", "4", "5", "6", "7", "8"]

    sel_ids, nodes = _sec4_selection_ids(client, v1_id)
    assert sel_ids

    sel = client.post("/api/v1/selections", json={
        "name": "safety-behaviour", "version_id": v1_id, "node_ids": sel_ids,
    }).json()

    # Generation: 3 cases, each attributed to real selection nodes.
    gen = client.post(
        f"/api/v1/selections/{sel['id']}/generations", json={}
    ).json()
    assert 3 <= gen["produced_cases"] <= 5
    for case in gen["test_cases"]:
        assert case["source_nodes"]
        for src in case["source_nodes"]:
            assert src["node_id"] in sel_ids

    # Duplicate policy: re-submit reuses; force makes a new generation.
    reused = client.post(
        f"/api/v1/selections/{sel['id']}/generations", json={}
    ).json()
    assert reused["reused"] is True
    assert reused["id"] == gen["id"]
    forced = client.post(
        f"/api/v1/selections/{sel['id']}/generations", json={"force": True}
    ).json()
    assert forced["reused"] is False
    assert forced["id"] != gen["id"]

    # Ingest v2.
    _, resp2 = ingest_pdf(client, REAL_V2, name="CT-200 Manual", document_id=doc_id)
    body2 = resp2.json()
    assert body2["diff_summary"] == {
        "unchanged": 45, "modified": 4, "added": 2, "removed": 0, "moved": 0
    }
    assert body2["reconciliation"]["stale"] >= 1

    # Retrieval: materialised flag + authoritative verdict.
    cases = client.get(
        "/api/v1/test-cases", params={"selection_id": sel["id"]}
    ).json()["items"]
    assert cases
    first = client.get(f"/api/v1/test-cases/{cases[0]['id']}").json()
    assert first["staleness"]["verdict"] in ("modified", "unchanged", "removed")
    assert first["staleness"]["checked_against_version_number"] == 2

    # Selection still resolves to EXACT v1 text (no v2-only 'E6').
    resolved = client.get(
        f"/api/v1/selections/{sel['id']}", params={"resolve": True}
    ).json()
    table_text = next(
        i["text"] for i in resolved["items"] if i["node_type"] == "table"
    )
    assert "E5" in table_text
    assert "E6" not in table_text

    # Trace exposes origin-vs-current per source node.
    trace = client.get(f"/api/v1/test-cases/{cases[0]['id']}/trace").json()
    assert trace["origin_version_number"] == 1
    assert trace["latest_version_number"] == 2
    assert trace["entries"]


@requires_real_pdf
def test_node_changes_and_search(client):
    doc_id, resp = ingest_pdf(client, REAL_V1, name="CT-200 Manual")
    v1_id = resp.json()["version"]["id"]
    _, nodes = _sec4_selection_ids(client, v1_id)
    ingest_pdf(client, REAL_V2, name="CT-200 Manual", document_id=doc_id)

    # The 4.2 error table changed (E3 timing + new E6 row).
    table = next(n for n in nodes if n["node_type"] == "table"
                 and "4.2" in (n.get("meta") or {}).get("section_path", ""))
    changes = client.get(f"/api/v1/nodes/{table['id']}/changes").json()
    assert changes["changed"] is True
    assert changes["status_vs_latest"] == "modified"
    assert changes["changes"]

    # Search finds overpressure content across versions.
    hits = client.get("/api/v1/search", params={"q": "overpressure"}).json()
    assert hits["total_nodes"] >= 1
