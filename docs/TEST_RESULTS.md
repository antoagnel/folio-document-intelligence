# F11 verification record

Local run on 16 December 2026, Windows, Python 3.11.9 and Node.js 26.7.0. These results distinguish local execution, saved benchmark observations and configuration checks.

## Executed checks

| Check | Observed result |
| --- | --- |
| `python -m pytest -q -s --tb=short --junitxml=storage/f11-results.xml` | 89 passed in 28.95 seconds. JUnit recorded zero skipped, failed or errored cases. |
| `python -m pip check` | No broken requirements found. |
| `npm.cmd --prefix frontend run build` | Next.js 16.5.2 compiled and generated four static pages. The API proxy route was dynamic. |
| `python -m frontend.smoke` | Playwright dashboard checks passed in headless Chrome against temporary servers using cached BGE-M3 and the mock generator. |
| Local OpenAPI and SQLAlchemy inspection | 18 operations across 16 paths and 10 mapped tables. |
| Compose JSON Schema validation | Both services passed validation with Python jsonschema against the [Compose schema](https://github.com/compose-spec/compose-spec/blob/main/schema/compose-spec.json). Schema SHA-256 `49EB9A1E1DE41315949F302F8E6221BB42ACD6038977F7C0974E38596EC4CDF6`. |
| Docker build and startup | **Unverified.** Windows lacked Docker and Podman. Ubuntu under WSL had no Docker executable or engine socket. |
| Secret handling | A targeted check of 83 candidate text files found zero matches for selected private key, cloud key, token and credential patterns. Git ignored the tested environment, key and storage paths. This check excluded ignored files, binaries and history. |

The [browser script](../frontend/smoke.py) exercised repeat demo loading, filtering, semantic and keyword search, Q&A, citation highlighting, changes, terms, findings, analytics, evaluation and mobile DOCX upload. It used a response fixture for the populated Evaluation view. API tests independently exercised persistence and run selection.

### JUnit breakdown

| Test module | Passed |
| --- | ---: |
| test_documents | 26 |
| test_parsing | 14 |
| test_demo | 13 |
| test_structure | 11 |
| test_document_api | 6 |
| test_qa | 6 |
| test_compare | 5 |
| test_evaluation | 3 |
| test_analysis | 2 |
| test_backend | 2 |
| test_dashboard | 1 |

The [security cases](../tests/test_documents.py) include malformed files, size boundaries, traversal names, duplicate Office parts differing by case and renamed VBA parts. Three [generated instruction-bearing DOCX files](../tests/test_qa.py) yielded abstention on the injected late fee and preserved the separate service fee. Fabricated quotes, changed claim values and invalid markers failed verification. The [workbook test](../tests/test_parsing.py) checked inert formula strings.

## Answer key and evaluation

The [comparison tests](../tests/test_compare.py) printed the following results with a deterministic test encoder.

```text
pdf changed clauses TP=5 FP=0 FN=0 precision=1.000 recall=1.000
docx changed clauses TP=5 FP=0 FN=0 precision=1.000 recall=1.000
```

The five changes are the payment window, late fee, removed liability cap, reworded confidentiality and added data protection. Renumbering was checked separately. [Analysis tests](../tests/test_analysis.py) checked the V3 deadline conflict, missing governing law across all revisions and warnings from the degraded V2 scan. Q&A tests checked late-delivery abstention. Together these cover the ten [answer-key cases](../data/demo/answer_key.json).

The [saved F09 benchmark](../eval/reports/20261215T224739533749Z.md) used BGE-M3, the mock generator and a local Qwen judge. F11 reran the harness tests using controlled model outputs. The numbers below come from the saved run.

| Measure | Pipeline | Plain RAG |
| --- | ---: | ---: |
| Correct answers including correct abstentions | 15/40 | 16/40 |
| Correct citations | 4/4 | 24/40 |
| Fully source-backed answers | 4/4 | 40/40 |
| Hallucinations | 0/40 | 12/40 |
| Abstention precision | 12/36 | Undefined |
| Abstention recall | 12/12 | 0/12 |
| Retrieval recall at 8 | 36/36 | 36/36 |

Change F1 was 1.00 on five planted changes. The pipeline missed 24 answerable questions through abstention. The judge rejected Q17 despite the correct CSV and portal answer, and accepted incomplete baseline comparisons on Q24 and Q27. No scores were manually adjusted. High faithfulness can coexist with irrelevant answers.

## SPEC section 10 audit

| Requirement | Assessment | Evidence or gap |
| --- | --- | --- |
| All seven deliverables exist and run | Demonstrated locally | Processing and multimodal OCR ran in parsing tests. Q&A, comparison, citations, search and analytics ran in Chrome. The evaluation runner has a saved 40-question report and passing integration tests. |
| Tier 1 and Tier 2 | Implemented and exercised | T1.1 verification and abstention, T1.2 alignment, T1.3 risk order, T1.4 terms and T1.5 evaluation have test coverage. T2.1 highlighted evidence ran in Chrome. T2.2 verified contradictions, T2.3 OCR warnings and T2.4 missing information passed analysis tests. |
| Honest answer-key reporting | Documented | Counts, model substitutes, missed answers and judge errors appear above. |
| README | Present | [Overview, setup, diagram, API, evaluation, limitations and agent workflow](../README.md). |
| One-command Compose startup | **Open** | Dockerfile and Compose configuration exist. Schema validation cannot establish a successful image build, startup, health check or volume persistence. |
| Agent log complete | Recorded for implemented work | [Log](../AGENT_LOG.md) covers F00–F09 and F11. No F10 prompt, implementation record or independent human sign-off was available. |

The overall definition of done remains open pending container verification. Tamil and DOCX report export are absent Tier 3 features. F11 did not implement F10.
