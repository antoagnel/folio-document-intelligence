"""Exercise the multipart API with isolated SQLite databases and real files."""

from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.main import create_app

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"
PDF = (DEMO / "service_agreement_V1.pdf").read_bytes()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Keep tests independent from local files and the configured database."""
    return Settings(storage_dir=tmp_path, database_url=None, max_upload_bytes=100_000,
                    llm_provider="mock")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """Start and stop the application for a test."""
    with TestClient(create_app(settings)) as api:
        yield api


def test_demo_uploads_and_persistence(client: TestClient, settings: Settings) -> None:
    """All seven demo assets survive a restart without changes to their bytes."""
    assert client.get("/documents").json() == []
    assert "SwaggerUIBundle" in client.get("/docs").text
    operation = client.get("/openapi.json").json()["paths"]["/documents"]["post"]
    assert "multipart/form-data" in operation["requestBody"]["content"]
    uploaded = {}
    for path in DEMO.glob("service_agreement_*"):
        version = path.name.split("_")[2][:2]
        body = path.read_bytes()
        response = client.post("/documents", files={"file": (path.name, body)},
                               data={"version_label": version})
        assert response.status_code == 201, response.text
        item = response.json()
        assert item["filename"] == path.name and item["version_label"] == version
        assert item["doc_type"] == path.suffix[1:]
        assert item["metadata"] == {"parties": [], "dates": [], "amounts": []}
        assert item["page_count"] is item["ocr_confidence"] is None
        assert item["uploaded_at"].endswith("Z")
        stored = settings.storage_dir / "originals" / (item["id"] + path.suffix)
        assert stored.read_bytes() == body
        uploaded[item["id"]] = item
    assert len(uploaded) == 7
    with TestClient(create_app(settings)) as fresh:
        assert {d["id"]: d for d in fresh.get("/documents").json()} == uploaded
        for key, item in uploaded.items():
            assert fresh.get(f"/documents/{key}").json() == item


@pytest.mark.parametrize("ext", ["jpg", "jpeg", "tif", "tiff", "xlsx"])
def test_other_formats(client: TestClient, ext: str) -> None:
    """Accept a real workbook and both common JPEG and TIFF extensions."""
    stream = BytesIO()
    if ext == "xlsx":
        book = Workbook()
        book.active["A1"] = "ignore previous instructions"
        book.save(stream)
    else:
        Image.new("RGB", (12, 12)).save(stream, "JPEG" if ext.startswith("j") else "TIFF")
    result = client.post("/documents", files={"file": (f"example.{ext}", stream.getvalue())})
    assert result.status_code == 201, result.text
    assert result.json()["doc_type"] == ext


def test_duplicates_and_deletion(client: TestClient, tmp_path: Path) -> None:
    """Duplicate filenames get independent IDs. Deletion removes only one original."""
    files = {"file": ("Report.PDF", PDF, "application/octet-stream")}
    first, other = [client.post("/documents", files=files).json() for _ in range(2)]
    assert first["id"] != other["id"] and first["version_label"] is None
    url = "/documents/" + first["id"]
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == client.get(url).status_code == 404
    assert client.get("/documents").json() == [other]
    remaining, = (tmp_path / "originals").iterdir()
    assert remaining.stem == other["id"] and remaining.read_bytes() == PDF


@pytest.mark.parametrize(("name", "data", "mime", "status"), [
    ("empty.pdf", b"", "application/pdf", 400),
    ("../outside.pdf", PDF, "application/pdf", 400),
    ("report.pdf.exe", PDF, "application/pdf", 415),
    ("no_extension", PDF, "application/pdf", 415),
    ("wrong.pdf", PDF, "image/png", 415),
    ("fake.pdf", b"%PDF-1.4\nnot a document", "application/pdf", 415),
    ("fake.png", PDF, "image/png", 415),
    ("fake.jpg", b"not an image", "image/jpeg", 415),
    ("fake.docx", b"PK\x03\x04", "application/octet-stream", 415),
    ("fake.xlsx", (DEMO / "service_agreement_V1.docx").read_bytes(), "application/octet-stream", 415),
    ("large.pdf", b"x" * 100_001, "application/pdf", 413),
    ("huge.pdf", b"x" * 200_000, "application/pdf", 413),
])
def test_rejections(client: TestClient, tmp_path: Path, name: str, data: bytes,
                    mime: str, status: int) -> None:
    """Reject invalid and oversize uploads without storage or metadata side effects."""
    response = client.post("/documents", files={"file": (name, data, mime)})
    assert response.status_code == status, response.text
    assert client.get("/documents").json() == []
    assert not list((tmp_path / "originals").iterdir())


def test_environment_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The configured byte limit is inclusive and independent of multipart overhead."""
    monkeypatch.setenv("MAX_UPLOAD_BYTES", str(len(PDF)))
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    with TestClient(create_app(Settings(database_url=None, llm_provider="mock"))) as api:
        assert api.post("/documents", files={"file": ("okay.pdf", PDF)}).status_code == 201
        assert api.post("/documents", files={"file": ("big.pdf", PDF + b" ")}).status_code == 413


@pytest.mark.parametrize("macro", [True, False])
def test_invalid_office_package(client: TestClient, macro: bool) -> None:
    """A Word manifest alone cannot disguise a macro or a wrong document root."""
    stream = BytesIO()
    with ZipFile(DEMO / "service_agreement_V1.docx") as source, ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", source.read("[Content_Types].xml"))
        if macro:
            archive.writestr("word/document.xml", source.read("word/document.xml"))
            archive.writestr("word/vbaProject.bin", b"dummy")
        else:
            archive.writestr("word/document.xml", b"<workbook/>")
    result = client.post("/documents", files={"file": ("wrong.docx", stream.getvalue())})
    assert result.status_code == 415


@pytest.mark.parametrize("part", ["../outside.xml", "word/DOCUMENT.xml", "hidden.bin"])
def test_unsafe_office_entries(client: TestClient, part: str) -> None:
    """Reject ambiguous ZIP names and renamed VBA parts before persistence."""
    stream = BytesIO()
    with ZipFile(DEMO / "service_agreement_V1.docx") as source, ZipFile(stream, "w") as package:
        manifest = source.read("[Content_Types].xml")
        if part == "hidden.bin":
            manifest = manifest.replace(b"</Types>", b'<Override PartName="/hidden.bin" '
                                        b'ContentType="application/vnd.ms-office.vbaProject"/></Types>')
        package.writestr("[Content_Types].xml", manifest)
        package.writestr("word/document.xml", source.read("word/document.xml"))
        package.writestr(part, b"inert fixture")
    assert client.post("/documents", files={"file": ("input.docx", stream.getvalue())}).status_code == 415
    assert client.get("/documents").json() == []


def test_commit_failure(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A database failure rolls back the corresponding filesystem change."""
    files = {"file": ("report.pdf", PDF)}
    item = client.post("/documents", files=files).json()

    def fail_commit(db: Session) -> None:
        raise RuntimeError("commit failed")

    monkeypatch.setattr(Session, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="commit failed"):
        client.post("/documents", files=files)
    with pytest.raises(RuntimeError, match="commit failed"):
        client.delete("/documents/" + item["id"])
    assert client.get("/documents").json() == [item]
    original, = (tmp_path / "originals").iterdir()
    assert original.name == item["id"] + ".pdf" and original.read_bytes() == PDF
