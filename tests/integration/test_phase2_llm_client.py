"""Phase 2 acceptance test for rule 6. Function names are provisional."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.phase(2)


def test_replay_miss_is_an_error_and_never_calls_the_api(tmp_path: Path) -> None:
    from prebind.llm.client import LLMClient, ReplayMiss

    client = LLMClient(mode="replay", cache_dir=tmp_path, model="test-model")
    with pytest.raises(ReplayMiss):  # a network attempt would raise RuntimeError (see conftest)
        client.complete(system="s", prompt="never recorded")
