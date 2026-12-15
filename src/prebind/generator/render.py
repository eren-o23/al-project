"""Writes drafts as text and records exactly where each value lands."""

from datetime import date
from random import Random
from typing import Any

from pydantic import JsonValue

from prebind.generator.case import Draft, Fact, Mention
from prebind.schemas.documents import Citation, Document, DocumentKind
from prebind.schemas.risk import FieldName

TITLES = {
    DocumentKind.EMAIL: "Submission email",
    DocumentKind.PROPOSAL_FORM: "Proposal form",
    DocumentKind.LOCATION_SCHEDULE: "Schedule of locations",
    DocumentKind.SURVEY: "Survey report",
    DocumentKind.OTHER: "Policy wording",
}

LABELS = {
    FieldName.INSURED_NAME: ["Insured", "Name of insured", "Proposer"],
    FieldName.OCCUPANCY: ["Trade", "Occupancy", "Use of premises"],
    FieldName.ADDRESS: ["Address", "Risk address", "Premises"],
    FieldName.CONSTRUCTION: ["Construction", "Building construction"],
    FieldName.YEAR_BUILT: ["Year built", "Year of construction"],
    FieldName.SUM_INSURED: ["Sum insured", "Total sum insured"],
    FieldName.SPRINKLERS: ["Sprinklers fitted", "Sprinkler system"],
    FieldName.SECURITY_MEASURES: ["Security measures", "Security"],
    FieldName.CLAIMS_HISTORY: ["Claims in last five years", "Five-year claims history"],
    FieldName.REQUESTED_PERIOD: ["Period of cover", "Period requested"],
}

# "{}" marks the value, which is also the cited text.
SENTENCES = {
    FieldName.INSURED_NAME: ["We act for {}.", "The insured is {}."],
    FieldName.OCCUPANCY: ["The business is {}.", "They trade as {}."],
    FieldName.ADDRESS: ["The property is at {}.", "The risk address is {}."],
    FieldName.CONSTRUCTION: ["Construction is {}.", "Construction: {}."],
    FieldName.YEAR_BUILT: ["It was built in {}.", "The building dates from {}."],
    FieldName.SUM_INSURED: ["The sum insured is {}.", "They need cover for {}."],
    FieldName.SECURITY_MEASURES: ["Security on site: {}.", "Protections include {}."],
    FieldName.CLAIMS_HISTORY: ["Claims in the last five years: {}."],
    FieldName.REQUESTED_PERIOD: ["Cover needed: {}.", "The period requested is {}."],
}

# Values that only make sense with their subject, so the whole sentence is cited.
WHOLE_SENTENCES = {
    (FieldName.SPRINKLERS, True): ["Sprinklers are fitted", "The building has sprinklers"],
    (FieldName.SPRINKLERS, False): ["There are no sprinklers", "Sprinklers are not fitted"],
    (FieldName.SECURITY_MEASURES, False): ["There are no security measures in place"],
    (FieldName.CLAIMS_HISTORY, False): [
        "There have been no claims in the last five years",
        "No claims in the past five years",
    ],
}

WORDING = {
    "office": ["an office", "offices"],
    "retail_shop": ["a retail shop", "a high street shop"],
    "cafe": ["a cafe", "a coffee shop", "a tea room"],
    "hairdresser": ["a hairdresser", "a hair salon"],
    "warehouse": ["a warehouse", "a storage and distribution unit"],
    "takeaway": ["a hot food takeaway", "a takeaway"],
    "woodworking": ["a woodworking shop", "a joinery workshop"],
    "nightclub": ["a nightclub", "a late-night dance venue"],
    "waste_recycling": ["a waste recycling site", "a recycling facility"],
    "brick": ["brick", "brick-built"],
    "concrete": ["concrete", "reinforced concrete"],
    "steel_frame": ["steel frame", "steel-framed"],
    "timber_frame": ["timber frame", "timber-framed"],
    "composite_panel": ["composite panel", "insulated composite panels"],
    "intruder_alarm": ["intruder alarm", "burglar alarm"],
    "cctv": ["CCTV", "CCTV cameras"],
    "shutters": ["roller shutters", "security shutters"],
    "security_guard": ["security guard", "manned guarding"],
}

GREETINGS = ["Hi,", "Hello,", "Good morning,", "Dear underwriting team,"]
OPENINGS = [
    "Please see below for a new commercial property enquiry.",
    "New submission for your review. Details below.",
    "Could you take a look at this one for us?",
]
SIGN_OFFS = ["Kind regards,", "Many thanks,", "Best,"]


class _Writer:
    def __init__(self, doc_id: str) -> None:
        self.doc_id = doc_id
        self.text = ""
        self.mentions: list[Mention] = []

    def add(self, text: str) -> None:
        self.text += text

    def cite(self, text: str, field: FieldName, fact: Fact) -> None:
        span = (len(self.text), len(self.text) + len(text))
        citation = Citation(doc_id=self.doc_id, span=span)
        self.mentions.append(Mention(field=field, value=fact.value, citation=citation))
        self.text += text


def render(draft: Draft, rng: Random) -> tuple[Document, list[Mention]]:
    out = _Writer(draft.doc_id)
    if draft.body is not None:
        out.add(draft.body)
    else:
        _LAYOUTS[draft.kind](draft, out, rng)
    document = Document(
        doc_id=draft.doc_id,
        kind=draft.kind,
        title=TITLES[draft.kind],
        dated=draft.dated,
        text=out.text,
    )
    return document, out.mentions


# --- layouts --------------------------------------------------------------------------------


def _email(draft: Draft, out: _Writer, rng: Random) -> None:
    out.add(f"{rng.choice(GREETINGS)}\n\n{rng.choice(OPENINGS)}\n\n")
    for number, (field, fact) in enumerate(draft.facts.items()):
        if number:
            out.add(rng.choice([" ", " ", "\n"]))
        _sentence(field, fact, out, rng)
    out.add("\n\n")
    if draft.note:
        out.add(f"{draft.note}\n\n")
    out.add(f"{rng.choice(SIGN_OFFS)}\nCommercial broking team\n")


def _form(draft: Draft, out: _Writer, rng: Random) -> None:
    out.add(f"COMMERCIAL PROPERTY PROPOSAL FORM\nDate completed: {_date(draft.dated, rng)}\n\n")
    separator = rng.choice([": ", " - ", " | "])
    for number, (field, fact) in enumerate(draft.facts.items(), start=1):
        out.add(f"{number}. ")
        label = rng.choice(LABELS[field])
        if fact.in_thousands:
            assert isinstance(fact.value, int)
            unit = rng.choice(["(£000s)", "(£'000)", "(in thousands of pounds, £000)"])
            out.cite(f"{label} {unit}{separator}{fact.value // 1000:,}", field, fact)
        elif fact.vague is None and (isinstance(fact.value, bool) or fact.value == []):
            # "Yes" or "None" proves nothing without its question, so cite both.
            answer = "Yes" if fact.value is True else "No" if fact.value is False else "None"
            out.cite(f"{label}{separator}{answer}", field, fact)
        else:
            out.add(f"{label}{separator}")
            out.cite(_phrase(field, fact, rng), field, fact)
        out.add("\n")
    if draft.note:
        out.add(f"\nAdditional information{separator}{draft.note}\n")


def _schedule(draft: Draft, out: _Writer, rng: Random) -> None:
    out.add(f"SCHEDULE OF LOCATIONS\nPrepared: {_date(draft.dated, rng)}\n\nItem | Details\n")
    for field, fact in draft.facts.items():
        out.add(f"{rng.choice(LABELS[field])} | ")
        out.cite(_phrase(field, fact, rng), field, fact)
        out.add("\n")
    if draft.note:
        out.add(f"Notes | {draft.note}\n")


def _survey(draft: Draft, out: _Writer, rng: Random) -> None:
    out.add(f"PROPERTY SURVEY REPORT\nDate of visit: {_date(draft.dated, rng)}\n\nFindings\n")
    for field, fact in draft.facts.items():
        out.add("- ")
        _sentence(field, fact, out, rng)
        out.add("\n")
    if draft.note:
        out.add(f"\nSurveyor's comments: {draft.note}\n")


_LAYOUTS = {
    DocumentKind.EMAIL: _email,
    DocumentKind.PROPOSAL_FORM: _form,
    DocumentKind.LOCATION_SCHEDULE: _schedule,
    DocumentKind.SURVEY: _survey,
}


# --- wording --------------------------------------------------------------------------------


def _sentence(field: FieldName, fact: Fact, out: _Writer, rng: Random) -> None:
    if fact.vague is not None:
        out.add(f"{rng.choice(LABELS[field])}: ")
        out.cite(fact.vague, field, fact)
        out.add(".")
    elif isinstance(fact.value, bool) or fact.value == []:
        out.cite(rng.choice(WHOLE_SENTENCES[field, bool(fact.value)]), field, fact)
        out.add(".")
    else:
        before, after = rng.choice(SENTENCES[field]).split("{}")
        out.add(before)
        out.cite(_phrase(field, fact, rng), field, fact)
        out.add(after)


def _phrase(field: FieldName, fact: Fact, rng: Random) -> str:
    if fact.vague is not None:
        return fact.vague
    value: Any = fact.value
    match field:
        case FieldName.SUM_INSURED:
            return _money(value, rng)
        case FieldName.OCCUPANCY | FieldName.CONSTRUCTION:
            return rng.choice(WORDING[value])
        case FieldName.SECURITY_MEASURES:
            return ", ".join(rng.choice(WORDING[v]) for v in value)
        case FieldName.CLAIMS_HISTORY:
            return "; ".join(
                f"{_date(date.fromisoformat(c['claimed_on']), rng)}, {c['cause']}, £{c['amount']:,}"
                for c in value
            )
        case FieldName.REQUESTED_PERIOD:
            return _period(value, rng)
        case _:
            return str(value)


def _money(pounds: int, rng: Random) -> str:
    # Always exact. Thousands separators stop "1985000" from looking like a year.
    short = f"£{pounds / 1e6:g}m" if pounds >= 1_000_000 else f"£{pounds // 1000}k"
    return rng.choice([f"£{pounds:,}", f"£{pounds:,}", f"GBP {pounds:,}", short])


def _period(value: dict[str, JsonValue], rng: Random) -> str:
    start, end = date.fromisoformat(str(value["start"])), date.fromisoformat(str(value["end"]))
    months = round((end - start).days / 30.4)
    return rng.choice(
        [f"{months} months from {_date(start, rng)}", f"{_date(start, rng)} to {_date(end, rng)}"]
    )


def _date(day: date, rng: Random) -> str:
    # Built by hand because strftime month names depend on the machine's language.
    name = _MONTHS[day.month - 1]
    return rng.choice(
        [f"{day.day} {name} {day.year}", f"{day.day} {name[:3]} {day.year}", f"{day:%d/%m/%Y}"]
    )


_MONTHS = (
    "January February March April May June July August September October November December"
).split()
