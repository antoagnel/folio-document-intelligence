"""F09 contract and end-to-end tests without remote model downloads."""

import json

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.llm import LLM
from backend.main import create_app
from backend.models import EvalResult
from backend.structure import embeddings
from eval.run import HERE, evaluate, save, summarize
from eval.scoring import accurate, changes, metrics, score


def test_judging_and_citations():
    """Judge retries invalid output and cannot override exact comparisons."""
    judge = LLM(Settings(llm_provider="mock"))
    answers = iter(["{}", '{"correct":true}'])
    judge.provider = lambda *args: next(answers)
    gold = dict(question="When?", expected_answer="1 April 2026.", answerable=True,
                expected_evidence=[dict(version_label="V1", page=1, clause_id="1", quote="Start")])
    assert accurate(gold, "2026-04-01", judge)[0]
    assert not accurate(gold, "2026-04-02", judge)[0]
    gold["expected_answer"] = "30 days"
    for wrong in ["130 days", "30 months", "30 days or 45 days"]:
        assert not accurate(gold, wrong, judge)[0]
    gold["expected_answer"] = "Start"
    source = dict(id="doc", text="Start", page="Start", location=("V1", 1, "1"))
    citation = dict(clause_id="uuid", document_id="doc", page=1, quote="Invented",
                    version_label="V1", bbox=[1, 2, 3, 4])
    response = dict(status="ANSWERED", answer_text="Invented [1]", evidence=[citation])
    result = score(gold, response, {"uuid": source}, [{"clause_id":"uuid"}], judge)
    assert result["correct"] and not result["cited_correctly"] and result["hallucinated"]
    assert result["retrieved"] == 1
    assert metrics([result], 3)["Abstention precision"]["value"] is None


def test_change_duplicates():
    """A duplicate detection is a false positive."""
    pair = dict(v_to="V2", from_number="1")
    change = dict(clause_pair=pair, change_type="removed", evidence=[dict(clause_id="1")])
    result = changes([change], [change, change])
    assert result["fp"] == 1 and result["f1"] == 2/3


def test_evaluation(tmp_path, monkeypatch):
    """Run all questions, persist two versions and load the selected dashboard report."""
    class Encoder:
        def encode(self, texts, **kwargs):
            return [[1., 0.] for _ in texts]

    monkeypatch.setattr(embeddings, "_model", lambda *args: Encoder())
    settings = Settings(storage_dir=tmp_path, database_url=None, llm_provider="mock")
    app = create_app(settings)
    judge = LLM(settings)
    judge.provider = lambda *args: '{"correct":false}'
    questions = json.loads((HERE / "gold_questions.json").read_bytes())
    with TestClient(app) as api, Session(app.state.engine) as db:
        assert api.get("/evaluations").json()["report"] is None
        rows, delta = evaluate(api, db, questions, judge)
        assert len(rows) == 40 and delta["f1"] == 1
        for version in ["01", "02"]:
            report = summarize(version, settings, questions, rows, delta)
            path = save(db, report, rows, questions, tmp_path)
            assert "Plain RAG" in path.read_text(encoding="utf-8")
        assert len(db.scalars(select(EvalResult)).all()) == 80
        assert api.get("/evaluations").json()["report"] == report
        assert api.get("/evaluations?run_id=01").json()["report"]["run_id"] == "01"
        assert api.get("/evaluations?run_id=missing").status_code == 404
        assert report["scores"]["pipeline"]["Abstention recall"]["denominator"] == 12
        assert report["scores"]["baseline"]["Hallucination rate"]["numerator"] >= 12
