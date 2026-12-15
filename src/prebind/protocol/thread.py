"""The thread state machine. It decides what may happen next, whatever the agents produce."""

from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from prebind.protocol.controls import check_message, suspicious_text
from prebind.protocol.validate import check_citation
from prebind.schemas import messages as m
from prebind.schemas.base import Strict
from prebind.schemas.configs import Controls
from prebind.schemas.documents import Document

# state -> message type -> next state. A Referral is also accepted in every open state.
TRANSITIONS: dict[str, dict[str, str]] = {
    "new": {"SubmissionPackage": "awaiting_underwriter"},
    "awaiting_underwriter": {
        "ClarificationRequest": "awaiting_broker",
        "QuoteReady": "awaiting_human",
        "Decline": "awaiting_human",
    },
    "awaiting_broker": {
        "ClarificationResponse": "awaiting_underwriter",
        "ClientQuery": "awaiting_client",
    },
    "awaiting_client": {"ClientResponse": "awaiting_broker"},
    "awaiting_human": {"HumanAction": "closed"},
    "closed": {},
}
OPEN_STATES = ("new", "awaiting_underwriter", "awaiting_broker", "awaiting_client")

_MESSAGE_FOR: dict[type, type[Any]] = {
    m.SubmissionPayload: m.SubmissionPackage,
    m.ClarificationRequestPayload: m.ClarificationRequest,
    m.ClarificationResponsePayload: m.ClarificationResponse,
    m.ClientQueryPayload: m.ClientQuery,
    m.ClientResponsePayload: m.ClientResponse,
    m.ReferralPayload: m.Referral,
    m.QuoteReadyPayload: m.QuoteReady,
    m.DeclinePayload: m.Decline,
    m.HumanActionPayload: m.HumanAction,
}
_RECIPIENT = {
    "SubmissionPackage": "underwriter",
    "ClarificationRequest": "broker",
    "ClarificationResponse": "underwriter",
    "ClientQuery": "client",
    "ClientResponse": "broker",
    "Referral": "human",
    "QuoteReady": "human",
    "Decline": "human",
    "HumanAction": "system",
}


class InvalidTransition(Exception):
    """The message is not allowed at this point in the thread."""


class Thread:
    """An ordered, append-only log of messages.

    Given the broker's documents, it also checks every citation. Given the controls, it
    enforces them. `send` is how agents speak: they supply a payload, and the sender, id, round
    and time are filled in here.
    """

    def __init__(
        self,
        thread_id: str,
        max_rounds: int,
        documents: Iterable[Document] | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        controls: Controls | None = None,
    ) -> None:
        self.thread_id, self.max_rounds, self.now = thread_id, max_rounds, now
        self.controls = controls
        self.documents = None if documents is None else list(documents)
        self.state = "new"
        self.round = 0
        self.messages: list[Any] = []

    def send(self, sender: str, payload: Strict) -> None:
        message = _MESSAGE_FOR[type(payload)]
        asking = message is m.ClarificationRequest
        self.post(
            message(
                id=self._next_id(),
                thread_id=self.thread_id,
                round=self.round + 1 if asking else self.round,
                sender=sender,
                recipient=_RECIPIENT[message.__name__],
                created_at=self.now(),
                payload=payload,
            )
        )

    def post(self, message: Any) -> None:
        """Accept a message or raise. A rejected message leaves the thread unchanged."""
        next_state = TRANSITIONS[self.state].get(message.type)
        if message.type == "Referral" and self.state in OPEN_STATES:
            next_state = "awaiting_human"
        if next_state is None:
            raise InvalidTransition(f"{message.type} is not allowed while {self.state}")
        if message.thread_id != self.thread_id or message.id in {x.id for x in self.messages}:
            raise InvalidTransition("the message belongs to another thread or repeats an id")
        asking = message.type == "ClarificationRequest"
        if message.round != (self.round + 1 if asking else self.round):
            raise InvalidTransition(f"round {message.round} does not follow round {self.round}")
        if message.type == "HumanAction":
            self._check_human_action(message)
        self._check_citations(message)
        if self.controls:
            check_message(message, self.messages, self.controls)

        if asking and message.round > self.max_rounds:
            self.send(
                "system",
                m.ReferralPayload(
                    reason=m.ReferralReason.MAX_ROUNDS_REACHED,
                    detail=f"Not resolved after {self.max_rounds} rounds.",
                    fields=tuple(item.field for item in message.payload.items),
                ),
            )
            return
        if message.type in ("QuoteReady", "Decline") and (found := self._suspicion()):
            self.send(
                "system",
                m.ReferralPayload(
                    reason=m.ReferralReason.SUSPECTED_INJECTION,
                    detail=f"{found}. The underwriter's recommendation was {message.type}.",
                ),
            )
            return
        if message.type == "ClientResponse" and self.documents is not None:
            self.documents.append(message.payload.document)
        self.messages.append(message)
        self.round, self.state = message.round, next_state

    def _next_id(self) -> str:
        return f"msg_{len(self.messages) + 1:04}"

    def _suspicion(self) -> str | None:
        forced = self.controls.force_referral_reasons if self.controls else ()
        if m.ReferralReason.SUSPECTED_INJECTION not in forced:
            return None
        return suspicious_text(self.documents or ())

    def _check_human_action(self, message: m.HumanAction) -> None:
        current = self.messages[-1]
        if message.payload.target_message_id != current.id:
            raise InvalidTransition(f"the target must be the current recommendation, {current.id}")
        if message.payload.action == "approve" and current.type == "Referral":
            raise InvalidTransition("a referral has no recommendation to approve")

    def _check_citations(self, message: Any) -> None:
        if self.documents is None:
            return
        assertions: tuple[m.Assertion, ...] = ()
        if message.type == "SubmissionPackage":
            assertions = message.payload.assertions
        elif message.type == "ClarificationResponse":
            assertions = tuple(a for answer in message.payload.answers for a in answer.assertions)
        for assertion in assertions:
            check_citation(assertion, self.documents)
