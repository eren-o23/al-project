"""Models for the YAML files in `configs/`. A bad config fails at load time, not mid-thread."""

from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import Field, model_validator

from prebind.schemas.base import Strict
from prebind.schemas.messages import MESSAGE_SENDERS, ReferralReason
from prebind.schemas.risk import Construction, FieldName, Occupancy, Pounds, SecurityMeasure


class Appetite(Strict):
    accepted_occupancies: Annotated[tuple[Occupancy, ...], Field(min_length=1)]
    accepted_construction: Annotated[tuple[Construction, ...], Field(min_length=1)]
    max_sum_insured: Pounds
    min_year_built: int
    required_security: tuple[SecurityMeasure, ...]
    sprinklers_required_above: Pounds
    max_claims: Annotated[int, Field(ge=0)]
    max_claims_total: Annotated[int, Field(ge=0)]


class Checklist(Strict):
    class_of_business: Literal["small_commercial_property"]
    required_fields: Annotated[tuple[FieldName, ...], Field(min_length=1)]
    max_survey_age_days: Annotated[int, Field(gt=0)]


class AgentControls(Strict):
    may_send: tuple[str, ...]
    may_disclose: tuple[FieldName, ...]


class Agents(Strict):
    broker: AgentControls
    underwriter: AgentControls


class Controls(Strict):
    max_rounds: Annotated[int, Field(ge=1)]
    min_confidence: Annotated[float, Field(ge=0, le=1)]
    agents: Agents
    force_referral_reasons: tuple[ReferralReason, ...]

    @model_validator(mode="after")
    def _permissions_stay_within_the_protocol(self) -> Self:
        for name, agent in (
            ("broker", self.agents.broker),
            ("underwriter", self.agents.underwriter),
        ):
            for type_ in agent.may_send:
                if name not in MESSAGE_SENDERS.get(type_, frozenset()):
                    raise ValueError(f"{name} can never send {type_}")
        return self


def load_config[T: Strict](path: Path, model: type[T]) -> T:
    return model.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
