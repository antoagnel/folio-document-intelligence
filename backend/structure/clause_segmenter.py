"""Segment parsed text without relying on consecutive or globally unique numbering."""

import re
from collections.abc import Iterator
from uuid import NAMESPACE_URL, uuid5

from ..models import Clause
from ..parsing.types import Line, ParsedDocument, ParsedPage

_MARKER = re.compile(r"^((?:\d+\.)*\d+|\([a-zA-Z]\))[.)]?(?:\s+|$)(.*)$")
_PAGE = re.compile(r"\bpage\s+\d+(?:\s+(?:of|/)\s*\d+)?\s*$", re.I)


def _lines(page: ParsedPage) -> list[Line]:
    """Keep Word table text in reading order and avoid duplicating PDF tables."""
    if not page.lines:
        return [Line(text=text) for text in page.text.splitlines() if text.strip()]
    if page.source != "docx" or not page.tables:
        return page.lines
    result = []
    offset = 0
    for line in page.lines:
        pos = page.text.index(line.text, offset)
        if table := page.text[offset:pos].strip("\n"):
            result.append(Line(text=table, style="Table"))
        result.append(line)
        offset = pos + len(line.text)
    if table := page.text[offset:].strip("\n"):
        result.append(Line(text=table, style="Table"))
    return result


def _marker(line: Line) -> tuple[str, str]:
    text = line.text.strip()
    if line.style == "Table":
        return "", ""
    if line.list_id and line.numbering:
        return line.numbering, text
    match = _MARKER.match(text)
    if match:
        number, rest = match.groups()
        # Quantities at the start of wrapped lines are not section labels.
        if not re.match(r"(?i)^(days?|months?|years?|hours?|percent)\b", rest):
            return number, rest.strip()
    return "", ""


def _heading(line: Line) -> bool:
    text = line.text.strip()
    return bool(line.heading_level or (
        line.style != "Table" and len(text.split()) <= 8 and (text.isupper() or text.istitle())
        and text[-1:] not in (".", "!", "?", ",", ";")
    ))


def _entries(page: ParsedPage) -> Iterator[tuple[str, str, list[Line]]]:
    """Join a separate PDF number and title while retaining both source boxes."""
    if page.source == "xlsx":
        if page.text.strip():
            sheet = page.tables[0].sheet_name if page.tables else None
            yield "", sheet or "", [Line(text=page.text)]
        return
    lines = _lines(page)
    i = 0
    # Page counters may be separate PDF runs or part of one OCR/Word header.
    for index, line in enumerate(lines[:2]):
        if _PAGE.search(line.text) and (_PAGE.fullmatch(line.text.strip()) or line.text.isupper()):
            i = index + 1
            if (i + 1 < len(lines) and not _marker(lines[i])[0] and _marker(lines[i + 1])[0]
                    and not lines[i].heading_level and not lines[i].text.endswith(".")):
                i += 1  # page title above the first numbered section
            break
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.text.strip() or _PAGE.fullmatch(line.text.strip()):
            continue
        number, title = _marker(line)
        group = [line]
        if number and not title and i < len(lines) and not _marker(lines[i])[0]:
            title = lines[i].text.strip()
            group.append(lines[i])
            i += 1
        if not number and _heading(line):
            title = line.text.strip()
        yield number, title, group


def segment_clauses(document: ParsedDocument) -> list[Clause]:
    """Build clauses with stable document-local identities and line offsets for chunking."""
    clauses = []
    current = None
    for page in document.pages:
        if page.source == "xlsx":
            current = None
        for number, heading, lines in _entries(page):
            if current is None or number or heading:
                current = Clause(
                    id=uuid5(NAMESPACE_URL, f"{document.document_id}/clause/{len(clauses)}").hex,
                    document_id=document.document_id, clause_number=number, heading=heading,
                    text="", page_start=page.page_number, page_end=page.page_number, bbox_list=[],
                )
                clauses.append(current)
            current.page_end = page.page_number
            for line in lines:
                start = len(current.text) + int(bool(current.text))
                current.text += ("\n" if current.text else "") + line.text
                current.bbox_list.append({
                    "page": page.page_number, "bbox": line.bbox, "start": start, "end": len(current.text),
                })
    return clauses
