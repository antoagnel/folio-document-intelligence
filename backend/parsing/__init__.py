"""Parse validated originals and persist the same representation for later reads."""

from pathlib import Path
from zipfile import BadZipFile

from pdfplumber.utils.exceptions import PdfminerException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, Page
from .ocr import parse_image
from .office import parse_office
from .pdf import parse_pdf
from .types import ParsedDocument, ParsedPage


class ParseError(ValueError):
    """The supplied file is unreadable or unsupported by its format reader."""


def parse_document(path: Path, output: Path) -> ParsedDocument:
    """Parse a local source into a dedicated output directory. Paths are relative to it."""
    output.mkdir(parents=True, exist_ok=True)
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            pages = parse_pdf(path, output)
        elif ext in {".docx", ".xlsx"}:
            pages = parse_office(path, output)
        elif ext in {".jpg", ".jpeg", ".png", ".tif", ".tiff"}:
            pages = parse_image(path, output)
        else:
            raise ParseError("Unsupported file type")
    except (BadZipFile, PdfminerException, ValueError, KeyError, SyntaxError, EOFError) as exc:
        raise ParseError("Unreadable or unsupported document") from exc
    except OSError as exc:
        if exc.errno is not None:
            raise
        raise ParseError("Unreadable image data") from exc
    if not pages:
        raise ParseError("Document has no pages")
    return ParsedDocument(document_id=path.stem, pages=pages)


def save_pages(db: Session, document: Document, parsed: ParsedDocument) -> None:
    """Stage the document summary and page records in the caller's transaction."""
    if parsed.document_id != document.id:
        raise ValueError("Parsed document does not match upload")
    document.page_count = parsed.page_count
    document.ocr_confidence = parsed.ocr_confidence
    for page in parsed.pages:
        db.add(Page(document_id=document.id, page_number=page.page_number, text=page.text,
                    image_path=page.image_path, ocr_confidence=page.ocr_confidence,
                    layout=page.model_dump(mode="json", exclude={
                        "page_number", "text", "image_path", "ocr_confidence"
                    })))


def load_parsed(db: Session, document_id: str) -> ParsedDocument | None:
    """Rebuild the parsed response from persisted rows in source order."""
    rows = db.scalars(select(Page).where(Page.document_id == document_id).order_by(Page.page_number))
    pages = [ParsedPage(page_number=row.page_number, text=row.text, image_path=row.image_path,
                        ocr_confidence=row.ocr_confidence, **row.layout) for row in rows if row.layout]
    return ParsedDocument(document_id=document_id, pages=pages) if pages else None
