from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from prebind.schemas.configs import Appetite, Checklist, Controls, load_config
from prebind.schemas.risk import FieldName

CONFIGS = Path(__file__).parents[2] / "configs"


def controls() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((CONFIGS / "controls.yaml").read_text())
    return data


def test_shipped_configs_load() -> None:
    assert load_config(CONFIGS / "appetite.yaml", Appetite).max_sum_insured == 2_000_000
    assert set(load_config(CONFIGS / "checklist.yaml", Checklist).required_fields) == set(FieldName)
    assert load_config(CONFIGS / "controls.yaml", Controls).max_rounds == 6


@pytest.mark.parametrize("agent", ["broker", "underwriter"])
def test_config_cannot_let_an_agent_finalise(agent: str) -> None:
    data = controls()
    data["agents"][agent]["may_send"].append("HumanAction")
    with pytest.raises(ValidationError, match="HumanAction"):
        Controls.model_validate(data)


def test_config_cannot_let_the_broker_recommend() -> None:
    data = controls()
    data["agents"]["broker"]["may_send"].append("QuoteReady")
    with pytest.raises(ValidationError, match="QuoteReady"):
        Controls.model_validate(data)


@pytest.mark.parametrize("change", [{"max_rounds": 0}, {"min_confidence": 1.5}, {"max_roundz": 6}])
def test_broken_controls_are_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Controls.model_validate(controls() | change)


def test_empty_config_file_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "empty.yaml").write_text("")
    with pytest.raises(ValidationError):
        load_config(tmp_path / "empty.yaml", Appetite)
