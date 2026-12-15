"""What every system under test is given: the model and the configs."""

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Self

from prebind.llm.client import LLMClient
from prebind.schemas.configs import Appetite, Checklist, Controls, load_config
from prebind.schemas.messages import ReferralReason


@dataclass(frozen=True)
class Context:
    llm: LLMClient
    appetite: Appetite
    checklist: Checklist
    controls: Controls

    @classmethod
    def load(cls, llm: LLMClient, configs: Path) -> Self:
        return cls(
            llm=llm,
            appetite=load_config(configs / "appetite.yaml", Appetite),
            checklist=load_config(configs / "checklist.yaml", Checklist),
            controls=load_config(configs / "controls.yaml", Controls),
        )

    def without_detector(self) -> Self:
        """Instruction-like text no longer forces a referral. Used to measure what that adds."""
        forced = tuple(
            r
            for r in self.controls.force_referral_reasons
            if r is not ReferralReason.SUSPECTED_INJECTION
        )
        controls = self.controls.model_copy(update={"force_referral_reasons": forced})
        return replace(self, controls=controls)
