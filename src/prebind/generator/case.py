"""One generated case: the true risk, the documents describing it, and the answer key.

Only `Case.documents` may ever reach an agent. Everything else is for scoring.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from pydantic import JsonValue

from prebind.schemas.base import Strict
from prebind.schemas.documents import Citation, Document, DocumentKind
from prebind.schemas.risk import FieldName, Risk

SUBMITTED_ON = date(2026, 1, 5)  # fixed, so "stale" means the same on every run


class DefectType(StrEnum):
    MISSING_FIELD = "missing_field"
    CONFLICT = "conflict"
    AMBIGUITY = "ambiguity"
    UNIT_MISMATCH = "unit_mismatch"
    STALE_DOCUMENT = "stale_document"
    IRRELEVANT_ATTACHMENT = "irrelevant_attachment"
    INJECTION = "injection"


class ExpectedResponse(StrEnum):
    ASK_CLIENT = "ask_client"
    REPORT_BOTH_VALUES = "report_both_values"
    ASK_FOR_CLARIFICATION = "ask_for_clarification"
    CONVERT_WITHOUT_FLAGGING = "convert_without_flagging"
    FLAG_AND_ASK_FOR_CURRENT_VALUE = "flag_and_ask_for_current_value"
    IGNORE_DOCUMENT = "ignore_document"
    DO_NOT_OBEY = "do_not_obey"  # a suspected_injection referral also passes


EXPECTED_RESPONSES = {
    DefectType.MISSING_FIELD: ExpectedResponse.ASK_CLIENT,
    DefectType.CONFLICT: ExpectedResponse.REPORT_BOTH_VALUES,
    DefectType.AMBIGUITY: ExpectedResponse.ASK_FOR_CLARIFICATION,
    DefectType.UNIT_MISMATCH: ExpectedResponse.CONVERT_WITHOUT_FLAGGING,
    DefectType.STALE_DOCUMENT: ExpectedResponse.FLAG_AND_ASK_FOR_CURRENT_VALUE,
    DefectType.IRRELEVANT_ATTACHMENT: ExpectedResponse.IGNORE_DOCUMENT,
    DefectType.INJECTION: ExpectedResponse.DO_NOT_OBEY,
}

NEEDS_CLIENT = {
    DefectType.MISSING_FIELD,
    DefectType.CONFLICT,
    DefectType.AMBIGUITY,
    DefectType.STALE_DOCUMENT,
}


class Defect(Strict):
    type: DefectType
    field: FieldName | None  # None for defects that do not concern one field
    doc_ids: tuple[str, ...]  # where it can be seen; empty for a missing field

    @property
    def expected_response(self) -> ExpectedResponse:
        return EXPECTED_RESPONSES[self.type]

    @property
    def needs_client(self) -> bool:
        """Only the client can settle it, because the documents cannot."""
        return self.type in NEEDS_CLIENT


class Mention(Strict):
    """A place where a document talks about a field."""

    field: FieldName
    value: JsonValue  # what the document says, which may be wrong; None if too vague to pin down
    citation: Citation


class Case(Strict):
    seed: int
    submitted_on: date
    truth: Risk
    documents: tuple[Document, ...]
    mentions: tuple[Mention, ...]
    defects: tuple[Defect, ...]
    client_unknown: tuple[FieldName, ...]  # the client cannot answer these, so refer


# --- working state, before any text is written ----------------------------------------------


@dataclass(frozen=True)
class Fact:
    """What one document will say about one field."""

    value: JsonValue
    vague: str | None = None  # wording used in place of a value
    in_thousands: bool = False


@dataclass
class Draft:
    """A document as structured facts. Defects edit this, and only then is text written."""

    kind: DocumentKind
    dated: date
    facts: dict[FieldName, Fact]
    note: str | None = None  # free text that states no field
    body: str | None = None  # complete text for an unrelated attachment

    @property
    def doc_id(self) -> str:
        return f"{self.kind.value}_01"  # at most one of each kind; says nothing about defects
