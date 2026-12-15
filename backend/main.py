"""FastAPI entry point for local document ingestion."""

import shutil
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Form, HTTPException, Response, UploadFile
from fastapi_offline import FastAPIOffline
from pydantic import BaseModel, Field, field_serializer
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from .config import Settings
from .dashboard import dashboard
from .analysis import exports
from .analysis.report_builder import ReportRequest, build_report
from .compare import CompareRequest, compare_documents
from .llm import LLM
from .qa import AnswerResponse, Question, answer
from .models import Base, Document
from .metadata import annotate
from .document_api import ExtractRequest, ExtractResponse, SummaryRequest, SummaryResponse, extract, summarize
from .query_router import Query, RoutedAnswer, route_query
from .parsing import ParseError, ParsedDocument, load_parsed, parse_document, save_pages
from .structure import index_document, replace_vectors
from .uploads import UploadLimit, validate_upload


class DocumentResponse(BaseModel):
    """Public document fields. SQLite CURRENT_TIMESTAMP is UTC."""

    id: str
    filename: str
    version_label: str | None
    doc_type: str
    metadata: dict = Field(validation_alias="doc_metadata")
    classification: Literal["contract", "invoice", "report", "other"] | None = None
    page_count: int | None
    ocr_confidence: float | None
    uploaded_at: datetime

    @field_serializer("uploaded_at")
    def _utc(self, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create an isolated API with its own SQLite database and original files."""
    settings = settings or Settings()
    originals = settings.storage_dir / "originals"
    parsed_root = settings.storage_dir / "parsed"
    url = make_url(settings.database_url or f"sqlite:///{settings.storage_dir / 'documents.db'}")
    if url.get_backend_name() != "sqlite":
        raise ValueError("DATABASE_URL must use SQLite")
    engine = create_engine(
        url, connect_args={"check_same_thread": False},
        poolclass=StaticPool if url.database in (None, "", ":memory:") else None,
    )

    @event.listens_for(engine, "connect")
    def _foreign_keys(connection, record) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        originals.mkdir(parents=True, exist_ok=True)
        Base.metadata.create_all(engine)
        # create_all does not extend the pages table in an existing F01 database.
        with engine.begin() as connection:
            if "layout" not in {c["name"] for c in inspect(connection).get_columns("pages")}:
                connection.exec_driver_sql("ALTER TABLE pages ADD COLUMN layout JSON NOT NULL DEFAULT '{}'")
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPIOffline(title="Document Intelligence", lifespan=lifespan)
    app.add_middleware(UploadLimit, limit=settings.max_upload_bytes)
    app.state.llm = LLM(settings)
    app.state.engine = engine

    def session() -> Iterator[Session]:
        with Session(engine, expire_on_commit=False) as db:
            yield db

    Database = Annotated[Session, Depends(session)]
    app.include_router(dashboard(settings, session))

    def find_document(id: str, db: Database) -> Document:
        document = db.get(Document, id)
        if document is None:
            raise HTTPException(404, "Document not found.")
        return document

    @app.post("/analysis/report", response_model=None)
    def report(request: ReportRequest, db: Database,
               format: Literal["json", "markdown", "pdf"] = "json") -> dict | Response:
        """Analyze indexed uploads in version order and export the consolidated report."""
        data = build_report(request, db, settings, app.state.llm)
        if format == "json":
            return data
        if format == "pdf":
            return Response(exports.pdf(data), media_type="application/pdf",
                            headers={"Content-Disposition": "attachment; filename=report.pdf"})
        return Response(exports.markdown(data), media_type="text/markdown",
                        headers={"Content-Disposition": "attachment; filename=report.md"})

    @app.post("/compare")
    def compare(request: CompareRequest, db: Database) -> dict:
        """Compare indexed documents in the supplied revision order."""
        return compare_documents(request, db, app.state.llm)

    @app.post("/summarize", tags=["Document intelligence"])
    def summary(request: SummaryRequest, db: Database) -> SummaryResponse:
        """Summarize one parsed document or unique version with section citations.

        Short returns up to three source statements. Long returns up to fifteen.
        """
        return summarize(db, request)

    @app.post("/extract", tags=["Document intelligence"])
    def extraction(request: ExtractRequest, db: Database) -> ExtractResponse:
        """Validate extracted fields against an inline JSON Schema 2020-12 object.

        Evidence keys are JSON pointers. Unsupported required fields cause abstention.
        """
        return extract(db, request)

    @app.post("/query", tags=["Document intelligence"])
    def query(request: Query, db: Database) -> RoutedAnswer:
        """Route a question to lookup, comparison, summary or extraction.

        For comparison supply ordered document_ids or name unique versions in the question.
        Extraction requires schema. Lookup and comparison use indexed uploads.
        """
        return route_query(request, db, settings, app.state.llm)

    @app.post("/qa")
    def qa(request: Question, db: Database) -> AnswerResponse:
        """Answer from indexed documents and report the evidence search."""
        return answer(request, db, settings, app.state.llm)

    @app.post("/documents", status_code=201, response_model=DocumentResponse)
    def upload_document(
        file: UploadFile, db: Database,
        version_label: Annotated[str | None, Form(max_length=64)] = None,
    ) -> Document:
        """Store one PDF, DOCX, XLSX, PNG, JPEG or TIFF without modifying its bytes."""
        ext = validate_upload(file, settings.max_upload_bytes)
        document = Document(filename=file.filename, doc_type=ext, version_label=version_label)
        db.add(document)
        db.flush()
        path = originals / f"{document.id}.{ext}"
        output = path.open("xb")
        try:
            with output:
                shutil.copyfileobj(file.file, output)
            db.commit()
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return document

    @app.get("/documents", response_model=list[DocumentResponse])
    def list_documents(db: Database) -> list[Document]:
        """List all uploads, newest timestamp first."""
        return list(db.scalars(select(Document).order_by(Document.uploaded_at.desc(), Document.id)))

    @app.get("/documents/{id}", response_model=DocumentResponse)
    def get_document(document: Annotated[Document, Depends(find_document)]) -> Document:
        """Return metadata for one uploaded document."""
        return document

    @app.post("/documents/{id}/parse")
    def parse_upload(document: Annotated[Document, Depends(find_document)], db: Database) -> ParsedDocument:
        """Parse an upload once. Repeated requests return its saved pages."""
        cached = load_parsed(db, document.id)
        if cached is not None:
            if not document.classification:
                annotate(document, cached)
                db.commit()
            return cached
        path = originals / f"{document.id}.{document.doc_type}"
        if not path.is_file():
            raise HTTPException(404, "Original file missing.")
        folder = parsed_root / document.id
        try:
            folder.mkdir(parents=True)
        except FileExistsError as exc:
            raise HTTPException(409, "Parse output directory already exists.") from exc
        try:
            result = parse_document(path, folder)
            annotate(document, result)
            save_pages(db, document, result)
            db.commit()
        except Exception as exc:
            if folder.is_dir():
                shutil.rmtree(folder)
            if isinstance(exc, ParseError):
                raise HTTPException(422, "Could not parse this document.") from exc
            raise
        return result

    @app.get("/documents/{id}/parsed")
    def parsed_document(document: Annotated[Document, Depends(find_document)], db: Database) -> ParsedDocument:
        """Read the saved page text, geometry, tables, image references and scores."""
        result = load_parsed(db, document.id)
        if result is None:
            raise HTTPException(404, "Document has not been parsed.")
        return result

    @app.post("/documents/{id}/index")
    def index_upload(document: Annotated[Document, Depends(find_document)], db: Database) -> dict:
        """Segment and index the stored pages of a previously parsed upload."""
        parsed = load_parsed(db, document.id)
        if parsed is None:
            raise HTTPException(409, "Parse the document before indexing.")
        return index_document(db, document, parsed, settings)

    @app.delete("/documents/{id}", status_code=204)
    def delete_document(document: Annotated[Document, Depends(find_document)], db: Database) -> Response:
        """Delete a document and its original, restoring the file if commit fails."""
        path = originals / f"{document.id}.{document.doc_type}"
        pending = path.with_suffix(".deleting")
        db.delete(document)
        db.flush()
        if path.exists():
            path.rename(pending)
        try:
            with replace_vectors(settings, document.id, document.version_label, []):
                db.commit()
        except Exception:
            if pending.exists():
                pending.rename(path)
            raise
        pending.unlink(missing_ok=True)
        folder = parsed_root / document.id
        if folder.is_dir():
            shutil.rmtree(folder)
        return Response(status_code=204)

    return app


app = create_app()
