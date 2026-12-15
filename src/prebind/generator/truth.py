"""Samples the true risk. Weights are invented, chosen so roughly half fit the toy appetite."""

import json
from datetime import date, timedelta
from random import Random
from typing import Any

from pydantic import JsonValue

from prebind.generator.case import SUBMITTED_ON
from prebind.schemas.risk import (
    Construction,
    FieldName,
    Occupancy,
    PastClaim,
    PolicyPeriod,
    Risk,
    SecurityMeasure,
)

# Invented words, and a postcode area that is not in use, so nothing points at a real business.
# Names say nothing about the trade, or a "missing" occupancy could be read off the name.
NAMES = ["Quillfern", "Obermere", "Tarnwick Vale", "Pellbrook", "Zephyrdene", "Harrowmint"]
SUFFIXES = ["Trading Ltd", "Enterprises Ltd", "Group Ltd", "Ventures Ltd", "& Sons Ltd"]
STREETS = ["Fennimore Lane", "Copperwell Road", "Larkspindle Street", "Old Thimble Way"]
TOWNS = ["Brackenhythe", "Nether Quorling", "Westermoss", "Dunsparrow"]
CAUSES = ["theft", "burst pipe", "storm damage", "accidental damage", "small fire", "vandalism"]

# 2012 is the latest so a year built can never be confused with a claim, survey or policy date.
EARLIEST_YEAR, LATEST_YEAR = 1860, 2012


def sample_risk(rng: Random) -> Risk:
    band = rng.choices([(10, 100), (100, 200), (200, 400), (401, 800)], [50, 25, 17, 8])[0]
    measures = {m for m in SecurityMeasure if rng.random() < 0.35}
    if rng.random() < 0.9:
        measures.add(SecurityMeasure.INTRUDER_ALARM)
    start = rng.choice([date(2026, m, d) for m in (2, 3, 4) for d in (1, 15)])
    old = rng.random() < 0.05
    return Risk(
        insured_name=f"{rng.choice(NAMES)} {rng.choice(SUFFIXES)}",
        occupancy=rng.choices(list(Occupancy), [17] * 5 + [4, 4, 4, 3])[0],
        address=f"{rng.randint(1, 299)} {rng.choice(STREETS)}, {rng.choice(TOWNS)}, "
        f"ZZ{rng.randint(1, 20)} {rng.randint(1, 9)}{rng.choice('ABDEFG')}{rng.choice('LNPQRS')}",
        construction=rng.choices(list(Construction), [50, 20, 20, 5, 5])[0],
        year_built=rng.randint(EARLIEST_YEAR, 1899) if old else rng.randint(1900, LATEST_YEAR),
        sum_insured=rng.randint(*band) * 5_000,
        sprinklers=rng.random() < 0.4,
        security_measures=tuple(measures),
        claims_history=tuple(
            sample_claim(rng) for _ in range(rng.choices(range(5), [50, 25, 15, 7, 3])[0])
        ),
        requested_period=PolicyPeriod(
            start=start, end=_months_later(start, rng.choice([6, 12, 12, 12]))
        ),
    )


def sample_claim(rng: Random) -> PastClaim:
    return PastClaim(
        claimed_on=SUBMITTED_ON - timedelta(days=rng.randint(60, 1_800)),
        cause=rng.choice(CAUSES),
        amount=rng.randint(10, 500) * 50,
    )


def _months_later(start: date, months: int) -> date:
    """The last day of cover. Only used with starts on the 1st or 15th, which every month has."""
    month = start.month - 1 + months
    return date(start.year + month // 12, month % 12 + 1, start.day) - timedelta(days=1)


def json_values(risk: Risk) -> dict[FieldName, JsonValue]:
    return {FieldName(k): v for k, v in risk.model_dump(mode="json").items()}


def different_value(field: FieldName, truth: Risk, rng: Random) -> JsonValue:
    """A believable wrong value for `field`, valid for its type and different from the truth."""
    now = json_values(truth)[field]
    new: Any
    match field:
        case FieldName.OCCUPANCY:
            new = rng.choice([o.value for o in Occupancy if o != truth.occupancy])
        case FieldName.ADDRESS:
            number, rest = truth.address.split(" ", 1)
            new = f"{int(number) + rng.choice([2, 10, 100])} {rest}"
        case FieldName.CONSTRUCTION:
            new = rng.choice([c.value for c in Construction if c != truth.construction])
        case FieldName.YEAR_BUILT:
            shift = rng.randint(3, 25)
            later = truth.year_built + shift
            new = later if later <= LATEST_YEAR else truth.year_built - shift
        case FieldName.SUM_INSURED:
            # whole steps of 5,000, as in the truth
            new = (
                max(1, round(truth.sum_insured / 5_000 * rng.choice([0.6, 0.8, 1.25, 1.5]))) * 5_000
            )
        case FieldName.SPRINKLERS:
            new = not truth.sprinklers
        case FieldName.SECURITY_MEASURES:
            new = sorted(set(truth.security_measures) ^ {rng.choice(list(SecurityMeasure))})
        case FieldName.CLAIMS_HISTORY:
            claims = truth.claims_history[:-1] or (
                () if truth.claims_history else (sample_claim(rng),)
            )
            new = [c.model_dump(mode="json") for c in claims]
        case FieldName.REQUESTED_PERIOD:
            start = truth.requested_period.start
            months = 12 if (truth.requested_period.end - start).days < 200 else 6
            new = {"start": start.isoformat(), "end": _months_later(start, months).isoformat()}
        case _:
            raise ValueError(f"no alternative value for {field}")
    # Back through Risk, so the value is checked and written in the same form as the truth.
    changed = Risk.model_validate_json(json.dumps(json_values(truth) | {field: new}))
    value = json_values(changed)[field]
    assert value != now
    return value
