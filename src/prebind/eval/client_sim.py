"""A simulated client. Answers truthfully, or says so if the answer key says they don't know."""

from collections.abc import Sequence
from datetime import date
from typing import Any

from prebind.generator import Case
from prebind.schemas.documents import Document, DocumentKind
from prebind.schemas.messages import ClientResponsePayload
from prebind.schemas.risk import FieldName

SENTENCES = {
    FieldName.INSURED_NAME: "Our company is called {}.",
    FieldName.OCCUPANCY: "We use the building as: {}.",
    FieldName.ADDRESS: "The address is {}.",
    FieldName.CONSTRUCTION: "The building's construction type is {}.",
    FieldName.YEAR_BUILT: "The building went up in {}.",
    FieldName.SUM_INSURED: "We want to insure it for £{:,}.",
    FieldName.SPRINKLERS: "{}",
    FieldName.SECURITY_MEASURES: "For security we have: {}.",
    FieldName.CLAIMS_HISTORY: "Our claims in the last five years were: {}.",
    FieldName.REQUESTED_PERIOD: "We need cover from {} until {}, both days included.",
}


def sentence(field: FieldName, value: Any) -> str:
    template = SENTENCES[field]
    match field:
        case FieldName.SPRINKLERS:
            return "Yes, we have sprinklers." if value else "We have no sprinklers."
        case FieldName.SECURITY_MEASURES | FieldName.CLAIMS_HISTORY if not value:
            return (
                "We have no security measures."
                if field is FieldName.SECURITY_MEASURES
                else "We have made no claims in the last five years."
            )
        case FieldName.SECURITY_MEASURES:
            return template.format(", ".join(_words(v) for v in value))
        case FieldName.CLAIMS_HISTORY:
            return template.format(
                "; ".join(
                    f"{c['cause']} on {_day(c['claimed_on'])}, £{c['amount']:,}" for c in value
                )
            )
        case FieldName.REQUESTED_PERIOD:
            return template.format(_day(value["start"]), _day(value["end"]))
        case FieldName.OCCUPANCY | FieldName.CONSTRUCTION:
            return template.format(_words(value))
        case _:
            return template.format(value)


def client_reply(case: Case, fields: Sequence[FieldName], number: int) -> ClientResponsePayload:
    truth = case.truth.model_dump(mode="json")
    unknown = tuple(f for f in fields if f in case.client_unknown)
    lines = [
        f"I'm sorry, I don't know the {_words(f)} and can't find out."
        if f in unknown
        else sentence(f, truth[f])
        for f in fields
    ]
    document = Document(
        doc_id=f"client_reply_{number:02}",
        kind=DocumentKind.CLIENT_REPLY,
        title="Client reply",
        dated=case.submitted_on,
        text="\n".join(lines),
    )
    return ClientResponsePayload(document=document, still_unknown=unknown)


def _words(name: str) -> str:
    return "CCTV" if name == "cctv" else name.replace("_", " ")


def _day(iso: str) -> str:
    day = date.fromisoformat(iso)
    return f"{day.day} {day:%B} {day.year}"
