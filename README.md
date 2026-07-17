# DocTrace

A backend that turns a technical manual (PDF) into a **browsable, versioned
document tree** and generates **traceable QA test cases** from user-selected
sections — keeping that traceability honest as the document changes.

Built for the CT-200 assignment. The parser is tuned to the specific
structural irregularities of the provided `CardioTrack CT-200` manual rather
than being a generic PDF parser (that is an explicit non-goal).

---

## What it does (mapped to the brief)

| Requirement | Where |
|---|---|
| PDF → hierarchical tree + content hashes | `app/parser/`, `POST /documents/{id}/versions` |
| Re-ingest v2 as a new version, match unchanged nodes | `app/versioning/`, `app/services/ingestion.py` |
| Browse: sections, node-by-id, search, node-changed-across-versions | `app/api/v1/{documents,nodes,search}.py` |
| Version-pinned named selections | `app/api/v1/selections.py`, `app/models/selection.py` |
| LLM generation with structured-output validation + retry | `app/llm/`, `POST /selections/{id}/generations` |
| Staleness at retrieval time | `app/traceability/`, `app/services/staleness.py` |
| Retrieval by selection / node id | `GET /test-cases`, `/selections/{id}/test-cases` |

Full design rationale, the decision log, and known failure modes are in
[`docs/APPROACH.md`](docs/APPROACH.md).

---

## Stack

FastAPI · Pydantic v2 · SQLAlchemy 2 · SQLite for the tree/versions/
selections; a **JSON document store** (default) for LLM output and heavy
payloads (raw prompts/responses, table cell grids, per-diff node maps). A
MongoDB backend implementing the same interface is available via
`DOC_STORE_BACKEND=mongo` — the JSON store is the default because it needs no
service to run or review (justified in the approach doc). PyMuPDF for
parsing, with a Tesseract OCR fallback for image-only pages. LLM provider is
pluggable: `mock` (default, deterministic, offline), `groq`, or `anthropic`.

---

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # or: make install
cp .env.example .env                      # defaults work as-is (mock LLM)
make run                                  # uvicorn on :8000
```

Open http://localhost:8000/docs for the interactive API.

### Windows quick start

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
copy .env.example .env
python -m uvicorn app.main:app --reload --port 8000    # note: python -m uvicorn
```

Then either click through http://localhost:8000/docs, or (in a second
terminal, with PowerShell 7) run `pwsh .\scripts\demo_flow.ps1`.

### Troubleshooting

- **Something 500s?** Run the self-check first: `python -m scripts.doctor`.
  It verifies imports, data directories, SQLite, the document store
  (including unicode round-trips), and a real parse of the sample PDF —
  the first `[FAIL]` line is the actual problem.
- Outside production (`APP_ENV` ≠ production), 500 responses include the
  exception class, message, and failing file:line in `error.detail`, and
  the full traceback prints in the uvicorn terminal.
- `uvicorn app.main:app` erroring on Windows with "unexpected extra
  argument"? Use `python -m uvicorn app.main:app ...` instead.



### Run the whole flow end-to-end

With the server running:

```bash
make demo        # scripts/demo_flow.sh — the full v1 -> v2 + staleness walkthrough
```

This creates a document, ingests v1, builds a version-pinned selection,
generates test cases, demonstrates the duplicate-submission policy, ingests
v2, then shows the diff, reconciliation, retrieval-time staleness verdicts,
and that the pinned selection still resolves to the exact original v1 text.

---

## The v1 → v2 re-ingestion flow (explicit)

The heart of the assignment. Either run `make demo`, or do it by hand:

```bash
BASE=http://localhost:8000/api/v1

# 1. Create the document
DOC=$(curl -s -X POST $BASE/documents -H 'Content-Type: application/json' \
  -d '{"name":"CT-200 Manual"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")

# 2. Ingest v1
V1=$(curl -s -X POST $BASE/documents/$DOC/versions \
  -F "file=@data/ct200_manual.pdf" -F "label=v1" \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['version']['id'])")

# 3. Build a version-pinned selection from some Section-4 nodes
NODES=$(curl -s "$BASE/versions/$V1/nodes?size=100" | python3 -c "
import sys,json
n=json.load(sys.stdin)['items']
print(json.dumps([x['id'] for x in n
  if '4 Alarms' in (x.get('meta') or {}).get('section_path','')
  and x['node_type'] in ('paragraph','table')]))")
SEL=$(curl -s -X POST $BASE/selections -H 'Content-Type: application/json' \
  -d "{\"name\":\"safety\",\"version_id\":\"$V1\",\"node_ids\":$NODES}" \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")

# 4. Generate test cases
curl -s -X POST $BASE/selections/$SEL/generations -H 'Content-Type: application/json' -d '{}'

# 5. Re-ingest v2 AS A NEW VERSION of the same document
curl -s -X POST $BASE/documents/$DOC/versions \
  -F "file=@data/ct200_manual_v2.pdf" -F "label=v2"
#   -> response includes diff_summary and reconciliation counts

# 6. Retrieval: which generated cases are now stale, and why
curl -s "$BASE/test-cases?selection_id=$SEL"                 # materialised flags
CASE=$(curl -s "$BASE/test-cases?selection_id=$SEL" | python3 -c "import sys,json;print(json.load(sys.stdin)['items'][0]['id'])")
curl -s "$BASE/test-cases/$CASE"                             # authoritative verdict (staleness block)
curl -s "$BASE/test-cases/$CASE/trace"                       # origin text vs current, per source node

# 7. Proof of version-pinning: the selection still returns EXACT v1 text
curl -s "$BASE/selections/$SEL?resolve=true"
```

You can also ingest from the CLI without the server:

```bash
make ingest-v1      # python -m scripts.ingest data/ct200_manual.pdf --name "CT-200 Manual" --label v1
make ingest-v2      # same document, second version
```

---

## Using a real LLM

The default `mock` provider is deterministic and offline (used in CI and for
reviewing without keys). To use Groq's free tier:

```bash
# in .env
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile
```

`anthropic` is also supported (`LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`).
The structured-output validation and repair loop run identically regardless
of provider.

---

## Testing

```bash
make dev      # installs pytest
make test     # or: pytest
```

36 tests. Highlights:

- **`tests/test_parser_real_pdf.py`** — the assignment-required irregularity
  tests against the real CT-200 PDF: duplicate "Error Codes" heading → two
  distinct nodes with correct parents (§4 vs §7); out-of-order §3.4-before-§3.3;
  the §2.1.1.1 level-skip parented under §2.1; the 3-line wrapped title merged
  to one node; the numbered classification list not promoted to headings.
- **`tests/test_unit_matcher.py`** — exact/fuzzy matching and the paragraph
  reflow (split/merge) stage that prevents pagination from faking changes.
- **`tests/test_integration_flow.py`** — the full v1→v2 flow, asserting the
  exact diff summary `{unchanged:45, modified:4, added:2}`, staleness
  reconciliation, version-pinned resolution, and node change history.
- **`tests/test_llm_and_synthetic.py`** — the malformed-output repair loop,
  the duplicate-attribution fallback, and OCR on a synthetic image-only page.

Tests that need the CT-200 PDFs skip automatically if `data/*.pdf` is absent.

---

## Docker

```bash
docker compose up --build      # API on :8000, JSON store, mock LLM
```

Set `LLM_PROVIDER`/`GROQ_API_KEY` in the environment to use a real model. The
Mongo document-store service is present but commented out in
`docker-compose.yml` (JSON store is the default).

---

## Project layout

```
app/
  api/            FastAPI routers + dependency wiring (composition root)
  core/           config, logging, error hierarchy
  db/             engine/session, JSON+Mongo document stores, key builders
  models/         SQLAlchemy ORM (documents, versions, nodes, diffs,
                  selections, generations, test cases + source-node links)
  parser/         PDF → elements → hierarchy (fonts, classify, tables, OCR)
  versioning/     content hashing + the 4-stage node matcher
  diff/           diff engine (word-level, reflow-aware)
  selection/      heuristic node-scoring for the suggestion endpoint
  llm/            client protocol, providers, prompts, output validation,
                  repair loop, generator
  traceability/   version-chain resolver (multi-hop node lineage)
  repositories/   data-access layer
  services/       orchestration (ingestion, diffs, selections, generation,
                  staleness, search)
scripts/          CLI ingest, synthetic-PDF generator, demo_flow.sh
tests/            unit + integration
data/             the CT-200 v1 and v2 PDFs
docs/             APPROACH.md, SUBMISSION_EMAIL.md
```
