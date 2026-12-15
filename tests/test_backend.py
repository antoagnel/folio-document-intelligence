"""Contract and provider boundary tests for the F01 skeleton."""

import pytest
from pydantic import BaseModel
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.llm import LLM, PROVIDERS
from backend.models import Answer, Base, Clause, Contradiction, Document, Evidence


def test_schema_and_citations() -> None:
    """Persist all tables and enforce verbatim quotes on standalone and nested evidence."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    assert set(inspect(engine).get_table_names()) == {
        "documents", "pages", "clauses", "chunks", "evidence", "answers",
        "changes", "contradictions", "terms", "eval_results",
    }
    with Session(engine) as db:
        db.add(Document(id="d", version_label="V1", filename="a.pdf", doc_type="pdf"))
        db.flush()
        db.add(Clause(id="c", document_id="d", clause_number="1", heading="Payment",
                      text="Due within 30 days.", page_start=1, page_end=1, bbox_list=[]))
        db.flush()
        citation = dict(document_id="d", version_label="V1", clause_id="c",
                        quote="within 30 days", page=1, bbox=[10, 20, 80, 40])
        db.add(Evidence(**citation))
        db.commit()
        with pytest.raises(ValueError, match="verbatim"), db.begin():
            db.add(Evidence(**{**citation, "quote": "within 45 days"}))
        with pytest.raises(ValueError, match="verbatim"), db.begin():
            db.add(Answer(question="When?", status="ANSWERED", answer_text="30 days",
                          evidence=[{**citation, "page": 2}]))
        with pytest.raises(IntegrityError), db.begin():
            db.add(Contradiction(type="payment", description="Conflict",
                                 evidence=[citation], verifier_status="pending"))


def test_llm_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the mock offline, retry invalid JSON or types and fail closed."""
    class Output(BaseModel):
        count: int

    assert LLM(Settings(llm_provider="mock")).generate("test", Output) is None
    responses = iter(["not JSON", '{"count": 3}', '{"count": "3"}', '{"other": 1}'])

    def provider(model: str, prompt: str, schema: dict) -> str:
        assert model == "example" and prompt == "test" and "count" in schema["properties"]
        return next(responses)

    monkeypatch.setitem(PROVIDERS, "test", provider)
    wrapper = LLM(Settings(llm_provider="test", llm_model="example"))
    assert wrapper.generate("test", Output) == Output(count=3)
    assert wrapper.generate("test", Output) is None
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        LLM(Settings(llm_provider="unknown"))
