"""Every message type in every state: only the planned ones are accepted."""

from typing import Any

import pytest

from prebind.protocol.thread import InvalidTransition, Thread
from prebind.protocol.validate import CitationError
from prebind.schemas.documents import Document
from prebind.schemas.messages import MESSAGE_ADAPTER

Examples = dict[str, dict[str, Any]]
ALLOWED = {
    "new": {"SubmissionPackage", "Referral"},
    "awaiting_underwriter": {"ClarificationRequest", "QuoteReady", "Decline", "Referral"},
    "awaiting_broker": {"ClarificationResponse", "ClientQuery", "Referral"},
    "awaiting_client": {"ClientResponse", "Referral"},
    "awaiting_human": {"HumanAction"},
    "closed": set(),
}
PATHS = {
    "new": [],
    "awaiting_underwriter": ["SubmissionPackage"],
    "awaiting_broker": ["SubmissionPackage", "ClarificationRequest"],
    "awaiting_client": ["SubmissionPackage", "ClarificationRequest", "ClientQuery"],
    "awaiting_human": ["SubmissionPackage", "QuoteReady"],
    "closed": ["SubmissionPackage", "QuoteReady", "HumanAction"],
}


def play(examples: Examples, types: list[str], **options: Any) -> Thread:
    thread = Thread("thr_0001", max_rounds=6, **options)
    for type_ in types:
        post(thread, examples, type_)
    return thread


def post(thread: Thread, examples: Examples, type_: str, **changes: Any) -> None:
    example = examples[type_]
    if type_ == "HumanAction" and thread.messages:
        example["payload"]["target_message_id"] = thread.messages[-1].id
    asked = type_ == "ClarificationRequest"
    defaults = {
        "id": f"msg_{len(thread.messages) + 1:04}",
        "round": thread.round + 1 if asked else thread.round,
    }
    thread.post(MESSAGE_ADAPTER.validate_python(example | defaults | changes))


@pytest.mark.parametrize("state", ALLOWED)
def test_only_planned_messages_are_accepted(examples: Examples, state: str) -> None:
    for type_ in examples:
        thread = play(examples, PATHS[state])
        assert thread.state == state
        if type_ in ALLOWED[state]:
            post(thread, examples, type_)
        else:
            with pytest.raises(InvalidTransition):
                post(thread, examples, type_)
            assert len(thread.messages) == len(PATHS[state])  # nothing was recorded


@pytest.mark.parametrize("changes", [{"thread_id": "thr_0002"}, {"id": "msg_0001"}, {"round": 5}])
def test_misaddressed_messages_are_rejected(examples: Examples, changes: dict[str, Any]) -> None:
    thread = play(examples, ["SubmissionPackage"])
    with pytest.raises(InvalidTransition):
        post(thread, examples, "QuoteReady", **changes)


def test_a_human_must_act_on_the_current_recommendation(examples: Examples) -> None:
    thread = play(examples, ["SubmissionPackage", "QuoteReady"])
    payload = {"action": "approve", "target_message_id": "msg_0001"}
    with pytest.raises(InvalidTransition):
        post(thread, examples | {"HumanAction": examples["HumanAction"]}, "Referral")
    action = examples["HumanAction"] | {"id": "msg_0003", "payload": payload}
    with pytest.raises(InvalidTransition, match="target"):
        thread.post(MESSAGE_ADAPTER.validate_python(action))


def test_a_referral_has_nothing_to_approve(examples: Examples) -> None:
    thread = play(examples, ["SubmissionPackage", "Referral"])
    with pytest.raises(InvalidTransition, match="approve"):
        post(thread, examples, "HumanAction")


def test_the_router_checks_citations_when_it_holds_the_documents(examples: Examples) -> None:
    form = Document(
        doc_id="form_01", kind="proposal_form", title="", dated=None, text="Built in: 1990 or so"
    )
    with pytest.raises(CitationError):
        play(examples, ["SubmissionPackage"], documents=[form])
