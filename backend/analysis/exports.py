"""Render the same report as Markdown and paginated PDF."""

import html
import re
from io import BytesIO

import pymupdf

from ..parsing.pdf import _pdf_lock


def _sections(report: dict):
    yield 1, "Document change report"
    for doc in report["documents"]:
        yield 0, f'{doc["version_label"] or "Unlabelled"} | {doc["filename"]} | {doc["document_id"]}'
    for i, item in enumerate(report["findings"], 1):
        title = item.get("kind", item.get("change_type", item["type"])).replace("_", " ")
        yield 2, f'{i}. {item["severity"]} | {title}'
        yield 0, item["explanation"]
        if item.get("status"):
            yield 0, item["status"]
        for warning in item["warnings"]:
            yield 3, warning
        if search := item.get("searched"):
            yield 0, (f'Searched {search["version_label"] or search["document_id"]} '
                      f'pages {search["pages"]}, clauses {", ".join(search["clause_numbers"])}.')
        for e in item["evidence"]:
            yield 4, (f'{e["version_label"] or e["document_id"]} | page {e["page"]} | '
                      f'clause ID {e["clause_id"]} | box {e["bbox"]}')
            yield 5, e["quote"]


def markdown(report: dict) -> str:
    """Escape untrusted text and display verbatim quotes as indented code."""
    lines = []
    for level, text in _sections(report):
        if level == 5:
            lines.append("\n".join("    " + s for s in text.splitlines()))
        else:
            escaped = re.sub(r"([\\*\[\]`#])", r"\\\1", html.escape(text, quote=False))
            lines.append({1: "# ", 2: "## ", 3: "> "}.get(level, "") + escaped)
    return "\n\n".join(lines) + "\n"


def pdf(report: dict) -> bytes:
    """Lay out escaped text, allowing long findings to continue onto new pages."""
    styles = ["", "font-size:24pt;color:#13385a", "font-size:15pt;color:#116965",
              "color:#974200", "font-size:8pt;color:#385977", "margin-left:12pt"]
    body = "".join(f'<p style="{styles[level]}">{html.escape(text)}</p>'
                   for level, text in _sections(report))
    output = BytesIO()
    with _pdf_lock:
        writer = pymupdf.DocumentWriter(output)
        story = pymupdf.Story(html=body, user_css="body {font-family:monospace;font-size:10pt}")
        rect = pymupdf.paper_rect("a4")
        more = True
        while more:
            device = writer.begin_page(rect)
            more, _ = story.place(rect + (42, 38, -42, -38))
            story.draw(device)
            writer.end_page()
        writer.close()
    return output.getvalue()
