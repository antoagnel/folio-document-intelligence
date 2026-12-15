"""Check the F00 fixtures against the stored documents and a fresh build."""

import json
import re
from pathlib import Path

import pymupdf as pdf
import pytest
from docx import Document
from PIL import Image, ImageChops, ImageStat

from data.demo.generate_demo import DEMO, agreement, generate

ITEMS = json.loads((DEMO / "answer_key.json").read_text(encoding="utf-8"))["items"]
GOLD = json.loads((DEMO.parents[1] / "eval/gold_questions.json").read_text(encoding="utf-8"))
VERSIONS = ("V1", "V2", "V3")


@pytest.fixture(scope="module", params=["stored", "generated"])
def files(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Exercise the shipped artifacts as well as the generator."""
    if request.param == "stored":
        return DEMO
    folder = tmp_path_factory.mktemp("demo")
    generate(folder)
    return folder


def test_only_planted_changes() -> None:
    """Check clause alignment and the exact numeric differences across revisions."""
    versions = []
    for version in VERSIONS:
        rows = [row for page in agreement(version) for row in page]
        clauses = {n: (heading, text) for n, heading, text in rows}
        assert len(clauses) == len(rows)
        assert not re.search(r"governing law|governed by|penalty|late delivery", str(rows), re.I)
        assert "within 30 days of receipt" in clauses["12.1"][1]
        versions.append(clauses)

    v1, v2, v3 = versions
    assert [re.search(r"(\d+) days", v["5.2"][1])[1] for v in versions] == ["30", "30", "45"]
    assert [re.search(r"(\d+)%", v["5.4"][1])[1] for v in versions] == ["2", "2", "5"]
    assert "USD 48,000" in v1["9"][1]
    assert v1["7"] == v2["7.1"]
    assert v1["11"] != v2["11"]
    assert all("non-public information confidential" in v["11"][1] for v in versions)
    assert v3["13"][0] == "Data protection"
    assert v1.keys() - v2.keys() == {"7", "9"}
    assert v2.keys() - v1.keys() == {"7.1"}
    assert v2.keys() < v3.keys() and v3.keys() - v2.keys() == {"13"}
    assert {k for k in v1.keys() & v2.keys() if v1[k] != v2[k]} == {"11"}
    assert {k for k in v2 if v2[k] != v3[k]} == {"5.2", "5.4"}


@pytest.mark.parametrize("version", VERSIONS)
def test_agreements(files: Path, version: str) -> None:
    """Verify the entire clause sequence, page breaks and PDF text layers."""
    base = files / f"service_agreement_{version}"
    paragraphs = Document(base.with_suffix(".docx")).paragraphs
    breaks = [i for i, p in enumerate(paragraphs) if p.paragraph_format.page_break_before]
    assert breaks == [18]
    pages = (paragraphs[:18], paragraphs[18:])
    with pdf.open(base.with_suffix(".pdf")) as doc:
        assert len(doc) == 2
        for i, clauses in enumerate(agreement(version)):
            assert version in pages[i][0].text
            expected = [s for n, h, body in clauses for s in (n, h, body)]
            assert [s for p in pages[i][2:] for s in p.text.split("\t")] == expected
            if version == "V2" and i == 0:
                assert not doc[i].get_text().strip()
                continue
            assert not doc[i].get_images()
            lines = doc[i].get_text().splitlines()
            assert version in lines[0]
            assert lines[3:] == expected


def test_scan(files: Path) -> None:
    """Check the standalone scan against the embedded pixels and original text layout."""
    with pdf.open(files / "service_agreement_V2.pdf") as doc:
        image, = doc[0].get_images()
        pixels = pdf.Pixmap(doc, image[0]).samples
    with Image.open(files / "service_agreement_V2_page_1.png") as scan:
        assert scan.mode == "L" and scan.tobytes() == pixels
        # Page 1 has identical clauses in V1 and V2. Exclude the version label.
        assert agreement("V2")[0] == agreement("V1")[0]
        with pdf.open(files / "service_agreement_V1.pdf") as v1:
            pix = v1[0].get_pixmap(dpi=144, colorspace=pdf.csGRAY)
        clean = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        assert clean.size == scan.size
        assert clean.getextrema()[0] < scan.getextrema()[0] < 128
        assert scan.getextrema()[1] < 255
        for i in range(8):
            top = 284 + 152 * i
            region = (100, top, 1020, top + 100)
            diff = ImageChops.difference(clean.crop(region), scan.crop(region))
            assert ImageStat.Stat(diff).rms[0] < 25


def test_answer_key() -> None:
    """Require all ten expectations and both sides of the conflict."""
    key = {item["id"]: item for item in ITEMS}
    assert len(ITEMS) == len(key) == 10
    assert {i["id"]: i["change_type"] for i in ITEMS if "change_type" in i} == {
        "payment_term": "substantive", "late_fee": "substantive", "liability_cap": "removed",
        "confidentiality": "reworded", "data_protection": "added", "renumbering": "unchanged",
    }
    assert key["payment_term"]["severity"] == key["liability_cap"]["severity"] == "High"
    assert [t["normalised_value"] for t in key["late_fee"]["terms"]] == [0.02, 0.05]
    conflict = key["payment_conflict"]["evidence"]
    assert [(e["version_label"], e["clause_id"]) for e in conflict] == [("V3", "5.2"), ("V3", "12.1")]
    assert key["governing_law"]["searched"]["version_labels"] == list(VERSIONS)
    assert "confidence warning" in key["scanned_page"]["expected_result"]
    penalty = key["late_delivery_penalty"]
    question, = [q for q in GOLD if q["question_id"] == penalty["question_id"]]
    assert question["question"] == penalty["question"] and not question["answerable"]


def test_gold_questions() -> None:
    """Check the split, statuses and search scope for abstentions."""
    assert len(GOLD) == len({q["question_id"] for q in GOLD}) == len({q["question"] for q in GOLD}) == 40
    assert sum(q["answerable"] is False for q in GOLD) == 12
    for q in GOLD:
        assert q["answerable"] is bool(q["expected_evidence"])
        if q["answerable"]:
            assert q["expected_status"] == "ANSWERED" and q["expected_answer"]
        else:
            assert q["expected_status"] == q["expected_answer"] == "CANNOT_BE_ESTABLISHED"
            assert q["searched"]["topic"] and q["searched"]["version_labels"]
            assert q["searched"]["pages"] == [1, 2]


def test_verbatim_evidence(files: Path) -> None:
    """Match every quote to its clause and exact PDF region or scan transcript."""
    citations = [e for item in ITEMS for e in item["evidence"]]
    citations.extend(e for item in ITEMS for term in item.get("terms", []) for e in term["evidence"])
    citations.extend(e for q in GOLD for e in q["expected_evidence"])
    for e in citations:
        version, page = e["version_label"], e["page"]
        assert version in VERSIONS and page in (1, 2)
        assert e["document_id"] == f"service_agreement_{version}.pdf"
        bodies = {n: text for n, _, text in agreement(version)[page - 1]}
        assert e["quote"] and e["quote"] in bodies[e["clause_id"]]
        # The scan has the same clause text and coordinates as V1 page 1.
        source = "service_agreement_V1.pdf" if (version, page) == ("V2", 1) else e["document_id"]
        with pdf.open(files / source) as doc:
            rect = pdf.Rect(e["bbox"])
            assert rect in doc[page - 1].rect
            assert doc[page - 1].get_text(clip=rect).strip() == e["quote"]
