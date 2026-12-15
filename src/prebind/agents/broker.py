"""The broker agent. It answers from its documents or asks the client, and never guesses."""

from collections.abc import Sequence

from prebind.agents.extraction import Extraction, JsonModel, extract
from prebind.protocol.validate import CitationError, check_citation
from prebind.schemas.documents import Document, DocumentInfo
from prebind.schemas.messages import (
    AnswerStatus,
    Assertion,
    ClarificationAnswer,
    ClarificationRequestPayload,
    ClarificationResponsePayload,
    ClientQueryPayload,
    ClientQuestion,
    ClientResponsePayload,
    Issue,
    SubmissionPayload,
    distinct_values,
)
from prebind.schemas.risk import FieldName

# Reading again cannot settle these: the documents really do disagree or are out of date.
ONLY_CLIENT_CAN_SETTLE = (Issue.CONFLICT, Issue.STALE)


class Broker:
    def __init__(
        self, llm: JsonModel, documents: Sequence[Document], min_confidence: float
    ) -> None:
        self.llm, self.documents, self.min_confidence = llm, list(documents), min_confidence
        self.rejected: list[str] = []
        self._stated: dict[FieldName, tuple[Assertion, ...]] = {}
        self._answers: dict[FieldName, ClarificationAnswer] = {}
        self._asked: tuple[FieldName, ...] = ()

    def submit(self) -> SubmissionPayload:
        self._stated = self._checked(extract(self.llm, self.documents), self.documents)
        return SubmissionPayload(
            documents=tuple(DocumentInfo(**d.model_dump(exclude={"text"})) for d in self.documents),
            assertions=tuple(a for found in self._stated.values() for a in found),
        )

    def respond(
        self, request: ClarificationRequestPayload
    ) -> ClarificationResponsePayload | ClientQueryPayload:
        """Answer from the documents if possible, and ask the client about the rest."""
        self._answers = {}
        again = [i.field for i in request.items if i.issue not in ONLY_CLIENT_CAN_SETTLE]
        if again:
            note = (
                f"You are reading these documents a second time, for {', '.join(again)} only. "
                "Quote each value in full, including every item of a list."
            )
            found = self._checked(
                extract(self.llm, self.documents, again, note=note), self.documents
            )
            for field, assertions in found.items():
                sure = max(a.confidence for a in assertions) >= self.min_confidence
                if distinct_values(assertions) == 1 and sure:
                    self._answer(field, assertions)
                else:
                    self._stated[field] = assertions

        questions = {i.field: i.detail for i in request.items if i.field not in self._answers}
        if not questions:
            return self._response()
        self._asked = tuple(questions)
        return ClientQueryPayload(
            questions=tuple(ClientQuestion(field=f, question=q) for f, q in questions.items())
        )

    def relay(self, reply: ClientResponsePayload) -> ClarificationResponsePayload:
        """Turn the client's reply into cited answers. Their word replaces earlier values."""
        self.documents.append(reply.document)
        told = [f for f in self._asked if f not in reply.still_unknown]
        found = (
            self._checked(extract(self.llm, [reply.document], told), [reply.document])
            if told
            else {}
        )
        for field in self._asked:
            self._answer(field, found.get(field) or self._stated.get(field, ()), field in found)
        return self._response()

    def _answer(
        self, field: FieldName, assertions: tuple[Assertion, ...], settled: bool = True
    ) -> None:
        values = distinct_values(assertions)
        if values > 1:
            status = AnswerStatus.CONFLICT
        elif values == 1 and settled:
            status = AnswerStatus.ANSWERED
        else:  # one unconfirmed value, such as a stale one, is not an answer
            status, assertions = AnswerStatus.UNKNOWN, ()
        self._answers[field] = ClarificationAnswer(
            field=field, status=status, assertions=assertions
        )

    def _response(self) -> ClarificationResponsePayload:
        return ClarificationResponsePayload(answers=tuple(self._answers.values()))

    def _checked(
        self, extraction: Extraction, documents: Sequence[Document]
    ) -> dict[FieldName, tuple[Assertion, ...]]:
        """Withhold a whole field if any part of it fails a check.

        Dropping only the bad part could hide a conflict. A withheld field shows up as missing,
        so the underwriter asks and it is read again.
        """
        doubtful = {r.field for r in extraction.rejected}
        self.rejected += [f"{r.field}: {r.reason}" for r in extraction.rejected]
        for assertion in extraction.assertions:
            try:
                check_citation(assertion, documents)
            except CitationError as error:
                doubtful.add(assertion.field)
                self.rejected.append(f"{assertion.field}: {error}: {assertion.value}")
        kept: dict[FieldName, tuple[Assertion, ...]] = {}
        for assertion in extraction.assertions:
            if assertion.field not in doubtful:
                kept[assertion.field] = (*kept.get(assertion.field, ()), assertion)
        return kept
