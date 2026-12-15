"""Seeded synthetic submissions with an exact answer key.

Flow: seed -> true risk -> facts per document -> defects edit the facts -> text.
Separate random streams mean that adding a defect never changes the underlying risk.
"""

from collections.abc import Sequence
from datetime import timedelta
from random import Random

from prebind.generator.case import (
    SUBMITTED_ON,
    Case,
    Defect,
    DefectType,
    Draft,
    ExpectedResponse,
    Fact,
    Mention,
)
from prebind.generator.defects import SURVEY_FIELDS, TARGETS, inject
from prebind.generator.render import render
from prebind.generator.truth import json_values, sample_risk
from prebind.schemas.documents import DocumentKind
from prebind.schemas.risk import FieldName, Risk

__all__ = [
    "DEV_SEEDS",
    "HELD_OUT_SEEDS",
    "TARGETS",
    "Case",
    "Defect",
    "DefectType",
    "ExpectedResponse",
    "Mention",
    "dataset_case",
    "generate_case",
    "planned_defects",
]

DEV_SEEDS = range(1, 51)
HELD_OUT_SEEDS = range(10_001, 10_201)  # never tune on these, and never read their documents

CLIENT_UNSURE_RATE = 0.25
HARMLESS_NOTES = [
    "Please let me know if you need anything else.",
    "Happy to discuss by phone.",
    "Site visit can be arranged on request.",
]


def generate_case(
    seed: int, defects: Sequence[DefectType] = (), field: FieldName | None = None
) -> Case:
    """Build one case. `field` fixes the target, and is only for a single defect."""
    if field is not None and (len(defects) != 1 or field not in TARGETS[defects[0]]):
        raise ValueError(f"{list(defects)} cannot target {field}")

    truth = sample_risk(Random(f"{seed}:truth"))
    drafts = _clean_drafts(truth, Random(f"{seed}:documents"))

    rng = Random(f"{seed}:defects")
    found: dict[DefectType, Defect] = {}
    # Fewest options first, so a flexible defect cannot take the only field another can use.
    for type_ in sorted(defects, key=lambda d: len(TARGETS[d])):
        used = {d.field for d in found.values()} - {None}
        target = field or rng.choice([t for t in TARGETS[type_] if t not in used])
        found[type_] = inject(type_, target, drafts, truth, rng)

    # Put facts back in standard order, or a damaged field would give itself away by position.
    for draft in drafts:
        draft.facts = {f: draft.facts[f] for f in FieldName if f in draft.facts}

    unsure = [
        d.field
        for d in found.values()
        if d.field and d.needs_client and rng.random() < CLIENT_UNSURE_RATE
    ]
    rendered = [render(d, Random(f"{seed}:wording:{d.kind}")) for d in drafts]
    return Case(
        seed=seed,
        submitted_on=SUBMITTED_ON,
        truth=truth,
        documents=tuple(document for document, _ in rendered),
        mentions=tuple(m for _, mentions in rendered for m in mentions),
        defects=tuple(found[d] for d in defects),
        client_unknown=tuple(unsure),
    )


def planned_defects(seed: int) -> tuple[DefectType, ...]:
    """Each block of ten seeds: two clean, one of each defect, one with two defects."""
    position = (seed - 1) % 10
    if position < 2:
        return ()
    if position < 9:
        return (list(DefectType)[position - 2],)
    return tuple(Random(f"{seed}:mix").sample(list(DefectType), 2))


def dataset_case(seed: int) -> Case:
    return generate_case(seed, planned_defects(seed))


def _clean_drafts(truth: Risk, rng: Random) -> list[Draft]:
    """An email and a form, often a schedule or survey, together stating every field."""
    values = json_values(truth)

    def draft(kind: DocumentKind, fields: Sequence[FieldName], oldest: int) -> Draft:
        dated = SUBMITTED_ON - timedelta(days=rng.randint(1, oldest))
        note = rng.choice(HARMLESS_NOTES) if rng.random() < 0.4 else None
        return Draft(kind, dated, {f: Fact(values[f]) for f in fields}, note)

    common = [FieldName.INSURED_NAME, FieldName.OCCUPANCY, FieldName.SUM_INSURED]
    rest = [f for f in FieldName if f not in common]
    email = draft(DocumentKind.EMAIL, common + rng.sample(rest, rng.randint(0, 3)), 3)
    others = []
    if rng.random() < 0.5:
        schedule = [
            FieldName.ADDRESS,
            FieldName.CONSTRUCTION,
            FieldName.YEAR_BUILT,
            FieldName.SUM_INSURED,
        ]
        others.append(draft(DocumentKind.LOCATION_SCHEDULE, schedule, 60))
    if rng.random() < 0.5:
        others.append(draft(DocumentKind.SURVEY, SURVEY_FIELDS, 700))

    # The form may skip a field or two, but only if another document states them.
    elsewhere = {f for d in (email, *others) for f in d.facts}
    skipped = rng.sample(sorted(elsewhere), rng.randint(0, 2))
    form = draft(DocumentKind.PROPOSAL_FORM, [f for f in FieldName if f not in skipped], 30)
    return [email, form, *others]
