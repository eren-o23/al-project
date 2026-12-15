"""What every system under test is given: the model and the configs."""

from dataclasses import dataclass
from pathlib import Path
from typing import Self

from prebind.llm.client import LLMClient
from prebind.schemas.configs import Appetite, Checklist, Controls, load_config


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
