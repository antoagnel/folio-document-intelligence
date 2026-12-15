"""Exercise F07 through the public endpoints with isolated indexed uploads."""

from io import BytesIO
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient
import pytest

from backend.main import Settings, create_app
from backend.structure import embeddings
from data.demo.generate_demo import DEMO


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Keep the pipeline offline while using persistent Chroma."""
    class Encoder:
        def encode(self, texts: list[str], **kwargs: object) -> list[list[float]]:
            return [[1., 0.] for _ in texts]

    monkeypatch.setattr(embeddings, "_model", lambda *args: Encoder())
    with TestClient(create_app(Settings(storage_dir=tmp_path, database_url=None,
                                        qa_top_k=32, llm_provider="mock"))) as client:
        yield client


def _demo(api: TestClient, version: str = "V1") -> str:
    file = DEMO / f"service_agreement_{version}.pdf"
    key = api.post("/documents", files={"file": (file.name, file.read_bytes())}).json()["id"]
    assert api.post(f"/documents/{key}/parse").status_code == 200
    return key


def test_contract_and_summary(api: TestClient) -> None:
    """Metadata, version inference, lengths and citations work before indexing."""
    key = _demo(api)
    doc = api.get("/documents/" + key).json()
    assert doc["doc_type"] == "pdf" and doc["classification"] == "contract"
    assert doc["version_label"] == "V1"
    assert doc["metadata"]["parties"] == ["Alder Press Ltd", "Birch Index Ltd"]
    assert "2026-04-01" in doc["metadata"]["dates"]
    assert "USD 4,000" in doc["metadata"]["amounts"]
    short = api.post("/summarize", json={"document_id": key}).json()
    long = api.post("/summarize", json={"version_label": "V1", "length": "long"}).json()
    assert len(short["sections"]) == 3 < len(long["sections"])
    pages = api.get(f"/documents/{key}/parsed").json()["pages"]
    for row in long["sections"]:
        e, = row["evidence"]
        assert row["section"] and e["clause_id"] and len(e["bbox"]) == 4
        assert row["text"] == e["quote"] and row["text"] in pages[e["page"] - 1]["text"]
    assert api.post("/summarize", json={}).status_code == 422
    _demo(api)
    assert api.post("/summarize", json={"version_label": "V1"}).status_code == 409


@pytest.mark.parametrize(("title", "category"), [
    ("Invoice #35", "invoice"), ("Annual report", "report"), ("Meeting notes", "other")])
def test_categories(api: TestClient, title: str, category: str) -> None:
    """Distinguish file extension from classification and preserve upload labels."""
    word = Document()
    word.add_heading(title, 1)
    word.add_paragraph("Version 2")
    word.add_paragraph("Bill to: Alder Press")
    word.add_paragraph("Total amount: USD 120.50")
    word.add_paragraph("Quantity: 12")
    word.add_paragraph("Paid: No")
    buffer = BytesIO()
    word.save(buffer)
    key = api.post("/documents", files={"file": ("file.docx", buffer.getvalue())},
                   data={"version_label": "Final"}).json()["id"]
    assert api.post(f"/documents/{key}/parse").status_code == 200
    doc = api.get("/documents/" + key).json()
    assert doc["classification"] == category and doc["version_label"] == "Final"
    assert doc["metadata"]["parties"] == ["Alder Press"]
    fields = {"quantity": {"type": "integer"}, "paid": {"type": "boolean"}}
    result = api.post("/extract", json={"document_id": key, "schema": {
        "type": "object", "properties": fields, "required": list(fields)}}).json()
    assert result["data"] == {"quantity": 12, "paid": False}


def test_extraction(api: TestClient) -> None:
    """Require a valid schema, grounded fields and a complete validated output."""
    key = _demo(api)
    schema = {"type": "object", "properties": {
        "monthly_fee": {"type": "number"}, "payment_term_days": {"type": "integer"},
        "parties": {"type": "array", "items": {"type": "string"}}},
        "required": ["monthly_fee", "payment_term_days", "parties"], "additionalProperties": False}
    body = {"document_id": key, "schema": schema}
    result = api.post("/extract", json=body).json()
    assert result["status"] == "ANSWERED"
    assert result["data"]["monthly_fee"] == 4000 and result["data"]["payment_term_days"] == 30
    assert set(result["evidence"]) == {"/monthly_fee", "/parties", "/payment_term_days"}
    fields = {"startDate": {"type": "string", "format": "date"}, "currency": {"type": "string"},
              "client": {"type": "string"}, "provider": {"type": "string"}}
    nested = {"type": "object", "properties": {"contract": {
        "type": "object", "properties": fields, "required": list(fields)}}, "required": ["contract"]}
    result = api.post("/extract", json={"version_label": "V1", "schema": nested}).json()
    assert result["data"] == {"contract": {"startDate": "2026-04-01", "currency": "USD",
                               "client": "Alder Press Ltd", "provider": "Birch Index Ltd"}}
    assert "/contract/startDate" in result["evidence"]
    schema["properties"]["monthly_fee"]["minimum"] = 5000
    missing = api.post("/extract", json=body).json()
    assert missing["status"] == "CANNOT_BE_ESTABLISHED" and missing["data"] is None
    schema["properties"]["monthly_fee"] = {"$ref": "https://example.org/schema"}
    assert api.post("/extract", json=body).status_code == 422
    assert api.post("/query", json={**body, "question": "Extract fees"}).status_code == 422


def test_router_and_docs(api: TestClient) -> None:
    """Verify dispatch with real responses from each pipeline."""
    for path in ("/query", "/summarize", "/extract"):
        post = api.get("/openapi.json").json()["paths"][path]["post"]
        assert post["description"] and post["responses"]["200"]["content"]
    for v in ("V1", "V3"):
        key = _demo(api, v)
        assert api.post(f"/documents/{key}/index").status_code == 200
    lookup = api.post("/query", json={"question": "What is the late fee in V3?"}).json()
    assert lookup["route"] == "lookup" and "5%" in lookup["result"]["answer_text"]
    comparison = api.post("/query", json={"question": "What changed between V1 and V3?"}).json()
    assert comparison["route"] == "comparison" and comparison["result"]["changes"]
    summary = api.post("/query", json={"question": "Summarize V1"}).json()
    assert summary["route"] == "summary" and summary["result"]["sections"]
    extraction = api.post("/query", json={"question": "Extract V3 dates", "schema": {
        "type": "object", "properties": {"dates": {"type": "array"}}}}).json()
    assert extraction["route"] == "extraction" and extraction["result"]["data"]["dates"] == ["2026-04-01"]
