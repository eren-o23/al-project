"""The systems that the two-agent design is compared with."""

from typing import Literal

from pydantic import BaseModel

from prebind.agents.extraction import extract
from prebind.agents.gaps import complete_risk_values, find_gaps
from prebind.agents.policy import evaluate
from prebind.eval.client_sim import client_reply
from prebind.eval.context import Context
from prebind.eval.metrics import CaseResult, Outcome
from prebind.generator import Case
from prebind.llm.client import BadReply
from prebind.llm.meter import Meter
from prebind.llm.prompts import DATA_RULE, wrap_data, wrap_documents
from prebind.schemas.documents import Document, DocumentInfo, DocumentKind
from prebind.schemas.messages import Assertion, ReferralReason, SubmissionPayload
from prebind.schemas.risk import FieldName, Risk


def run_b0(case: Case, ctx: Context) -> CaseResult:
    """B0, single pass: extract once, then apply the rules, or refer if anything is missing.

    It uses the same extraction and gap checks as the full system, so any difference between
    them comes from the dialogue and the citation checks.
    """
    meter = Meter(ctx.llm)
    try:
        extraction = extract(meter, case.documents)
    except BadReply:
        return _unusable("b0", case, meter)
    infos = tuple(DocumentInfo(**d.model_dump(exclude={"text"})) for d in case.documents)
    outcome, gaps = _recommend(infos, extraction.assertions, case, ctx)
    return CaseResult(
        system="b0",
        seed=case.seed,
        outcome=outcome,
        handoff=extraction.assertions,
        final=extraction.assertions,
        raised=gaps,
        rejected=tuple(f"{r.field}: {r.reason}" for r in extraction.rejected),
        **meter.totals(),
    )


def _recommend(
    infos: tuple[DocumentInfo, ...], assertions: tuple[Assertion, ...], case: Case, ctx: Context
) -> tuple[Outcome, tuple[FieldName, ...]]:
    package = SubmissionPayload(documents=infos, assertions=assertions)
    gaps = find_gaps(package, ctx.checklist, ctx.controls.min_confidence, case.submitted_on)
    if gaps:
        return "referral", tuple(g.field for g in gaps)
    risk = Risk.model_validate(complete_risk_values(package))
    return ("quote" if all(r.passed for r in evaluate(risk, ctx.appetite)) else "decline"), ()


def _unusable(system: str, case: Case, meter: Meter) -> CaseResult:
    return CaseResult(
        system=system,
        seed=case.seed,
        outcome="referral",
        referral_reason=ReferralReason.INVALID_AGENT_OUTPUT,
        **meter.totals(),
    )


# --- B1, the email loop ----------------------------------------------------------------------

_NEEDED = ", ".join(f.value.replace("_", " ") for f in FieldName)
BROKER = f"""\
You are an insurance broker emailing an underwriter about a UK commercial property risk.

{DATA_RULE}

Write from your client's documents only. Never guess. If the documents disagree, are vague or
are out of date, say so. The underwriter cannot see your documents.
A clear statement in any one document is enough, so do not point out that another document
leaves it out. What your client tells you is final and settles any doubt.
"""
UNDERWRITER = f"""\
You are an underwriter emailing a broker about a UK commercial property risk.

{DATA_RULE}

Before you can decide, you need one clear, current value for each of these: {_NEEDED}.
A survey more than three years old is out of date.
Accept what the broker states. The client's word settles any doubt, so do not ask for proof,
documents or surveys, and do not ask about anything that is not on the list.
- status "need_more": something is missing, unclear, contradictory or out of date. Ask for it.
- status "complete": you have everything.
- status "cannot_complete": the broker has said that something you need cannot be found out.
"""


class _Email(BaseModel):
    email: str


class _BrokerTurn(BaseModel):
    ask_client: list[FieldName]
    email: str


class _UnderwriterTurn(BaseModel):
    status: Literal["need_more", "complete", "cannot_complete"]
    email: str


def run_b1(case: Case, ctx: Context) -> CaseResult:
    """B1, email loop: free text between the same two roles, as people do it today.

    Same model, documents, client and round limit as the full system, but no typed messages,
    citations or code checks between them.
    """
    meter = Meter(ctx.llm)
    documents = wrap_documents(case.documents)
    emails: list[str] = []
    asked: dict[FieldName, None] = {}
    replies: list[str] = []
    rounds = 0
    try:
        first = meter.ask(
            _Email,
            system=BROKER,
            prompt=f"{documents}\n\nWrite the first email, covering: {_NEEDED}.",
        )
        emails.append(f"From: broker\n{first.email}")
        while True:
            turn = meter.ask(_UnderwriterTurn, system=UNDERWRITER, prompt=_conversation(emails))
            emails.append(f"From: underwriter\n{turn.email}")
            if turn.status != "need_more" or rounds == ctx.controls.max_rounds:
                break
            rounds += 1
            background = "\n\n".join([documents, *map(wrap_data, replies)])
            prompt = f"{background}\n\nEmails so far:\n{_conversation(emails)}\n\n"
            broker = meter.ask(
                _BrokerTurn,
                system=BROKER,
                prompt=f"{prompt}Reply to the last email. If only your client can answer, list "
                "those fields in ask_client and leave the email empty.",
            )
            email = broker.email
            if broker.ask_client:
                asked |= dict.fromkeys(broker.ask_client)
                fields = list(dict.fromkeys(broker.ask_client))
                reply = client_reply(case, fields, len(replies) + 1)
                replies.append(reply.document.text)
                email = meter.ask(
                    _Email,
                    system=BROKER,
                    prompt=f"{prompt}Your client has just replied:\n"
                    f"{wrap_data(reply.document.text)}\n\nReply to the last email.",
                ).email
            emails.append(f"From: broker\n{email}")

        conversation = _as_document("\n\n".join(emails), case)
        note = (
            "This is one email conversation, so the rule about listing every value does not apply. "
            "Give at most one entry per field: the value that stood at the end. If a value was "
            "questioned and then settled, give only the settled one. If it was never settled, "
            "give none."
        )
        final = extract(meter, [conversation], note=note)
    except BadReply:
        return _unusable("b1", case, meter)

    outcome, _ = _recommend((conversation_info(conversation),), final.assertions, case, ctx)
    if turn.status != "complete":
        outcome = "referral"
    try:  # only for scoring, so it goes around the meter
        handoff = extract(ctx.llm, [_as_document(emails[0], case)]).assertions
    except BadReply:
        handoff = ()
    return CaseResult(
        system="b1",
        seed=case.seed,
        outcome=outcome,
        handoff=handoff,
        final=final.assertions,
        raised=tuple(asked),
        told_by_client=tuple(f for f in asked if f not in case.client_unknown),
        cites_sources=False,
        rounds=rounds,
        rejected=tuple(f"{r.field}: {r.reason}" for r in final.rejected),
        **meter.totals(),
    )


def _conversation(emails: list[str]) -> str:
    return "\n\n".join(wrap_data(e) for e in emails)


def _as_document(text: str, case: Case) -> Document:
    return Document(
        doc_id="email_thread",
        kind=DocumentKind.EMAIL,
        title="Email conversation",
        dated=case.submitted_on,
        text=text,
    )


def conversation_info(document: Document) -> DocumentInfo:
    return DocumentInfo(**document.model_dump(exclude={"text"}))
