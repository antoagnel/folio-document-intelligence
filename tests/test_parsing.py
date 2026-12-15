"""F02 integration checks with real readers, Tesseract and isolated storage."""

import sqlite3
from pathlib import Path

import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook
from openpyxl.drawing.image import Image as SheetImage
from PIL import Image
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.main import create_app
from backend.parsing import ParsedDocument, parse_document

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"
SCAN = DEMO / "service_agreement_V2_page_1.png"


@pytest.mark.parametrize("version", ["V1", "V2", "V3"])
def test_demo_agreements(tmp_path: Path, version: str) -> None:
    """Match source text to Word paragraphs and the rendered PDF page coordinates."""
    base = DEMO / f"service_agreement_{version}"
    word = parse_document(base.with_suffix(".docx"), tmp_path / "word")
    pdf = parse_document(base.with_suffix(".pdf"), tmp_path / "pdf")
    assert word.page_count == pdf.page_count == 2
    assert word.ocr_confidence is None
    assert {"5.2", "5.4"} <= {p.numbering for p in word.pages[0].lines}
    assert "12.1" in {p.numbering for p in word.pages[1].lines}
    with pymupdf.open(base.with_suffix(".pdf")) as source:
        for index, page in enumerate(pdf.pages):
            assert page.page_number == index + 1 and page.bbox_unit == "pt"
            with Image.open(tmp_path / "pdf" / page.image_path) as image:
                assert image.format == "PNG" and image.size == (1224, 1584)
            for line in page.lines:
                assert line.text in page.text and pymupdf.Rect(line.bbox) in source[index].rect
                if page.source == "pdf":
                    assert line.ocr_confidence is None and line.block_id is not None
                    assert pymupdf.Rect(line.bbox) in pymupdf.Rect(line.block_bbox)
                    assert line.text in source[index].get_text(clip=pymupdf.Rect(line.bbox))
            if version == "V2" and index == 0:
                assert page.source == "ocr" and 0 < page.ocr_confidence <= 1
                assert all(0 <= line.ocr_confidence <= 1 for line in page.lines)
                assert "5.2 Payment deadline" in page.text and "5.4 Late fee" in page.text
                assert "within 30 days of receipt" in page.text and "2%" in page.text
                assert pdf.ocr_confidence == page.ocr_confidence
                embedded, = page.images
                assert embedded.page_number == 1 and embedded.bbox == (0, 0, 612, 792)
                assert (tmp_path / "pdf" / embedded.path).is_file()
            else:
                assert page.source == "pdf" and page.ocr_confidence is None
            # Paragraph bodies are verbatim in the editable source and PDF.
            for paragraph in word.pages[index].lines[3::2]:
                assert paragraph.text in page.text


def test_scan_pixels(tmp_path: Path) -> None:
    """Direct OCR uses the PNG's original pixels, even when upscaled internally."""
    result = parse_document(SCAN, tmp_path)
    page, = result.pages
    assert page.bbox_unit == "px" and page.source == "ocr"
    fee, = [line for line in page.lines if "2%" in line.text]
    assert 0 < fee.ocr_confidence <= 1
    x0, y0, x1, y1 = fee.bbox
    assert 190 <= x0 < x1 <= 915 and 1400 <= y0 < y1 <= 1440


@pytest.mark.parametrize("ext", ["jpg", "png"])
def test_image_variants(tmp_path: Path, ext: str) -> None:
    """Recognize a JPEG and a transparent PNG containing black text."""
    path = tmp_path / f"scan.{ext}"
    with Image.open(SCAN) as scan:
        if ext == "png":
            ink = Image.new("RGBA", scan.size, "black")
            ink.putalpha(scan.point(lambda value: 255 - value))
            ink.save(path)
        else:
            scan.save(path, quality=95)
    page, = parse_document(path, tmp_path / "out").pages
    assert "within 30 days" in page.text and "2%" in page.text


def test_ruled_pdf_table(tmp_path: Path) -> None:
    """Extract a ruled grid and locate it in PDF points."""
    path = tmp_path / "table.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        for x in (40, 140, 240):
            page.draw_line((x, 40), (x, 120))
        for y in (40, 80, 120):
            page.draw_line((40, y), (240, y))
        for y, row in [(65, ("Item", "Price")), (105, ("Index", "4000"))]:
            for x, value in zip((50, 150), row):
                page.insert_text((x, y), value)
        doc.save(path)
    table, = parse_document(path, tmp_path / "out").pages[0].tables
    assert table.rows == [["Item", "Price"], ["Index", "4000"]]
    assert table.bbox == (40, 40, 240, 120)


def test_word_structure(tmp_path: Path) -> None:
    """Keep paragraph styles, automatic numbering, tables and pictures in page order."""
    path = tmp_path / "sample.docx"
    doc = Document()
    doc.add_heading("Summary", level=2)
    doc.add_paragraph("Review", style="List Number")
    doc.add_table(rows=1, cols=2).cell(0, 1).text = "Term"
    doc.add_paragraph("After table")
    doc.add_page_break()
    doc.add_picture(str(SCAN))
    doc.add_paragraph("Second page")
    doc.add_paragraph("Approve", style="List Number")
    doc.save(path)
    first, second = parse_document(path, tmp_path / "out").pages
    assert first.lines[0].heading_level == 2
    assert first.lines[1].list_id and first.lines[1].list_level == 0
    assert first.tables[0].rows == [["", "Term"]]
    assert first.text == "Summary\nReview\n\tTerm\nAfter table"
    assert second.text == "Second page\nApprove"
    assert [first.lines[1].numbering, second.lines[1].numbering] == ["1", "2"]
    picture, = second.images
    assert picture.page_number == 2
    assert (tmp_path / "out" / picture.path).read_bytes() == SCAN.read_bytes()


def test_workbook(tmp_path: Path) -> None:
    """Keep formula strings inert and preserve sheet, cell and image references."""
    path = tmp_path / "sample.xlsx"
    book = Workbook()
    book.active.title = "Line items"
    book.active["B2"] = 4000
    sheet = book.create_sheet("Totals")
    sheet["A1"] = "='Line items'!B2"
    sheet.add_image(SheetImage(str(SCAN)), "C3")
    book.save(path)
    first, second = parse_document(path, tmp_path / "out").pages
    table, = first.tables
    assert table.sheet_name == "Line items"
    assert table.rows[1] == [None, "4000"] and table.cell_refs[1] == ["A2", "B2"]
    assert second.tables[0].sheet_name == "Totals" and second.text == "='Line items'!B2"
    picture, = second.images
    assert picture.page_number == 2 and picture.cell_ref == "C3"
    assert (tmp_path / "out" / picture.path).read_bytes() == SCAN.read_bytes()


def test_tiff_frames(tmp_path: Path) -> None:
    """A blank frame stays blank and the next frame is processed independently."""
    path = tmp_path / "pages.tif"
    with Image.open(SCAN) as scan:
        Image.new("L", (128, 128), 255).save(path, save_all=True, append_images=[scan])
    blank, scanned = parse_document(path, tmp_path / "out").pages
    assert blank.text == "" and blank.ocr_confidence == 0
    assert scanned.page_number == 2 and "within 30 days" in scanned.text


def test_parse_api(tmp_path: Path) -> None:
    """Persist pages through a restart, retain originals and clean up on deletion."""
    settings = Settings(storage_dir=tmp_path, database_url=None, llm_provider="mock")
    source = DEMO / "service_agreement_V2.pdf"
    with TestClient(create_app(settings)) as api:
        upload = api.post("/documents", files={"file": (source.name, source.read_bytes())}).json()
        base = "/documents/" + upload["id"]
        assert api.get(base + "/parsed").status_code == 404
        response = api.post(base + "/parse")
        assert response.status_code == 200, response.text
        result = ParsedDocument.model_validate(response.json())
        assert result.document_id == upload["id"] and result.page_count == 2
        assert result.pages[0].source == "ocr" and result.pages[1].source == "pdf"
        assert api.post(base + "/parse").json() == response.json()
        assert api.get(base).json()["ocr_confidence"] == result.pages[0].ocr_confidence
        assert api.get(base).json()["page_count"] == 2
        original, = (tmp_path / "originals").iterdir()
        assert original.read_bytes() == source.read_bytes()
    with TestClient(create_app(settings)) as api:
        assert api.get(base + "/parsed").json() == response.json()
        folder = tmp_path / "parsed" / upload["id"]
        assert (folder / result.pages[0].image_path).exists()
        assert api.delete(base).status_code == 204
        assert not folder.exists() and not original.exists()
        assert api.post(base + "/parse").status_code == 404
    with sqlite3.connect(tmp_path / "documents.db") as db:
        assert db.execute("SELECT count(*) FROM pages").fetchone() == (0,)


def test_f01_upgrade(tmp_path: Path) -> None:
    """F01 page data survives the additive layout migration."""
    with sqlite3.connect(tmp_path / "documents.db") as db:
        db.execute("CREATE TABLE pages (id TEXT PRIMARY KEY, document_id TEXT, page_number INTEGER,"
                   "image_path TEXT, text TEXT, ocr_confidence FLOAT)")
        db.execute("INSERT INTO pages (id, text) VALUES ('old', 'retained')")
    with TestClient(create_app(Settings(storage_dir=tmp_path, database_url=None, llm_provider="mock"))):
        with sqlite3.connect(tmp_path / "documents.db") as db:
            assert db.execute("SELECT text, layout FROM pages").fetchone() == ("retained", "{}")


def test_locked_pdf(tmp_path: Path) -> None:
    """A PDF requiring a password stays available without partial parse output."""
    with pymupdf.open(DEMO / "service_agreement_V1.pdf") as doc:
        data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="test")
    settings = Settings(storage_dir=tmp_path, database_url=None, llm_provider="mock")
    with TestClient(create_app(settings)) as api:
        upload = api.post("/documents", files={"file": ("locked.pdf", data)}).json()
        base = "/documents/" + upload["id"]
        assert api.post(base + "/parse").status_code == 422
        assert api.get(base + "/parsed").status_code == 404
        assert api.get(base).json()["page_count"] is None
        assert not list((tmp_path / "parsed").iterdir())
        original, = (tmp_path / "originals").iterdir()
        assert original.read_bytes() == data


def test_parse_rollback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Rollback removes rendered files and allows a clean retry."""
    def fail_commit(db: Session) -> None:
        db.flush()
        raise RuntimeError("commit failed")

    settings = Settings(storage_dir=tmp_path, database_url=None, llm_provider="mock")
    with TestClient(create_app(settings)) as api:
        path = DEMO / "service_agreement_V1.pdf"
        upload = api.post("/documents", files={"file": (path.name, path.read_bytes())}).json()
        base = "/documents/" + upload["id"]
        with monkeypatch.context() as patch:
            patch.setattr(Session, "commit", fail_commit)
            with pytest.raises(RuntimeError, match="commit failed"):
                api.post(base + "/parse")
        assert not list((tmp_path / "parsed").iterdir())
        assert api.get(base + "/parsed").status_code == 404
        assert api.post(base + "/parse").status_code == 200
