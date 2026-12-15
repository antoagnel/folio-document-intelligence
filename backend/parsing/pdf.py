"""PDF layout, rendered pages, inline images and ruled tables."""

from pathlib import Path
from threading import Lock

import pdfplumber
import pymupdf
from PIL import Image

from .ocr import recognize
from .types import Box, Line, ParsedPage, Table

# PyMuPDF requires serialized access from the API's worker threads.
_pdf_lock = Lock()
_DPI = 144


def _box(page: pymupdf.Page, coords: tuple) -> Box:
    """Align native PDF coordinates with the rotated page shown in the PNG."""
    return tuple(pymupdf.Rect(coords) * page.rotation_matrix)


def parse_pdf(path: Path, output: Path) -> list[ParsedPage]:
    """Render every PDF page and reserve OCR for pages without usable text."""
    pages = []
    with _pdf_lock, pymupdf.open(path) as doc, pdfplumber.open(path) as tables:
        if doc.needs_pass:
            raise ValueError("Encrypted PDF")
        for number, sheet in enumerate(doc, 1):
            page = ParsedPage(page_number=number, source="pdf", bbox_unit="pt",
                              image_path=f"page-{number}.png")
            if sheet.rect.get_area() * (_DPI / 72) ** 2 > Image.MAX_IMAGE_PIXELS:
                raise ValueError("PDF page too large to render")
            pix = sheet.get_pixmap(dpi=_DPI)
            pix.save(str(output / page.image_path))
            for block in sheet.get_text("dict", sort=True)["blocks"]:
                bounds = _box(sheet, block["bbox"])
                if block["type"] == 1:
                    page.add_image(output, block["image"], block["ext"], bbox=bounds)
                for line in block.get("lines", []):
                    text = "".join(span["text"] for span in line["spans"])
                    if text.strip():
                        page.lines.append(Line(text=text, bbox=_box(sheet, line["bbox"]),
                                               block_id=block["number"], block_bbox=bounds))
            if page.lines:
                page.text = "\n".join(line.text for line in page.lines)
            else:
                recognize(Image.frombytes("RGB", (pix.width, pix.height), pix.samples), page, _DPI)
            grid = tables.pages[number - 1]
            for table in grid.find_tables():
                page.tables.append(Table(rows=table.extract(), bbox=table.bbox))
            grid.close()
            pages.append(page)
    return pages
