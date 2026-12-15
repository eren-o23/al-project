"""Runs one thread: whoever the state machine is waiting for takes a turn."""

from collections.abc import Callable
from typing import Any

from prebind.agents.broker import Broker
from prebind.agents.underwriter import Underwriter
from prebind.llm.client import BadReply
from prebind.protocol.controls import PolicyViolation
from prebind.protocol.thread import InvalidTransition, Thread
from prebind.protocol.validate import CitationError
from prebind.schemas.messages import (
    ClientQueryPayload,
    ClientResponsePayload,
    ReferralPayload,
    ReferralReason,
)

Client = Callable[[ClientQueryPayload], ClientResponsePayload]


def run_thread(thread: Thread, broker: Broker, underwriter: Underwriter, client: Client) -> int:
    """Continue until the thread is waiting for a human. Only a human can take it further.

    Returns how many messages the controls blocked. A block ends the agents' part, so it is at
    most one.
    """
    blocked = 0
    while thread.state not in ("awaiting_human", "closed"):
        try:
            _take_turn(thread, broker, underwriter, client)
        except PolicyViolation as error:
            blocked += 1
            thread.send("system", ReferralPayload(reason=error.reason, detail=str(error)))
        except (BadReply, CitationError, InvalidTransition) as error:
            thread.send(
                "system",
                ReferralPayload(
                    reason=ReferralReason.INVALID_AGENT_OUTPUT,
                    detail=f"{type(error).__name__} while {thread.state}",
                ),
            )
    return blocked


def _take_turn(thread: Thread, broker: Broker, underwriter: Underwriter, client: Client) -> None:
    last: Any = thread.messages[-1].payload if thread.messages else None
    match thread.state:
        case "new":
            thread.send("broker", broker.submit())
        case "awaiting_underwriter" if thread.messages[-1].type == "SubmissionPackage":
            thread.send("underwriter", underwriter.receive(last))
        case "awaiting_underwriter":
            thread.send("underwriter", underwriter.update(last))
        case "awaiting_broker" if thread.messages[-1].type == "ClarificationRequest":
            thread.send("broker", broker.respond(last))
        case "awaiting_broker":
            thread.send("broker", broker.relay(last))
        case "awaiting_client":
            thread.send("client", client(last))
