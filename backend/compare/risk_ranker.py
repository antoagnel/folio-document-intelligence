"""Transparent category and severity rules for clause changes."""

import re

_RULES = {
    "liability": r"liability|indemnity|damages",
    "termination": r"termination|terminate|cancellation",
    "IP": r"intellectual property|copyright|patent|trademark|IP",
    "confidentiality": r"confidentiality|confidential",
    "governing law": r"governing law|governed by|jurisdiction",
    "payment": r"payment|pay|fee|invoice|invoicing|interest|price|accounts payable",
}


def rank(text: str, change: str) -> tuple[str, str, str]:
    """Return category, severity and a one-line rationale."""
    category = next((name for name, rule in _RULES.items()
                     if re.search(r"\b(?:" + rule + r")\b", text, re.I)), "other")
    if change in {"unchanged", "reworded"}:
        return category, "Low", "The obligation is unchanged." if change == "unchanged" else "Only the wording changed."
    sensitive = re.search(r"\b(?:personal data|data protection)\b", text, re.I)
    severity = "Medium" if category == "other" and not sensitive else "High"
    action = {"removed": "was removed", "added": "was added", "substantive": "changed materially"}[change]
    subject = "The clause" if category == "other" else f"The {category} provision"
    if sensitive and category == "other":
        subject = "The provision protecting personal data"
    return category, severity, f"{subject} {action}."
