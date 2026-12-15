"""Clause-bounded, overlapping text windows with source-page geometry."""

from collections.abc import Iterator
from uuid import NAMESPACE_URL, uuid5

from ..models import Chunk, Clause


def _windows(text: str, size: int, overlap: int) -> Iterator[tuple[int, int]]:
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Prefer a nearby word boundary without stalling on a long token.
            floor = start + max(size * 3 // 4, overlap + 1)
            boundary = max(text.rfind(sep, floor, end) for sep in (" ", "\n"))
            if boundary != -1:
                end = boundary
        yield start, end
        if end == len(text):
            return
        start = end - overlap


def _location(clause: Clause, start: int, end: int) -> tuple[int, list[float]]:
    spans = [s for s in clause.bbox_list if s["start"] < end and s["end"] > start]
    page = spans[0]["page"] if spans else clause.page_start
    # Coordinates from different pages cannot be combined into one box.
    boxes = [s["bbox"] for s in spans if s["page"] == page and s["bbox"]]
    if not boxes:
        return page, []
    left, top, right, bottom = zip(*boxes)
    return page, [min(left), min(top), max(right), max(bottom)]


def chunk_clauses(clauses: list[Clause], max_chars: int = 1200, overlap: int = 160) -> list[Chunk]:
    """Keep short clauses intact. Longer chunks remain verbatim slices of one clause."""
    if not 0 <= overlap < max_chars:
        raise ValueError("Require 0 <= overlap < max_chars")
    chunks = []
    parents: dict[str, str] = {}
    path = ""
    for clause in clauses:
        number = clause.clause_number
        label = f"{number} {clause.heading}".strip()
        if not number:
            section = path = label
            parents = {"": label}
        elif number.startswith("("):
            section = " / ".join(filter(None, [path, label]))
        else:
            parent = number.rpartition(".")[0]
            prefix = parents.get(parent, parents.get(""))
            section = path = " / ".join(filter(None, [prefix, label]))
            parents[number] = path
        for start, end in _windows(clause.text, max_chars, overlap):
            page, bbox = _location(clause, start, end)
            chunks.append(Chunk(
                id=uuid5(NAMESPACE_URL, f"{clause.id}/chunk/{start}").hex,
                document_id=clause.document_id, clause_id=clause.id, text=clause.text[start:end],
                section_path=section, page=page, bbox=bbox,
            ))
    return chunks
