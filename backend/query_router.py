"""Dispatch user questions without consulting untrusted document content."""

import re
from typing import Literal

from fastapi import HTTPException
from pydantic import AliasChoices, BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from .compare import CompareRequest, compare_documents
from .config import Settings
from .document_api import ExtractRequest, ExtractResponse, Source, SummaryRequest, SummaryResponse, extract, resolve, summarize
from .llm import LLM
from .qa import AnswerResponse, Question, answer


class Query(Question):
    document_ids: list[str] | None = Field(None, min_length=2, max_length=3)
    json_schema: dict | None = Field(None, validation_alias=AliasChoices("schema", "json_schema"))
    length: Literal["short", "long"] | None = None


class RoutedAnswer(BaseModel):
    question: str
    route: Literal["lookup", "comparison", "summary", "extraction"]
    result: AnswerResponse | SummaryResponse | ExtractResponse | dict


def route_query(query: Query, db: Session, settings: Settings, llm: LLM) -> RoutedAnswer:
    """Select a pipeline from the request and preserve the requested source scope."""
    text = query.question
    versions = list(dict.fromkeys(re.findall(r"\bV\d+\b", text.upper())))
    if query.json_schema is not None or re.search(r"\b(extract|structured output|json)\b", text, re.I):
        route = "extraction"
    elif query.document_ids or len(versions) > 1 or re.search(
            r"\b(compar\w*|changes?|changed|differences?|differ|versus|vs|added|removed)\b", text, re.I):
        route = "comparison"
    elif re.search(r"\b(summari[sz]e|summary|overview|summarise|recap)\b", text, re.I):
        route = "summary"
    else:
        route = "lookup"
    if route == "comparison":
        if query.document_id or query.version_label:
            raise HTTPException(422, "Use document_ids or mention the versions in comparison order.")
        ids = query.document_ids or [resolve(db, Source(version_label=v)).id for v in versions]
        if len(ids) not in (2, 3):
            raise HTTPException(422, "Specify two or three revisions.")
        result = compare_documents(CompareRequest(document_ids=ids), db, llm)
    else:
        if query.document_ids or len(versions) > 1 or (versions and query.version_label and query.version_label != versions[0]):
            raise HTTPException(422, "Conflicting document or version selection.")
        source = dict(document_id=query.document_id,
                      version_label=query.version_label or next(iter(versions), None))
        if route == "summary":
            length = query.length or ("long" if re.search(r"\b(long|detailed)\b", text, re.I) else "short")
            result = summarize(db, SummaryRequest(**source, length=length))
        elif route == "extraction":
            if not query.json_schema:
                raise HTTPException(422, "Supply a schema for extraction.")
            try:
                extraction = ExtractRequest(**source, schema=query.json_schema)
            except ValidationError as exc:
                raise HTTPException(422, "Invalid extraction schema.") from exc
            result = extract(db, extraction)
        else:
            result = answer(Question(question=text, **source), db, settings, llm)
    return RoutedAnswer(question=text, route=route, result=result)
