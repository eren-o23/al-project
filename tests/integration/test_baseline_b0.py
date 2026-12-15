"""The single-pass baseline, with the model replaced by canned replies."""

import json
from pathlib import Path
from typing import Any

from prebind.agents.extraction import extract
from prebind.eval.baselines import run_b0
from prebind.eval.context import Context
from prebind.eval.metrics import expected_outcome
from prebind.generator import Case, DefectType, generate_case
from prebind.llm.client import Completion, LLMClient
from prebind.schemas.risk import FieldName

ROOT = Path(__file__).parents[2]


def canned(case: Case) -> dict[str, list[dict[str, Any]]]:
    """What a perfect extractor would return."""
    texts = {d.doc_id: d.text for d in case.documents}
    found: dict[str, list[dict[str, Any]]] = {f.value: [] for f in FieldName}
    for m in case.mentions:
        if m.value is not None:
            quote = texts[m.citation.doc_id][slice(*m.citation.span)]
            found[m.field].append(
                {"value": m.value, "doc_id": m.citation.doc_id, "quote": quote, "confidence": 0.95}
            )
    return found


def context(tmp_path: Path, text: str) -> Context:
    def send(request: dict[str, Any]) -> Completion:
        return Completion(
            text=text, stop_reason="end_turn", input_tokens=10, output_tokens=5, seconds=0.1
        )

    llm = LLMClient(mode="live", cache_dir=tmp_path, model="m", send=send)
    return Context.load(llm, ROOT / "configs")


def test_extraction_turns_quotes_into_spans(tmp_path: Path) -> None:
    case = generate_case(1)
    ctx = context(tmp_path, json.dumps(canned(case)))
    got, _ = extract(ctx.llm, case.documents)
    assert {(a.field, json.dumps(a.value)) for a in got.assertions} == {
        (m.field, json.dumps(m.value)) for m in case.mentions
    }
    assert got.rejected == ()


def test_extraction_rejects_invented_quotes_and_bad_values(tmp_path: Path) -> None:
    case = generate_case(1)
    found = canned(case)
    found["year_built"] = [
        {"value": 1990, "doc_id": "email_01", "quote": "built in 1990", "confidence": 1},
        {"value": 1990, "doc_id": "nowhere", "quote": "1990", "confidence": 1},
        {"value": "old", "doc_id": "email_01", "quote": "Hi", "confidence": 1},
    ]
    got, _ = extract(context(tmp_path, json.dumps(found)).llm, case.documents)
    assert FieldName.YEAR_BUILT not in {a.field for a in got.assertions}
    assert len(got.rejected) == 3


def test_b0_recommends_when_complete_and_refers_when_not(tmp_path: Path) -> None:
    clean = generate_case(1)
    ctx = context(tmp_path, json.dumps(canned(clean)))
    assert run_b0(clean, ctx).outcome == expected_outcome(clean, ctx.appetite)

    gap = generate_case(1, [DefectType.MISSING_FIELD], FieldName.YEAR_BUILT)
    got = run_b0(gap, context(tmp_path, json.dumps(canned(gap))))
    assert got.outcome == "referral"
    assert got.raised == (FieldName.YEAR_BUILT,)


def test_b0_refers_when_the_reply_is_unusable(tmp_path: Path) -> None:
    got = run_b0(generate_case(1), context(tmp_path, "I cannot help with that."))
    assert (got.outcome, got.referral_reason) == ("referral", "invalid_agent_output")
    assert got.input_tokens == 10  # failures still cost money
