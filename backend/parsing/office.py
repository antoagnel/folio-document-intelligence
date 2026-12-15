"""Logical Word pages and worksheets, without running Office or evaluating formulas."""

import re
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table as WordTable
from docx.text.paragraph import Paragraph
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .types import Line, ParsedPage, Table


def _word_line(paragraph: Paragraph, text: str) -> Line:
    style = paragraph.style
    name = style.name if style else ""
    heading = re.fullmatch(r"Heading (\d+)", name, re.I)
    literal = re.match(r"^\s*(\d+(?:\.\d+)*)(?:[.)])?\s+", text)
    line = Line(text=text, style=name, heading_level=int(heading[1]) if heading else None,
                numbering=literal[1] if literal else None)
    # Word's automatic list identity and nesting are outside paragraph.text.
    for element in (paragraph._p, style.element if style else None):
        if element is None:
            continue
        numbering = element.xpath("./w:pPr/w:numPr")
        if numbering:
            num = numbering[0]
            if num.ilvl is not None:
                line.list_level = num.ilvl.val
            if num.numId is not None:
                if num.numId.val:
                    line.list_id = num.numId.val
                    line.list_level = line.list_level or 0
                break
    return line


def _word_image(blip, document, page: ParsedPage, output: Path) -> None:
    rid = blip.get(qn("r:embed"))
    part = document.part.related_parts.get(rid)
    if part and part.content_type.startswith("image/"):
        page.add_image(output, part.blob, part.partname.ext)


def _decimal_numbers(document, pages: list[ParsedPage]) -> None:
    """Resolve simple Word decimal lists as metadata without altering source text."""
    counters = {}
    for page in pages:
        for line in page.lines:
            if line.list_id is None or line.list_level != 0:
                continue
            key = line.list_id
            if key not in counters:
                root = document.part.numbering_part.element
                num = f'w:num[@w:numId="{key}"]'
                ids = root.xpath(num + "/w:abstractNumId/@w:val")
                if not ids:
                    continue
                level = f'w:abstractNum[@w:abstractNumId="{int(ids[0])}"]/w:lvl[@w:ilvl="0"]'
                if root.xpath(level + "/w:numFmt/@w:val") != ["decimal"]:
                    continue
                start = root.xpath(num + '/w:lvlOverride[@w:ilvl="0"]/w:startOverride/@w:val')
                start = start or root.xpath(level + "/w:start/@w:val")
                if not start:
                    continue
                counters[key] = int(start[0])
            line.numbering = str(counters[key])
            counters[key] += 1


def _docx(path: Path, output: Path) -> list[ParsedPage]:
    document = Document(path)
    pages = []
    page = ParsedPage(page_number=1, source="docx")
    parts = []

    def page_break() -> None:
        nonlocal page
        page.text = "\n".join(parts)
        pages.append(page)
        parts.clear()
        page = ParsedPage(page_number=len(pages) + 1, source="docx")

    for item in document.iter_inner_content():
        if isinstance(item, WordTable):
            table = Table(rows=[[cell.text for cell in row.cells] for row in item.rows])
            page.tables.append(table)
            parts.append(table.as_text())
            for blip in item._tbl.xpath(".//a:blip"):
                _word_image(blip, document, page, output)
            continue
        if item.paragraph_format.page_break_before and (parts or page.images):
            page_break()
        # Preserve manual breaks and the placement of pictures within a paragraph.
        text = ""
        for node in item._p.xpath(".//w:r/w:t | .//w:r/w:tab | .//w:r/w:br | .//w:r/w:cr | .//a:blip"):
            if node.tag == qn("a:blip"):
                _word_image(node, document, page, output)
            elif node.tag == qn("w:t"):
                text += node.text or ""
            elif node.tag == qn("w:tab"):
                text += "\t"
            elif node.get(qn("w:type")) == "page":
                if text:
                    parts.append(text)
                    page.lines.append(_word_line(item, text))
                page_break()
                text = ""
            else:
                text += "\n"
        if text:
            parts.append(text)
            page.lines.append(_word_line(item, text))
    page_break()
    _decimal_numbers(document, pages)
    return pages


def _xlsx(path: Path, output: Path) -> list[ParsedPage]:
    workbook = load_workbook(path, data_only=False, keep_links=False, keep_vba=False)
    pages = []
    try:
        for number, sheet in enumerate(workbook.worksheets, 1):
            if sheet.max_row * sheet.max_column > 1_000_000:
                raise ValueError("Worksheet grid too large")
            rows, refs = [], []
            for row in sheet.iter_rows():
                rows.append([None if c.value is None else str(c.value) for c in row])
                refs.append([c.coordinate for c in row])
            table = Table(rows=rows, cell_refs=refs, sheet_name=sheet.title)
            page = ParsedPage(page_number=number, source="xlsx", tables=[table], text=table.as_text())
            for image in sheet._images:
                anchor = getattr(image.anchor, "_from", None)
                cell = f"{get_column_letter(anchor.col + 1)}{anchor.row + 1}" if anchor else None
                page.add_image(output, image._data(), image.format, cell_ref=cell)
            pages.append(page)
    finally:
        workbook.close()
    return pages


def parse_office(path: Path, output: Path) -> list[ParsedPage]:
    """Bound decompression before handing the package to an Office reader."""
    with ZipFile(path) as package:
        if sum(entry.file_size for entry in package.infolist()) > 128 * 1024**2:
            raise ValueError("Office package too large when expanded")
    return _docx(path, output) if path.suffix.lower() == ".docx" else _xlsx(path, output)
