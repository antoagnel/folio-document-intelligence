"""Compare adjacent revisions and build a shared table of aligned terms."""

from collections import defaultdict

import numpy as np
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..llm import LLM
from ..models import Chunk, Clause, Document, Page, Term
from .aligner import align
from .change_classifier import classify
from .risk_ranker import rank
from .term_extractor import evidence, extract_terms


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_ids: list[str] = Field(min_length=2, max_length=3)


def _vectors(db: Session, ids: list[str]) -> dict[str, np.ndarray]:
    groups = defaultdict(list)
    for chunk in db.scalars(select(Chunk).where(Chunk.document_id.in_(ids))):
        if chunk.embedding:
            groups[chunk.clause_id].append(chunk.embedding)
    result = {}
    for key, vectors in groups.items():
        average = np.mean(vectors, axis=0)
        norm = np.linalg.norm(average)
        if norm:
            result[key] = average / norm
    return result


def compare_documents(request: CompareRequest, db: Session, llm: LLM) -> dict:
    """Align consecutive versions, persist terms and return evidence for every row."""
    ids = request.document_ids
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Use distinct document IDs.")
    documents, revisions = [], []
    sources, terms, labels = {}, {}, {}
    for key in ids:
        doc = db.get(Document, key)
        if doc is None:
            raise HTTPException(404, "Document not found.")
        clauses = list(db.scalars(select(Clause).where(Clause.document_id == key)
                                  .order_by(Clause.page_start, Clause.clause_number)))
        if not clauses:
            raise HTTPException(409, "Index each document before comparing.")
        pages = {p.page_number: p for p in db.scalars(select(Page).where(Page.document_id == key))}
        documents.append(doc)
        revisions.append(clauses)
        labels[key] = doc.version_label or key
        for clause in clauses:
            try:
                citations = evidence(clause, doc, pages)
            except (KeyError, ValueError) as exc:
                raise HTTPException(409, "Stored source evidence is inconsistent.") from exc
            if not citations:
                raise HTTPException(409, "Missing clause evidence.")
            sources[clause.id] = citations
            terms[clause.id] = extract_terms(clause, citations, llm)

    vectors = _vectors(db, ids)
    changes = []
    groups = {key: key for key in terms}
    for old, new in zip(revisions, revisions[1:]):
        for a, b in align(old, new, vectors):
            if a and b:
                groups[b.id] = groups[a.id]
            kind, ratio = classify(a, b, llm)
            pair = [c for c in (a, b) if c]
            category, severity, reason = rank(" ".join(c.text for c in pair), kind)
            moved = bool(a and b and a.clause_number != b.clause_number)
            if moved:
                reason = f"Renumbered from {a.clause_number} to {b.clause_number}. " + reason
            changes.append(dict(
                clause_pair=dict(v_from=labels[old[0].document_id], v_to=labels[new[0].document_id],
                                 from_id=a.id if a else None, to_id=b.id if b else None,
                                 from_number=a.clause_number if a else None,
                                 to_number=b.clause_number if b else None),
                change_type=kind, diff_ratio=ratio, renumbered=moved, category=category,
                severity=severity, explanation=reason,
                evidence=[e for c in pair for e in sources[c.id]],
            ))

    rows = {}
    db.execute(delete(Term).where(Term.clause_id.in_(list(terms))))
    for index, clauses in enumerate(revisions):
        for clause in clauses:
            occurrence = defaultdict(int)
            for term in terms[clause.id]:
                occurrence[term.name] += 1
                key = (groups[clause.id], term.name, occurrence[term.name])
                row = rows.setdefault(key, dict(heading=clause.heading, name=term.name,
                                                values=[None] * len(ids)))
                row["values"][index] = dict(value=term.value, normalised_value=term.normalised_value,
                                            unit=term.unit, clause_id=term.clause_id,
                                            version_label=term.version_label, evidence=term.evidence)
                db.add(term)
    db.commit()
    changes.sort(key=lambda c: ("High", "Medium", "Low").index(c["severity"]))
    return {"documents": [{"document_id": d.id, "version_label": d.version_label} for d in documents],
            "changes": changes, "term_table": list(rows.values())}
