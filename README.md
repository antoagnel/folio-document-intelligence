# Document Intelligence Agent

[Project guide](PROJECT_MASTER.md) · [UI design system](UI_DESIGN_SYSTEM.md) · [Changelog](CHANGELOG.md)

Use Ctrl/Cmd+K to open Search. In Documents, sort the filtered list by name or upload order and use Manage to see metadata or open pages. The evidence viewer supports zoom and fit controls. On phones, press Escape or use the close button to dismiss navigation.

The Folio dashboard uses Next.js, React and Tailwind. The local FastAPI service stores uploads, parses documents, runs English OCR and indexes clause embeddings in Chroma. SQLite holds the source text, clauses and chunks.

Use Folio to compare revisions of a service agreement, inspect the passages behind changes, and check whether a question can be answered from the documents. Start with **Load demo data**, open **Comparison** and inspect the V3 payment deadline. **Findings** shows the conflicting deadline in clause 12.1. Select a citation to see the page.

## Start with Docker Compose

From the repository root with a running Linux container engine and Docker Compose, run

```sh
docker compose up
```

Open [Folio](http://127.0.0.1:3000) or [API docs](http://127.0.0.1:8000/docs). The first build requires internet access. First indexing downloads the embedding model unless cached. Allow several GB of memory and disk. The dashboard waits for the API health check. Both published ports bind to loopback.

The `library` and `reports` volumes retain container data across `docker compose down`. Host uploads and results remain separate. Run `docker compose exec api python -m eval.run` to populate Evaluation in the container. Use `docker compose cp api:/app/eval/reports/. eval/reports/` to copy reports out. Configure the variables listed in [Compose](docker-compose.yml) through the shell or a root `.env`. Local model paths must exist inside the container.

**Verification limit** — The Compose file passed schema validation. This workstation had no Docker engine, so image builds and container startup remain unverified. The native setup below was tested. See [test results](docs/TEST_RESULTS.md) and [technical documentation](docs/TECHNICAL_DOCUMENTATION.md).

## Architecture

```mermaid
flowchart TD
    UI[Next.js dashboard] -->|Same-origin proxy| API[FastAPI]
    API --> Upload[Validate and preserve original]
    Upload --> Parse[PDF, Office and image readers]
    Parse --> OCR[Tesseract for scans]
    Parse --> DB[(SQLite and stored pages)]
    OCR --> DB
    DB --> Index[Segment clauses and embed chunks]
    Index --> V[(Chroma)]
    API --> QA[Retrieve, rerank, generate and verify]
    V --> QA
    DB --> QA
    DB --> Compare[Align clauses and compare terms]
    Compare --> Report[Risk, contradictions and missing information]
    Report --> API
    QA --> API
    Eval[Isolated gold evaluation] --> API
    Eval --> Results[EvalResult and Markdown]
    Results --> UI
```

## Run the dashboard

Start the backend below. In a second PowerShell terminal at the repository root, use Node.js 22 or newer and run

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev -- --hostname 127.0.0.1
```

Open [Folio](http://127.0.0.1:3000) and click **Load demo data**. The three PDF agreements go through upload, parsing and indexing. The first model load may take several minutes. Expand a library row for metadata and page previews. Use revision selectors to control comparison order. Click a citation to highlight its source. Word and Excel use logical text pages.

Next.js proxies requests to `http://127.0.0.1:8000`. Set `API_URL` in the frontend process to change it. The F08 dashboard uses read-only API routes for demo PDFs, index status, keyword and semantic searches, and rendered PNG pages.

For the browser smoke test, install `requirements-test.txt` and Chrome, then run the following from the repository root. The test starts temporary servers and stores test documents separately. Set `SMOKE_MODEL` to a local Sentence Transformers model path to override the default.

```powershell
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m frontend.smoke
```

## Run the backend

From the repository root in PowerShell, use Python 3.11 or newer. Skip the first line if you already have a virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [Swagger UI](http://127.0.0.1:8000/docs), expand **POST /documents**, select **Try it out**, choose one file from [data/demo](data/demo/), optionally enter a version such as `V2`, and click **Execute**. Swagger assets are served locally. Keep this unauthenticated service on localhost.

## API reference

Use the API base URL `http://127.0.0.1:8000`. The [OpenAPI schema](http://127.0.0.1:8000/openapi.json) defines request bodies and responses. Send JSON for analysis operations and multipart form data for uploads.

| Method | Path | Result |
| --- | --- | --- |
| POST | `/documents` | Multipart `file` and optional `version_label`. Returns the document with status 201. |
| GET | `/documents` | List uploaded documents. |
| GET | `/documents/{id}` | Fetch metadata for one document. |
| GET | `/demo/{version}` | Download the V1, V2 or V3 fixture PDF. |
| GET | `/indexed` | List IDs with indexed chunks. |
| GET | `/documents/{id}/pages/{page}/image` | Read a rendered PNG by one-based page number. |
| GET | `/search` | Supply `q`, optional `mode=semantic` or `mode=keyword` and optional `document_id`. |
| GET | `/evaluations` | List runs and return the latest summary or select a `run_id`. |
| POST | `/documents/{id}/parse` | Parse the upload and return a `ParsedDocument`. Repeat calls reuse saved pages. |
| GET | `/documents/{id}/parsed` | Read the saved result. Returns 404 before parsing. |
| POST | `/documents/{id}/index` | Index a parsed document. Returns the clause count, chunk count and embedding model. |
| POST | `/qa` | Ask a question with optional `document_id` and `version_label` filters. |
| POST | `/summarize` | Return short or long extractive summaries with section citations. |
| POST | `/extract` | Validate structured data against an inline JSON Schema and return field evidence. |
| POST | `/query` | Route questions to lookup, comparison, summary or extraction. |
| POST | `/compare` | Compare two or three indexed uploads in the supplied order. |
| POST | `/analysis/report` | Analyze one to three indexed uploads. Choose `format=json`, `format=markdown` or `format=pdf`. |
| DELETE | `/documents/{id}` | Remove the record, original, derived files and index entries. Returns 204. |

Accepted formats are PDF, DOCX, XLSX, PNG, JPG/JPEG and TIF/TIFF. The default limit is 20 MiB per file. Empty files return 400, oversized uploads 413, invalid formats 415 and unknown IDs 404. Upload validates file type and preserves the original bytes. Extracted metadata starts empty, and page count and OCR confidence start as null.

The defaults use `storage/documents.db` and `storage/originals/<id>.<extension>`. See [.env.example](.env.example) for optional overrides. Keep secrets in local environment variables and out of source control. The default generator is an offline mock. The binary judge is dedicated to evaluation.

## Parse an upload

In Swagger, copy the upload's `id` into **POST /documents/{id}/parse** and click **Execute**. Try the [V2 PDF](data/demo/service_agreement_V2.pdf). Page 1 uses OCR and page 2 uses native text. The server updates the document's page count and OCR confidence. Existing F01 databases gain a JSON `pages.layout` column at startup.

The [Python parser](backend/parsing/__init__.py) also exposes `parse_document(path, output)` for a local file and a dedicated output directory. The API stores rendered PNGs and embedded images under `storage/parsed/<id>/`. Image paths are relative to that directory.

- PDF pages render at 144 dpi. Line, block and image boxes use PDF points from the top left in `[left, top, right, bottom]` order. Multiply by two for rendered pixels. pdfplumber extracts ruled tables from native PDF content.
- Pages without a text layer and standalone images use Tesseract through `tesserocr` and the packaged English model. Direct image boxes use oriented image pixels. Each TIFF frame is a page. Scores range from 0 to 1. Pages average recognized line scores, blank OCR pages score zero, and document averages exclude native pages. A null score means OCR was unused.
- Word uses explicit page breaks for logical pages. Paragraph styles, heading levels, typed numbers, automatic list IDs and levels, simple decimal numbering and tables are retained. Word's automatic pagination and complex list labels are unavailable.
- Each worksheet becomes a table with a sheet name and a grid of A1 references. Formulas are kept as text. Office documents have no invented page geometry. Parsing limits expanded Office packages to 128 MiB and each worksheet grid to one million cells.

## Summarize and extract after parsing

After parsing, **GET /documents/{id}** includes a `classification` of contract, invoice, report or other. The file extension remains in `doc_type`. Metadata includes recognized parties, ISO dates, original amounts and evidence. A supplied version label takes precedence over one detected in the text. Calling parse on an older cached upload fills missing metadata.

Use **POST /summarize** with `{"version_label":"V1","length":"short"}`. Short selects up to three statements across sections and long returns up to fifteen. Use `document_id` instead of a version if several uploads share a label. Both summary and extraction work before indexing.

For **POST /extract**, supply a self-contained JSON Schema 2020-12 object without references.

```json
{
  "version_label": "V1",
  "schema": {
    "type": "object",
    "properties": {
      "monthly_fee": {"type": "number"},
      "payment_term_days": {"type": "integer"},
      "parties": {"type": "array", "items": {"type": "string"}}
    },
    "required": ["monthly_fee", "payment_term_days", "parties"]
  }
}
```

Evidence keys use JSON pointers such as `/monthly_fee`. Extraction uses known metadata, labeled values and numeric terms. Unsupported required fields or schema violations return `CANNOT_BE_ESTABLISHED`. Invalid schemas return 422.

The F07 router accepts **POST /query** with a `question` and returns `route` and `result`. Try `{"question":"What changed between V1 and V3?"}` after indexing both revisions. Comparison returns the full comparison for the requested versions. Supply ordered `document_ids` for ambiguous labels. Extraction questions also require `schema`. The original **POST /qa** remains available for direct lookup.

## Index a parsed document

After parsing, use the same upload ID in **POST /documents/{id}/index**. Calling this before parsing returns 409. The [segmenter](backend/structure/clause_segmenter.py) retains printed numbering, including gaps and repeated sublabels. A clause can span pages. Its `bbox_list` links each source line to a page, box and character range within the clause.

Each short clause produces one chunk. Longer clauses use windows of up to 1,200 characters with 160 characters of overlap. A chunk keeps its section path, clause ID and the union of its source boxes on its first page.

The first index request downloads the configured Sentence Transformers model to `storage/models/` if needed. The default `BAAI/bge-m3` weights are about 2.3 GB. Embedding runs locally. To switch models, set `EMBEDDING_MODEL` in `.env`, restart the service and index each document again.

Chroma stores model-specific collections in `storage/chroma/`. Vector IDs match SQLite chunk IDs. Metadata includes the document ID, version label, page, clause ID, section path and box. A missing label is an empty string. A missing box uses the string `"[]"` because Chroma rejects empty arrays. Physical boxes are numeric arrays in the parsed page's units.

## Ask a question

After indexing, try this request in **POST /qa** using the version label supplied at upload.

```json
{"question": "What is the late fee?", "version_label": "V2"}
```

The search retrieves up to `QA_TOP_K` candidates (default 8) from Chroma. It checks the configured similarity threshold (`QA_THRESHOLD`, default 0.55), clause references and keyword overlap. The offline mock selects a source line. Each claim must reproduce a complete line from the cited chunk, clause and stored page. Markers such as `[1]` refer to entries in `evidence`. Office sources without coordinates use an empty box. Confidence is a ranking score.

When evidence is insufficient or verification fails, the response carries `CANNOT_BE_ESTABLISHED` and reports filters and searched chunks in `verifier_result`. The extractive approach can miss paraphrases and questions that require several passages.

## Compare revisions

Upload, parse and index each version, then send its actual document ID in chronological order to **POST /compare**.

```json
{"document_ids": ["id-for-V1", "id-for-V2", "id-for-V3"]}
```

The response lists adjacent clause pairs by severity, including unchanged and renumbered clauses. Supply just V1 and V3 for a direct comparison. Each term row has a `values` array in request order. A null cell means no matching term was extracted. Percentages are normalized to fractions. Office terms retain empty boxes for logical pages.

The [F05 comparison code](backend/compare/) combines printed numbers, headings, text similarity and mean chunk embeddings. The default mock uses deterministic fallback rules. Model-suggested methods must occur in a source quote, and a model judgment cannot override numeric differences. Severity is rule-based. Run `python -m pytest tests/test_compare.py -qs` for demo precision and recall.

## Export an analysis report

In Swagger, use **POST /analysis/report** with the same ordered document IDs as comparison. The default format is JSON. The Markdown and PDF options return downloadable files. A single ID runs the within-document checks only.

```json
{"document_ids": ["id-for-V1", "id-for-V2", "id-for-V3"], "document_type": "service_agreement"}
```

The F06 report ranks findings by severity. Numeric checks compare values in matching text contexts within a revision. Each verified contradiction cites at least two passages. Missing checklist items show the indexed pages and clauses searched with `CANNOT_BE_ESTABLISHED`. Added and removed clauses identify the other revision searched. Keyword searches can miss unusual phrasing.

Set `CHECKLISTS` in the environment to a JSON mapping of document types to topics. The default service agreement checklist covers governing law, termination notice, liability cap, payment terms, confidentiality and dispute resolution. Set `OCR_WARNING_THRESHOLD` between 0 and 1 to change the default 0.97 warning threshold. Warnings use cited OCR lines and pages, including scanned pages searched for missing information.

## Evaluate the demo

With the project virtual environment active and `requirements-test.txt` installed, run

```powershell
python -m eval.run
```

The F09 runner starts FastAPI in process. It indexes the three PDFs in a temporary library, sends every gold question to `/qa` and compares adjacent versions through `/compare`. Your uploads stay separate. On first use it downloads BGE-M3 and the Qwen2.5 0.5B Instruct judge to the storage model cache. Allow several GB of disk and RAM. Set `EMBEDDING_MODEL` and `EVAL_JUDGE_MODEL` to compatible local directories for offline use. The judge uses a chat template and single-token Yes and No choices. No document text leaves the machine with the default configuration.

Open **Evaluation** in Folio after a run. `GET /evaluations` returns the latest report and available UTC run IDs. Use `?run_id=...` for a previous run. Each run writes a Markdown file under `eval/reports/` and one SQLite EvalResult per question containing both outputs. The first row also holds the summary. Temporary document IDs refer to the isolated run.

Plain RAG uses the same dense hits and generator as the pipeline, skipping reranking, thresholding and verification. This compares the combined safeguards. The default mock copies a candidate line. The local judge grades prose against the reference, including mixed answers after exact normalized numbers and dates pass. Treat its decisions as estimates. Inspect errors before drawing conclusions.

Citation accuracy measures the fraction of supplied citations matching both their source and a gold passage. Faithfulness measures the fraction of non-abstentions with every claim copied from its cited source. An irrelevant quote can be faithful. Hallucination rate counts unsupported responses and answers to unanswerable questions once per question. Recall@k counts retrieved gold clause locations across questions. Change F1 compares destination revision, clause number and change type, excluding unchanged renumbering. Empty denominators display N/A.

## Generate and test

The demo files are included. Run the generator only to rebuild them.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe data/demo/generate_demo.py
.\.venv\Scripts\python.exe -m pytest -q
```

The generator replaces only the [three PDF/DOCX pairs and V2 scan](data/demo/). The [answer key](data/demo/answer_key.json) and [40 gold questions](eval/gold_questions.json) stay independent so rerunning the generator cannot silently update the expected results.

## Reading the fixtures

- Use the PDFs for page citations. The DOCX copies contain the same clauses as editable text. The [V2 scan](data/demo/service_agreement_V2_page_1.png) is a simulated grayscale scan embedded as the entire first page of the V2 PDF. The V2 DOCX supplies its transcript.
- Each citation identifies the PDF by filename and the clause by its printed number. Pages start at 1. Each `bbox` gives left, top, right and bottom in PDF points from the top left. Multiply by two for pixels in the 144 dpi scan.
- The [answer key](data/demo/answer_key.json) covers all ten cases in [SPEC section 8](SPEC.md#8-demo-dataset-planted-items--answer-key). V2 removes clause 9, rewords clause 11 and renumbers clause 7 to 7.1. V3 retains these edits, changes both payment terms and adds clause 13. Clause 12.1 stays at 30 days throughout.
- The gold set has 28 answerable questions and 12 with `CANNOT_BE_ESTABLISHED`. Missing information has a search scope and no fabricated quote. Tests check document contents, scan layout, OCR output and verbatim citations.

## Evaluation results and limitations

The [saved benchmark](eval/reports/20261215T224739533749Z.md) used all 40 gold questions, BGE-M3, the extractive mock and a local Qwen2.5 0.5B judge.

| Metric | Pipeline | Plain RAG |
| --- | ---: | ---: |
| Answer accuracy | 15/40 (37.5%) | 16/40 (40%) |
| Citation accuracy | 4/4 | 24/40 |
| Faithfulness | 4/4 | 40/40 |
| Hallucination rate | 0/40 | 12/40 |
| Abstention precision | 12/36 | Undefined |
| Abstention recall | 12/12 | 0/12 |
| Retrieval recall@8 | 36/36 | 36/36 |

The pipeline abstained on 24 answerable questions. Its perfect citation score covers four answers. The judge rejected a correct answer on Q17 and accepted incomplete baseline comparisons on Q24 and Q27. Scores remain unadjusted. Change detection matched all five planted changes (F1 1.00). This small synthetic corpus does not establish performance on other contracts.

This is a local, single-workspace application. Anyone with API access can read or delete documents. Upload checks and prompt filtering reduce risk but cannot guarantee safe parsing or detect every malicious instruction. Use trusted inputs and review the source evidence. OCR is English-only. Exports support JSON, Markdown and PDF. Classification, topic matching and risk scoring are heuristic.

## How this was built

The human-directed Codex agent workflow divides the [specification](SPEC.md) into fragments F00–F11. For each step the agent reads the [rules](AGENTS.md), follows one prompt, adds tests, records results and proposes a commit. Human review at each step covers the diff, test output and demo behavior. The [agent log](AGENT_LOG.md) records agent work and limitations. It does not certify human sign-off.

F00–F03 cover fixtures, ingestion, parsing and indexing. F04–F07 cover Q&A, comparison, analysis and document APIs. F08–F09 add the dashboard and evaluation. F10 (Tamil and DOCX export) has no prompt or implementation entry in this checkout. F11 covers hardening, packaging, verification and disclosure.
