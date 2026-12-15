"""Shared test setup: replay mode, no network, and the expected-failure rule."""

import socket
from typing import Any

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "phase(n): acceptance test for phase n; may fail only while its module is absent"
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # Only a missing module is tolerated. Once it exists, a wrong result fails, and so does a
    # passing test that is still marked (strict), so delete a file's marker when its phase starts.
    for item in items:
        if marker := item.get_closest_marker("phase"):
            item.add_marker(
                pytest.mark.xfail(
                    strict=True,
                    raises=ModuleNotFoundError,
                    reason=f"built in phase {marker.args[0]}",
                )
            )


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise RuntimeError("tests must not use the network")

    monkeypatch.setenv("PREBIND_LLM_MODE", "replay")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def _message(type_: str, sender: str, recipient: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": type_,
        "id": "msg_0001",
        "thread_id": "thr_0001",
        "round": 0,
        "sender": sender,
        "recipient": recipient,
        "created_at": "2026-01-05T09:00:00Z",
        "payload": payload,
    }


@pytest.fixture
def examples() -> dict[str, dict[str, Any]]:
    """One valid JSON message of each type, keyed by type. Safe to mutate."""
    cite = {"doc_id": "form_01", "span": [10, 14]}
    year = {"field": "year_built", "value": 1987, "confidence": 0.95, "citation": cite}
    info = {"doc_id": "form_01", "kind": "proposal_form", "title": "Form", "dated": "2026-01-02"}
    reply = {
        "doc_id": "client_reply_01",
        "kind": "client_reply",
        "title": "Client reply",
        "dated": "2026-01-06",
        "text": "It was built in 1987.",
    }
    passed = {"rule": "min_year_built", "passed": True, "detail": "1987 is not before 1900"}
    failed = {"rule": "max_sum_insured", "passed": False, "detail": "3000000 exceeds 2000000"}
    messages = [
        _message(
            "SubmissionPackage",
            "broker",
            "underwriter",
            {"documents": [info], "assertions": [year]},
        ),
        _message(
            "ClarificationRequest",
            "underwriter",
            "broker",
            {
                "items": [
                    {"field": "sprinklers", "issue": "missing", "detail": "Not stated."},
                    {
                        "field": "sum_insured",
                        "issue": "conflict",
                        "detail": "Two values appear.",
                        "evidence": [cite, {"doc_id": "email_01", "span": [4, 9]}],
                    },
                ]
            },
        ),
        _message(
            "ClarificationResponse",
            "broker",
            "underwriter",
            {"answers": [{"field": "year_built", "status": "answered", "assertions": [year]}]},
        ),
        _message(
            "ClientQuery",
            "broker",
            "client",
            {"questions": [{"field": "year_built", "question": "When was it built?"}]},
        ),
        _message(
            "ClientResponse",
            "client",
            "broker",
            {"document": reply, "still_unknown": ["sprinklers"]},
        ),
        _message(
            "Referral",
            "system",
            "human",
            {"reason": "max_rounds_reached", "detail": "Six rounds without resolution."},
        ),
        _message("QuoteReady", "underwriter", "human", {"rules": [passed]}),
        _message("Decline", "underwriter", "human", {"rules": [passed, failed]}),
        _message(
            "HumanAction",
            "human",
            "system",
            {"action": "approve", "target_message_id": "msg_0001"},
        ),
    ]
    return {m["type"]: m for m in messages}
