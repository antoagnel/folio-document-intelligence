"""Build the F00 agreements. The reviewed answer key and questions stay independent."""

from pathlib import Path

import pymupdf as pdf
from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.shared import Pt, RGBColor
from PIL import Image, ImageFilter

DEMO = Path(__file__).resolve().parent
INK = "192E43"
TEAL = "096C68"
TITLES = ("Services and fees", "Operating terms")
Clause = tuple[str, str, str]


def agreement(version: str) -> tuple[list[Clause], list[Clause]]:
    """Return the two pages as numbered headings and verbatim clause bodies."""
    revised = version in ("V2", "V3")
    days, fee = (45, 5) if version == "V3" else (30, 2)
    first = [
        ("1", "Parties", "Alder Press Ltd (Client) engages Birch Index Ltd (Provider)."),
        ("2", "Term", "The agreement runs for 12 months starting on 1 April 2026."),
        ("3", "Services", "The Provider will catalogue the Client's archive and deliver a monthly index."),
        ("4", "Service fee", "The Client will pay a fixed monthly fee of USD 4,000."),
        ("5.1", "Invoicing", "The Provider will email an invoice on the last business day of each month."),
        ("5.2", "Payment deadline", f"The Client must pay each invoice within {days} days of receipt."),
        ("5.3", "Payment method", "The Client will pay by bank transfer in US dollars."),
        ("5.4", "Late fee", f"A one-time late fee of {fee}% applies to the unpaid balance after the due date."),
    ]
    second = [
        ("6", "Delivery", "The Provider will deliver each index as a CSV file through the Client's portal."),
        ("7.1" if revised else "7", "Review", "The Client has 7 days after delivery to request corrections."),
        ("8", "Records", "The Provider will retain work logs for 24 months after the agreement ends."),
    ]
    if not revised:
        second.append(("9", "Liability cap",
                       "The Provider's total liability under this agreement is capped at USD 48,000."))
    second.extend([
        ("10", "Termination", "Either party may terminate the agreement with 60 days of written notice."),
        ("11", "Confidentiality",
         "Each party must keep the other party's non-public information confidential."
         if revised else "Both parties must keep each other's non-public information confidential."),
        ("12.1", "Accounts payable", "The Client must pay each invoice within 30 days of receipt."),
    ])
    if version == "V3":
        second.append(("13", "Data protection",
                       "The Provider must encrypt personal data at rest and in transit."))
    return first, second


def _labels(version: str, page: int) -> tuple[str, str]:
    return f"SERVICE AGREEMENT     /     {version}", f"PAGE  {page}  OF  2"


def _pdf_page(doc: pdf.Document, version: str, page: int, clauses: list[Clause]) -> None:
    sheet = doc.new_page(width=612, height=792)
    ink, teal = (pdf.sRGB_to_pdf(int(color, 16)) for color in (INK, TEAL))
    label, count = _labels(version, page)
    right = 558 - pdf.get_text_length(count, fontname="hebo", fontsize=10)
    sheet.insert_text((54, 53), label, fontname="hebo", fontsize=10, color=teal)
    sheet.insert_text((right, 53), count, fontname="hebo", fontsize=10, color=teal)
    sheet.insert_text((53, 99), TITLES[page - 1], fontname="tiro", fontsize=31, color=ink)
    sheet.draw_line((54, 120), (558, 120), color=teal, width=1.5)
    for index, (number, heading, body) in enumerate(clauses):
        y = 158 + index * 76
        sheet.insert_text((54, y), number, fontname="hebo", fontsize=12, color=teal)
        sheet.insert_text((98, y), heading, fontname="hebo", fontsize=12, color=ink)
        sheet.insert_text((98, y + 23), body, fontname="tiro", fontsize=12, color=ink)
    sheet.draw_line((54, 744), (558, 744), color=teal, width=0.7)


def _scan(doc: pdf.Document, path: Path) -> None:
    # Rasterize before replacing the page so OCR cannot fall back to a text layer.
    pix = doc[0].get_pixmap(dpi=144, colorspace=pdf.csGRAY)
    image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    image = image.filter(ImageFilter.GaussianBlur(1.0))
    image.point(lambda v: 36 + 0.81 * v).save(path, dpi=(144, 144))
    doc.delete_page(0)
    sheet = doc.new_page(pno=0, width=612, height=792)
    sheet.insert_image(sheet.rect, filename=str(path))


def _docx(path: Path, version: str, pages: tuple[list[Clause], ...]) -> None:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Pt(612), Pt(792)
    section.left_margin = section.right_margin = Pt(54)
    section.top_margin = section.bottom_margin = Pt(40)
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.line_spacing = Pt(18)
    normal.paragraph_format.space_after = Pt(0)
    for page, clauses in enumerate(pages, start=1):
        label = doc.add_paragraph()
        label.paragraph_format.page_break_before = page > 1
        label.paragraph_format.tab_stops.add_tab_stop(Pt(504), WD_TAB_ALIGNMENT.RIGHT)
        run = label.add_run("\t".join(_labels(version, page)))
        run.font.name, run.font.size, run.bold = "Arial", Pt(10), True
        run.font.color.rgb = RGBColor.from_string(TEAL)
        title = doc.add_paragraph()
        title.paragraph_format.line_spacing = Pt(52)
        title.add_run(TITLES[page - 1]).font.size = Pt(31)
        for number, heading, body in clauses:
            line = doc.add_paragraph()
            line.paragraph_format.space_before = Pt(34)
            line.paragraph_format.tab_stops.add_tab_stop(Pt(44))
            line.paragraph_format.keep_with_next = True
            for text, color in [(number + "\t", TEAL), (heading, INK)]:
                run = line.add_run(text)
                run.font.name, run.bold = "Arial", True
                run.font.color.rgb = RGBColor.from_string(color)
            paragraph = doc.add_paragraph(body)
            paragraph.paragraph_format.left_indent = Pt(44)
            paragraph.paragraph_format.space_before = Pt(5)
    doc.save(path)


def generate(output: Path = DEMO) -> None:
    """Write three DOCX/PDF pairs and the exact image used in the V2 PDF."""
    output.mkdir(parents=True, exist_ok=True)
    for version in ("V1", "V2", "V3"):
        pages = agreement(version)
        base = output / f"service_agreement_{version}"
        _docx(base.with_suffix(".docx"), version, pages)
        with pdf.open() as doc:
            for page, clauses in enumerate(pages, start=1):
                _pdf_page(doc, version, page, clauses)
            if version == "V2":
                _scan(doc, output / "service_agreement_V2_page_1.png")
            doc.save(base.with_suffix(".pdf"), garbage=4, deflate=True, no_new_id=True)


if __name__ == "__main__":
    generate()
    for file in sorted(DEMO.glob("service_agreement_*")):
        print(file.name, file.stat().st_size, "bytes")
