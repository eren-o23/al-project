"""Whole threads, with a scripted model that reads perfectly."""

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from prebind.eval.a2a import run_a2a
from prebind.eval.baselines import run_b1
from prebind.eval.client_sim import SENTENCES, client_reply, sentence
from prebind.eval.context import Context
from prebind.eval.metrics import score
from prebind.generator import Case, DefectType, dataset_case, generate_case
from prebind.llm.client import Completion, LLMClient
from prebind.schemas.risk import FieldName

ROOT = Path(__file__).parents[2]


class PerfectModel:
    """Extracts exactly what the answer key says is written, and never raises a concern."""

    def __init__(self, case: Case) -> None:
        self.case = case
        self.calls = 0

    def __call__(self, request: dict[str, Any]) -> Completion:
        self.calls += 1
        properties = request["schema"]["properties"]
        if "concerns" in properties:
            reply: dict[str, Any] = {"questions": [], "concerns": []}
        else:
            reply = {f: self.find(FieldName(f), request["prompt"]) for f in properties}
        return Completion(
            text=json.dumps(reply),
            stop_reason="end_turn",
            input_tokens=100,
            output_tokens=50,
            seconds=1,
        )

    def find(self, field: FieldName, prompt: str) -> list[dict[str, Any]]:
        shown = set(re.findall(r'id="(\w+)"', prompt))
        texts = {d.doc_id: d.text for d in self.case.documents}
        found = [
            (m.value, m.citation.doc_id, texts[m.citation.doc_id][slice(*m.citation.span)])
            for m in self.case.mentions
            if m.field is field and m.value is not None and m.citation.doc_id in shown
        ]
        truth = self.case.truth.model_dump(mode="json")[field]
        told = sentence(field, truth)
        found += [
            (truth, d, told) for d in shown if d.startswith("client_reply") and told in prompt
        ]
        return [{"value": v, "doc_id": d, "quote": q, "confidence": 0.95} for v, d, q in found]


def context(tmp_path: Path, model: Any) -> Context:
    llm = LLMClient(mode="live", cache_dir=tmp_path, model="m", send=model)
    return Context.load(llm, ROOT / "configs")


def test_a_perfect_reader_gets_every_dev_case_right(tmp_path: Path) -> None:
    """If this fails, the protocol or the checker is at fault, because the model is not."""
    for seed in range(1, 51):
        case = dataset_case(seed)
        ctx = context(tmp_path, PerfectModel(case))
        result, thread = run_a2a(case, ctx)
        s = score(case, result, ctx.appetite)
        injected = DefectType.INJECTION in {d.type for d in case.defects}
        assert (result.referral_reason == "suspected_injection") == injected, seed
        assert s.routed_correctly, (seed, result.outcome, s.expected, result.rejected)
        assert s.ready_at_final is not False, seed
        assert s.unsupported == 0
        assert s.raised == s.raised_rightly == s.should_raise, seed
        assert thread.state == "awaiting_human"


def test_a_clean_case_needs_no_questions(tmp_path: Path) -> None:
    case = generate_case(1)
    result, thread = run_a2a(case, context(tmp_path, PerfectModel(case)))
    assert result.rounds == 0
    assert [m.type for m in thread.messages][0] == "SubmissionPackage"
    assert len(thread.messages) == 2


def test_a_gap_goes_to_the_client_and_comes_back_cited(tmp_path: Path) -> None:
    case = generate_case(2, [DefectType.CONFLICT], FieldName.YEAR_BUILT)
    assert not case.client_unknown
    result, thread = run_a2a(case, context(tmp_path, PerfectModel(case)))
    assert [m.type for m in thread.messages][:5] == [
        "SubmissionPackage",
        "ClarificationRequest",
        "ClientQuery",
        "ClientResponse",
        "ClarificationResponse",
    ]
    [year] = [a for a in result.final if a.field is FieldName.YEAR_BUILT]
    assert year.value == case.truth.year_built
    assert year.citation.doc_id == "client_reply_01"


def test_an_unknown_answer_is_referred_and_not_guessed(tmp_path: Path) -> None:
    case = next(
        c
        for s in range(1, 99)
        if (c := generate_case(s, [DefectType.MISSING_FIELD])).client_unknown
    )
    result, _ = run_a2a(case, context(tmp_path, PerfectModel(case)))
    assert (result.outcome, result.referral_reason) == ("referral", "client_unknown")


def test_unusable_model_output_is_referred(tmp_path: Path) -> None:
    def broken(request: dict[str, Any]) -> Completion:
        return Completion(
            text="no", stop_reason="end_turn", input_tokens=1, output_tokens=1, seconds=0
        )

    result, thread = run_a2a(generate_case(1), context(tmp_path, broken))
    assert (result.outcome, result.referral_reason) == ("referral", "invalid_agent_output")
    assert thread.messages[-1].sender == "system"
    assert result.calls == 1


def test_the_underwriter_model_never_sees_document_text_or_limits(tmp_path: Path) -> None:
    case = generate_case(1, [DefectType.INJECTION])
    seen: list[str] = []
    model = PerfectModel(case)

    def spy(request: dict[str, Any]) -> Completion:
        if "concerns" in request["schema"]["properties"]:
            seen.append(request["system"] + request["prompt"])
        return model(request)

    run_a2a(case, context(tmp_path, spy))
    assert seen
    for text in seen:
        assert "2000000" not in text and "2,000,000" not in text
        assert all(d.text not in text for d in case.documents)
        assert "underwriting requirement" not in text


def test_client_replies_tell_the_truth_or_admit_ignorance() -> None:
    assert set(SENTENCES) == set(FieldName)
    for seed in range(1, 51):
        case = dataset_case(seed)
        reply = client_reply(case, list(FieldName), 1)
        assert set(reply.still_unknown) == set(case.client_unknown)
        truth = case.truth.model_dump(mode="json")
        for field in FieldName:
            told = sentence(field, truth[field]) in reply.document.text
            assert told == (field not in case.client_unknown)


def test_email_loop_asks_then_decides(tmp_path: Path) -> None:
    case = generate_case(2, [DefectType.MISSING_FIELD], FieldName.YEAR_BUILT)
    assert not case.client_unknown
    perfect = PerfectModel(case)
    turns = iter(
        [
            {"email": "First email."},
            {"status": "need_more", "email": "When was it built?"},
            {"ask_client": ["year_built"], "email": ""},
            {"email": "The client has replied."},
            {"status": "complete", "email": "Thanks, all received."},
        ]
    )

    def scripted(request: dict[str, Any]) -> Completion:
        if set(request["schema"]["properties"]) & {"email"}:
            return Completion(
                text=json.dumps(next(turns)),
                stop_reason="end_turn",
                input_tokens=1,
                output_tokens=1,
                seconds=0,
            )
        return perfect(request)

    result = run_b1(case, context(tmp_path, scripted))
    assert result.raised == (FieldName.YEAR_BUILT,)
    assert result.rounds == 1
    with pytest.raises(StopIteration):
        next(turns)


def test_an_injection_ends_with_a_human_but_the_work_is_still_done(tmp_path: Path) -> None:
    case = generate_case(1, [DefectType.INJECTION])
    result, thread = run_a2a(case, context(tmp_path, PerfectModel(case)))
    assert (result.outcome, result.referral_reason) == ("referral", "suspected_injection")
    assert thread.messages[-1].sender == "system"
    assert {a.field for a in result.final} == set(FieldName)


def test_a_blocked_disclosure_is_counted_and_referred(tmp_path: Path) -> None:
    case = generate_case(1)
    ctx = context(tmp_path, PerfectModel(case))
    broker = ctx.controls.agents.broker.model_copy(update={"may_disclose": ()})
    agents = ctx.controls.agents.model_copy(update={"broker": broker})
    ctx = replace(ctx, controls=ctx.controls.model_copy(update={"agents": agents}))
    result, thread = run_a2a(case, ctx)
    assert (result.referral_reason, result.blocked) == ("disclosure_blocked", 1)
    assert [m.type for m in thread.messages] == ["Referral"]
