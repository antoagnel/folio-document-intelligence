"""Cited summaries and schema-validated extraction from parsed documents."""

import re
from typing import Literal

from fastapi import HTTPException
from jsonschema import Draft202012Validator, FormatChecker, SchemaError
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .compare.term_extractor import normalise
from .models import Document
from .parsing import load_parsed
from .qa import Citation
from .qa.retrieval import _DIRECTIVE
from .structure import segment_clauses


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    document_id: str | None = Field(None, min_length=1, description="Upload ID. Supply this or version_label.")
    version_label: str | None = Field(None, min_length=1, description="Must select one document.")


class SummaryRequest(Source):
    length: Literal["short", "long"] = "short"


class Section(BaseModel):
    section: str
    text: str
    evidence: list[Citation]


class SummaryResponse(BaseModel):
    status: Literal["ANSWERED", "CANNOT_BE_ESTABLISHED"]
    sections: list[Section]
    searched: dict


class ExtractRequest(Source):
    json_schema: dict = Field(validation_alias=AliasChoices("schema", "json_schema"),
                              examples=[{"type": "object", "properties": {"monthly_fee": {"type": "number"}},
                                         "required": ["monthly_fee"]}])

    @field_validator("json_schema")
    @classmethod
    def check_schema(cls, schema: dict) -> dict:
        """Require a self-contained object schema without external resolution."""
        def check(node: object, depth: int = 0) -> None:
            if depth > 20:
                raise ValueError("Schema too deeply nested")
            if isinstance(node, dict):
                if {"$ref", "$dynamicRef", "$recursiveRef"} & node.keys():
                    raise ValueError("Use an inline schema without references")
                if "$schema" in node and node["$schema"] != "https://json-schema.org/draft/2020-12/schema":
                    raise ValueError("Use JSON Schema 2020-12")
                for value in node.values():
                    check(value, depth + 1)
            elif isinstance(node, list):
                for value in node:
                    check(value, depth + 1)
        check(schema)
        if schema.get("type") != "object" or not schema.get("properties"):
            raise ValueError("Supply an object schema with properties")
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as exc:
            raise ValueError("Invalid JSON Schema") from exc
        return schema


class ExtractResponse(BaseModel):
    status: Literal["ANSWERED", "CANNOT_BE_ESTABLISHED"]
    data: dict | None
    evidence: dict[str, list[Citation]]
    searched: dict


def resolve(db: Session, source: Source) -> Document:
    """Refuse ambiguous targets instead of selecting an arbitrary version."""
    if not source.document_id and not source.version_label:
        raise HTTPException(422, "Supply document_id or version_label.")
    query = select(Document)
    if source.document_id:
        query = query.where(Document.id == source.document_id)
    if source.version_label:
        query = query.where(Document.version_label == source.version_label)
    docs = list(db.scalars(query.limit(2)))
    if not docs:
        raise HTTPException(404, "No matching document.")
    if len(docs) > 1:
        raise HTTPException(409, "Multiple documents match. Supply document_id.")
    return docs[0]


def _sections(db: Session, doc: Document) -> tuple[list[Section], dict]:
    parsed = load_parsed(db, doc.id)
    if parsed is None:
        raise HTTPException(409, "Parse the document first.")
    pages = {p.page_number: p.text for p in parsed.pages}
    sections = []
    for clause in segment_clauses(parsed):
        if _DIRECTIVE.search(clause.text):
            continue
        title = f"{clause.clause_number} {clause.heading}".strip()
        for span in clause.bbox_list:
            quote = clause.text[span["start"]:span["end"]]
            if not quote.strip() or quote not in pages[span["page"]]:
                continue
            if len(clause.bbox_list) > 1 and " ".join(quote.split()) in (title, clause.heading, clause.clause_number):
                continue
            citation = Citation(document_id=doc.id, version_label=doc.version_label, clause_id=clause.id,
                                page=span["page"], quote=quote, bbox=span["bbox"] or [])
            sections.append(Section(section=title, text=quote, evidence=[citation]))
    return sections, dict(document_id=doc.id, version_label=doc.version_label, pages=list(pages))


def summarize(db: Session, request: SummaryRequest) -> SummaryResponse:
    """Select representative source statements with one citation per section."""
    rows, search = _sections(db, resolve(db, request))
    ranked = sorted(rows, key=lambda s: (
        not bool(normalise(s.text)), not bool(re.search(r"must|shall|require", s.text, re.I))))
    unique = {}
    for row in ranked:
        unique.setdefault(row.evidence[0].clause_id, row)
    selected = list(unique.values())[:3] if request.length == "short" else ranked[:15]
    return SummaryResponse(status="ANSWERED" if selected else "CANNOT_BE_ESTABLISHED",
                           sections=selected, searched=search)


def _field(name: str, spec: dict, sections: list[Section]) -> tuple | None:
    label = re.sub(r"[_-]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)).lower()
    label = label.replace("payment terms", "payment term")
    words = set(label.split()) - {"amount", "days", "percent", "percentage", "rate", "value"}
    candidates = []
    for row in sections:
        text = row.text
        context = (row.section + " " + text).lower()
        if match := re.match(re.escape(label) + r"\s*[:=]\s*(.+)", text, re.I):
            raw = match[1].strip()
            if spec.get("type") == "string" and spec.get("format") != "date":
                candidates.append((raw, row.evidence))
                continue
            if spec.get("type") in ("integer", "number") and re.fullmatch(r"-?\d+(?:\.\d+)?", raw):
                candidates.append((float(raw) if "." in raw else int(raw), row.evidence))
                continue
            if spec.get("type") == "boolean" and raw.lower() in ("yes", "no", "true", "false"):
                candidates.append((raw.lower() in ("yes", "true"), row.evidence))
                continue
        if label in ("client", "provider") and spec.get("type") == "string":
            pair = re.match(r"(.+?)\s*\(Client\)\s+engages\s+(.+?)\s*\(Provider\)", text, re.I)
            if pair:
                candidates.append((pair[1 if label == "client" else 2].strip(), row.evidence))
            continue
        tokens = set(re.findall(r"\w+", context))
        if "payment" in tokens and "deadline" in tokens:
            tokens.add("term")
        if "starting" in tokens:
            tokens.update(["start", "effective", "date"])
        for kind, raw, unit, value in normalise(text):
            if ("date" in words or spec.get("format") == "date") and kind != "date":
                continue
            if "currency" in words and kind == "amount":
                tokens.add("currency")
                value = unit
            if words - (tokens | {kind, unit.lower()}):
                continue
            if "days" in label and unit != "days":
                continue
            if any(w in label for w in ("percent", "rate")) and kind != "percentage":
                continue
            if "amount" in label and kind != "amount":
                continue
            if kind == "percentage":
                value = float(re.search(r"[\d.]+", raw)[0])
            if spec.get("type") == "string" and kind != "date" and "currency" not in words:
                value = raw
            candidates.append((value, row.evidence))
    if candidates and all(v == candidates[0][0] for v, _ in candidates):
        return candidates[0]
    return None


def extract(db: Session, request: ExtractRequest) -> ExtractResponse:
    """Return only a complete schema-valid result with field-level provenance."""
    doc = resolve(db, request)
    sections, search = _sections(db, doc)
    citations = {}
    metadata = doc.doc_metadata

    def build(schema: dict, prefix: str) -> dict:
        output = {}
        for name, spec in schema.get("properties", {}).items():
            key = prefix + "/" + name.replace("~", "~0").replace("/", "~1")
            if not isinstance(spec, dict):
                continue
            if spec.get("type") == "object":
                nested = build(spec, key)
                if nested:
                    output[name] = nested
                continue
            refs = metadata.get("evidence", {}).get(name)
            if refs:
                output[name] = doc.version_label if name == "version_label" else metadata[name]
                citations[key] = refs
            elif found := _field(name, spec, sections):
                output[name], citations[key] = found
        return output

    data = build(request.json_schema, "")
    search["fields"] = list(request.json_schema["properties"])
    validator = Draft202012Validator(request.json_schema, format_checker=FormatChecker())
    if not data or not validator.is_valid(data):
        return ExtractResponse(status="CANNOT_BE_ESTABLISHED", data=None, evidence={}, searched=search)
    return ExtractResponse(status="ANSWERED", data=data, evidence=citations, searched=search)
