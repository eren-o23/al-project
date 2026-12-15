"""The citation checker, in both directions: accept honest quotes, reject false ones."""

from typing import Any

import pytest

from prebind.protocol.validate import CitationError, check_citation
from prebind.schemas.documents import Citation, Document, DocumentKind
from prebind.schemas.messages import Assertion
from prebind.schemas.risk import FieldName

PERIOD = {"start": "2026-02-01", "end": "2027-01-31"}
THEFT = {"claimed_on": "2024-03-07", "cause": "theft", "amount": 4500}


def check(field: str, value: Any, quote: str, after: str = "") -> None:
    document = Document(
        doc_id="d", kind=DocumentKind.EMAIL, title="", dated=None, text=f"Note. {quote}{after}"
    )
    claim = Assertion(
        field=FieldName(field),
        value=value,
        confidence=1,
        citation=Citation(doc_id="d", span=(6, 6 + len(quote))),
    )
    check_citation(claim, [document])


@pytest.mark.parametrize(
    ("field", "value", "quote"),
    [
        ("insured_name", "Example Ltd", "We act for EXAMPLE  Ltd"),
        ("year_built", 1987, "built in 1987"),
        ("sum_insured", 1_500_000, "£1.5m"),
        ("sum_insured", 1_500_000, "GBP 1,500,000"),
        ("sum_insured", 750_000, "£750k"),
        ("sum_insured", 750_000, "Sum insured (£000s): 750"),
        ("sum_insured", 750_000, "Sum insured (£'000) - 750"),
        ("sum_insured", 1_250_000, "1.25 million pounds"),
        ("occupancy", "warehouse", "Trade: Warehouse"),
        ("construction", "timber_frame", "a timber-framed building"),
        ("sprinklers", True, "Sprinklers are fitted"),
        ("sprinklers", False, "Sprinklers: No"),
        ("security_measures", ["cctv", "intruder_alarm"], "an intruder alarm and CCTV"),
        ("security_measures", [], "Security: none"),
        ("claims_history", [THEFT], "7 March 2024, theft, £4,500"),
        ("claims_history", [THEFT], "07/03/2024 theft £4,500"),
        ("claims_history", [], "No claims in five years"),
        ("requested_period", PERIOD, "1 Feb 2026 to 31 January 2027"),
        ("requested_period", PERIOD, "12 months from 01/02/2026"),
    ],
)
def test_honest_quotes_are_accepted(field: str, value: Any, quote: str) -> None:
    check(field, value, quote)


@pytest.mark.parametrize(
    ("field", "value", "quote"),
    [
        ("insured_name", "Example Ltd", "We act for Sample Ltd"),
        ("year_built", 1987, "built in 1978"),
        ("year_built", 1987, "ref 19870"),
        ("sum_insured", 1_500_000, "£150,000"),
        ("sum_insured", 750, "Sum insured (£000s): 750"),
        ("sum_insured", 1_500_000, "approx. 1.5M"),
        ("occupancy", "office", "Trade: Warehouse"),
        ("occupancy", "retail_shop", "a coffee shop"),
        ("occupancy", "retail_shop", "a woodworking shop"),
        ("sprinklers", False, "Sprinklers are fitted"),
        ("sprinklers", True, "There are no sprinklers"),
        ("sprinklers", False, "not sure whether the sprinklers work"),
        ("sprinklers", False, "No"),
        ("security_measures", ["cctv"], "an intruder alarm and CCTV"),
        ("security_measures", ["cctv", "shutters"], "CCTV"),
        ("security_measures", [], "Security: CCTV"),
        ("claims_history", [THEFT], "7 March 2024, theft, £4,900"),
        ("claims_history", [], "7 March 2024, theft, £4,500"),
        ("claims_history", [THEFT], "7 March 2024, theft, £4,500; 1 May 2025, fire, £900"),
        ("requested_period", PERIOD, "1 Feb 2026 to 30 January 2027"),
        ("requested_period", PERIOD, "6 months from 01/02/2026"),
    ],
)
def test_false_or_vague_quotes_are_rejected(field: str, value: Any, quote: str) -> None:
    with pytest.raises(CitationError):
        check(field, value, quote)


def test_a_list_cut_short_is_rejected() -> None:
    with pytest.raises(CitationError, match="cut"):
        check("claims_history", [THEFT], "7 March 2024, theft, £4,500", "; 1 May 2025, fire, £900")
