"""F06 fixtures, independent verification and export tests."""

import json
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
import pytest

from backend.analysis.contradiction_detector import detect
from backend.config import Settings
from backend.llm import LLM
from backend.main import create_app
from backend.models import Clause, Page
from backend.structure import embeddings
from data.demo.generate_demo import DEMO


def test_answer_key_and_exports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Check all F06 answer-key rows on parsed sources including the actual V2 scan."""
    class Encoder:
        def encode(self, texts: list[str], **kwargs: object) -> list[list[float]]:
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(embeddings, "_model", lambda *args: Encoder())
    key = {i["id"]: i for i in json.loads((DEMO / "answer_key.json").read_text())["items"]}
    settings = Settings(storage_dir=tmp_path, database_url=None, llm_provider="mock")
    with TestClient(create_app(settings)) as api:
        ids = []
        for version in ("V1", "V2", "V3"):
            path = DEMO / f"service_agreement_{version}.pdf"
            item = api.post("/documents", files={"file": (path.name, path.read_bytes())},
                            data={"version_label": version}).json()
            ids.append(item["id"])
            for op in ("parse", "index"):
                assert api.post(f"/documents/{ids[-1]}/{op}").status_code == 200
        body = {"document_ids": ids}
        route = "/analysis/report"
        findings = api.post(route, json=body).json()["findings"]
        order = [("High", "Medium", "Low").index(f["severity"]) for f in findings]
        assert order == sorted(order)
        conflict, = [f for f in findings if f["type"] == "contradiction"]
        assert conflict["verifier_status"] == "verified"
        assert {(e["version_label"], e["page"], e["quote"]) for e in conflict["evidence"]} == {
            (e["version_label"], e["page"], e["quote"]) for e in key["payment_conflict"]["evidence"]}
        missing = [f for f in findings if f["type"] == "missing_information"]
        assert all(f["status"] == "CANNOT_BE_ESTABLISHED" and not f["evidence"] for f in missing)
        law = [f["searched"] for f in missing if f["topic"] == "governing law"]
        assert [s["version_label"] for s in law] == key["governing_law"]["searched"]["version_labels"]
        assert all(s["pages"] == [1, 2] and "5.2" in s["clause_numbers"] for s in law)
        assert {f["topic"] for f in missing} == {"governing law", "liability cap", "dispute resolution"}
        removed, = [f for f in findings if f.get("change_type") == "removed"]
        assert removed["missing_in"] == ids[1] and removed["clause_pair"]["from_number"] == "9"
        for source in key["scanned_page"]["evidence"]:
            assert any(f["warnings"] and any(e["quote"] == source["quote"] and e["document_id"] == ids[1]
                       for e in f["evidence"]) for f in findings)
        assert not conflict["warnings"]
        md = api.post(route + "?format=markdown", json=body).text
        response = api.post(route + "?format=pdf", json=body)
        with pymupdf.open(stream=response.content, filetype="pdf") as pdf:
            text = " ".join(" ".join(p.get_text() for p in pdf).split())
        for rendered in (md, text):
            for phrase in ("45 days", "30 days", "OCR confidence", "cannot be established",
                           "governing law", "Searched", "clause ID"):
                assert phrase in rendered
        assert api.post(route, json={"document_ids": [ids[2]]}).status_code == 200
        assert api.post(route, json={**body, "document_type": "unknown"}).status_code == 422


def test_candidates() -> None:
    """Require independent verification of generated pairs and section targets."""
    lines = ["Effective date is 1 April 2026.", "Effective date is 1 May 2026.",
             "See section 99 and clause 2.", "Client must disclose records.",
             "Client must not disclose records.", "Fee is USD 20.", "Fee is USD 40."]
    clauses = [Clause(id=str(i), document_id="d", clause_number=str(i), text=t)
               for i, t in enumerate(lines, 1)]
    pages = {1: Page(document_id="d", text="3 References\n" + "\n".join(lines))}
    sources = {c.id: [dict(quote=c.text, document_id="d", clause_id=c.id, page=1)] for c in clauses}
    clauses[2].text = "3 References\n" + clauses[2].text
    sources["3"].insert(0, dict(quote="3 References", document_id="d", clause_id="3", page=1))
    llm = LLM(Settings(llm_provider="mock"))
    llm.provider = lambda *args: json.dumps({"pairs": [
        {"kind": "opposing_duties", "left": 4, "right": 5},
        {"kind": "term_conflict", "left": 0, "right": 3},
        {"kind": "date_conflict", "left": 0, "right": 99}]})
    results = detect(clauses, sources, pages, {}, llm)
    assert sorted(f["kind"] for f in results) == [
        "date_conflict", "missing_reference", "opposing_duties", "term_conflict"]
    assert all(len(f["evidence"]) >= 2 for f in results)
    pages[1].text = "\n".join(lines[1:])
    remaining = detect(clauses, sources, pages, {}, llm)
    assert not any(f.get("kind") == "date_conflict" for f in remaining)
    unresolved, = [f for f in remaining if f["type"] == "unresolved_reference"]
    assert unresolved["status"] == "CANNOT_BE_ESTABLISHED"
