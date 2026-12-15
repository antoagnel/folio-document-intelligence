"""F03 coverage for source-preserving segmentation and persistent vector indexing."""

from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.main import create_app
from backend.models import Chunk, Clause
from backend.parsing import parse_document
from backend.parsing.types import Line, ParsedDocument, ParsedPage, Table
from backend.structure import chunk_clauses, embeddings, segment_clauses
from data.demo.generate_demo import DEMO, agreement


@pytest.mark.parametrize("version", ["V1", "V2", "V3"])
@pytest.mark.parametrize("suffix", ["pdf", "docx"])
def test_demo_clauses(tmp_path: Path, version: str, suffix: str) -> None:
    """Assert every heading, body and location, including OCR, gaps and renumbering."""
    document = parse_document(DEMO / f"service_agreement_{version}.{suffix}", tmp_path)
    expected = [(page, row) for page, rows in enumerate(agreement(version), 1) for row in rows]
    clauses = segment_clauses(document)
    chunks = chunk_clauses(clauses)
    assert len(clauses) == len(chunks) == len(expected)
    assert len({c.id for c in clauses}) == len(expected)
    for (page, (number, heading, body)), clause, chunk in zip(expected, clauses, chunks, strict=True):
        assert (clause.clause_number, clause.heading) == (number, heading)
        assert clause.page_start == clause.page_end == chunk.page == page
        assert body in clause.text and clause.text in document.pages[page - 1].text
        assert chunk.text == clause.text and chunk.clause_id == clause.id
        assert chunk.section_path == f"{number} {heading}"
        for span in clause.bbox_list:
            assert span["page"] == page
            assert clause.text[span["start"]:span["end"]] in document.pages[page - 1].text
            if suffix == "pdf":
                left, top, right, bottom = chunk.bbox
                x0, y0, x1, y1 = span["bbox"]
                assert left <= x0 < x1 <= right and top <= y0 < y1 <= bottom
            else:
                assert span["bbox"] is None and chunk.bbox == []


def test_degraded_standalone(tmp_path: Path) -> None:
    """Preserve actual scan coordinates for OCR-only input."""
    parsed = parse_document(DEMO / "service_agreement_V2_page_1.png", tmp_path)
    clauses = segment_clauses(parsed)
    assert [c.clause_number for c in clauses] == [n for n, _, _ in agreement("V2")[0]]
    assert "30 days" in clauses[5].text and "2%" in clauses[7].text
    assert chunk_clauses(clauses)[7].bbox[3] > 1400


def test_hierarchy_and_overlap() -> None:
    """A repeated letter has its own ID, and chunk geometry moves with the text."""
    first = ParsedPage(page_number=1, source="pdf", lines=[
        Line(text="1 Services"), Line(text="1.1 Delivery"), Line(text="(a) Timing", bbox=(1, 8, 20, 16)),
        Line(text="The first delivery is due within", bbox=(1, 20, 70, 27)),
    ])
    second = ParsedPage(page_number=2, source="pdf", lines=[
        Line(text="30 days of signing. " + "Each delivery must be recorded. " * 5, bbox=(1, 1, 100, 9)),
        Line(text="(b) Method"), Line(text="3 Fees"), Line(text="(a) Amount"),
        Line(text="RECORDS"), Line(text="The logs are retained."),
        Line(text="Access rights", heading_level=1), Line(text="The client may inspect logs."),
    ])
    parsed = ParsedDocument(document_id="one", pages=[first, second])
    clauses = segment_clauses(parsed)
    assert [c.clause_number for c in clauses] == ["1", "1.1", "(a)", "(b)", "3", "(a)", "", ""]
    assert clauses[-2].heading == "RECORDS" and clauses[-1].heading == "Access rights"
    timing = clauses[2]
    assert (timing.page_start, timing.page_end) == (1, 2)
    assert timing.id != clauses[5].id
    chunks = chunk_clauses(clauses, max_chars=50, overlap=10)
    windows = [c for c in chunks if c.clause_id == timing.id]
    assert len(windows) > 2 and all(0 < len(c.text) <= 50 for c in windows)
    assert {c.section_path for c in windows} == {"1 Services / 1.1 Delivery / (a) Timing"}
    assert windows[0].page == 1 and windows[0].bbox == [1, 8, 70, 27]
    assert windows[-1].page == 2 and windows[-1].bbox == [1, 1, 100, 9]
    for before, after in zip(windows, windows[1:]):
        assert before.text[-10:] == after.text[:10]
    assert windows[0].text + "".join(c.text[10:] for c in windows[1:]) == timing.text
    with pytest.raises(ValueError):
        chunk_clauses(clauses, max_chars=10, overlap=10)


def test_heading_and_table_boundaries() -> None:
    """Keep tables with their heading and distinguish numeric cells from labels."""
    table = Table(rows=[["1", "Review"], ["2", "New Terms"]], sheet_name="Rates")
    page = ParsedPage(page_number=1, source="docx", tables=[table],
                      lines=[Line(text="Terms Of Service"), Line(text="Fees", heading_level=2)],
                      text="Terms Of Service\n" + table.as_text() + "\nFees")
    clauses = segment_clauses(ParsedDocument(document_id="word", pages=[page]))
    assert [c.heading for c in clauses] == ["Terms Of Service", "Fees"]
    assert table.as_text() in clauses[0].text
    sheet = ParsedPage(page_number=1, source="xlsx", tables=[table], text=table.as_text())
    clause, = segment_clauses(ParsedDocument(document_id="book", pages=[sheet]))
    assert clause.heading == "Rates" and clause.text == table.as_text()


def test_unchanged_vector_on_failure(tmp_path: Path) -> None:
    """A failed SQLite operation restores the last committed Chroma representation."""
    settings = Settings(storage_dir=tmp_path)
    chunk = Chunk(id="one", document_id="doc", clause_id="c", page=1, bbox=[],
                  section_path="Terms", text="Original text", embedding=[0.0, 1.0])
    with embeddings.replace_vectors(settings, "doc", None, [chunk]):
        pass
    chunk.embedding = [1.0, 0.0]
    with pytest.raises(RuntimeError, match="commit failed"):
        with embeddings.replace_vectors(settings, "doc", None, [chunk]):
            raise RuntimeError("commit failed")
    with closing(embeddings._client(tmp_path / "chroma")) as client:
        collection, = client.list_collections()
        saved = collection.get(include=["embeddings", "metadatas"])
        assert saved["embeddings"].tolist() == [[0.0, 1.0]]
        assert saved["metadatas"][0]["version_label"] == ""


def test_persistent_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the real SQLite and Chroma clients with a small deterministic test encoder."""
    class Encoder:
        def encode(self, texts: list[str], **kwargs: object) -> list[list[float]]:
            return [[float(len(text)), 1.0] for text in texts]

    def model(name: str, cache: Path) -> Encoder:
        assert name == "test/multilingual" and cache == tmp_path / "models"
        return Encoder()

    monkeypatch.setenv("EMBEDDING_MODEL", "test/multilingual")
    monkeypatch.setattr(embeddings, "_model", model)
    settings = Settings(storage_dir=tmp_path, database_url=None, llm_provider="mock")
    with TestClient(create_app(settings)) as api:
        urls = []
        for version, ext in [("V1", "pdf"), ("V2", "docx")]:
            path = DEMO / f"service_agreement_{version}.{ext}"
            item = api.post("/documents", files={"file": (path.name, path.read_bytes())},
                            data={"version_label": version}).json()
            url = "/documents/" + item["id"]
            urls.append(url)
            assert api.post(url + "/index").status_code == 409
            assert api.post(url + "/parse").status_code == 200
            result = api.post(url + "/index")
            assert result.status_code == 200, result.text
            assert result.json()["clause_count"] == result.json()["chunk_count"] == (15 if ext == "pdf" else 14)
            assert api.post(url + "/index").json() == result.json()
        engine = create_engine(f"sqlite:///{tmp_path / 'documents.db'}")
        with Session(engine) as db, closing(embeddings._client(tmp_path / "chroma")) as client:
            collection, = client.list_collections()
            assert collection.count() == 29
            data = collection.get(include=["metadatas", "documents", "embeddings"])
            for i, key in enumerate(data["ids"]):
                chunk = db.get(Chunk, key)
                clause = db.get(Clause, chunk.clause_id)
                assert clause.document_id == chunk.document_id
                assert data["documents"][i] == chunk.text == clause.text
                assert data["embeddings"][i].tolist() == chunk.embedding
                assert data["metadatas"][i] == {
                    "document_id": chunk.document_id, "version_label": "V1" if chunk.bbox else "V2",
                    "page": chunk.page, "clause_id": clause.id,
                    "bbox": pytest.approx(chunk.bbox, abs=1e-9) if chunk.bbox else "[]",
                    "section_path": chunk.section_path,
                }
        assert api.delete(urls[0]).status_code == 204
        with Session(engine) as db, closing(embeddings._client(tmp_path / "chroma")) as client:
            collection, = client.list_collections()
            ids = set(db.scalars(select(Chunk.id)))
            assert len(ids) == 14 and set(collection.get()["ids"]) == ids
        engine.dispose()
