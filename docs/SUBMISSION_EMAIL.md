# Submission Email (template)

> Fill in the repo and approach-doc links before sending. Keep it short.

---

**Subject:** CT-200 take-home submission — DocTrace

Hi <name>,

My submission for the CT-200 assignment is ready.

- **Repository:** <github-repo-url>
- **Approach document:** <github-repo-url>/blob/main/docs/APPROACH.md
- **README (setup + the v1→v2 flow):** <github-repo-url>/blob/main/README.md

**What it is.** A FastAPI backend that parses the CT-200 manual into a
versioned, browsable tree, generates traceable QA test cases from
version-pinned selections via an LLM, and keeps that traceability honest when
the document is re-ingested — with staleness verdicts you can actually query.

**Running it end-to-end.** `make run` then `make demo` walks the full
v1→v2 + staleness flow (the README has the manual curl version too). The
default LLM provider is a deterministic offline mock, so it runs with no keys;
set `LLM_PROVIDER=groq` + `GROQ_API_KEY` for a real model.

**Where I'd point your attention.** The approach doc's decision log is the
honest core: what can silently go wrong (fuzzy matching), where I traded
correctness for simplicity (greedy matching, sync ingestion), and an input I
don't handle (encrypted PDFs → clean 422; multi-column pages → known-weak).
The version matcher's reflow stage and the two-layer staleness design
(materialised flag + retrieval-time chain walk) are the parts I'd most like to
walk through.

Happy to screen-share and make a live change to any part of it.

Thanks,
<your name>
