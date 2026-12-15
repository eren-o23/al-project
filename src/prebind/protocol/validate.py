"""Checks that cited text really supports the claimed value.

The vocabulary below is written separately from the generator's. Importing the generator's
wording would make this checker look better than it is.
"""

import re
from calendar import monthrange
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from prebind.schemas.documents import Document
from prebind.schemas.messages import Assertion
from prebind.schemas.risk import FieldName, Occupancy

# Any of these words counts as naming the category.
WORDS: dict[str, str] = {
    "office": r"offices?",
    "retail_shop": r"shops?|retail(er)?|stores?",
    "cafe": r"caf[eé]s?|coffee|tea ?rooms?|bistro",
    "hairdresser": r"hair(dresser|dressing)?s?|barbers?|salon",
    "warehouse": r"warehous(e|ing)|storage|distribution|depot",
    "takeaway": r"take-?aways?|hot food|fast food",
    "woodworking": r"woodwork(ing)?|joinery|joiners?|carpent(ry|ers?)|timber workshop",
    "nightclub": r"night-? ?clubs?|disco|dance (venue|club)",
    "waste_recycling": r"recycling|waste",
    "brick": r"brick\w*|masonry|blockwork",
    "concrete": r"concrete",
    "steel_frame": r"steel\w*",
    "timber_frame": r"timber\w*|wood(en)?",
    "composite_panel": r"composite|insulated|sandwich",
    "intruder_alarm": r"(intruder|burglar|security) alarms?",
    "cctv": r"cctv|cameras?",
    "shutters": r"shutters?|grilles?",
    "security_guard": r"guards?|guarding|manned",
}
HEDGES = re.compile(
    r"\b(not sure|unsure|unknown|tbc|confirm(ed)?|approx\w*|around|about|roughly|circa|some ?time"
    r"|we think|possibly|maybe)\b",
    re.IGNORECASE,
)
NEGATIVE = re.compile(r"\b(no|not|none|nil|without|n/a)\b", re.IGNORECASE)
NUMBER = re.compile(
    r"(?<![\d.,])(\d[\d,]*(?:\.\d+)?)\s*(k|m|bn|thousand|million)?(?![\w])", re.IGNORECASE
)
IN_THOUSANDS = re.compile(r"£\s*['’]?000|thousands", re.IGNORECASE)
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
DATE = re.compile(
    r"(?P<d>\d{1,2})[/.-](?P<m>\d{1,2})[/.-](?P<y>\d{4})"
    r"|(?P<d2>\d{1,2})(?:st|nd|rd|th)?\s+(?P<name>[A-Za-z]{3,9})\s+(?P<y2>\d{4})"
)


class CitationError(ValueError):
    """The cited text does not exist or does not support the claim."""


def check_citation(assertion: Assertion, documents: Iterable[Document]) -> None:
    document = next((d for d in documents if d.doc_id == assertion.citation.doc_id), None)
    if document is None:
        raise CitationError(f"there is no document {assertion.citation.doc_id}")
    start, end = assertion.citation.span
    if end > len(document.text):
        raise CitationError("the span runs past the end of the document")
    quote = document.text[start:end]
    if _is_cut_short(assertion.field, quote, document.text[end:]):
        raise CitationError("the quote was cut off partway through a list")
    if not _supports(assertion.field, assertion.value, quote):
        raise CitationError(f"the quote does not support the value given for {assertion.field}")


def _is_cut_short(field: FieldName, quote: str, rest: str) -> bool:
    if field not in (FieldName.SECURITY_MEASURES, FieldName.CLAIMS_HISTORY):
        return False
    return quote.rstrip().endswith((",", ";")) or rest.lstrip(" ").startswith((",", ";"))


def _supports(field: FieldName, value: Any, quote: str) -> bool:
    if field in (FieldName.INSURED_NAME, FieldName.ADDRESS):
        return _plain(value) in _plain(quote)
    if HEDGES.search(quote):
        return False
    match field:
        case FieldName.YEAR_BUILT:
            return re.search(rf"(?<!\d){value}(?!\d)", quote) is not None
        case FieldName.SUM_INSURED:
            return value in _amounts(quote)
        case FieldName.OCCUPANCY if value == "retail_shop":
            # "Shop" is also part of other trades, such as "coffee shop".
            others = (o for o in Occupancy if o != value)
            return _names(value, quote) and not any(_names(o, quote) for o in others)
        case FieldName.OCCUPANCY | FieldName.CONSTRUCTION:
            return _names(value, quote)
        case FieldName.SPRINKLERS:
            mentioned = "sprinkler" in quote.casefold()
            return mentioned and value is not bool(NEGATIVE.search(quote))
        case FieldName.SECURITY_MEASURES:
            measures = ("intruder_alarm", "cctv", "shutters", "security_guard")
            named = {m for m in measures if _names(m, quote)}
            return named == set(value) and (bool(value) or bool(NEGATIVE.search(quote)))
        case FieldName.CLAIMS_HISTORY:
            return _supports_claims(value, quote)
        case FieldName.REQUESTED_PERIOD:
            return _supports_period(value, quote)
    raise AssertionError(field)


def _supports_claims(claims: list[dict[str, Any]], quote: str) -> bool:
    dates = _dates(quote)
    if not claims:
        return not dates and bool(NEGATIVE.search(quote))
    amounts = _amounts(DATE.sub(" ", quote))
    return len(dates) == len(claims) and all(
        date.fromisoformat(c["claimed_on"]) in dates
        and c["amount"] in amounts
        and _plain(c["cause"]) in _plain(quote)
        for c in claims
    )


def _supports_period(period: dict[str, str], quote: str) -> bool:
    start, end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
    dates = _dates(quote)
    if start not in dates:
        return False
    months = re.search(r"(\d+)[ -]months?", quote, re.IGNORECASE)
    return end in dates or (months is not None and end == _end_of(start, int(months[1])))


def _end_of(start: date, months: int) -> date:
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, monthrange(year, month)[1])) - timedelta(days=1)


def _plain(text: str) -> str:
    return " ".join(text.casefold().split())


def _names(category: str, quote: str) -> bool:
    return re.search(rf"\b({WORDS[category]})\b", quote, re.IGNORECASE) is not None


def _amounts(quote: str) -> set[float]:
    found = set()
    thousands = IN_THOUSANDS.search(quote) is not None
    for digits, unit in NUMBER.findall(quote):
        scale = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9}.get(
            unit.casefold(), 1e3 if thousands else 1
        )
        found.add(round(float(digits.replace(",", "")) * scale, 2))
    return found


def _dates(quote: str) -> list[date]:
    found = []
    for match in DATE.finditer(quote):
        name = (match["name"] or "")[:3].casefold()
        try:
            if name:
                found.append(date(int(match["y2"]), MONTHS.index(name) + 1, int(match["d2"])))
            else:
                found.append(date(int(match["y"]), int(match["m"]), int(match["d"])))
        except ValueError:  # not a real date or month
            continue
    return found
