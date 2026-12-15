# SPEC.md - Multimodal Generative AI Document Intelligence Platform

## 1. Goal
Build a deployable platform that extracts, understands, compares and reasons over complex documents
(text, tables, images, scanned pages) and gives reliable, source-grounded answers. It must clearly state when
an answer cannot be established from the uploaded documents.

**Primary demo:** upload three versions of a business agreement. The system finds modified clauses, missing information
and contradictions, compares financial and contractual terms, produces a consolidated change report, and attaches
evidence from the original documents to every important finding.

## 2. Original technical requirements
1. Support PDF, DOCX, XLSX and scanned image uploads.
2. Implement OCR for scanned documents.
3. Extract structured information from text, tables and images.
4. Document classification and metadata extraction.
5. Semantic chunking and embedding generation.
6. RAG pipeline using a vector database.
7. Answers with page-level or section-level source references.
8. Document comparison and contradiction detection.
9. Summarization and information extraction APIs.
10. Searchable document management dashboard.

## 3. Advanced challenge outputs
Modified clauses; missing information; contradictory statements; financial and contractual comparison;
consolidated change report; evidence from original documents for every important finding; explicit
"cannot be established" when applicable.

## 4. Expected deliverables
Document processing pipeline; OCR and multimodal extraction module; RAG question-answering system; document comparison engine;
source citation functionality; search and analytics dashboard; evaluation report (accuracy and hallucination rate).

## 5. Hidden judging signals and consequences
| Signal | Consequence |
|---|---|
| "go beyond ordinary PDF text extraction" | Layout-aware parsing, tables, OCR with confidence, bboxes, optional vision model |
| "source-grounded", "evidence for every finding" | Structured evidence on every output; no evidence, no claim |
| "indicate when the answer cannot be established" | Retrieval threshold + verifier + CANNOT_BE_ESTABLISHED status |
| "accuracy and hallucination rate" | Automated evaluation harness with gold set incl. unanswerable questions |
| "three versions of a business agreement" | Clause segmentation, alignment, risk categories, missing-clause checklist |
| "comparing and reasoning over" | Term table + deterministic checks + LLM reasoning |
| "searchable dashboard" | UI must show intelligence: search, Q&A, comparison, evidence viewer, evaluation |

## 6. Innovations
**Tier 1 (must):** T1.1 evidence-locked answers with abstention and verifier; T1.2 clause-level alignment across versions;
T1.3 risk-ranked change report; T1.4 structured financial/contractual term table; T1.5 built-in evaluation harness.
**Tier 2:** T2.1 click-to-evidence viewer with highlighted bbox; T2.2 contradiction detector with verifier;
T2.3 OCR confidence scoring propagated to findings; T2.4 missing-information detector.
**Tier 3:** Tamil + English support; change-aware Q&A with query routing; exportable PDF/DOCX change report.

## 7. Shared data contracts
- Document: id, filename, version_label, doc_type, metadata(parties, dates, amounts), page_count, ocr_confidence, uploaded_at
- Page: id, document_id, page_number, image_path, text, ocr_confidence
- Clause: id, document_id, clause_number, heading, text, page_start, page_end, bbox_list
- Chunk: id, document_id, clause_id, text, embedding, page, bbox, section_path
- Evidence: document_id, version_label, page, clause_id, quote(verbatim), bbox
- Answer: question, status(ANSWERED|CANNOT_BE_ESTABLISHED), answer_text, evidence[], confidence, verifier_result
- Change: clause_pair(v_from,v_to), change_type(unchanged|reworded|substantive|added|removed), category, severity, explanation, evidence[]
- Contradiction: type, description, evidence[>=2], verifier_status
- Term: name, value, unit, normalised_value, clause_id, version_label, evidence
- EvalResult: run_id, question_id, expected, actual, correct, cited_correctly, hallucinated, abstained_correctly

## 8. Demo dataset (planted items = answer key)
| Planted item | Where | Expected behaviour |
|---|---|---|
| Payment term 30 -> 45 days | Cl. 5.2, V1->V3 | Substantive change, High, evidence both versions |
| Late fee 2% -> 5% | Cl. 5.4, V2->V3 | Flagged with term row and severity |
| Liability cap removed | Cl. 9, V1->V2 | Removed clause, High |
| Reworded confidentiality, same meaning | Cl. 11 | Labelled reworded, not substantive |
| New data-protection clause | V3 only | Added |
| Internal contradiction (30 vs 45 days) | V3, 5.2 vs 12.1 | Contradiction with both passages |
| Missing governing law clause | All versions | Missing-information report |
| Clause renumbering | V2 | Still aligned correctly |
| One scanned, degraded page | V2 | OCR + confidence warning on findings |
| Unanswerable question (late delivery penalty) | Q&A | CANNOT_BE_ESTABLISHED |

## 9. Evaluation metrics
Answer accuracy; citation accuracy; faithfulness; hallucination rate (unsupported claims + answers to unanswerable questions);
abstention precision/recall; retrieval recall@k; change-detection F1 vs answer key. Include a baseline (plain RAG without verifier) for comparison.

## 10. Definition of done
- All seven expected deliverables exist and run.
- All Tier 1 innovations implemented and tested; Tier 2 as time permits.
- Answer-key results reported honestly, including failures and limitations.
- README with setup, architecture diagram, API docs, evaluation report, and "How this was built" (AI-agent workflow).
- `docker compose up` runs the full app.
- Footer badge "Built with AI agents" and AGENT_LOG.md complete.

## 11. Milestones
F0 foundation + demo data; F1 backend + upload; F2 parsing/OCR/tables; F3 clauses/chunks/embeddings; F4 RAG + abstention;
F5 alignment/terms/risk; F6 contradictions/missing info/report; F7 summarize/extract/classify/router; F8 dashboard + evidence viewer;
F9 evaluation; F10 Tamil + export; F11 hardening, docs, disclosure.
