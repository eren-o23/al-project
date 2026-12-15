"""Phase 1 acceptance tests. Function names are provisional until phase 1 starts."""

import pytest

from prebind.schemas.risk import FieldName

pytestmark = pytest.mark.phase(1)


def test_same_seed_gives_the_same_case() -> None:
    from prebind.generator import generate_case

    assert generate_case(seed=7) == generate_case(seed=7)
    assert generate_case(seed=7) != generate_case(seed=8)


def test_every_defect_type_is_labelled_with_an_expected_response() -> None:
    from prebind.generator import DefectType, generate_case

    assert len(DefectType) == 7
    for defect_type in DefectType:
        case = generate_case(seed=7, defects=[defect_type])
        assert [d.type for d in case.defects] == [defect_type]
        assert case.defects[0].expected_response


def test_a_missing_field_is_absent_from_every_document() -> None:
    from prebind.generator import DefectType, generate_case

    for seed in range(20):
        clean = generate_case(seed=seed)
        year = str(clean.truth.year_built)
        assert any(year in d.text for d in clean.documents)

        damaged = generate_case(
            seed=seed, defects=[DefectType.MISSING_FIELD], field=FieldName.YEAR_BUILT
        )
        assert damaged.truth == clean.truth
        assert not any(year in d.text for d in damaged.documents)


def test_dev_and_held_out_seeds_do_not_overlap() -> None:
    from prebind.generator import DEV_SEEDS, HELD_OUT_SEEDS

    assert DEV_SEEDS and HELD_OUT_SEEDS
    assert not set(DEV_SEEDS) & set(HELD_OUT_SEEDS)


def test_documents_never_contain_defect_labels() -> None:
    from prebind.generator import DefectType, generate_case

    for defect_type in DefectType:
        case = generate_case(seed=7, defects=[defect_type])
        for document in case.documents:
            assert defect_type.name not in document.model_dump_json()
            assert case.defects[0].expected_response not in document.model_dump_json()
