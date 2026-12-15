"""Submission documents and citations into them. Document text is untrusted data."""

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import Field, field_validator

from prebind.schemas.base import Strict

DocId = Annotated[str, Field(pattern=r"^[a-z0-9_]+$")]


class DocumentKind(StrEnum):
    EMAIL = "email"
    PROPOSAL_FORM = "proposal_form"
    LOCATION_SCHEDULE = "location_schedule"
    SURVEY = "survey"
    CLIENT_REPLY = "client_reply"
    OTHER = "other"


class DocumentInfo(Strict):
    """What the underwriter sees of a document: enough to judge age and type, but no text."""

    doc_id: DocId
    kind: DocumentKind
    title: str
    dated: date | None


class Document(DocumentInfo):
    text: str


class Citation(Strict):
    """Characters `start` up to but not including `end`, so `text[start:end]` is the quote."""

    doc_id: DocId
    span: tuple[int, int]

    @field_validator("span")
    @classmethod
    def _ordered(cls, span: tuple[int, int]) -> tuple[int, int]:
        if not 0 <= span[0] < span[1]:
            raise ValueError("span must satisfy 0 <= start < end")
        return span
