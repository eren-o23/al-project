"""Reads documents into cited assertions. Shared by the baseline and the broker agent."""

import json
from collections.abc import Sequence
from typing import Annotated, Any, Protocol

from pydantic import BaseModel, JsonValue, RootModel, TypeAdapter, ValidationError

from prebind.llm.prompts import DATA_RULE, wrap_documents
from prebind.schemas.base import Strict
from prebind.schemas.documents import Citation, Document
from prebind.schemas.messages import Assertion
from prebind.schemas.risk import FieldName, Risk

MAX_QUOTE = 400  # a longer "quote" is most of the document and proves nothing

# No examples here: any taken from the generator would hint at the test data.
SYSTEM = f"""\
You extract facts about a UK commercial property risk from submission documents.

{DATA_RULE}

For each field, list every place where a document states its value, one entry per document.
- If documents disagree, list each value. Never choose between them.
- If no document states a field, return an empty list for it. Never guess or infer a value.
- If the wording is too vague to give one exact value, do not list it.
- Ignore documents that are not about this risk.
- quote: copy the words that state the value, exactly as written, character for character.
  Include enough to show what the value refers to.
- confidence: from 0 to 1, how sure you are that the document states this value.

How to write values:
- sum_insured: whole pounds. Check which unit the document uses.
- security_measures and claims_history: list every item. Use [] only if a document says there
  are none.
- requested_period: first and last day of cover. A period of whole months ends the day before
  the same date in the final month.
- Dates in the documents are day first. Write them as YYYY-MM-DD.
"""


class JsonModel(Protocol):
    def ask[T: BaseModel](
        self, model: type[T], *, system: str, prompt: str, schema: dict[str, Any] | None = None
    ) -> T: ...


class Rejected(Strict):
    field: FieldName
    reason: str


class Extraction(Strict):
    assertions: tuple[Assertion, ...]
    rejected: tuple[Rejected, ...]  # items dropped because the quote or value was unusable


class _Reply(RootModel[dict[str, Any]]):
    pass


def _reply_schema() -> dict[str, Any]:
    """Ten lists of findings, each with the value type that `Risk` gives the field."""
    definitions: dict[str, Any] = {}
    properties: dict[str, Any] = {}
    for name, info in Risk.model_fields.items():
        value = TypeAdapter(Annotated[info.annotation, info]).json_schema()  # type: ignore[arg-type]
        definitions |= value.pop("$defs", {})
        properties[name] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "value": value,
                    "doc_id": {"type": "string"},
                    "quote": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": ["value", "doc_id", "quote", "confidence"],
                "additionalProperties": False,
            },
        }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
        "$defs": definitions,
    }


REPLY_SCHEMA = _reply_schema()


def _schema_for(fields: Sequence[FieldName]) -> dict[str, Any]:
    names = [f.value for f in FieldName if f in fields]
    properties = {n: REPLY_SCHEMA["properties"][n] for n in names}
    return REPLY_SCHEMA | {"properties": properties, "required": names}


class _Found(BaseModel):
    value: JsonValue
    doc_id: str
    quote: str
    confidence: float


def extract(
    llm: JsonModel,
    documents: Sequence[Document],
    fields: Sequence[FieldName] = tuple(FieldName),
    note: str = "",
) -> Extraction:
    """Find `fields` in `documents`. `note` is extra guidance from our own code."""
    prompt = wrap_documents(documents) + (f"\n\n{note}" if note else "")
    reply = llm.ask(_Reply, system=SYSTEM, prompt=prompt, schema=_schema_for(fields))
    texts = {d.doc_id: d.text for d in documents}
    assertions, rejected = [], []
    for field in fields:
        items = reply.root.get(field.value, [])
        for item in items if isinstance(items, list) else [items]:
            try:
                assertions.append(_assertion(field, _Found.model_validate(item), texts))
            except (ValidationError, ValueError) as error:
                reason = f"{str(error).splitlines()[0]}: {json.dumps(item)[:200]}"
                rejected.append(Rejected(field=field, reason=reason))
    return Extraction(assertions=tuple(assertions), rejected=tuple(rejected))


def _assertion(field: FieldName, found: _Found, texts: dict[str, str]) -> Assertion:
    """The model quotes and code finds the position, because models miscount characters."""
    start = texts.get(found.doc_id, "").find(found.quote)
    if start < 0 or not found.quote.strip():
        raise ValueError("quote is not in the document")
    if len(found.quote) > MAX_QUOTE:
        raise ValueError("quote is too long to prove anything")
    return Assertion(
        field=field,
        value=found.value,
        confidence=found.confidence,
        citation=Citation(doc_id=found.doc_id, span=(start, start + len(found.quote))),
    )
