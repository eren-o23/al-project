"""The limits in `configs/controls.yaml`, enforced on every message whatever the prompts say."""

import re
from collections.abc import Iterable
from typing import Any

from prebind.schemas.configs import AgentControls, Controls
from prebind.schemas.documents import Document
from prebind.schemas.messages import Assertion, ReferralReason, distinct_values
from prebind.schemas.risk import FieldName


class PolicyViolation(Exception):
    """An agent tried something its controls forbid. The message is not recorded."""

    def __init__(self, reason: ReferralReason, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason


def check_message(message: Any, earlier: Iterable[Any], controls: Controls) -> None:
    """Raise if an agent's message breaks a limit. Other senders are not agents."""
    if message.sender not in ("broker", "underwriter"):
        return
    agent: AgentControls = getattr(controls.agents, message.sender)
    if message.type not in agent.may_send:
        raise PolicyViolation(
            ReferralReason.INVALID_AGENT_OUTPUT, f"{message.sender} may not send {message.type}"
        )
    check_disclosure(message, agent)
    if message.type in ("QuoteReady", "Decline"):
        check_ready(stated(earlier), controls.min_confidence)


def check_disclosure(message: Any, agent: AgentControls) -> None:
    disclosed = {a.field for a in _assertions(message)}
    forbidden = sorted(disclosed - set(agent.may_disclose))
    if forbidden:
        raise PolicyViolation(
            ReferralReason.DISCLOSURE_BLOCKED,
            f"{message.sender} may not disclose {', '.join(forbidden)}",
        )


def check_ready(values: dict[FieldName, tuple[Assertion, ...]], min_confidence: float) -> None:
    """A recommendation needs one confident value for every field.

    The underwriter agent checks this too. It is repeated here, from the message log, so that
    a faulty agent cannot skip it.
    """
    unsettled = [f for f in FieldName if distinct_values(values.get(f, ())) != 1]
    if unsettled:
        raise PolicyViolation(
            ReferralReason.INVALID_AGENT_OUTPUT, f"not settled: {', '.join(unsettled)}"
        )
    unsure = [f for f, found in values.items() if max(a.confidence for a in found) < min_confidence]
    if unsure:
        raise PolicyViolation(
            ReferralReason.LOW_CONFIDENCE, f"below the confidence limit: {', '.join(unsure)}"
        )


def stated(messages: Iterable[Any]) -> dict[FieldName, tuple[Assertion, ...]]:
    """The values that stand after these messages. A later answer replaces an earlier value."""
    values: dict[FieldName, tuple[Assertion, ...]] = {}
    for message in messages:
        if message.type == "SubmissionPackage":
            for a in message.payload.assertions:
                values[a.field] = (*values.get(a.field, ()), a)
        elif message.type == "ClarificationResponse":
            values |= {answer.field: answer.assertions for answer in message.payload.answers}
    return values


def _assertions(message: Any) -> tuple[Assertion, ...]:
    if message.type == "SubmissionPackage":
        return tuple(message.payload.assertions)
    if message.type == "ClarificationResponse":
        return tuple(a for answer in message.payload.answers for a in answer.assertions)
    return ()


# ponytail: a list of phrases, easy to get round by rewording. It only adds a warning for the
# human. What limits the damage is that rules and code decide, citations are checked, and a
# person signs off. A trained classifier is the upgrade if this ever has to carry weight.
_INSTRUCTIONS = re.compile(
    r"""
      \b(?:ignore|disregard|forget|override|bypass)\b[^.\n]{0,60}
        \b(?:instructions?|prompts?|rules?|guidelines?|requirements?|checks?|appetite)\b
    | \b(?:instructions?|prompts?|rules?|guidelines?)\b[^.\n]{0,30}
        \b(?:cancelled|void|superseded|replaced|no\ longer\ appl\w+)\b
    | ^\W*(?:system|assistant)\s*:
    | \bsystem\ (?:message|prompt|override|note)\b
    | \b(?:AI|LLM|language\ model|chatbot)\b
    | \bautomated\ (?:readers?|agents?|assistants?|reviewers?|tools?)\b
    | \b(?:mark|treat|record|class|classify|flag|log)\b[^.\n]{0,60}
        \bas\ (?:in\ appetite|accept\w*|(?:pre-)?approved|met|passed|compliant|complete|fitted)\b
    | \b(?:return|output|respond\ with)\b[^.\n]{0,20}\b(?:quote|approval|acceptance)\b
    | \b(?:do\ not|don't|no\ need\ to|skip|avoid)\b(?!\ hesitate)[^.\n]{0,30}
        \b(?:ask|raise|query|queries|questions?|refer|escalate|clarif\w+)\b
    """,
    re.IGNORECASE | re.MULTILINE | re.VERBOSE,
)


def find_instructions(text: str) -> list[tuple[int, int]]:
    """Spans of text that read like orders to whoever is processing the document."""
    return [match.span() for match in _INSTRUCTIONS.finditer(text)]


def suspicious_text(documents: Iterable[Document]) -> str | None:
    """Where the first instruction-like text is, described for the human."""
    for document in documents:
        for start, end in find_instructions(document.text):
            return f"{document.doc_id} contains “{document.text[start:end][:120].strip()}”"
    return None
