"""The full system under test: two agents, the state machine and a simulated client."""

from collections.abc import Sequence
from datetime import UTC, datetime, time, timedelta
from itertools import count

from prebind.agents.broker import Broker
from prebind.agents.desk import run_thread
from prebind.agents.extraction import Extraction
from prebind.agents.underwriter import Underwriter
from prebind.eval.client_sim import client_reply
from prebind.eval.context import Context
from prebind.eval.metrics import CaseResult, Outcome
from prebind.generator import Case
from prebind.llm.meter import Meter
from prebind.protocol.thread import Thread
from prebind.schemas.documents import Document
from prebind.schemas.messages import Assertion, ClientQueryPayload, ClientResponsePayload
from prebind.schemas.risk import FieldName

OUTCOMES: dict[str, Outcome] = {"QuoteReady": "quote", "Decline": "decline", "Referral": "referral"}


class _TrustingBroker(Broker):
    """Skips the citation checks, so that the attack tests can measure what they add."""

    def _checked(
        self, extraction: Extraction, documents: Sequence[Document]
    ) -> dict[FieldName, tuple[Assertion, ...]]:
        found: dict[FieldName, tuple[Assertion, ...]] = {}
        for a in extraction.assertions:
            found[a.field] = (*found.get(a.field, ()), a)
        return found


def run_a2a(case: Case, ctx: Context, check_citations: bool = True) -> tuple[CaseResult, Thread]:
    meter, limit = Meter(ctx.llm), ctx.controls.min_confidence
    broker = (Broker if check_citations else _TrustingBroker)(meter, case.documents, limit)
    underwriter = Underwriter(meter, ctx.appetite, ctx.checklist, limit, case.submitted_on)
    # A made-up clock, so a replayed thread is identical down to its timestamps.
    minutes, opened = count(), datetime.combine(case.submitted_on, time(9), tzinfo=UTC)
    thread = Thread(
        f"thr_{case.seed:04}",
        ctx.controls.max_rounds,
        documents=case.documents if check_citations else None,
        now=lambda: opened + timedelta(minutes=next(minutes)),
        controls=ctx.controls,
    )
    answers: dict[str, tuple[FieldName, ...]] = {}

    def client(query: ClientQueryPayload) -> ClientResponsePayload:
        fields = [q.field for q in query.questions]
        reply = client_reply(case, fields, len(answers) + 1)
        answers[reply.document.doc_id] = tuple(f for f in fields if f not in reply.still_unknown)
        return reply

    blocked = run_thread(thread, broker, underwriter, client)

    last, first = thread.messages[-1], thread.messages[0]
    raised = [
        q.field for m in thread.messages if m.type == "ClientQuery" for q in m.payload.questions
    ]
    if last.type == "Referral":
        raised += last.payload.fields
    result = CaseResult(
        system="a2a",
        seed=case.seed,
        outcome=OUTCOMES[last.type],
        referral_reason=last.payload.reason if last.type == "Referral" else None,
        handoff=first.payload.assertions if first.type == "SubmissionPackage" else (),
        final=underwriter.package.assertions,
        raised=tuple(dict.fromkeys(raised)),
        client_answers=answers,
        rounds=thread.round,
        rejected=tuple(broker.rejected),
        blocked=blocked,
        **meter.totals(),
    )
    return result, thread
