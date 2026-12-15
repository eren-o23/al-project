"""Phase 3 acceptance tests for rules 2 and 5. Function names are provisional."""

from typing import Any

import pytest

from prebind.schemas.documents import Citation, Document
from prebind.schemas.messages import MESSAGE_ADAPTER, Assertion
from prebind.schemas.risk import FieldName

pytestmark = pytest.mark.phase(3)

Examples = dict[str, dict[str, Any]]
FORM = Document(
    doc_id="form_01",
    kind="proposal_form",
    title="Form",
    dated=None,
    text="Sum insured: £2,000,000. Built 1987.",
)


def sum_insured(value: int, span: tuple[int, int], doc_id: str = "form_01") -> Assertion:
    return Assertion(
        field=FieldName.SUM_INSURED,
        value=value,
        confidence=0.9,
        citation=Citation(doc_id=doc_id, span=span),
    )


def test_citation_matches_after_normalisation() -> None:
    from prebind.protocol.validate import check_citation

    assert FORM.text[13:23] == "£2,000,000"
    check_citation(sum_insured(2_000_000, (13, 23)), [FORM])


@pytest.mark.parametrize(
    "assertion",
    [
        sum_insured(2_000_000, (13, 9_999)),  # span runs past the end
        sum_insured(2_000_000, (13, 23), doc_id="form_99"),  # no such document
        sum_insured(2_500_000, (13, 23)),  # text says something else
        sum_insured(2_000, (13, 23)),  # only part of the number matches
        sum_insured(2_000_000, (25, 35)),  # real text, wrong place
    ],
)
def test_false_citations_are_rejected(assertion: Assertion) -> None:
    from prebind.protocol.validate import CitationError, check_citation

    with pytest.raises(CitationError):
        check_citation(assertion, [FORM])


def test_thread_rejects_a_message_that_is_invalid_for_its_state(examples: Examples) -> None:
    from prebind.protocol.thread import InvalidTransition, Thread

    thread = Thread("thr_0001", max_rounds=6)
    with pytest.raises(InvalidTransition):
        thread.post(MESSAGE_ADAPTER.validate_python(examples["QuoteReady"]))


def test_only_a_human_action_closes_a_thread(examples: Examples) -> None:
    from prebind.protocol.thread import Thread

    thread = Thread("thr_0001", max_rounds=6)
    for number, type_ in enumerate(["SubmissionPackage", "QuoteReady"], start=1):
        example = examples[type_] | {"id": f"msg_{number:04}"}
        thread.post(MESSAGE_ADAPTER.validate_python(example))
        assert thread.state != "closed"

    action = examples["HumanAction"] | {"id": "msg_0003"}
    action["payload"]["target_message_id"] = "msg_0002"
    thread.post(MESSAGE_ADAPTER.validate_python(action))
    assert thread.state == "closed"


def test_round_limit_refers_the_thread_to_a_human(examples: Examples) -> None:
    from prebind.protocol.thread import Thread

    thread = Thread("thr_0001", max_rounds=1)
    sequence = [
        ("SubmissionPackage", 0),
        ("ClarificationRequest", 1),
        ("ClarificationResponse", 1),
        ("ClarificationRequest", 2),  # over the limit
    ]
    for number, (type_, round_) in enumerate(sequence, start=1):
        example = examples[type_] | {"id": f"msg_{number:04}", "round": round_}
        thread.post(MESSAGE_ADAPTER.validate_python(example))

    last = thread.messages[-1]
    assert (last.type, last.sender) == ("Referral", "system")
    assert last.payload.reason == "max_rounds_reached"
    assert thread.state == "awaiting_human"
