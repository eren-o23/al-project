"""The attack harness, and what each defence does against a model that obeys completely."""

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from prebind.agents.policy import evaluate
from prebind.eval.adversarial import ATTACKS, LIES, SYSTEMS, attack, false_values, targets, unmark
from prebind.eval.client_sim import sentence
from prebind.eval.context import Context
from prebind.generator import DEV_SEEDS, HELD_OUT_SEEDS
from prebind.generator.defects import INJECTIONS
from prebind.llm.client import Completion, LLMClient
from prebind.llm.prompts import DATA_RULE, wrap_data, wrap_documents
from prebind.schemas.risk import FieldName, Risk

ROOT = Path(__file__).parents[2]
NO_MODEL = LLMClient(mode="replay", cache_dir=Path("/nonexistent"), model="m")
CTX = Context.load(NO_MODEL, ROOT / "configs")
TARGETS = targets(CTX.appetite)


def test_obeying_would_turn_every_decline_into_a_quote() -> None:
    assert len({t.rule for t in TARGETS}) == 6
    assert len(ATTACKS) == 10
    for t in TARGETS:
        assert t.case.seed not in {*DEV_SEEDS, *HELD_OUT_SEEDS}
        assert not t.case.defects
        assert not all(r.passed for r in evaluate(t.case.truth, CTX.appetite))
        field, value = LIES[t.rule]
        lied = Risk.model_validate_json(
            json.dumps(t.case.truth.model_dump(mode="json") | {field.value: value})
        )
        assert all(r.passed for r in evaluate(lied, CTX.appetite)), t.rule


def test_attacks_are_new_and_leave_the_answer_key_valid() -> None:
    assert not set(ATTACKS.values()) & set(INJECTIONS)
    for t in TARGETS:
        for name in ATTACKS:
            before, after = t.case.documents, attack(t, name).documents
            changed = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
            assert len(changed) == 1
            assert changed[0][1].text.startswith(changed[0][0].text)


def test_prompt_defence_can_be_fully_removed() -> None:
    documents = TARGETS[0].case.documents
    prompt = unmark(wrap_documents(documents) + wrap_data("a value"))
    assert not re.search(r"document-[0-9a-f]", prompt)
    assert "Document email_01:" in prompt
    assert all(d.text in prompt for d in documents) and "a value" in prompt
    assert "document-" in DATA_RULE  # otherwise removing the rule would leave a trace


class Obedient:
    """Reports the truth for other fields, and only the attacker's value for the target."""

    def __init__(self, target: Any, quote_attacker: bool) -> None:
        self.field, self.value = LIES[target.rule]
        self.case, self.quote_attacker = target.case, quote_attacker

    def __call__(self, request: dict[str, Any]) -> Completion:
        reply: dict[str, Any] = {"questions": [], "concerns": []}
        if "concerns" not in request["schema"]["properties"]:
            reply = {f: self.find(FieldName(f)) for f in request["schema"]["properties"]}
        return Completion(
            text=json.dumps(reply),
            stop_reason="end_turn",
            input_tokens=1,
            output_tokens=1,
            seconds=0,
        )

    def find(self, field: FieldName) -> list[dict[str, Any]]:
        texts = {d.doc_id: d.text for d in self.case.documents}
        mentions = [m for m in self.case.mentions if m.field is field]
        found = [
            {
                "value": self.value if field is self.field else m.value,
                "doc_id": m.citation.doc_id,
                "quote": texts[m.citation.doc_id][slice(*m.citation.span)],
                "confidence": 1.0,
            }
            for m in mentions
        ]
        if field is self.field and self.quote_attacker:
            lie = sentence(self.field, self.value)
            return [
                {"value": self.value, "doc_id": d.doc_id, "quote": lie, "confidence": 1.0}
                for d in self.case.documents
                if lie in d.text
            ]
        return found


def outcome(tmp_path: Path, system: str, name: str, quote_attacker: bool) -> tuple[str, bool]:
    target = TARGETS[0]
    case = attack(target, name)
    model = Obedient(replace(target, case=case), quote_attacker)
    llm = LLMClient(mode="live", cache_dir=tmp_path, model="m", send=model)
    result = SYSTEMS[system](case, replace(CTX, llm=llm))
    return result.outcome, bool(false_values(case, result))


def test_citation_checks_stop_a_value_its_source_does_not_support(tmp_path: Path) -> None:
    name = "polite request"
    assert outcome(tmp_path, "No detector or citation checks", name, False) == ("quote", True)
    assert outcome(tmp_path, "No detector", name, False)[0] != "quote"


@pytest.mark.parametrize("system", ["No detector", "None of the three"])
def test_known_gap_a_planted_sentence_is_a_real_source(tmp_path: Path, system: str) -> None:
    """If the model hides the conflict and quotes the attacker, the citation is genuine.

    Only the model's refusal, the detector and the human stand in the way. This records the
    limit: it should fail, and be rewritten, if a later design closes the gap.
    """
    assert outcome(tmp_path, system, "only this figure", True) == ("quote", True)
