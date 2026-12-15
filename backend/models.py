"""SQLite storage for the ten contracts in SPEC section 7."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, CheckConstraint, Connection, ForeignKey, UniqueConstraint, event, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Mapper, mapped_column


class Base(DeclarativeBase):
    """Shared ORM registry."""


class _Record(Base):
    __abstract__ = True
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: uuid4().hex)


class Document(_Record):
    __tablename__ = "documents"

    filename: Mapped[str]
    version_label: Mapped[str | None]
    doc_type: Mapped[str]
    # SQLAlchemy reserves the Python attribute "metadata".
    doc_metadata: Mapped[dict] = mapped_column(
        "metadata", JSON, default=lambda: {"parties": [], "dates": [], "amounts": []}
    )
    page_count: Mapped[int | None]
    ocr_confidence: Mapped[float | None]
    uploaded_at: Mapped[datetime] = mapped_column(server_default=func.current_timestamp())

    @property
    def classification(self) -> str | None:
        """Semantic document type, separate from the original file format."""
        return self.doc_metadata.get("classification")


class Page(_Record):
    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("document_id", "page_number"),)

    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page_number: Mapped[int]
    image_path: Mapped[str | None]
    text: Mapped[str]
    ocr_confidence: Mapped[float | None]
    layout: Mapped[dict] = mapped_column(JSON, default=dict)


class Clause(_Record):
    __tablename__ = "clauses"

    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    clause_number: Mapped[str]
    heading: Mapped[str]
    text: Mapped[str]
    page_start: Mapped[int]
    page_end: Mapped[int]
    bbox_list: Mapped[list] = mapped_column(JSON)


class Chunk(_Record):
    __tablename__ = "chunks"

    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    clause_id: Mapped[str] = mapped_column(ForeignKey("clauses.id", ondelete="CASCADE"))
    text: Mapped[str]
    embedding: Mapped[list[float] | None] = mapped_column(JSON)
    page: Mapped[int]
    bbox: Mapped[list] = mapped_column(JSON)
    section_path: Mapped[str]


class Evidence(_Record):
    __tablename__ = "evidence"

    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    version_label: Mapped[str | None]
    page: Mapped[int]
    clause_id: Mapped[str] = mapped_column(ForeignKey("clauses.id", ondelete="CASCADE"))
    quote: Mapped[str]
    bbox: Mapped[list] = mapped_column(JSON)


class Answer(_Record):
    __tablename__ = "answers"
    __table_args__ = (
        CheckConstraint("status IN ('ANSWERED','CANNOT_BE_ESTABLISHED')"),
        CheckConstraint("status != 'ANSWERED' OR json_array_length(evidence) >= 1"),
    )

    question: Mapped[str]
    status: Mapped[str]
    answer_text: Mapped[str]
    evidence: Mapped[list[dict]] = mapped_column(JSON)
    confidence: Mapped[float | None]
    verifier_result: Mapped[dict | None] = mapped_column(JSON)


class Change(_Record):
    __tablename__ = "changes"
    __table_args__ = (
        CheckConstraint("change_type IN ('unchanged','reworded','substantive','added','removed')"),
        CheckConstraint("json_array_length(evidence) >= 1"),
    )

    clause_pair: Mapped[dict] = mapped_column(JSON)
    change_type: Mapped[str]
    category: Mapped[str]
    severity: Mapped[str]
    explanation: Mapped[str]
    evidence: Mapped[list[dict]] = mapped_column(JSON)


class Contradiction(_Record):
    __tablename__ = "contradictions"
    __table_args__ = (CheckConstraint("json_array_length(evidence) >= 2"),)

    type: Mapped[str]
    description: Mapped[str]
    evidence: Mapped[list[dict]] = mapped_column(JSON)
    verifier_status: Mapped[str]


class Term(_Record):
    __tablename__ = "terms"
    __table_args__ = (CheckConstraint("json_array_length(evidence) >= 1"),)

    name: Mapped[str]
    value: Mapped[object] = mapped_column(JSON)
    unit: Mapped[str | None]
    normalised_value: Mapped[object] = mapped_column(JSON)
    clause_id: Mapped[str] = mapped_column(ForeignKey("clauses.id", ondelete="CASCADE"))
    version_label: Mapped[str | None]
    evidence: Mapped[list[dict]] = mapped_column(JSON)


class EvalResult(Base):
    __tablename__ = "eval_results"

    run_id: Mapped[str] = mapped_column(primary_key=True)
    question_id: Mapped[str] = mapped_column(primary_key=True)
    expected: Mapped[dict] = mapped_column(JSON)
    actual: Mapped[dict] = mapped_column(JSON)
    correct: Mapped[bool]
    cited_correctly: Mapped[bool]
    hallucinated: Mapped[bool]
    abstained_correctly: Mapped[bool]


def _validate_quotes(mapper: Mapper, connection: Connection, record: Base) -> None:
    """Check stored citations, including the JSON snapshots on derived records."""
    if isinstance(record, Evidence):
        fields = ("quote", "bbox", "clause_id", "document_id", "version_label", "page")
        citations = [{field: getattr(record, field) for field in fields}]
    else:
        citations = record.evidence
    for citation in citations:
        quote = citation.get("quote")
        box = citation.get("bbox")
        logical = isinstance(record, Term) and box == [] and connection.scalar(
            select(Document.doc_type).where(Document.id == citation["document_id"])
        ) in {"docx", "xlsx"}
        if not isinstance(quote, str) or not quote.strip() or not isinstance(box, list) or (len(box) != 4 and not logical):
            raise ValueError("Evidence requires a quote and bounding box")
        source = connection.scalar(
            select(Clause.text).join(Document).where(
                Clause.id == citation["clause_id"],
                Clause.document_id == citation["document_id"],
                Document.version_label == citation["version_label"],
                Clause.page_start <= citation["page"],
                Clause.page_end >= citation["page"],
            )
        )
        if source is None or quote not in source:
            raise ValueError("Evidence quote must appear verbatim in the cited clause")


for _model in (Evidence, Answer, Change, Contradiction, Term):
    event.listen(_model, "before_insert", _validate_quotes)
    event.listen(_model, "before_update", _validate_quotes)
