"""Run the gold corpus against an isolated in-process FastAPI instance."""

import json
import tempfile
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import ROOT, Settings
from backend.llm import LLM
from backend.main import create_app
from backend.models import Chunk, Clause, Document, EvalResult, Page
from backend.qa import generate
from backend.qa.retrieval import Hit
from .scoring import changes, metrics, score

DEMO = ROOT / "data/demo"
HERE = ROOT / "eval"


def _local(name: str, cache: Path, weights: str) -> str:
    if Path(name).is_dir():
        return str(Path(name).resolve())
    snapshots = cache / ("models--" + name.replace("/", "--")) / "snapshots"
    for candidate in dict.fromkeys((weights, "model.safetensors")):
        cached = next(snapshots.glob("*/" + candidate), None)
        if cached:
            return str(cached.parent.resolve())
    from huggingface_hub import snapshot_download
    return snapshot_download(name, cache_dir=cache, allow_patterns=[
        "*.json", weights, "*.model", "merges.txt", "vocab.txt"])


def baseline(question: str, hits: list, db: Session, llm: LLM) -> dict:
    """Generate directly from dense top-k, without eligibility gates or verification."""
    raw = []
    for item in hits:
        chunk = db.get(Chunk, item["chunk_id"])
        hit = Hit(chunk, db.get(Clause, chunk.clause_id), db.get(Document, chunk.document_id),
                  item["similarity"])
        hit.candidate = chunk.text.strip().splitlines()[-1]
        raw.append(hit)
    draft = generate(question, raw, llm) if raw else None
    claims = draft.claims if draft else []
    evidence = []
    for claim in claims:
        if claim.citation > len(raw):
            continue
        h = raw[claim.citation-1]
        evidence.append(dict(document_id=h.document.id, version_label=h.document.version_label,
                             clause_id=h.clause.id, page=h.chunk.page, bbox=h.chunk.bbox,
                             quote=claim.quote))
    return dict(status="ANSWERED" if claims else "CANNOT_BE_ESTABLISHED", evidence=evidence,
                answer_text="\n".join(f"{c.text} [{i}]" for i, c in enumerate(claims, 1)))


def evaluate(api: TestClient, db: Session, questions: list, judge: LLM) -> tuple:
    """Index the three demo PDFs and run both strategies on every gold question."""
    ids = []
    for version in ("V1", "V2", "V3"):
        pdf = DEMO / f"service_agreement_{version}.pdf"
        doc = api.post("/documents", files={"file": (pdf.name, pdf.read_bytes())},
                       data={"version_label": version}).raise_for_status().json()
        ids.append(doc["id"])
        for operation in ("parse", "index"):
            api.post(f"/documents/{doc['id']}/{operation}").raise_for_status()
    sources = {}
    for clause in db.scalars(select(Clause)):
        doc = db.get(Document, clause.document_id)
        page = db.scalar(select(Page).where(Page.document_id == doc.id,
                                            Page.page_number == clause.page_start))
        sources[clause.id] = dict(id=doc.id, text=clause.text, page=page.text,
                                  location=(doc.version_label, page.page_number, clause.clause_number))
    rows = []
    for gold in questions:
        result = api.post("/qa", json={"question": gold["question"]}).raise_for_status().json()
        hits = result["verifier_result"]["searched"]
        plain = baseline(gold["question"], hits, db, api.app.state.llm)
        rows.append({name: score(gold, response, sources, hits, judge)
                     for name, response in (("pipeline", result), ("baseline", plain))})
    comparison = api.post("/compare", json={"document_ids": ids}).raise_for_status().json()
    key = json.loads((DEMO / "answer_key.json").read_bytes())
    return rows, changes(key["items"], comparison["changes"])


def summarize(run_id: str, settings: Settings, questions: list, rows: list, delta: dict) -> dict:
    """Build the common dashboard and Markdown payload."""
    failures = []
    for gold, row in zip(questions, rows, strict=True):
        for name, r in row.items():
            issues = []
            if not r["correct"]:
                issues.append("incorrect (" + r["reason"] + ")")
            if not r["abstained"] and not r["cited_correctly"]:
                issues.append("citation incomplete or irrelevant")
            if r["hallucinated"]:
                issues.append("hallucination")
            if r["retrieved"] < r["relevant"]:
                issues.append("retrieval miss")
            if issues:
                failures.append(dict(id=gold["question_id"], question=gold["question"],
                                     strategy=name, issues=", ".join(issues),
                                     expected=gold["expected_answer"],
                                     actual=r["response"]["answer_text"]))
    return dict(run_id=run_id, count=len(rows), changes=delta, failures=failures,
                model=settings.embedding_model, judge=settings.eval_judge_model,
                generator=settings.llm_provider + "/" + settings.llm_model,
                threshold=settings.qa_threshold,
                gold_hash=sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest(),
                scores={name: metrics([r[name] for r in rows], settings.qa_top_k)
                        for name in ("pipeline", "baseline")})


def markdown(report: dict) -> str:
    """Render counts, limitations and question-level failures."""
    scores = report["scores"]
    lines = [f"# Evaluation {report['run_id']}", "",
             f"{report['count']} questions · {report['model']} · threshold {report['threshold']} · "
             f"generator {report['generator']} · text judge {report['judge']}",
             "", f"Gold SHA-256 `{report['gold_hash']}`", "",
             "| Metric | Pipeline | Plain RAG |", "|---|---:|---:|"]
    for label in scores["pipeline"]:
        cells = []
        for model in scores.values():
            m = model[label]
            cells.append(f"{m['value']:.1%} ({m['numerator']}/{m['denominator']})"
                         if m["denominator"] else "N/A")
        lines.append(f"| {label} | {' | '.join(cells)} |")
    c = report["changes"]
    lines.extend(["", f"Change F1 {c['f1']:.1%} · TP {c['tp']} · FP {c['fp']} · FN {c['fn']}",
                  f"Extra {c['extra']} · missed {c['missed']}", "",
                  "Both strategies share dense retrieval. Plain RAG skips reranking, threshold and verification. "
                  "The mock generator copies a candidate line. The small text judge can misgrade prose. "
                  "Invalid verdicts after retry count as incorrect. "
                  "Numeric and date comparisons use normalized exact values. Accuracy includes correct abstentions.",
                  "", "Citation precision requires a verbatim linked claim and its gold passage. "
                  "Faithfulness counts fully source-backed responses among answers, even if irrelevant. "
                  "Hallucinations count unsupported answers or answers to unanswerable questions over all questions. "
                  "Retrieval counts gold clause locations. Change F1 scores destination version, clause and type.",
                  "", "## Errors and misses", ""])
    for f in report["failures"]:
        lines.extend([f"- **{f['id']} · {f['strategy']}** {f['question']} — {f['issues']}",
                      f"  - Expected {f['expected']}", f"  - Returned {f['actual']}"])
    return "\n".join(lines) + "\n"


def save(db: Session, report: dict, rows: list, questions: list, folder: Path) -> Path:
    """Keep one EvalResult per question with paired observations and a run summary."""
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / (report["run_id"] + ".md")
    for i, (gold, row) in enumerate(zip(questions, rows, strict=True)):
        actual = dict(row)
        if i == 0:
            actual["summary"] = report
        db.add(EvalResult(run_id=report["run_id"], question_id=gold["question_id"],
                          expected=gold, actual=actual, **{key: row["pipeline"][key] for key in
                          ("correct", "cited_correctly", "hallucinated", "abstained_correctly")}))
    db.flush()
    with path.open("x", encoding="utf-8") as stream:
        stream.write(markdown(report))
    db.commit()
    return path


def main() -> None:
    """Evaluate without indexing fixtures into the user's document library."""
    settings = Settings()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    questions = json.loads((HERE / "gold_questions.json").read_bytes())
    cache = settings.storage_dir / "models"
    judge = LLM(settings.model_copy(update=dict(llm_provider="binary_judge",
        llm_model=_local(settings.eval_judge_model, cache, "model.safetensors"))))
    with tempfile.TemporaryDirectory() as folder:
        isolated = settings.model_copy(update=dict(storage_dir=Path(folder), database_url=None,
            embedding_model=_local(settings.embedding_model, cache, "pytorch_model.bin")))
        app = create_app(isolated)
        with TestClient(app) as api, Session(app.state.engine) as db:
            rows, delta = evaluate(api, db, questions, judge)
    report = summarize(run_id, settings, questions, rows, delta)
    target = create_app(settings)
    with TestClient(target), Session(target.state.engine) as db:
        print(save(db, report, rows, questions, HERE / "reports"))
    print(markdown(report).split("## Errors")[0])


if __name__ == "__main__":
    main()
