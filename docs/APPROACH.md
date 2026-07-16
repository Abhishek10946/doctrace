# DocTrace — Approach Document

## 1. Data model

SQLite (via SQLAlchemy) holds everything structural and relational; a JSON
document store holds LLM output and heavy/append-only payloads.

**Relational (SQLite)**

- `documents` — logical document; owns a monotonic `tc_sequence` counter so
  test-case external keys (`TC-0001`) are stable and unique per document.
- `document_versions` — one row per ingested PDF; keeps file sha256, page
  count, parser metadata. Versions are immutable once written.
- `nodes` — the tree. Each node: `version_id`, `parent_id`, `node_type`
  (title/section/subsection/paragraph/list/list_item/table/figure/caption),
  `level`, `seq` (document order), `path` (materialised sibling path),
  `label` (e.g. `2.1.1.1`), `text`, `content_hash`, page span, `meta`
  (section breadcrumb, table store key). Nodes are immutable per version.
- `version_diffs` + `changes` — persisted diff between two versions: a
  summary plus one row per change (`old_node_id`, `new_node_id`,
  `change_type`, `similarity`, `detail` with word-level diff).
- `selections` + `selection_items` — a named set of node IDs pinned to one
  version. Each item snapshots the node's content hash and breadcrumb.
- `generations` — one LLM run: provider/model/prompt version/params, an
  `input_fingerprint`, status, attempt count, and a pointer to the raw
  exchange in the document store.
- `test_cases` + `test_case_source_nodes` — generated cases and the
  per-case link rows recording which source nodes each case came from (with
  frozen hash/breadcrumb/excerpt snapshots). The link table makes
  "fetch cases by node id" a plain indexed join.

**Document store (JSON default, Mongo optional)**

Holds three kinds of payload keyed by stable string keys: the full parsed
tree per version, table cell grids per table node, raw prompt/response
exchanges per generation, and **per-diff node-transition maps** (the
backbone of staleness — see §4). All are append-only and either large,
schemaless, or both, which is exactly what the brief's "NoSQL / well-
justified JSON store" is for. JSON files are the default because a reviewer
can run and inspect the whole system with zero external services; the Mongo
implementation satisfies the same `DocumentStore` protocol for anyone who
wants it.

## 2. OCR / parsing approach

The CT-200 PDF has a real text layer, so the primary path reads structured
text via **PyMuPDF** (`page.get_text("dict")`) — that preserves font size,
weight, and bounding boxes, which are the signal for hierarchy. OCR would
throw that structure away. OCR (Tesseract) is wired in as a **fallback**,
triggered per page only when a page has essentially no extractable text
(an image-only scan); the synthetic test suite exercises that path. This
matches the brief's intent — "appropriate OCR and document understanding" —
without degrading a document that already has clean text.

### Hierarchy reconstruction

1. **Font profiling.** Aggregate character counts per font size across the
   document to find the body size, then rank larger sizes into heading tiers
   (observed: 22pt title, 16.5pt section, 12.9pt subsection, 11pt body).
2. **Line classification.** Each line becomes a heading candidate by size,
   by boldness, or by a dotted-decimal label (`3.2`, `2.1.1.1`). Labels are
   authoritative when present: `3.2 Cuff Inflation` is only 11pt bold, so a
   pure size rule would miss it — the dotted-label + bold rule catches it.
3. **Parenting by label depth, not physical order.** `2.1.1.1` attaches to
   the nearest existing ancestor by label (`2.1`, since `2.1.1` doesn't
   exist). Section 3 lists `3.4` before `3.3`; both parent to `3` and
   reading order is preserved rather than "corrected".
4. **Title merge.** The title wraps across three same-size unlabeled lines;
   a post-pass merges consecutive heading lines with no label, equal size,
   and tight vertical spacing into one node.
5. **Lists.** Numbered/bulleted runs collapse into a `list` with `list_item`
   children. Wrapped continuation lines re-join by indentation *or* a tight
   vertical gap. This keeps the classification list (1..5) as list items,
   not as five spurious `Section N` headings.
6. **Tables.** PyMuPDF's finder over-detects (aligned cells look like nested
   tables). Candidates are filtered by structural minimums (≥2 rows, ≥2
   cols) and a containment pass dropping any candidate whose centre lies
   inside a larger one. The node text is the **flattened grid** (not a
   preview), so a changed cell or a new row registers as a content change
   with a meaningful word-diff.
7. **Character normalisation.** Ligatures (`ﬀ ﬁ ﬂ`) and non-breaking
   hyphens are normalised at extraction, otherwise searching `cuff` never
   matches the stored `cu\ufb00`.

### Irregularities discovered, and how they were caught

Everything above was driven by inspecting the actual PDF, not assumed. The
failures the first implementation had, and how each surfaced:

- **Title split into three nodes** — caught by asserting `len(roots) == 1`;
  fixed with the heading-merge pass. The merge initially failed because
  ascender/descender overshoot makes the line gap slightly negative; the
  tolerance had to allow a small negative gap.
- **`3.2 Cuff Inflation` dropped to a paragraph** — it's body-size; caught
  by eyeballing the tree, fixed by the dotted-label + bold rule.
- **Table finder over-detection** (7 phantom tables on the specs page) —
  caught by counting `table` nodes; fixed with the containment filter.
- **Pagination reflow faking diffs** — see §3; caught by the v1→v2
  regression test expecting an exact summary.

The parser is validated by the required irregularity tests
(`tests/test_parser_real_pdf.py`): duplicate "Error Codes" → two nodes with
parents §4 and §7; the §3.4/§3.3 order; the §2.1.1.1 level-skip; the merged
title; the classification list.

## 3. Version-matching strategy

A **4-stage matcher** compares two versions' nodes (`app/versioning/matcher.py`):

1. **Exact content-hash** — identical normalised text ⇒ UNCHANGED (or MOVED
   if the section breadcrumb changed).
2. **Reflow (split/merge)** — pagination between versions splits one
   paragraph into two (or merges two into one) with *identical prose*. This
   stage runs **before** fuzzy matching: it finds adjacent same-section
   paragraph pairs whose concatenation equals (or nearly equals) a single
   node on the other side, and records them as one logical UNCHANGED/MODIFIED
   event (a primary match carrying the trace + a secondary sibling excluded
   from summary counts). Without it, reflow shows up as false ADDED+REMOVED
   and — worse — silently invalidates test cases traced to untouched text.
3. **Fuzzy within node type** — `difflib` ratio over normalised text, gated
   by a length-ratio floor and nudged by same-section / same-label bonuses.
   Above threshold ⇒ MODIFIED with the similarity score attached.
4. **Leftovers** — unmatched old ⇒ REMOVED, unmatched new ⇒ ADDED.

Validated against the real pair: the summary is exactly
`{unchanged:45, modified:4, added:2, removed:0, moved:0}` — the four true
edits (battery cycles, cuff increment, E3 timing + E6 row, alarm range) plus
the new §5.3, with all three reflow points (§3.1, §6.1, §8.1) correctly
absorbed as unchanged.

**Why this strategy, and where it breaks.** Hash-first is exact and cheap;
fuzzy handles edits; reflow handles the one structural artifact this document
actually exhibits. Known failure modes, honestly:

- **Greedy, not optimal.** Fuzzy matching takes the best candidate per node
  in order; it is not a global optimal assignment. Two paragraphs that were
  both heavily edited *and* swapped could mismatch.
- **Short, similar paragraphs.** Boilerplate lines ("Displays E4") can score
  above threshold against the wrong sibling. The section/label bonus and
  length gate reduce this but don't eliminate it.
- **Semantics are invisible.** Matching is lexical. A paragraph rewritten to
  mean the opposite with similar wording reads as a small MODIFIED.
- **Reflow only handles 1↔2** adjacent same-section paragraphs. A 1↔3 split,
  or a split that also changes wording past threshold, degrades to
  ADDED/REMOVED.

## 4. Staleness / impact detection

Two layers, deliberately:

- **Write-time (materialised flag).** At each ingest, every non-retired
  case's source nodes are resolved to the new version; the case's `status`
  becomes `active` / `stale` / `orphaned`. This is the cheap, filterable
  signal (`GET /test-cases?needs_attention=true`).
- **Retrieval-time (authoritative).** When a case is fetched with
  `verify=true` (default), `StalenessService` recomputes the verdict live by
  walking the **stored per-diff node-transition maps** from the case's origin
  version to the latest — multi-hop, so a case generated on v1 stays correct
  when v3, v4… arrive. The same resolver backs both layers, so they can't
  drift. `GET /test-cases/{id}/trace` shows, per source node, the exact
  origin text vs. what stands now.

**Honesty about limits (surfaced in the payload, not hidden).** Similarity is
`difflib` ratio over normalised text. A one-word wording tweak and a changed
pressure threshold can land in the same band — so the API reports *"the
source changed, by this much"* and a labelled `severity` (minor/moderate/
major from similarity), never *"the test is now wrong."* A reviewer sees the
number and the diff and decides. If any transition map is missing (e.g. a
version ingested by an older build), the verdict is `unknown` — the system
refuses to guess. This is the single biggest place where correctness is
bounded by design: staleness detects *textual* change, not *semantic*
impact, and it says so.

## 5. LLM generation: prompt, validation, retry, duplicates

**Prompt** (`app/llm/prompts.py`, versioned `v2`). The selection's nodes are
concatenated with explicit `[NODE:<id>]` markers; the model must return a
bare JSON array and attribute each case to the marker ids it used
(`source_node_ids`). Tables are rendered as markdown so the model sees real
cell values. Prompt version is part of the fingerprint (§ below).

**Structured-output validation** (`app/llm/output_parser.py`). The response
is a probabilistic string; this module is the deterministic gate. It tolerates
cosmetic noise (markdown fences, prose around the array; bracket-matching is
string-aware) but strictly validates every field and enum via Pydantic.
Attribution ids are constrained to the selection's real nodes — unknown ids
are dropped, and a case left with no valid attribution falls back to *all*
selection nodes (conservative for staleness). Every correction is recorded.

**Retry / repair.** Two independent loops: transient transport failures
(429/5xx/timeout) retry with backoff in the client; *validation* failures
trigger a repair round that feeds the exact error and the previous output
back to the model. If repair also fails, the generation is persisted as
`failed` with the error — never a half-parsed result. The case-count contract
(3–5) is enforced: too many are truncated (recorded), too few trigger one
repair, and a persistent shortfall is surfaced rather than hidden. "It
usually works" is explicitly not the design — malformed output has a defined,
recorded outcome.

**Duplicate-submission policy.** Each generation carries an
`input_fingerprint` = SHA-256 over the selection's node content hashes
(order-independent) + prompt version + provider + model + case-count params.
Re-POSTing an unchanged selection returns the prior completed generation with
`reused: true` and spends no tokens; `force: true` deliberately re-runs and
records a new immutable generation. **Rationale:** because selections are
version-pinned, identical inputs are genuinely deterministic, so a silent
duplicate is almost always an accidental double-submit — but regeneration
after a prompt or model change is legitimate and must stay possible. Both the
reuse and the force path keep a full audit trail.

## 6. Deviations from the suggested stack

None material. FastAPI + Pydantic + SQLAlchemy + SQLite as specified. For the
NoSQL requirement I default to a **JSON file store** (justified in §1: zero-
setup review) with a drop-in Mongo implementation behind the same interface,
which the brief explicitly permits.

---

## Decision log (required)

**1. What's most likely to silently give wrong results without erroring, and
how would you catch it?**

The fuzzy version matcher. If it mismatches two similar paragraphs, nothing
errors — but a test case gets silently attributed to, or marked stale
against, the wrong node, which is exactly the "stale traceability" failure the
brief is about. I catch it three ways: the reflow stage removes the most
common false-positive source (pagination); a regression test pins the exact
v1→v2 summary and specific per-node verdicts, so any drift in matching breaks
CI; and every MODIFIED carries its similarity score into the API, so a human
reviewing staleness sees a suspiciously low number rather than a bare
"changed" flag. What I can't catch automatically is a semantically inverted
edit with high lexical similarity — that's acknowledged in §4, not papered
over.

**2. Where did you choose simplicity over correctness, and what breaks first
in production?**

Matching is greedy (best candidate per node in order), not a global optimal
assignment; and ingestion is a single synchronous transaction on SQLite. For
this document both are fine. In production the first thing to break is
concurrency: two overlapping uploads of the same document, or a very large
manual, will hit SQLite's single-writer lock and the greedy matcher's
O(n·m) fuzzy pass. The fix is a real DB (Postgres) + a background job for
ingestion, but that's over-building for the brief.

**3. Name one input you did not handle, and what the system does when it sees
it.**

An **encrypted / password-protected PDF**. The parser opens with PyMuPDF and
raises a typed `ParserError` that the API surfaces as a clean `422` with a
message — it does not hang, crash, or silently produce an empty tree. A
second, subtler one I know I don't handle: a **multi-column page**. PyMuPDF's
reading order can interleave columns, and I'd mis-order paragraphs without
erroring. The CT-200 manual is single-column so it doesn't arise here, but on
a two-column regulatory doc the hierarchy would be quietly wrong — this is the
honest weak spot I'd flag before reusing the parser elsewhere.

---

## What I'd do with more time

- Replace greedy matching with a Hungarian-style optimal assignment over the
  similarity matrix, and add a semantic similarity signal (embeddings)
  alongside the lexical one so a threshold change and a wording tweak get
  *different* severities.
- Structured table-cell diffing (which cell/row changed) rather than a
  word-diff over the flattened grid.
- Move ingestion to a background worker and the store to Postgres + Mongo for
  real concurrency.
- A small evaluation harness scoring generated test cases against the source
  for coverage and executability.
