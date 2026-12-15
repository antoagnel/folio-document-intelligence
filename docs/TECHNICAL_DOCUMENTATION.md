# Folio technical documentation

Verified on 16 December 2026 against the local application, OpenAPI output and SQLAlchemy metadata. See the [architecture and API reference](../README.md#architecture) and [verification record](TEST_RESULTS.md).

## Runtime and data ownership

The production Next.js application forwards GET, POST and document DELETE requests under `/api` to FastAPI. FastAPI also exposes Swagger at `/docs`. The local OpenAPI document contained 18 operations across 16 paths. Manage expands document details. Delete requests confirmation before removing the original, derived pages and index entries.

| Boundary | Implementation | Output |
| --- | --- | --- |
| Upload | [uploads.py](../backend/uploads.py) and [main.py](../backend/main.py) | Original bytes under a generated ID and an upload record |
| Parse | [parsing](../backend/parsing/) and [metadata.py](../backend/metadata.py) | Text, layout, tables, images, classification and metadata |
| Index | [structure](../backend/structure/) | Numbered clauses, overlapping chunks, normalized vectors and Chroma metadata |
| Search and answers | [dashboard.py](../backend/dashboard.py), [qa](../backend/qa/) and [query_router.py](../backend/query_router.py) | Keyword or semantic hits, routed requests, cited answers or an explicit search scope |
| Review | [compare](../backend/compare/) and [analysis](../backend/analysis/) | Aligned terms, changes, verified conflicts, missing items and JSON, Markdown or PDF reports |
| Evaluation | [run.py](../eval/run.py) and [scoring.py](../eval/scoring.py) | Paired question observations and versioned reports |

SQLAlchemy registered ten tables in the inspected application, grouped below by role. A declared model does not imply that every API response is persisted.

- Source and index records use `documents`, `pages`, `clauses` and `chunks`.
- Contracts for analysis use `evidence`, `answers`, `changes`, `contradictions` and `terms`.
- Evaluation uses `eval_results` keyed by run ID and question ID.

The implementation follows the contracts in [SPEC section 7](../SPEC.md#7-shared-data-contracts). The agent rules refer to section 5, which describes judging signals.

## Source integrity and review

1. Upload, parse and index are separate operations. The dashboard performs all three. Parse results are reused on subsequent requests. Word and spreadsheet pages are logical locations. The viewer uses text when page images are unavailable.
2. Native PDFs retain point coordinates. Rendered pages at 144 dpi use twice those coordinates. Scans use English OCR with line confidence. Image coordinates use pixels. The default warning threshold is 0.97.
3. Dense lookup filters before selecting up to eight hits by default. SQLite supplies the corresponding source records. Reranking checks requested clause references and topic overlap. A similarity threshold of 0.55 applies by default.
4. The default generator copies a candidate line. The verifier checks the marker, chunk, clause span and stored page. An unsupported claim causes abstention. Missing information includes the search scope instead of invented evidence. Confidence is a ranking score.
5. Comparison processes revisions in caller order. Exact clause content gets priority over a weighted match using headings, numbering, cosine similarity and text similarity. Greedy one-to-one matching can miss splits or merges. Normalized terms support numeric checks. A verified contradiction requires at least two source passages.
6. Evaluation runs against temporary copies of three demo PDFs. The persistent database receives paired results and the first result contains the dashboard summary. The Markdown report records the gold hash, models, threshold and failures. Temporary document IDs cannot be used to reopen pages in the main library.

## Security review

| Area | Controls checked in F11 | Residual exposure |
| --- | --- | --- |
| Upload | The proxy streams requests. The API limits POST bytes to the configured file limit plus 64 KiB, then checks exact file size, filename, suffix, MIME and format structure. The default file limit is 20 MiB. | A small compressed document can still be expensive to process. There is no per-user quota. |
| Office | Reject over 10,000 ZIP entries, over 128 MiB declared expansion, ambiguous or unsafe names, VBA project names and macro content types. Manifest and main root checks use defused XML. Spreadsheet formulas stay as strings with external workbook links and VBA disabled. | The checks do not inspect every embedded format or certify files as malware-free. |
| PDF and images | Render through PyMuPDF and read images through Pillow. Check page or frame pixel area. Retain a password-protected PDF as an original and reject unreadable parsing. | Many pages or frames can still consume substantial resources. Native parsers run in the API process. |
| Execution | Original and extracted image paths use generated names. The backend review found no shell invocation, dynamic Python execution of uploads or Office application automation. Model loaders disable remote code. | Only use trusted model repositories and local paths. No application-level parser sandbox was tested. |
| Prompt injection | JSON data envelopes separate instructions from content. Directive filters, schema validation, retries and source checks supplement each other. Three generated DOCX variants exercised the lookup path. | Keyword filters can miss novel wording. Verbatim evidence alone does not guarantee relevance. |
| Secrets | Git excludes local environment files, private key extensions and storage. Docker builds copy explicit application paths. No credentials are required for the default setup. | Pattern checks have limited coverage. Never put credentials in frontend code, demo files, prompts or reports. |
| Access | Compose publishes loopback ports, uses non-root processes and disables privilege escalation. Only a validated rendered image route serves page files. | There is no login, tenant isolation, TLS or application-level encryption at rest. Keep the service private and restrict access to storage and backups. |

## Operation

Start locally as described in the [README](../README.md#run-the-backend). Compose targets `api` and `dashboard` share a [Dockerfile](../Dockerfile). The dashboard calls `http://api:8000` on the Compose network. The API health check reads `/indexed`, which does not warm the embedding model. The first indexing request can take longer than subsequent requests.

The native storage root contains SQLite, originals, derived pages, Chroma and cached models. The container uses named volumes for storage and evaluation reports. Keep database, files and vector index together when backing up a stopped instance. Reports contain document excerpts. Restrict their access like the source documents.

Container build and runtime remain unverified. On an engine-equipped host run `docker compose up --build`, check `docker compose ps`, open the dashboard, load the demo, inspect a cited answer and run `docker compose exec api python -m eval.run`. Restart and confirm that the library and evaluation history persist.
