#!/usr/bin/env bash
# End-to-end demo of the DocTrace v1 -> v2 + staleness flow via curl.
#
# Prereq: server running on :8000 (make run), and the CT-200 PDFs under data/.
#   bash scripts/demo_flow.sh
set -euo pipefail

BASE="${BASE:-http://localhost:8000/api/v1}"
V1="data/ct200_manual.pdf"
V2="data/ct200_manual_v2.pdf"

jqget() { python3 -c "import sys,json;print(json.load(sys.stdin)$1)"; }
hr() { printf '\n\033[1m== %s ==\033[0m\n' "$1"; }

hr "1. Create document"
DOC_ID=$(curl -s -X POST "$BASE/documents" \
  -H 'Content-Type: application/json' \
  -d '{"name":"CT-200 Manual"}' | jqget "['id']")
echo "document_id=$DOC_ID"

hr "2. Ingest v1"
V1_ID=$(curl -s -X POST "$BASE/documents/$DOC_ID/versions" \
  -F "file=@$V1" -F "label=v1" | jqget "['version']['id']")
echo "version1_id=$V1_ID"

hr "3. Top-level sections (v1)"
curl -s "$BASE/documents/$DOC_ID/sections" \
  | jqget "and [print(f\"  {s['label']:>4}  {s['text'][:48]}\") for s in json.load(open('/dev/stdin'))]" 2>/dev/null \
  || curl -s "$BASE/documents/$DOC_ID/sections" | python3 -c "import sys,json;[print(f\"  {s['label'] or '-':>5}  {s['text'][:48]}\") for s in json.load(sys.stdin)]"

hr "4. Pick Section 4 nodes and create a version-pinned selection"
SEL_IDS=$(curl -s "$BASE/versions/$V1_ID/nodes?size=100" | python3 -c "
import sys,json
nodes=json.load(sys.stdin)['items']
ids=[n['id'] for n in nodes
     if '4 Alarms' in (n.get('meta') or {}).get('section_path','')
     and n['node_type'] in ('paragraph','table')]
print(json.dumps(ids))
")
echo "selection node ids: $SEL_IDS"
SEL_ID=$(curl -s -X POST "$BASE/selections" -H 'Content-Type: application/json' \
  -d "{\"name\":\"safety-behaviour\",\"version_id\":\"$V1_ID\",\"node_ids\":$SEL_IDS}" \
  | jqget "['id']")
echo "selection_id=$SEL_ID"

hr "5. Generate QA test cases (LLM)"
curl -s -X POST "$BASE/selections/$SEL_ID/generations" \
  -H 'Content-Type: application/json' -d '{}' \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print('  produced:',d['produced_cases'],'reused:',d['reused']);[print(f\"   {c['external_key']} [{c['case_type']}] {c['title'][:52]}\") for c in d['test_cases']]"

hr "6. Duplicate submission (policy: reuse, no new tokens)"
curl -s -X POST "$BASE/selections/$SEL_ID/generations" \
  -H 'Content-Type: application/json' -d '{}' \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print('  reused:',d['reused'])"

hr "7. Ingest v2 (re-versioning) -> diff + reconciliation"
curl -s -X POST "$BASE/documents/$DOC_ID/versions" \
  -F "file=@$V2" -F "label=v2" \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print('  diff_summary:',d['diff_summary']);print('  reconciliation:',d['reconciliation'])"

hr "8. Retrieval: are the generated cases still valid?"
curl -s "$BASE/test-cases?selection_id=$SEL_ID" \
  | python3 -c "import sys,json;[print(f\"  {c['external_key']} status={c['status']} :: {str(c['stale_reason'])[:60]}\") for c in json.load(sys.stdin)['items']]"

hr "9. Authoritative staleness verdict for the first case"
CASE_ID=$(curl -s "$BASE/test-cases?selection_id=$SEL_ID" | jqget "['items'][0]['id']")
curl -s "$BASE/test-cases/$CASE_ID" \
  | python3 -c "import sys,json;d=json.load(sys.stdin)['staleness'];print('  verdict:',d['verdict'],'| checked vs v',d['checked_against_version_number']);[print(f\"    node {n['node_id'][:8]} {n['status']} sim={n['min_similarity']} ({n['severity']})\") for n in d['source_nodes']]"

hr "10. Selection still resolves to EXACT original v1 text"
curl -s "$BASE/selections/$SEL_ID?resolve=true" \
  | python3 -c "import sys,json;items=json.load(sys.stdin)['items'];t=[i['text'] for i in items if i['node_type']=='table'][0];print('  pinned table has E5:', 'E5' in t, '| has v2-only E6:', 'E6' in t)"

hr "11. Node change history (the 4.2 error table)"
TBL_ID=$(curl -s "$BASE/versions/$V1_ID/nodes?size=100" | python3 -c "
import sys,json
nodes=json.load(sys.stdin)['items']
print(next(n['id'] for n in nodes if n['node_type']=='table' and '4.2' in (n.get('meta') or {}).get('section_path','')))
")
curl -s "$BASE/nodes/$TBL_ID/changes" \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print('  status_vs_latest:',d['status_vs_latest'],'changed:',d['changed'],'sim:',d['min_similarity'])"

printf '\n\033[1;32mDemo complete.\033[0m\n'
