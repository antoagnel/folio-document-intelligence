"""Checklist searches over stored pages and aligned revision history."""

import re

from ..models import Clause, Document, Page

_PATTERNS = {
    "governing law": [r"governing law|governed by|laws? of"],
    "termination notice": [r"terminat\w*|cancel\w*", r"notice"],
    "liability cap": [r"liabilit\w*", r"cap\w*|limit\w*|not exceed"],
    "payment terms": [r"pay\w*|invoice\w*", r"deadline|due|within|payment terms|net \d+"],
    "confidentiality": [r"confidential\w*|non.disclosure"],
    "dispute resolution": [r"dispute resolution|arbitration|mediation|resolve disputes"],
}


def scope(doc: Document, pages: dict[int, Page], clauses: list[Clause]) -> dict:
    """Identify the complete search area without inventing a supporting quote."""
    return dict(document_id=doc.id, version_label=doc.version_label, pages=sorted(pages),
                clause_numbers=[c.clause_number for c in clauses])


def missing_info(checklist: list[str], pages: dict[int, Page], clauses: list[Clause],
                 searched: dict) -> list[dict]:
    """Report checklist gaps conservatively, retaining the search terms."""
    results = []
    for topic in checklist:
        patterns = _PATTERNS.get(topic, [re.escape(topic)])
        texts = [c.text for c in clauses] + [p.text for p in pages.values()]
        if any(all(re.search(pattern, text, re.I) for pattern in patterns) for text in texts):
            continue
        results.append(dict(type="missing_information", topic=topic, severity="Medium",
                            status="CANNOT_BE_ESTABLISHED", evidence=[],
                            searched={**searched, "patterns": patterns},
                            explanation=f"The {topic} provision cannot be established from the searched text."))
    return results
