# Agent log

## 2026-12-15 · F00 · Foundation and demo dataset

- **Agent and scope** — Codex followed the F00 prompt. No application code or later fragments were started.
- **Changes** — Created the directory structure, ignored local storage and the virtual environment, and added setup instructions, dependencies, the generator, six agreements, one scan, the ten-item answer key, 40 gold questions and tests. Initialized this log because the checkout had no log or template.
- **Decisions** — Used the evidence fields in SPEC section 7. AGENTS.md refers to section 5, which lists judging signals. V2 renumbers 7 to 7.1 and rewords 11. The payment window remains 30 days until V3. The key assigns High severity to the fee increase and added data protection, and Low to renumbering and rewording.
- **Verification** — Ran the generator on Python 3.11.9. Both `python -m pytest -q` and `pytest -q` passed all 13 tests after fixing the direct pytest command's initial import error with `pytest.ini`. Verified 28 answerable and 12 unanswerable questions, clause differences, image-only V2 page 1, quote locations and ignored storage. `pip check` found no broken requirements.
- **Limitations** — The scan is simulated. Its quotes are checked against the editable transcript and the corresponding V1 layout. OCR and model performance were outside F00.
- **Proposed commit** — `F00: foundation [built by Codex agent]`

## 2026-12-15 · F01 · Backend and upload

- **Agent and scope** — Codex implemented the F01 prompt using the section 7 contracts. Work stopped at ingestion.
- **Changes** — Added the ten SQLite models, four FastAPI document operations, locally served Swagger UI, environment settings, a schema-validating mock LLM wrapper, dependency lists and tests. Updated the README and environment example.
- **Decisions** — Defaulted to a configurable 20 MiB file limit and optional version labels. Originals use generated IDs to avoid collisions. DELETE removes the original along with its row. Metadata lists start empty, and page count and OCR confidence remain null.
- **Verification** — Both `pytest -q` and `python -m pytest -q` passed 38 tests. `pip check` passed. Used headless Chrome with a temporary Uvicorn server and database to submit the six agreements and one PNG through Swagger at `/docs`. All seven returned 201 and matched the source bytes. Tests also covered XLSX, JPEG, TIFF, invalid files, size limits, persistence, deletion, rollback, evidence checks and mock retries.
- **Limitations** — Local service without authentication. Format checks do not provide malware scanning. No extraction, OCR or live LLM integration was attempted. The temporary server stopped after verification.
- **Proposed commit** — `F01: backend + upload [built by Codex agent]`

## 2026-12-15 · F02 · Parsing and OCR

- **Agent and scope** — Codex implemented the F02 prompt. Work covered parsing and page persistence only.
- **Changes** — Added the [unified parser](backend/parsing/__init__.py), PyMuPDF page images and geometry, pdfplumber tables, offline Tesseract line recognition, Word structure, spreadsheet cells and embedded images. Added the SQLite page layout column and startup upgrade, parse and read endpoints, tests, dependencies and README instructions.
- **Decisions** — Parsing is an explicit, cached action for existing and new uploads. PDF boxes use points and standalone image boxes use oriented pixels. Word pages follow explicit breaks and each worksheet is a logical page. Page scores average OCR lines and document scores average only OCR pages.
- **Verification** — All seven demo assets parsed and round-tripped through temporary SQLite storage. Tesseract 5.5.4 returned mean line confidence 0.9578 on V2 PDF page 1 and its standalone PNG. The scan yielded the 30-day and 2% passages verbatim. V2 page 2 used native text. Final `pytest -q` passed 52 tests and `pip check` passed. Coverage includes PDF tables, automatic numbering, worksheet images, JPEG, transparent PNG, TIFF frames, schema upgrade, restart, rollback and deletion.
- **Limitations** — English OCR confidence is an engine score, not measured accuracy. Word pagination is logical and complex automatic list labels are not reconstructed. Scanned table grids are not inferred from OCR. Expanded Office packages are limited to 128 MiB and worksheet grids to one million cells.
- **Proposed commit** — `F02: parsing and OCR [built by Codex agent]`

## 2026-12-16 · F03 · Clause segmentation, chunking and embeddings

- **Agent and scope** — Codex implemented the F03 prompt through local indexing only.
- **Changes** — Added [backend/structure](backend/structure/), the index endpoint, SQLite clause and chunk persistence, configurable Sentence Transformers embeddings, persistent Chroma storage, deletion cleanup, tests and setup notes.
- **Decisions** — Use 1,200-character windows with 160 characters of overlap. Each chunk references its first covered page and retains the source clause ID. Clause line spans preserve all page locations. Chroma uses the string `"[]"` for absent geometry and an empty string for missing version labels.
- **Verification** — All 63 tests passed and pip check passed. Both PDF and DOCX yielded 15, 14 and 15 clauses in V1, V2 and V3 respectively. Tests used real Chroma with a deterministic test encoder. A separate offline run used the cached BAAI/bge-m3 model on V2 PDF, produced 14 normalized 1,024-dimensional vectors, reopened Chroma and verified the count and clause 5.2 vector and metadata.
- **Limitations** — Unstyled heading recognition is heuristic. Word provides logical pages without physical boxes. The first model download needs about 2.3 GB. No cross-version alignment or retrieval was implemented.
- **Proposed commit** — `F03: clause segmentation, chunking and embeddings [built by Codex agent]`

## 2026-12-16 · F04 · Evidence-locked Q&A

- **Scope** — Codex implemented the F04 prompt in [backend/qa](backend/qa/), the existing LLM wrapper and FastAPI.
- **Decisions** — Retrieve eight filtered Chroma hits by default, rerank using lexical overlap and require similarity of at least 0.55. The offline mock selects an extractive answer. Verify each claim against the chunk, clause and page before assigning markers. Reject the entire draft if any claim fails. Record the search in verifier_result.
- **Verification** — All 67 tests passed and pip check passed. Tests cover filters, citations, weak retrieval, late delivery, injection, false claims and fabricated quotes. In a separate offline BGE-M3 run on the V2 scan, the first payment-term question abstained. After normalizing payment-term wording, the rerun cited the 30-day window, 2% fee and USD 4,000 monthly fee and abstained on the late-delivery penalty.
- **Limitations** — The default generator selects one source line. Lexical checks can miss paraphrases. Office citations have empty boxes when the parser supplies no physical coordinates. No live LLM was tested.
- **Proposed commit** — `F04: evidence-locked Q&A [built by Codex agent]`

## 2026-12-16 · F05 · Clause and term comparison

- **Scope** — Codex implemented the F05 prompt in [backend/compare](backend/compare/) and added POST /compare, setup notes and tests.
- **Decisions** — Compare adjacent revisions in request order. Align one-to-one using content, headings, numbers and cosine similarity. Store terms with verified source lines and allow empty boxes for logical Office pages. The mock uses deterministic fallbacks. Model suggestions and judgments pass through the existing schema-validating wrapper.
- **Verification** — After fixing missing-heading handling, all 72 tests passed. Pip check passed. For each of PDF and DOCX, five unique changed clauses matched the answer key with zero false positives or misses, precision 1.000 and recall 1.000. Renumbering was checked separately. A separate offline BGE-M3 run confirmed all five changes and the renumbering on the three PDFs and the V1 to V3 pair.
- **Limitations** — Metrics cover demo content changes only. Alignment and severity are heuristic. Live LLM quality was not evaluated. Contradiction and missing-clause detection remain outside this fragment.
- **Proposed commit** — `F05: clause and term comparison [built by Codex agent]`

## 2026-12-16 · F06 · Contradictions, missing information and reports

- **Scope** — Codex implemented the F06 prompt under [backend/analysis](backend/analysis/), with POST /analysis/report, configurable checklists and OCR warnings, and JSON, Markdown and PDF exports.
- **Decisions** — Check conflicts within one revision, then combine verified findings with adjacent F05 changes. Keep search scopes for missing information. Require two verified passages for contradictions and abstain when a reference lacks corroboration. Default to the service agreement checklist and a 0.97 OCR warning threshold.
- **Verification** — All 74 tests passed and pip check passed. Tests matched the V3 payment conflict, missing governing law across the three versions, V2 scan warnings and removed liability cap. Checked Markdown and extracted PDF content, date and amount conflicts, reference targets, proposed opposing duties and rejection of invalid candidates.
- **Limitations** — Matching numeric contexts and checklist keywords can miss paraphrases. Tests used a deterministic encoder and mock or injected model outputs. No live LLM was evaluated.
- **Proposed commit** — `F06: contradiction checks, missing information and report exports [built by Codex agent]`

## 2026-12-16 · F07 · Summaries, extraction, classification and routing

- **Scope** — Codex implemented the F07 prompt with POST /summarize, /extract and /query, Pydantic contracts, OpenAPI descriptions, post-parse metadata and tests.
- **Decisions** — Preserve the storage extension in doc_type and expose classification separately. Prefer user-supplied version labels. Summaries select up to three or fifteen source statements. Extraction uses inline JSON Schema 2020-12 objects and field-level evidence. The new router leaves direct /qa lookup intact and reuses /compare for change questions.
- **Verification** — All 80 tests passed and pip check passed. Exercised all four document categories and routes, version ambiguity, verbatim summary citations, nested extraction, invalid schemas, abstention and generated OpenAPI operations.
- **Limitations** — Classification, routing and field recognition are heuristic. Summaries are extractive. Schema references are unsupported. Routing tests used a deterministic test encoder with real Chroma and the offline mock.
- **Proposed commit** — `F07: summaries, structured extraction, classification and query routing [built by Codex agent]`

## 2026-12-16 · F08 · Document dashboard

- **Agent and scope** — Codex implemented only the F08 prompt.
- **Changes** — Added a responsive Next.js and Tailwind dashboard for uploads, metadata, search, cited Q&A, comparison, findings, evidence and analytics. Added demo loading, setup instructions, API tests and Playwright checks.
- **Decisions** — Used a same-origin proxy and added read-only FastAPI routes for bundled PDFs, index status, rendered pages and search. Demo loading processes all three PDFs through the existing ingestion pipeline.
- **Verification** — All 81 pytest tests, pip check and the production build passed. Playwright passed in Chrome with local BGE-M3 and the mock LLM. Checked all seven views, repeat demo loading, highlighted evidence, mobile navigation and DOCX upload. Corrected two test selectors and added an icon after a browser 404. The final run reported no HTTP failures.
- **Limitations** — DOCX and XLSX use text evidence when no rendered page exists. Keyword search returns up to 100 matches. Browser coverage was limited to Chrome.
- **Proposed commit** — `F08: document intelligence dashboard [built by Codex agent]`

## 2026-12-16 · F09 · Evaluation

- **Agent and scope** — Codex implemented the F09 prompt only.
- **Changes** — Added `python -m eval.run`, a local binary text judge through the shared LLM wrapper, independent scoring, versioned EvalResult records, Markdown reports, the Evaluation dashboard, tests and usage notes.
- **Decisions** — Isolated the demo PDFs from workspace uploads. Plain RAG reuses the exact dense hits and mock generator, skipping reranking, eligibility checks and verification. Change F1 matches destination revision, clause and change type. Scores include denominators.
- **Verification** — 84 pytest tests passed, pip check passed, Next.js built and Chrome smoke tests passed with an empty database and a populated UI fixture. Ran the [40-question benchmark](eval/reports/20261215T224739533749Z.md) with BGE-M3 and Qwen2.5 0.5B Instruct. Confirmed 40 saved records and an exact match between the dashboard API summary rendered as Markdown and the saved report.
- **Limitations** — Pipeline accuracy was 37.5% versus 40% for plain RAG. The pipeline abstained on 24 answerable questions, despite full retrieval recall. Citation accuracy covered only four pipeline answers. The judge rejected a correct CSV and portal answer on Q17 and accepted incomplete baseline comparisons on Q24 and Q27. Scores remain unadjusted. Change F1 was 100% on five planted changes.
- **Proposed commit** — `F09: evaluation harness and baseline dashboard [built by Codex agent]`

## 2026-12-16 · F11 · Hardening, packaging and verification

- **Agent and scope** — Codex followed the F11 prompt. F10 was outside this request and has no prompt or implementation entry in this checkout.
- **Changes** — Streamed uploads through the Next.js proxy, hardened Office and image checks, expanded injection and upload regression tests, excluded sensitive files, added non-root Docker targets and Compose, updated the README and wrote [technical documentation](docs/TECHNICAL_DOCUMENTATION.md) and the [section 10 audit](docs/TEST_RESULTS.md).
- **Decisions** — Published ports only on loopback and kept container storage separate from host uploads. Reported the existing F09 benchmark separately from the controlled F11 harness tests. Human review is part of the workflow, with no independent sign-off claimed.
- **Verification** — 89 pytest cases passed with zero skips or failures. Pip check, the production Next.js build and Chrome Playwright smoke suite passed. Both fixture formats yielded five true changes and no false or missed changes. Checked all 18 README operations against OpenAPI and checked local documentation links. Targeted credential patterns found no matches in 83 candidate text files. Both Compose services passed JSON Schema validation.
- **Limitations** — Neither Windows nor Ubuntu under WSL had an available Docker engine. Image builds, startup and volume persistence remain unverified, so SPEC section 10 stays open. The local application lacks access controls and parser isolation. The security checks are limited to the reviewed code and cases. English OCR and JSON, Markdown and PDF reports remain the supported scope.
- **Proposed commit** — `F11: harden uploads, package the app and document verification [built by Codex agent]`
## 2026-12-16 · Website wording and prompt cleanup

- Removed the shared sidebar attribution and deleted the prompts directory at the user's explicit request, overriding the prompt retention rule for this change. Retained historical notes and removed broken prompt links.
- The production build and all 89 pytest cases passed. No matching attribution remained in frontend or backend source or the rebuilt site JavaScript and HTML.

## 2026-12-16 · Document management controls

- Added visible Manage and Delete buttons to each document on desktop and mobile. The dashboard proxy now accepts document deletion. Confirmation precedes deletion and the library, selection and cached views update afterward.
- The production build and all 89 pytest cases passed. Chrome smoke tests exercised expansion, cancellation and confirmed deletion of a temporary DOCX followed by a reload.

## 2026-12-16 · Workspace design review

- Refined the shared layout and eight existing views, added local sorting, pagination, keyboard navigation and evidence zoom. Preserved backend contracts, calculations, dependencies and deletion confirmation.
- Added the [project guide](PROJECT_MASTER.md), design and architecture notes, status, changelog and handoff. Updated the README and browser tests.
- The production build, 89 pytest cases and Chrome smoke checks passed. Reviewed viewport screenshots and corrected focus timing, cramped headings and phone form layout. See [verification scope](IMPLEMENTATION_STATUS.md) for fixture use and browser limitations.

## 2026-12-16 · GitHub publication

- Prepared the accumulated project for origin/main at the user's request. Reviewed the staged paths and checked common credential patterns. Local storage, models, environment overrides and build artifacts remain ignored.
