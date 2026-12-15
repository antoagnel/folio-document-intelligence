"""One-to-one clause alignment across revisions, independent of position."""

import re
from difflib import SequenceMatcher

import numpy as np

from ..models import Clause


def content(clause: Clause) -> str:
    """Remove only the leading printed clause marker and collapse layout whitespace."""
    text = clause.text.strip()
    if clause.clause_number:
        text = re.sub(r"^" + re.escape(clause.clause_number) + r"[.)]?(?:\s+|$)", "", text)
    return " ".join(text.split())


def align(left: list[Clause], right: list[Clause], vectors: dict[str, np.ndarray]) -> list[tuple]:
    """Prefer exact content, then combine cosine similarity, headings and numbering."""
    candidates = []
    for a in left:
        for b in right:
            same_number = bool(a.clause_number and a.clause_number == b.clause_number)
            same_heading = bool(a.heading and a.heading.casefold() == b.heading.casefold())
            x, y = content(a), content(b)
            cosine = 0.0
            if a.id in vectors and b.id in vectors and vectors[a.id].shape == vectors[b.id].shape:
                cosine = float(vectors[a.id] @ vectors[b.id])
            ratio = SequenceMatcher(None, x.lower(), y.lower(), autojunk=False).ratio()
            if x == y:
                score = 2 + 0.1 * same_number
            elif (same_heading or (same_number and (cosine >= 0.55 or ratio >= 0.5))
                  or (cosine >= 0.80 and ratio >= 0.4) or ratio >= 0.86):
                score = 0.45 * cosine + 0.35 * ratio + 0.25 * same_heading + 0.15 * same_number
            else:
                continue
            candidates.append((score, a, b))
    matched, used = {}, set()
    for _, a, b in sorted(candidates, key=lambda row: -row[0]):
        if a.id not in matched and b.id not in used:
            matched[a.id] = b
            used.add(b.id)
    return [(a, matched.get(a.id)) for a in left] + [(None, b) for b in right if b.id not in used]
