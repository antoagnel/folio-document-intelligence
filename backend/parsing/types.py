"""Format-independent page structure. All boxes use a top-left origin."""

from pathlib import Path
from statistics import mean
from typing import Literal

from pydantic import BaseModel, Field, computed_field

Box = tuple[float, float, float, float]


class Line(BaseModel):
    """One PDF or OCR line, or a logical Word paragraph."""

    text: str
    bbox: Box | None = None
    block_id: int | None = None
    block_bbox: Box | None = None
    ocr_confidence: float | None = Field(None, ge=0, le=1)
    style: str | None = None
    heading_level: int | None = None
    numbering: str | None = None
    list_id: int | None = None
    list_level: int | None = None


class Table(BaseModel):
    """Rows in source order with an optional PDF box or spreadsheet coordinates."""

    rows: list[list[str | None]]
    bbox: Box | None = None
    sheet_name: str | None = None
    cell_refs: list[list[str]] | None = None

    def as_text(self) -> str:
        """Keep cell boundaries when flattening Office tables into page text."""
        return "\n".join("\t".join(value or "" for value in row) for row in self.rows)


class EmbeddedImage(BaseModel):
    """Extracted image with a source page and optional position."""

    page_number: int
    path: str
    bbox: Box | None = None
    cell_ref: str | None = None


class ParsedPage(BaseModel):
    """A rendered page, image frame, Word logical page or worksheet."""

    page_number: int
    source: Literal["pdf", "ocr", "docx", "xlsx"]
    text: str = ""
    image_path: str | None = None
    ocr_confidence: float | None = None
    bbox_unit: Literal["pt", "px"] | None = None
    lines: list[Line] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    images: list[EmbeddedImage] = Field(default_factory=list)

    def add_image(self, output: Path, data: bytes, extension: str,
                  bbox: Box | None = None, cell_ref: str | None = None) -> None:
        """Never use embedded filenames as filesystem paths."""
        ext = extension.lower()
        if ext not in {"png", "jpg", "jpeg", "tif", "tiff", "bmp", "gif", "webp", "jp2"}:
            ext = "bin"
        name = f"page-{self.page_number}-image-{len(self.images) + 1}.{ext}"
        (output / name).write_bytes(data)
        self.images.append(EmbeddedImage(page_number=self.page_number, path=name,
                                         bbox=bbox, cell_ref=cell_ref))


class ParsedDocument(BaseModel):
    """A unified document with confidence averaged over OCR pages only."""

    document_id: str
    pages: list[ParsedPage]

    @computed_field
    @property
    def page_count(self) -> int:
        """Count physical pages, logical Word pages, sheets or frames."""
        return len(self.pages)

    @computed_field
    @property
    def ocr_confidence(self) -> float | None:
        """Return None if there were no OCR pages."""
        scores = [p.ocr_confidence for p in self.pages if p.ocr_confidence is not None]
        return mean(scores) if scores else None
