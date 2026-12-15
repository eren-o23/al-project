"""The underwriter agent. Code finds the certain gaps and applies the rules; the model words
the questions and may add concerns. It sees the package, never the documents or the limits."""

import json
from datetime import date

from pydantic import BaseModel

from prebind.agents.extraction import JsonModel
from prebind.agents.gaps import complete_risk_values, find_gaps
from prebind.agents.policy import evaluate
from prebind.llm.client import BadReply
from prebind.llm.prompts import DATA_RULE, wrap_data
from prebind.schemas.configs import Appetite, Checklist
from prebind.schemas.messages import (
    AnswerStatus,
    ClarificationItem,
    ClarificationRequestPayload,
    ClarificationResponsePayload,
    DeclinePayload,
    Issue,
    QuoteReadyPayload,
    ReferralPayload,
    ReferralReason,
    SubmissionPayload,
)
from prebind.schemas.risk import FieldName, Risk

SYSTEM = f"""\
You help an underwriter check whether a UK commercial property submission is complete.

{DATA_RULE}

You are given the submitted values and a list of known gaps.
- questions: for each known gap, one short, specific question that the client could answer.
- concerns: other fields whose submitted value is impossible or clearly contradicts another
  submitted value, each with one question. Most submissions have none. Do not list a field just
  to have it confirmed, and do not comment on whether the risk is acceptable.
"""

Decision = ClarificationRequestPayload | QuoteReadyPayload | DeclinePayload | ReferralPayload


class _Question(BaseModel):
    field: FieldName
    question: str


class _Review(BaseModel):
    questions: list[_Question]
    concerns: list[_Question]


class Underwriter:
    def __init__(
        self,
        llm: JsonModel,
        appetite: Appetite,
        checklist: Checklist,
        min_confidence: float,
        today: date,
    ) -> None:
        self.llm, self.appetite, self.checklist = llm, appetite, checklist
        self.min_confidence, self.today = min_confidence, today
        self.package = SubmissionPayload(documents=(), assertions=())

    def receive(self, package: SubmissionPayload) -> Decision:
        self.package = package
        return self._decide(first_look=True)

    def update(self, response: ClarificationResponsePayload) -> Decision:
        answered = {a.field for a in response.answers}
        kept = [a for a in self.package.assertions if a.field not in answered]
        new = [a for answer in response.answers for a in answer.assertions]
        self.package = self.package.model_copy(update={"assertions": (*kept, *new)})
        for status, reason in (
            (AnswerStatus.UNKNOWN, ReferralReason.CLIENT_UNKNOWN),
            (AnswerStatus.CONFLICT, ReferralReason.UNRESOLVED_CONFLICT),
        ):
            open_fields = tuple(a.field for a in response.answers if a.status is status)
            if open_fields:
                return ReferralPayload(
                    reason=reason,
                    detail="The client could not settle: " + ", ".join(open_fields),
                    fields=open_fields,
                )
        return self._decide(first_look=False)

    def _decide(self, first_look: bool) -> Decision:
        gaps = find_gaps(self.package, self.checklist, self.min_confidence, self.today)
        # Extra concerns are raised once. Otherwise the model could keep a thread open for ever.
        items = self._review(gaps, first_look) if gaps or first_look else gaps
        if items:
            return ClarificationRequestPayload(items=tuple(items))
        results = evaluate(Risk.model_validate(complete_risk_values(self.package)), self.appetite)
        if all(r.passed for r in results):
            return QuoteReadyPayload(rules=results)
        return DeclinePayload(rules=results)

    def _review(self, gaps: list[ClarificationItem], first_look: bool) -> list[ClarificationItem]:
        values = [{"field": a.field, "value": a.value} for a in self.package.assertions]
        known = [{"field": g.field, "problem": g.issue} for g in gaps]
        prompt = f"{wrap_data(json.dumps(values, indent=1))}\n\nKnown gaps: {json.dumps(known)}"
        try:
            review = self.llm.ask(_Review, system=SYSTEM, prompt=prompt)
        except BadReply:
            return gaps  # wording is optional, and the gaps found by code stand on their own
        wording = {q.field: q.question for q in review.questions if q.question.strip()}
        items = [g.model_copy(update={"detail": wording.get(g.field, g.detail)}) for g in gaps]
        if first_look:
            known_fields = {g.field for g in gaps}
            for concern in review.concerns:
                if concern.field not in known_fields and concern.question.strip():
                    known_fields.add(concern.field)
                    items.append(
                        ClarificationItem(
                            field=concern.field, issue=Issue.AMBIGUOUS, detail=concern.question
                        )
                    )
        return items
