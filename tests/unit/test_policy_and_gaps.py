from datetime import date
from pathlib import Path
from typing import Any

import pytest

from prebind.agents.gaps import find_gaps
from prebind.agents.policy import evaluate
from prebind.schemas.configs import Appetite, Checklist, load_config
from prebind.schemas.documents import Citation, DocumentInfo, DocumentKind
from prebind.schemas.messages import Assertion, Issue, SubmissionPayload
from prebind.schemas.risk import FieldName, Risk

CONFIGS = Path(__file__).parents[2] / "configs"
APPETITE = load_config(CONFIGS / "appetite.yaml", Appetite)
CHECKLIST = load_config(CONFIGS / "checklist.yaml", Checklist)
TODAY = date(2026, 1, 5)
CLAIM = {"claimed_on": "2024-01-01", "cause": "theft"}
GOOD: dict[str, Any] = {
    "insured_name": "Example Ltd",
    "occupancy": "office",
    "address": "1 Sample Street",
    "construction": "brick",
    "year_built": 1980,
    "sum_insured": 900_000,
    "sprinklers": False,
    "security_measures": ["intruder_alarm"],
    "claims_history": [],
    "requested_period": {"start": "2026-02-01", "end": "2027-01-31"},
}


def failed(**changes: Any) -> set[str]:
    return {r.rule for r in evaluate(Risk.model_validate(GOOD | changes), APPETITE) if not r.passed}


def test_every_rule_is_reported() -> None:
    assert len(evaluate(Risk.model_validate(GOOD), APPETITE)) == len(Appetite.model_fields)
    assert failed() == set()


@pytest.mark.parametrize(
    ("changes", "rules"),
    [
        ({"occupancy": "nightclub"}, {"accepted_occupancies"}),
        ({"construction": "timber_frame"}, {"accepted_construction"}),
        ({"sum_insured": 2_000_000, "sprinklers": True}, set()),
        ({"sum_insured": 2_005_000, "sprinklers": True}, {"max_sum_insured"}),
        ({"year_built": 1900}, set()),
        ({"year_built": 1899}, {"min_year_built"}),
        ({"security_measures": ["cctv"]}, {"required_security"}),
        ({"sum_insured": 1_000_000}, set()),
        ({"sum_insured": 1_005_000}, {"sprinklers_required_above"}),
        ({"claims_history": [CLAIM | {"amount": 25_000}] * 2}, set()),
        ({"claims_history": [CLAIM | {"amount": 25_001}] * 2}, {"max_claims_total"}),
        ({"claims_history": [CLAIM | {"amount": 100}] * 3}, {"max_claims"}),
    ],
)
def test_rules_at_their_limits(changes: dict[str, Any], rules: set[str]) -> None:
    assert failed(**changes) == rules


def assertion(
    field: str, value: Any, doc_id: str = "form_01", confidence: float = 0.9
) -> Assertion:
    return Assertion(
        field=FieldName(field),
        value=value,
        confidence=confidence,
        citation=Citation(doc_id=doc_id, span=(0, 4)),
    )


def package(*extra: Assertion, without: str = "") -> SubmissionPayload:
    infos = [
        DocumentInfo(doc_id="form_01", kind=DocumentKind.PROPOSAL_FORM, title="", dated=TODAY),
        DocumentInfo(doc_id="old_01", kind=DocumentKind.SURVEY, title="", dated=date(2020, 1, 1)),
    ]
    base = [assertion(f, v) for f, v in GOOD.items() if f != without]
    return SubmissionPayload(documents=tuple(infos), assertions=(*base, *extra))


def gaps(payload: SubmissionPayload) -> dict[str, Issue]:
    return {g.field.value: g.issue for g in find_gaps(payload, CHECKLIST, 0.8, TODAY)}


def test_complete_package_has_no_gaps() -> None:
    assert gaps(package()) == {}


def test_each_kind_of_gap_is_found() -> None:
    assert gaps(package(without="address")) == {"address": Issue.MISSING}
    assert gaps(package(assertion("year_built", 1990))) == {"year_built": Issue.CONFLICT}
    low = package(assertion("year_built", 1980, confidence=0.5), without="year_built")
    assert gaps(low) == {"year_built": Issue.LOW_CONFIDENCE}
    stale = package(assertion("sprinklers", True, "old_01"), without="sprinklers")
    assert gaps(stale) == {"sprinklers": Issue.STALE}


def test_agreement_from_an_old_survey_is_not_stale() -> None:
    assert gaps(package(assertion("sprinklers", False, "old_01"))) == {}


def test_capitals_and_spaces_are_not_a_conflict() -> None:
    assert gaps(package(assertion("insured_name", "EXAMPLE  Ltd"))) == {}
