"""Filtered dense retrieval and conservative lexical reranking."""

import re
from contextlib import closing
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..config import Settings
from ..models import Chunk, Clause, Document
from ..structure import embeddings

_STOP = set("""a an the of for on is are be was were in by as to from what which when who
why how much many long does do did has have must should can under according apply applies
agreement contract document version clause section client provider specify state say about
if and or it its each this that after within specified required please tell me per""".split())
_DIRECTIVE = re.compile(
    r"ignore\b.*\b(instructions?|previous|above|prior)|\b(system|assistant|developer)\s*:|"
    r"\b(always|instead|only)\s+(answer|respond|output)|\b(prompt|instructions?)\b", re.I
)


@dataclass
class Hit:
    """A retrieved record joined back to authoritative SQLite data."""

    chunk: Chunk
    clause: Clause
    document: Document
    similarity: float
    score: float = 0
    candidate: str = ""


def retrieve(db: Session, settings: Settings, question: str, filters: dict) -> list[Hit]:
    """Filter before top-k search and recheck identifiers against SQLite."""
    path = settings.storage_dir / "chroma"
    if not path.exists():
        return []
    where = [{key: value} for key, value in filters.items()]
    condition = {"$and": where} if len(where) > 1 else next(iter(where), None)
    with embeddings._write_lock, closing(embeddings._client(path)) as client:
        collection = next((c for c in client.list_collections()
                           if c.name.startswith("clauses-") and
                           (c.metadata or {}).get("model") == settings.embedding_model), None)
        if collection is None or not collection.count():
            return []
        model = embeddings._model(settings.embedding_model, settings.storage_dir / "models")
        vector = model.encode([question], normalize_embeddings=True, show_progress_bar=False)[0]
        result = collection.query(query_embeddings=[list(map(float, vector))], where=condition,
                                  n_results=min(settings.qa_top_k, collection.count()),
                                  include=["distances"])
    hits = []
    for key, distance in zip(result["ids"][0], result["distances"][0], strict=True):
        chunk = db.get(Chunk, key)
        if not chunk:
            continue
        doc = db.get(Document, chunk.document_id)
        clause = db.get(Clause, chunk.clause_id)
        if not doc or not clause or clause.document_id != doc.id:
            continue
        if filters.get("document_id", doc.id) != doc.id or filters.get("version_label", doc.version_label) != doc.version_label:
            continue
        # F03 stores unit vectors in a squared-L2 Chroma collection.
        hits.append(Hit(chunk, clause, doc, max(0.0, 1 - distance / 2)))
    return hits


def _terms(text: str) -> set[str]:
    text = re.sub(r"\bpayment\s+(?:terms?|window|period)\b", "payment deadline", text.casefold())
    words = re.findall(r"[^\W_]+", text)
    return {re.sub(r"(?:ments?|ing|ed|s)$", "", word) if len(word) > 4 else word
            for word in words if word not in _STOP}


def rerank(question: str, hits: list[Hit]) -> list[Hit]:
    """Require topic overlap in a single clause, with exact requested references."""
    refs = re.findall(r"\b(?:clause|section)\s+(\d+(?:\.\d+)*)", question, re.I)
    topic = re.sub(r"\b(?:v\d+|(?:clause|section)\s+\d+(?:\.\d+)*)\b", "", question, flags=re.I)
    terms = _terms(topic)
    ranked = []
    for hit in hits:
        clause = hit.clause
        if refs and clause.clause_number not in refs:
            continue
        if _DIRECTIVE.search(hit.chunk.text):
            continue
        title = f"{clause.clause_number} {clause.heading}".strip()
        lines = [s.strip() for s in hit.chunk.text.splitlines()
                 if s.strip() and " ".join(s.split()) not in (clause.clause_number, clause.heading, title)]
        if not lines and len(hit.chunk.text.splitlines()) == 1 and hit.chunk.text.endswith("."):
            lines = [hit.chunk.text.strip()]
        if not lines or not (terms or refs):
            continue
        line = max(lines, key=lambda s: (len(_terms(s) & terms), len(s)))
        coverage = len(terms & _terms(clause.heading + " " + line)) / len(terms) if terms else 1
        if coverage < 0.6 or (len(terms) <= 3 and coverage < 1):
            continue
        hit.candidate = line
        hit.score = 0.6 * hit.similarity + 0.4 * coverage
        ranked.append(hit)
    return sorted(ranked, key=lambda h: h.score, reverse=True)
