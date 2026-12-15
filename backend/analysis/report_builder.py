"""Consolidate verified changes, internal conflicts and checklist search results."""

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..compare import CompareRequest, compare_documents
from ..compare.term_extractor import evidence
from ..config import Settings
from ..llm import LLM
from ..models import Clause, Document, Page
from .contradiction_detector import detect
from .missing_info import missing_info, scope


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_ids: list[str] = Field(min_length=1, max_length=3)
    document_type: str = "service_agreement"


def _warnings(finding: dict, pages: dict, threshold: float) -> list[str]:
    scores = {}
    for e in finding["evidence"]:
        key = (e["document_id"], e["page"])
        page = pages[key]
        values = [line.get("ocr_confidence") for line in page.layout.get("lines", [])
                  if line["text"] == e["quote"]]
        for score in [page.ocr_confidence, *values]:
            if score is not None:
                scores[key] = min(scores.get(key, 1), score)
    search = finding.get("searched")
    if search:
        for number in search["pages"]:
            key = (search["document_id"], number)
            score = pages[key].ocr_confidence
            if score is not None:
                scores[key] = min(scores.get(key, 1), score)
    return [f"OCR confidence {score:.1%} on {doc} page {number}. Check the original scan."
            for (doc, number), score in scores.items() if score < threshold]


def build_report(request: ReportRequest, db: Session, settings: Settings, llm: LLM) -> dict:
    """Use request order for revisions and evaluate contradictions within each one."""
    ids = request.document_ids
    checklist = settings.checklists.get(request.document_type)
    if checklist is None or len(set(ids)) != len(ids):
        raise HTTPException(422, "Supply a configured document type and distinct document IDs.")
    findings, documents, searches, page_map = [], [], {}, {}
    for key in ids:
        doc = db.get(Document, key)
        if doc is None:
            raise HTTPException(404, "Unknown document.")
        clauses = list(db.scalars(select(Clause).where(Clause.document_id == key)
                                  .order_by(Clause.page_start, Clause.clause_number)))
        if not clauses:
            raise HTTPException(409, "Index each document before analysis.")
        pages = {p.page_number: p for p in db.scalars(select(Page).where(Page.document_id == key))}
        page_map.update({(key, n): p for n, p in pages.items()})
        try:
            sources = {c.id: evidence(c, doc, pages) for c in clauses}
        except (ValueError, KeyError) as exc:
            raise HTTPException(409, "Inconsistent source evidence.") from exc
        searches[key] = scope(doc, pages, clauses)
        documents.append(dict(document_id=key, filename=doc.filename, version_label=doc.version_label))
        findings.extend(detect(clauses, sources, pages, searches[key], llm))
        findings.extend(missing_info(checklist, pages, clauses, searches[key]))
    if len(ids) > 1:
        comparison = compare_documents(CompareRequest(document_ids=ids), db, llm)
        for change in comparison["changes"]:
            kind, pair = change["change_type"], change["clause_pair"]
            if kind == "unchanged" and not change["renumbered"]:
                continue
            change["type"] = "change"
            transition = f'{pair["v_from"]} to {pair["v_to"]}'
            change["explanation"] = f'{transition}, clause {pair["from_number"] or pair["to_number"]}. ' + change["explanation"]
            if kind in {"added", "removed"}:
                origin = change["evidence"][0]["document_id"]
                other = ids[ids.index(origin) + (1 if kind == "removed" else -1)]
                change["searched"] = searches[other]
                change["missing_in"] = other
            findings.append(change)
    for finding in findings:
        finding["warnings"] = _warnings(finding, page_map, settings.ocr_warning_threshold)
    findings.sort(key=lambda f: ("High", "Medium", "Low").index(f["severity"]))
    return dict(document_type=request.document_type, documents=documents, findings=findings)
