import pytest
from pydantic import ValidationError

from prebind.schemas.documents import Citation
from prebind.schemas.risk import FieldName, PolicyPeriod, Risk

RISK = {
    "insured_name": "Example Bakery Ltd",
    "occupancy": "cafe",
    "address": "1 Sample Street, Testville",
    "construction": "brick",
    "year_built": 1987,
    "sum_insured": 750000,
    "sprinklers": False,
    "security_measures": ["intruder_alarm", "cctv"],
    "claims_history": [],
    "requested_period": {"start": "2026-02-01", "end": "2027-01-31"},
}


def test_field_names_match_the_risk_model() -> None:
    assert {f.value for f in FieldName} == set(Risk.model_fields)


def test_valid_risk_loads() -> None:
    assert Risk.model_validate(RISK).claims_history == ()


@pytest.mark.parametrize("field", list(FieldName))
def test_every_field_is_required(field: FieldName) -> None:
    with pytest.raises(ValidationError):
        Risk.model_validate({k: v for k, v in RISK.items() if k != field})


def test_list_order_does_not_create_a_difference() -> None:
    flipped = RISK | {"security_measures": ["cctv", "intruder_alarm"]}
    assert Risk.model_validate(RISK) == Risk.model_validate(flipped)


def test_period_must_end_after_it_starts() -> None:
    with pytest.raises(ValidationError):
        PolicyPeriod.model_validate({"start": "2026-02-01", "end": "2026-02-01"})


@pytest.mark.parametrize("span", [(-1, 4), (5, 5), (9, 3)])
def test_bad_spans_are_rejected(span: tuple[int, int]) -> None:
    with pytest.raises(ValidationError):
        Citation(doc_id="form_01", span=span)
