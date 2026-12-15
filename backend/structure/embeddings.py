"""Local multilingual sentence embeddings and document-scoped Chroma writes."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from functools import lru_cache
from hashlib import sha256
from math import isfinite
from pathlib import Path
from threading import Lock

from ..config import Settings
from ..models import Chunk

_write_lock = Lock()


@lru_cache(maxsize=1)
def _model(name: str, cache: Path):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(name, cache_folder=str(cache), trust_remote_code=False)


def embed_chunks(chunks: list[Chunk], settings: Settings) -> None:
    """Attach one normalized dense vector to every chunk in the same order."""
    if not chunks:
        return
    model = _model(settings.embedding_model, settings.storage_dir / "models")
    vectors = model.encode([chunk.text for chunk in chunks], batch_size=16,
                           normalize_embeddings=True, show_progress_bar=False)
    if len(vectors) != len(chunks):
        raise ValueError("Expected one embedding per chunk")
    dimension = len(vectors[0])
    for chunk, vector in zip(chunks, vectors, strict=True):
        if not dimension or len(vector) != dimension or not all(map(isfinite, vector)):
            raise ValueError("Invalid embedding")
        chunk.embedding = list(map(float, vector))


def _client(path: Path):
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    return chromadb.PersistentClient(path=str(path), settings=ChromaSettings(anonymized_telemetry=False))


def _metadata(chunk: Chunk, version: str | None) -> dict:
    return {
        "document_id": chunk.document_id, "version_label": version or "",
        "page": chunk.page, "clause_id": chunk.clause_id,
        "bbox": chunk.bbox or "[]", "section_path": chunk.section_path,
    }


@contextmanager
def replace_vectors(settings: Settings, document_id: str, version: str | None,
                    chunks: list[Chunk]) -> Iterator[None]:
    """Replace only this document's vectors and restore them if SQLite fails."""
    path = settings.storage_dir / "chroma"
    if not chunks and not path.exists():
        yield
        return
    name = "clauses-" + sha256(settings.embedding_model.encode()).hexdigest()[:16]
    where = {"document_id": document_id}
    with _write_lock, closing(_client(path)) as client:
        if chunks:
            client.get_or_create_collection(name, embedding_function=None,
                                            metadata={"model": settings.embedding_model})
        previous = []
        try:
            for collection in client.list_collections():
                if not collection.name.startswith("clauses-"):
                    continue
                saved = collection.get(where=where, include=["embeddings", "documents", "metadatas"])
                previous.append((collection, saved))
                if saved["ids"]:
                    collection.delete(where=where)
                if chunks and collection.name == name:
                    for start in range(0, len(chunks), 256):
                        batch = chunks[start:start + 256]
                        collection.upsert(
                            ids=[c.id for c in batch], documents=[c.text for c in batch],
                            embeddings=[c.embedding for c in batch],
                            metadatas=[_metadata(c, version) for c in batch],
                        )
            yield
        except Exception:
            for collection, saved in previous:
                collection.delete(where=where)
                if saved["ids"]:
                    collection.upsert(ids=saved["ids"], documents=saved["documents"],
                                      embeddings=saved["embeddings"], metadatas=saved["metadatas"])
            raise
