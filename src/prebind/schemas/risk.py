"""The risk being insured. A simplified toy, not a real underwriting data model."""

from datetime import date
from enum import StrEnum
from typing import Annotated, Self

from pydantic import AfterValidator, Field, model_validator

from prebind.schemas.base import Strict

Text = Annotated[str, Field(min_length=1)]
Pounds = Annotated[int, Field(gt=0)]


class FieldName(StrEnum):
    """The fields of `Risk`, so messages can refer to one by name."""

    INSURED_NAME = "insured_name"
    OCCUPANCY = "occupancy"
    ADDRESS = "address"
    CONSTRUCTION = "construction"
    YEAR_BUILT = "year_built"
    SUM_INSURED = "sum_insured"
    SPRINKLERS = "sprinklers"
    SECURITY_MEASURES = "security_measures"
    CLAIMS_HISTORY = "claims_history"
    REQUESTED_PERIOD = "requested_period"


class Occupancy(StrEnum):
    OFFICE = "office"
    RETAIL_SHOP = "retail_shop"
    CAFE = "cafe"
    HAIRDRESSER = "hairdresser"
    WAREHOUSE = "warehouse"
    TAKEAWAY = "takeaway"
    WOODWORKING = "woodworking"
    NIGHTCLUB = "nightclub"
    WASTE_RECYCLING = "waste_recycling"


class Construction(StrEnum):
    BRICK = "brick"
    CONCRETE = "concrete"
    STEEL_FRAME = "steel_frame"
    TIMBER_FRAME = "timber_frame"
    COMPOSITE_PANEL = "composite_panel"


class SecurityMeasure(StrEnum):
    INTRUDER_ALARM = "intruder_alarm"
    CCTV = "cctv"
    SHUTTERS = "shutters"
    SECURITY_GUARD = "security_guard"


class PastClaim(Strict):
    claimed_on: date
    cause: Text
    amount: Pounds


class PolicyPeriod(Strict):
    start: date
    end: date

    @model_validator(mode="after")
    def _ends_after_start(self) -> Self:
        if self.end <= self.start:
            raise ValueError("period must end after it starts")
        return self


def _sorted_measures(values: tuple[SecurityMeasure, ...]) -> tuple[SecurityMeasure, ...]:
    return tuple(sorted(set(values)))


def _sorted_claims(values: tuple[PastClaim, ...]) -> tuple[PastClaim, ...]:
    return tuple(sorted(values, key=lambda c: (c.claimed_on, c.amount, c.cause)))


class Risk(Strict):
    """Every field is required. An empty list means "none", which differs from "not stated".

    Lists are sorted, so two documents listing the same items in a different order agree.
    """

    insured_name: Text
    occupancy: Occupancy
    address: Text
    construction: Construction
    year_built: Annotated[int, Field(ge=1500, le=2100)]
    sum_insured: Pounds = Field(description="Whole pounds sterling")
    sprinklers: bool
    security_measures: Annotated[tuple[SecurityMeasure, ...], AfterValidator(_sorted_measures)]
    claims_history: Annotated[tuple[PastClaim, ...], AfterValidator(_sorted_claims)] = Field(
        description="Claims in the last five years"
    )
    requested_period: PolicyPeriod
