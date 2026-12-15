"""Deterministic classification and evidence-backed metadata after parsing."""

import re

from .compare.term_extractor import normalise
from .models import Document
from .parsing import ParsedDocument
from .structure import segment_clauses

_CLASSES = {
    "invoice": r"^invoice(?:\s*(?:no\.?|number|#|:|\d)|$)|^tax invoice",
    "contract": r"\b(?:agreement|contract)\b",
    "report": r"\breport\b",
}


def annotate(document: Document, parsed: ParsedDocument) -> None:
    """Retain upload labels and record exact page lines for extracted fields."""
    clauses = segment_clauses(parsed)
    anchors = {}
    for clause in clauses:
        for span in clause.bbox_list:
            quote = clause.text[span["start"]:span["end"]]
            anchors[span["page"], quote] = clause.id
    rows = []
    for page in parsed.pages:
        boxes = {line.text: line.bbox for line in page.lines}
        for text in page.text.splitlines():
            if text.strip():
                rows.append((text, dict(document_id=document.id, page=page.page_number,
                    clause_id=anchors.get((page.page_number, text), f"page-{page.page_number}"),
                    quote=text, bbox=boxes.get(text) or [])))
    metadata = {"parties": [], "dates": [], "amounts": [], "evidence": {}}

    def add(name: str, value: str, citation: dict) -> None:
        if value not in metadata[name]:
            metadata[name].append(value)
            metadata["evidence"].setdefault(name, []).append(citation)

    metadata["classification"] = "other"
    for text, citation in rows[:10]:
        category = next((k for k, pattern in _CLASSES.items() if re.search(pattern, text.strip(), re.I)), None)
        if category:
            metadata["classification"] = category
            metadata["evidence"]["classification"] = [citation]
            break
    for text, citation in rows:
        if not document.version_label:
            label = re.search(r"\b(?:version\s*:?\s*|v)(\d+(?:\.\d+)*)\b", text, re.I)
            if label:
                document.version_label = "V" + label[1]
                metadata["evidence"]["version_label"] = [citation]
        for kind, raw, unit, value in normalise(text):
            if kind == "date":
                add("dates", value, citation)
            elif kind == "amount":
                add("amounts", raw, citation)
        pair = re.search(r"(.+?)\s*\(Client\)\s+engages\s+(.+?)\s*\(Provider\)", text, re.I)
        if not pair:
            pair = re.search(r"\bbetween\s+(.+?)\s+and\s+(.+?)(?:\.|$)", text, re.I)
        if pair:
            for party in pair.groups():
                add("parties", party.strip(), citation)
        named = re.match(r"(?:client|provider|vendor|customer|bill to|seller|buyer)\s*:\s*(.+)", text, re.I)
        if named:
            add("parties", named[1].strip(), citation)
    for _, citation in rows:
        citation["version_label"] = document.version_label
    document.doc_metadata = metadata
