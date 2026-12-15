"""Read-only resources for the F08 dashboard."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import ROOT, Settings
from .models import Chunk, Document, EvalResult, Page
from .qa.retrieval import retrieve


def dashboard(settings: Settings, session) -> APIRouter:
    """Expose indexed text and page images without mounting private storage."""
    router = APIRouter(tags=["Dashboard"])

    @router.get("/evaluations")
    def evaluations(run_id: str | None = None, db: Session = Depends(session)) -> dict:
        """List saved runs and return the selected or latest evaluation."""
        runs = list(db.scalars(select(EvalResult.run_id).distinct().order_by(EvalResult.run_id.desc())))
        if not runs and run_id is None:
            return {"runs": [], "report": None}
        summary = EvalResult.actual["summary"]
        report = db.scalar(select(summary).where(EvalResult.run_id == (run_id or runs[0]),
                                                  summary.as_string().is_not(None)))
        if report is None:
            raise HTTPException(404, "Evaluation unavailable.")
        return {"runs": runs, "report": report}

    @router.get("/demo/{version}")
    def demo(version: Literal["V1", "V2", "V3"]) -> FileResponse:
        """Read one of the three bundled PDF fixtures."""
        return FileResponse(ROOT / "data" / "demo" / f"service_agreement_{version}.pdf")

    @router.get("/indexed")
    def indexed(db: Session = Depends(session)) -> list[str]:
        """Return upload IDs with indexed chunks."""
        return list(db.scalars(select(Chunk.document_id).distinct()))

    @router.get("/documents/{id}/pages/{page}/image")
    def image(id: str, page: int, db: Session = Depends(session)) -> FileResponse:
        """Serve only the PNG for an existing parsed page."""
        record = db.scalar(select(Page).where(Page.document_id == id, Page.page_number == page))
        root = (settings.storage_dir / "parsed").resolve()
        path = (root / id / f"page-{page}.png").resolve()
        if not record or not record.image_path or not path.is_relative_to(root) or not path.is_file():
            raise HTTPException(404, "Page image unavailable.")
        return FileResponse(path, media_type="image/png")

    @router.get("/search")
    def search(q: str = Query(min_length=1, max_length=2000),
               mode: Literal["semantic", "keyword"] = "semantic",
               document_id: str | None = None, db: Session = Depends(session)) -> list[dict]:
        """Return source chunks with first-page coordinates and optional similarity."""
        if mode == "semantic":
            filters = {"document_id": document_id} if document_id else {}
            hits = [(h.chunk, h.document, h.similarity) for h in retrieve(db, settings, q, filters)]
        else:
            query = select(Chunk, Document).join(Document).where(Chunk.text.icontains(q, autoescape=True))
            if document_id:
                query = query.where(Chunk.document_id == document_id)
            hits = [(c, d, None) for c, d in db.execute(query.limit(100))]
        return [dict(section=c.section_path, score=score, document_id=d.id,
                     version_label=d.version_label, clause_id=c.clause_id,
                     page=c.page, bbox=c.bbox, quote=c.text) for c, d, score in hits]

    return router
