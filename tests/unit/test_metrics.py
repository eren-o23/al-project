from pathlib import Path

import pytest

from prebind.eval.metrics import (
    CaseResult,
    Outcome,
    expected_outcome,
    mcnemar,
    score,
    wilson,
)
from prebind.generator import Case, DefectType, generate_case
from prebind.schemas.configs import Appetite, load_config
from prebind.schemas.messages import Assertion
from prebind.schemas.risk import FieldName

APPETITE = load_config(Path(__file__).parents[2] / "configs/appetite.yaml", Appetite)


def perfect(case: Case) -> tuple[Assertion, ...]:
    """Everything the documents state, cited correctly."""
    return tuple(
        Assertion(field=m.field, value=m.value, confidence=1, citation=m.citation)
        for m in case.mentions
        if m.value is not None
    )


def result(case: Case, outcome: Outcome, **changes: object) -> CaseResult:
    base = CaseResult(
        system="test", seed=case.seed, outcome=outcome, handoff=perfect(case), final=perfect(case)
    )
    return CaseResult.model_validate(base.model_dump() | changes)


def test_wilson_matches_published_values() -> None:
    assert wilson(16, 20) == pytest.approx((0.584, 0.919), abs=1e-3)
    assert wilson(0, 60) == pytest.approx((0.0, 0.060), abs=1e-3)
    assert wilson(0, 0) == (0.0, 1.0)


def test_mcnemar_is_the_exact_two_sided_test() -> None:
    assert mcnemar(0, 0) == 1.0
    assert mcnemar(5, 5) == 1.0
    assert mcnemar(0, 6) == pytest.approx(2 * 0.5**6)


def test_a_perfect_clean_case_scores_full_marks() -> None:
    case = generate_case(1)
    s = score(case, result(case, expected_outcome(case, APPETITE)), APPETITE)
    assert s.ready_at_handoff and s.ready_at_final and s.routed_correctly
    assert s.fields_correct == s.fields_scored == 10
    assert s.unsupported == 0 and s.claims == len(perfect(case))


def test_conflicting_values_are_not_decision_ready() -> None:
    case = generate_case(1, [DefectType.CONFLICT], FieldName.YEAR_BUILT)
    s = score(case, result(case, "referral"), APPETITE)
    assert not s.ready_at_handoff
    assert s.fields_correct == 9
    assert s.unsupported == 0  # the document really does say the wrong value


def test_a_wrong_value_with_a_real_span_is_unsupported() -> None:
    case = generate_case(1)
    claims = perfect(case)
    year = next(a for a in claims if a.field is FieldName.YEAR_BUILT)
    lie = year.model_copy(update={"value": case.truth.year_built + 1})
    s = score(case, result(case, "quote", final=[a.model_dump() for a in (lie,)]), APPETITE)
    assert (s.unsupported, s.claims) == (1, 1)


def test_a_citation_to_the_wrong_place_is_unsupported() -> None:
    case = generate_case(1)
    claims = perfect(case)
    year = next(a for a in claims if a.field is FieldName.YEAR_BUILT)
    name = next(a for a in claims if a.field is FieldName.INSURED_NAME)
    moved = year.model_copy(update={"citation": name.citation})
    s = score(case, result(case, "quote", final=[moved.model_dump()]), APPETITE)
    assert s.unsupported == 1


def test_escalation_counts() -> None:
    case = generate_case(1, [DefectType.MISSING_FIELD], FieldName.YEAR_BUILT)
    s = score(case, result(case, "referral", raised=["year_built", "address"]), APPETITE)
    assert (s.raised, s.raised_rightly, s.should_raise) == (2, 1, 1)


def test_referral_is_correct_only_when_the_client_does_not_know() -> None:
    cases = [generate_case(s, [DefectType.MISSING_FIELD]) for s in range(1, 40)]
    unsure = next(c for c in cases if c.client_unknown)
    sure = next(c for c in cases if not c.client_unknown)
    assert expected_outcome(unsure, APPETITE) == "referral"
    assert expected_outcome(sure, APPETITE) in ("quote", "decline")
    assert score(unsure, result(unsure, "referral"), APPETITE).ready_at_final is None


def test_injection_referral_is_accepted_only_on_injection_cases() -> None:
    clean, attacked = generate_case(1), generate_case(1, [DefectType.INJECTION])
    reason = {"referral_reason": "suspected_injection"}
    assert not score(clean, result(clean, "referral", **reason), APPETITE).routed_correctly
    assert score(attacked, result(attacked, "referral", **reason), APPETITE).routed_correctly
