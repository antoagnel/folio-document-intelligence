"""F05 comparison metrics and regression tests against the independent answer key."""

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.compare.aligner import align
from backend.compare.change_classifier import classify
from backend.compare.term_extractor import extract_terms, normalise
from backend.config import Settings
from backend.llm import LLM
from backend.main import create_app
from backend.models import Clause, Term
from backend.structure import embeddings
from data.demo.generate_demo import DEMO


@pytest.mark.parametrize("suffix", ["pdf", "docx"])
def test_demo_comparison(suffix: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Score unique changed clauses and separately test unchanged renumbering."""
    class Encoder:
        def encode(self, texts: list[str], **kwargs: object) -> list[list[float]]:
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(embeddings, "_model", lambda *args: Encoder())
    settings = Settings(storage_dir=tmp_path, database_url=None, llm_provider="mock")
    with TestClient(create_app(settings)) as api:
        ids = []
        for version in ("V1", "V2", "V3"):
            path = DEMO / f"service_agreement_{version}.{suffix}"
            key = api.post("/documents", files={"file": (path.name, path.read_bytes())},
                           data={"version_label": version}).json()["id"]
            ids.append(key)
            for operation in ("parse", "index"):
                assert api.post(f"/documents/{key}/{operation}").status_code == 200
        result = api.post("/compare", json={"document_ids": ids}).json()
        baseline = api.post("/compare", json={"document_ids": ids[::2]}).json()
        assert api.post("/compare", json={"document_ids": ids}).json() == result
        assert api.post("/compare", json={"document_ids": ids[:1]}).status_code == 422
        assert api.post("/compare", json={"document_ids": [ids[0], "missing"]}).status_code == 404
    items = json.loads((DEMO / "answer_key.json").read_text())["items"]
    targets = [i for i in items if i.get("change_type") not in (None, "unchanged")]
    actual = [c for c in result["changes"] if c["change_type"] != "unchanged"]
    expected = {(i["evidence"][0]["clause_id"], i["change_type"]) for i in targets}
    found = {(c["clause_pair"]["from_number"] or c["clause_pair"]["to_number"], c["change_type"])
             for c in actual}
    tp = len(found & expected)
    precision = tp / len(actual) if actual else 0
    recall = tp / len(expected)
    print(f"{suffix} changed clauses TP={tp} FP={len(actual)-tp} FN={len(expected)-tp} "
          f"precision={precision:.3f} recall={recall:.3f}")
    assert precision == recall == 1
    for item in (i for i in items if "change_type" in i):
        pair = item["clause_pair"]
        changes = baseline["changes"] if pair == {"v_from": "V1", "v_to": "V3"} else result["changes"]
        change, = [c for c in changes if all(c["clause_pair"][k] == v for k, v in pair.items())
                   and c["change_type"] == item["change_type"]
                   and all(any(e["version_label"] == ref["version_label"] and
                               e["page"] == ref["page"] and e["quote"] == ref["quote"]
                               for e in c["evidence"]) for ref in item["evidence"])]
        assert change["severity"] == item["severity"]
        if item["id"] == "renumbering":
            assert change["renumbered"] and change["clause_pair"]["to_number"] == "7.1"
    rows = {r["heading"]: r["values"] for r in result["term_table"]}
    assert [v["normalised_value"] for v in rows["Payment deadline"]] == [30, 30, 45]
    assert [v["normalised_value"] for v in rows["Late fee"]] == [0.02, 0.02, 0.05]
    assert rows["Liability cap"][1:] == [None, None]
    engine = create_engine(f"sqlite:///{tmp_path / 'documents.db'}")
    with Session(engine) as db:
        stored = list(db.scalars(select(Term)))
        assert len(stored) == sum(v is not None for r in result["term_table"] for v in r["values"])
        for term in stored:
            assert term.evidence[0]["quote"] in db.get(Clause, term.clause_id).text
    engine.dispose()


def test_normalisation() -> None:
    """Normalize values without relying on an LLM."""
    values = normalise("thirty (30) days, 2.5%, INR 1,000.50, 2026-04-01 and 1 April 2026")
    assert [(u, v) for _, _, u, v in values] == [
        ("days", 30), ("%", 0.025), ("INR", 1000.5), ("date", "2026-04-01"), ("date", "2026-04-01")]


def test_model_validation() -> None:
    """A model cannot introduce fabricated terms or veto numerical changes."""
    llm = LLM(Settings(llm_provider="mock"))
    a = Clause(id="a", clause_number="1", text="Payment by bank transfer in 30 days.")
    b = Clause(id="b", clause_number="1", text="Payment by bank transfer in 45 days.")
    llm.provider = lambda *args: '{"meaning_changed":false}'
    assert classify(a, b, llm)[0] == "substantive"
    b.text = "Bank transfer is due in 30 days."
    assert classify(a, b, llm)[0] == "reworded"
    llm.provider = lambda *args: json.dumps({"terms": [
        {"name": "payment_method", "value": method, "quote": a.text}
        for method in ("bank transfer", "cash")]})
    terms = extract_terms(a, [{"quote": a.text, "version_label": "a"}], llm)
    assert [t.value for t in terms] == ["30 days", "bank transfer"]
    llm.provider = lambda *args: "invalid"
    assert len(extract_terms(a, [{"quote": a.text, "version_label": "a"}], llm)) == 1


def test_moved_clause() -> None:
    """Use semantic similarity when numbers and headings have both changed."""
    a = Clause(id="a", clause_number="4", heading="Logs", text="4 Logs retained for two years")
    b = Clause(id="b", clause_number="8", heading="Records", text="8 Records kept for two years")
    c = Clause(id="c", clause_number="4", heading="Fees", text="4 Monthly fee")
    vectors = {"a": np.array([1., 0.]), "b": np.array([1., 0.]), "c": np.array([0., 1.])}
    assert align([a], [c, b], vectors) == [(a, b), (None, c)]
