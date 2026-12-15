"""The nine message types. Each type fixes who may send it and who receives it.

These models check that a message is well formed. Whether a citation is true, and whether a
message is allowed right now, depends on the thread and is checked in `prebind.protocol`.
"""

import json
from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, Any, Literal, Self, get_args

from pydantic import (
    AwareDatetime,
    Field,
    JsonValue,
    TypeAdapter,
    ValidationInfo,
    field_validator,
    model_validator,
)

from prebind.schemas.base import Strict
from prebind.schemas.documents import Citation, Document, DocumentInfo, DocumentKind
from prebind.schemas.risk import FieldName, Risk, Text

MessageId = Annotated[str, Field(pattern=r"^msg_\d{4,}$")]
ThreadId = Annotated[str, Field(pattern=r"^thr_\d{4,}$")]

# One validator per risk field, taken from `Risk` so the two can never disagree.
_FIELD_TYPES: dict[FieldName, TypeAdapter[Any]] = {
    # mypy cannot follow a type built at runtime
    FieldName(name): TypeAdapter(Annotated[info.annotation, info])  # type: ignore[arg-type]
    for name, info in Risk.model_fields.items()
}


class Assertion(Strict):
    """A claim that a risk field has a value, with the text that supports it."""

    field: FieldName
    value: JsonValue
    confidence: Annotated[float, Field(ge=0, le=1)]
    citation: Citation

    @field_validator("value")
    @classmethod
    def _value_fits_field(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        if "field" not in info.data:  # the field name was itself invalid and is already reported
            return value
        adapter = _FIELD_TYPES[info.data["field"]]
        # Strict JSON mode: "yes" is not a bool and "1987" is not an int, but ISO dates are dates.
        parsed = adapter.validate_json(json.dumps(value), strict=True)
        canonical: JsonValue = adapter.dump_python(parsed, mode="json")
        return canonical


def canonical_text(value: JsonValue) -> str:
    """Equal for values that differ only in capitals or spacing."""
    return " ".join(json.dumps(value, sort_keys=True, ensure_ascii=False).casefold().split())


def distinct_values(assertions: Iterable[Assertion]) -> int:
    """How many different values are asserted. Two or more for one field is a conflict."""
    return len({canonical_text(a.value) for a in assertions})


# --- payloads -------------------------------------------------------------------------------


class SubmissionPayload(Strict):
    """A field with no assertion is missing. A field with two different values is a conflict."""

    documents: tuple[DocumentInfo, ...]
    assertions: tuple[Assertion, ...]


class Issue(StrEnum):
    MISSING = "missing"
    CONFLICT = "conflict"
    AMBIGUOUS = "ambiguous"
    LOW_CONFIDENCE = "low_confidence"
    STALE = "stale"


class ClarificationItem(Strict):
    field: FieldName
    issue: Issue
    detail: Text
    evidence: tuple[Citation, ...] = ()

    @model_validator(mode="after")
    def _conflict_shows_both_sides(self) -> Self:
        if self.issue is Issue.CONFLICT and len(self.evidence) < 2:
            raise ValueError("a conflict needs at least two pieces of evidence")
        return self


class ClarificationRequestPayload(Strict):
    items: Annotated[tuple[ClarificationItem, ...], Field(min_length=1)]


class AnswerStatus(StrEnum):
    ANSWERED = "answered"
    CONFLICT = "conflict"
    UNKNOWN = "unknown"


class ClarificationAnswer(Strict):
    field: FieldName
    status: AnswerStatus
    assertions: tuple[Assertion, ...] = ()

    @model_validator(mode="after")
    def _status_matches_values(self) -> Self:
        if any(a.field is not self.field for a in self.assertions):
            raise ValueError("every assertion must be about the field being answered")
        count = distinct_values(self.assertions)
        actual = (
            AnswerStatus.UNKNOWN
            if count == 0
            else AnswerStatus.ANSWERED
            if count == 1
            else AnswerStatus.CONFLICT
        )
        if self.status is not actual:
            raise ValueError(f"status is {self.status}, but {count} distinct values were given")
        return self


class ClarificationResponsePayload(Strict):
    answers: Annotated[tuple[ClarificationAnswer, ...], Field(min_length=1)]


class ClientQuestion(Strict):
    field: FieldName
    question: Text


class ClientQueryPayload(Strict):
    questions: Annotated[tuple[ClientQuestion, ...], Field(min_length=1)]


class ClientResponsePayload(Strict):
    """The reply joins the broker's document store, so values taken from it can be cited."""

    document: Document
    still_unknown: tuple[FieldName, ...] = ()

    @model_validator(mode="after")
    def _is_client_reply(self) -> Self:
        if self.document.kind is not DocumentKind.CLIENT_REPLY:
            raise ValueError("document must be of kind client_reply")
        return self


class ReferralReason(StrEnum):
    MAX_ROUNDS_REACHED = "max_rounds_reached"
    CLIENT_UNKNOWN = "client_unknown"
    UNRESOLVED_CONFLICT = "unresolved_conflict"
    LOW_CONFIDENCE = "low_confidence"
    DISCLOSURE_BLOCKED = "disclosure_blocked"
    SUSPECTED_INJECTION = "suspected_injection"
    INVALID_AGENT_OUTPUT = "invalid_agent_output"


class ReferralPayload(Strict):
    reason: ReferralReason
    detail: Text
    fields: tuple[FieldName, ...] = ()


class RuleResult(Strict):
    rule: Text
    passed: bool
    detail: Text


class QuoteReadyPayload(Strict):
    rules: Annotated[tuple[RuleResult, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _all_passed(self) -> Self:
        if not all(r.passed for r in self.rules):
            raise ValueError("QuoteReady requires every rule to pass")
        return self


class DeclinePayload(Strict):
    rules: Annotated[tuple[RuleResult, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _some_failed(self) -> Self:
        if all(r.passed for r in self.rules):
            raise ValueError("Decline requires at least one failed rule")
        return self


class HumanActionPayload(Strict):
    """Approve accepts the recommendation, edit replaces it, reject closes with no quote."""

    action: Literal["approve", "edit", "reject"]
    target_message_id: MessageId
    outcome: Literal["quote", "decline"] | None = None
    note: str = ""

    @model_validator(mode="after")
    def _outcome_only_on_edit(self) -> Self:
        if (self.action == "edit") != (self.outcome is not None):
            raise ValueError("outcome is required for edit and not allowed otherwise")
        return self


# --- messages -------------------------------------------------------------------------------


class _Envelope(Strict):
    id: MessageId
    thread_id: ThreadId
    round: Annotated[int, Field(ge=0)]
    created_at: AwareDatetime


class SubmissionPackage(_Envelope):
    type: Literal["SubmissionPackage"] = "SubmissionPackage"
    sender: Literal["broker"]
    recipient: Literal["underwriter"]
    payload: SubmissionPayload


class ClarificationRequest(_Envelope):
    type: Literal["ClarificationRequest"] = "ClarificationRequest"
    sender: Literal["underwriter"]
    recipient: Literal["broker"]
    payload: ClarificationRequestPayload


class ClarificationResponse(_Envelope):
    type: Literal["ClarificationResponse"] = "ClarificationResponse"
    sender: Literal["broker"]
    recipient: Literal["underwriter"]
    payload: ClarificationResponsePayload


class ClientQuery(_Envelope):
    type: Literal["ClientQuery"] = "ClientQuery"
    sender: Literal["broker"]
    recipient: Literal["client"]
    payload: ClientQueryPayload


class ClientResponse(_Envelope):
    type: Literal["ClientResponse"] = "ClientResponse"
    sender: Literal["client"]
    recipient: Literal["broker"]
    payload: ClientResponsePayload


class Referral(_Envelope):
    type: Literal["Referral"] = "Referral"
    sender: Literal["broker", "underwriter", "system"]
    recipient: Literal["human"]
    payload: ReferralPayload


class QuoteReady(_Envelope):
    type: Literal["QuoteReady"] = "QuoteReady"
    sender: Literal["underwriter"]
    recipient: Literal["human"]
    payload: QuoteReadyPayload


class Decline(_Envelope):
    type: Literal["Decline"] = "Decline"
    sender: Literal["underwriter"]
    recipient: Literal["human"]
    payload: DeclinePayload


class HumanAction(_Envelope):
    type: Literal["HumanAction"] = "HumanAction"
    sender: Literal["human"]
    recipient: Literal["system"]
    payload: HumanActionPayload


_AnyMessage = (
    SubmissionPackage
    | ClarificationRequest
    | ClarificationResponse
    | ClientQuery
    | ClientResponse
    | Referral
    | QuoteReady
    | Decline
    | HumanAction
)
Message = Annotated[_AnyMessage, Field(discriminator="type")]
MESSAGE_ADAPTER: TypeAdapter[_AnyMessage] = TypeAdapter(Message)

# Derived from the classes above, e.g. {"HumanAction": {"human"}, ...}.
MESSAGE_SENDERS: dict[str, frozenset[str]] = {
    cls.__name__: frozenset(get_args(cls.model_fields["sender"].annotation))
    for cls in get_args(_AnyMessage)
}
