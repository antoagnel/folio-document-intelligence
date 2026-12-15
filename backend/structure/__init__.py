"""Clause segmentation, chunking and indexing of already parsed documents."""

from sqlalchemy import delete
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import Chunk, Document
from ..parsing import ParsedDocument
from .chunking import chunk_clauses
from .clause_segmenter import segment_clauses
from .embeddings import embed_chunks, replace_vectors


def index_document(db: Session, document: Document, parsed: ParsedDocument, settings: Settings) -> dict:
    """Persist the clause structure and vectors without changing the stored source."""
    if document.id != parsed.document_id:
        raise ValueError("Source does not match document")
    clauses = segment_clauses(parsed)
    chunks = chunk_clauses(clauses)
    embed_chunks(chunks, settings)
    db.execute(delete(Chunk).where(Chunk.document_id == document.id))
    for clause in clauses:
        db.merge(clause)
    db.flush()
    db.add_all(chunks)
    db.flush()
    with replace_vectors(settings, document.id, document.version_label, chunks):
        db.commit()
    return {"document_id": document.id, "clause_count": len(clauses),
            "chunk_count": len(chunks), "embedding_model": settings.embedding_model}
