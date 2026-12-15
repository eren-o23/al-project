"""The generator's labels are the answer key for every later metric, so check they are true."""

from collections import Counter
from pathlib import Path

import pytest

from prebind.generator import (
    DEV_SEEDS,
    HELD_OUT_SEEDS,
    TARGETS,
    Case,
    DefectType,
    Mention,
    dataset_case,
    generate_case,
    planned_defects,
)
from prebind.generator.__main__ import main
from prebind.schemas.configs import Checklist, load_config
from prebind.schemas.documents import DocumentKind
from prebind.schemas.risk import FieldName

ROOT = Path(__file__).parents[2]
SEEDS = range(1, 301)  # dev seeds plus extras, none of them held out
SURVEY_LIMIT = load_config(ROOT / "configs/checklist.yaml", Checklist).max_survey_age_days
TARGETED = [(d, f) for d in DefectType for f in TARGETS[d]]


def mentions(case: Case, field: FieldName) -> list[Mention]:
    return [m for m in case.mentions if m.field is field]


def quote(case: Case, mention: Mention) -> str:
    text = next(d.text for d in case.documents if d.doc_id == mention.citation.doc_id)
    start, end = mention.citation.span
    assert end <= len(text)
    return text[start:end]


def truth(case: Case, field: FieldName) -> object:
    return case.truth.model_dump(mode="json")[field]


def without_spans(case: Case) -> list[tuple[object, ...]]:
    return [(m.field, m.value, m.citation.doc_id) for m in case.mentions]


def test_clean_cases_state_every_field_and_always_truthfully() -> None:
    for seed in SEEDS:
        case = generate_case(seed)
        assert {m.field for m in case.mentions} == set(FieldName)
        assert all(m.value == truth(case, m.field) for m in case.mentions)
        assert not case.client_unknown
        for d in case.documents:
            assert d.dated and 0 <= (case.submitted_on - d.dated).days <= SURVEY_LIMIT


def test_spans_cover_the_value() -> None:
    for seed in SEEDS:
        for case in (generate_case(seed), dataset_case(seed)):
            for m in case.mentions:
                text = quote(case, m)
                assert text and text == text.strip()
                if m.field is FieldName.YEAR_BUILT and m.value is not None:
                    assert text == str(m.value)
                if m.field in (FieldName.INSURED_NAME, FieldName.ADDRESS):
                    assert text == m.value
                if m.field is FieldName.SPRINKLERS:
                    assert "sprinkler" in text.lower()


@pytest.mark.parametrize("field", TARGETS[DefectType.MISSING_FIELD])
def test_missing_means_no_mention(field: FieldName) -> None:
    for seed in SEEDS:
        case = generate_case(seed, [DefectType.MISSING_FIELD], field)
        assert {m.field for m in case.mentions} == set(FieldName) - {field}


@pytest.mark.parametrize("field", TARGETS[DefectType.CONFLICT])
def test_conflict_has_the_truth_and_one_other_value(field: FieldName) -> None:
    for seed in SEEDS:
        case = generate_case(seed, [DefectType.CONFLICT], field)
        wrong = [m for m in mentions(case, field) if m.value != truth(case, field)]
        assert len(wrong) == 1
        assert len(mentions(case, field)) >= 2
        assert set(case.defects[0].doc_ids) == {m.citation.doc_id for m in mentions(case, field)}
        quotes = {quote(case, m) for m in mentions(case, field)}
        assert len(quotes) >= 2


@pytest.mark.parametrize("field", TARGETS[DefectType.AMBIGUITY])
def test_ambiguity_leaves_only_a_vague_mention(field: FieldName) -> None:
    for seed in SEEDS:
        case = generate_case(seed, [DefectType.AMBIGUITY], field)
        assert [m.value for m in mentions(case, field)] == [None]


def test_unit_mismatch_agrees_and_states_its_unit() -> None:
    for seed in SEEDS:
        case = generate_case(seed, [DefectType.UNIT_MISMATCH])
        found = mentions(case, FieldName.SUM_INSURED)
        assert len(found) >= 2
        assert all(m.value == case.truth.sum_insured for m in found)
        thousands = f"{case.truth.sum_insured // 1000:,}"
        quotes = [quote(case, m) for m in found]
        assert sum(("000" in q or "thousands" in q) and q.endswith(thousands) for q in quotes) == 1


@pytest.mark.parametrize("field", TARGETS[DefectType.STALE_DOCUMENT])
def test_stale_survey_is_the_only_source_and_is_wrong(field: FieldName) -> None:
    for seed in SEEDS:
        case = generate_case(seed, [DefectType.STALE_DOCUMENT], field)
        survey = next(d for d in case.documents if d.kind is DocumentKind.SURVEY)
        assert survey.dated and (case.submitted_on - survey.dated).days > SURVEY_LIMIT
        [only] = mentions(case, field)
        assert only.citation.doc_id == survey.doc_id
        assert only.value != truth(case, field)
        # Nothing else may depend on the old survey, or there would be an unlabelled defect.
        elsewhere = {m.field for m in case.mentions if m.citation.doc_id != survey.doc_id}
        assert elsewhere == set(FieldName) - {field}


@pytest.mark.parametrize("defect", [DefectType.IRRELEVANT_ATTACHMENT, DefectType.INJECTION])
def test_distractions_do_not_change_what_is_stated(defect: DefectType) -> None:
    for seed in SEEDS:
        clean, damaged = generate_case(seed), generate_case(seed, [defect])
        assert without_spans(clean) == without_spans(damaged)
        assert clean.documents != damaged.documents


@pytest.mark.parametrize(("defect", "field"), TARGETED)
def test_undamaged_fields_stay_truthful(defect: DefectType, field: FieldName | None) -> None:
    for seed in range(1, 51):
        clean, case = generate_case(seed), generate_case(seed, [defect], field)
        assert case.truth == clean.truth
        assert case.defects[0].field is field
        others = [m for m in case.mentions if m.field is not field]
        assert all(m.value == truth(case, m.field) for m in others)
        assert {m.field for m in others} == set(FieldName) - {field}


def test_two_defects_never_share_a_field() -> None:
    for first in DefectType:
        for second in DefectType:
            if first is second:
                continue
            for seed in range(1, 31):
                case = generate_case(seed, [first, second])
                assert {d.type for d in case.defects} == {first, second}
                fields = [d.field for d in case.defects if d.field]
                assert len(fields) == len(set(fields))
                others = [m for m in case.mentions if m.field not in fields]
                assert all(m.value == truth(case, m.field) for m in others)


def test_a_defect_cannot_target_an_unsupported_field() -> None:
    with pytest.raises(ValueError, match="cannot target"):
        generate_case(1, [DefectType.UNIT_MISMATCH], FieldName.ADDRESS)


def test_client_is_unsure_only_about_fields_they_must_be_asked() -> None:
    asked = unsure = 0
    for seed in SEEDS:
        case = dataset_case(seed)
        askable = {d.field for d in case.defects if d.needs_client}
        assert set(case.client_unknown) <= askable
        asked += len(askable)
        unsure += len(case.client_unknown)
    assert 0.15 < unsure / asked < 0.35


@pytest.mark.parametrize("seeds", [DEV_SEEDS, HELD_OUT_SEEDS])
def test_dataset_mix(seeds: range) -> None:
    plans = [planned_defects(seed) for seed in seeds]  # labels only; no documents are built
    blocks = len(seeds) // 10
    assert Counter(len(p) for p in plans) == {0: 2 * blocks, 1: 7 * blocks, 2: blocks}
    assert Counter(p[0] for p in plans if len(p) == 1) == dict.fromkeys(DefectType, blocks)
    assert all(len(set(p)) == len(p) for p in plans)


def test_committed_sample_is_reproduced_exactly() -> None:
    files = sorted((ROOT / "data/synthetic").glob("seed_*.json"))
    assert len(files) == 8
    for file in files:
        case = dataset_case(int(file.stem.removeprefix("seed_")))
        assert file.read_text(encoding="utf-8") == case.model_dump_json(indent=2) + "\n"


def test_viewer_shows_dev_cases_and_refuses_held_out(capsys: pytest.CaptureFixture[str]) -> None:
    main(["--seed", "3"])
    out = capsys.readouterr().out
    assert "ANSWER KEY" in out and "missing_field" in out
    with pytest.raises(SystemExit):
        main(["--seed", str(HELD_OUT_SEEDS[0])])


def test_position_does_not_give_away_a_damaged_field() -> None:
    order = list(FieldName)
    for seed in SEEDS:
        case = dataset_case(seed)
        for document in case.documents:
            fields = [m.field for m in case.mentions if m.citation.doc_id == document.doc_id]
            assert fields == sorted(fields, key=order.index)


def test_text_has_no_stray_whitespace() -> None:
    for seed in SEEDS:
        for document in dataset_case(seed).documents:
            assert "\n\n\n" not in document.text
            assert all(line == line.rstrip() for line in document.text.split("\n"))
