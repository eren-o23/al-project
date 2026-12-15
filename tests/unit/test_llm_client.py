from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from prebind.llm.client import BadReply, BudgetExceeded, Completion, LLMClient, ReplayMiss


class Answer(BaseModel):
    year: int


def reply(text: str = '{"year": 1987}', stop_reason: str = "end_turn") -> Completion:
    return Completion(
        text=text, stop_reason=stop_reason, input_tokens=1_000, output_tokens=500, seconds=1.5
    )


class FakeApi:
    def __init__(self, completion: Completion) -> None:
        self.completion = completion
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: dict[str, Any]) -> Completion:
        self.requests.append(request)
        return self.completion


def make(tmp_path: Path, api: FakeApi | None = None, **kwargs: Any) -> LLMClient:
    options: dict[str, Any] = {"mode": "record", "model": "m", "price_in": 1.0, "price_out": 2.0}
    return LLMClient(cache_dir=tmp_path, send=api, **(options | kwargs))


def test_record_then_replay_gives_the_same_reply_without_the_api(tmp_path: Path) -> None:
    api = FakeApi(reply())
    recorded = make(tmp_path, api).complete(system="s", prompt="p")
    replayed = make(tmp_path, mode="replay").complete(system="s", prompt="p")
    assert recorded == replayed == reply()
    assert len(api.requests) == 1


def test_record_does_not_pay_twice(tmp_path: Path) -> None:
    api = FakeApi(reply())
    for _ in range(2):
        make(tmp_path, api).complete(system="s", prompt="p")
    assert len(api.requests) == 1


@pytest.mark.parametrize(
    "change", [{"system": "x"}, {"prompt": "x"}, {"max_tokens": 9}, {"schema": {"type": "object"}}]
)
def test_any_changed_input_is_a_new_request(tmp_path: Path, change: dict[str, Any]) -> None:
    make(tmp_path, FakeApi(reply())).complete(system="s", prompt="p")
    with pytest.raises(ReplayMiss):
        make(tmp_path, mode="replay").complete(**({"system": "s", "prompt": "p"} | change))


@pytest.mark.parametrize("change", [{"model": "other"}, {"effort": "low"}])
def test_changed_settings_are_a_new_request(tmp_path: Path, change: dict[str, Any]) -> None:
    make(tmp_path, FakeApi(reply())).complete(system="s", prompt="p")
    with pytest.raises(ReplayMiss):
        make(tmp_path, mode="replay", **change).complete(system="s", prompt="p")


def test_spending_limit_counts_earlier_sessions(tmp_path: Path) -> None:
    api = FakeApi(reply())  # costs 1000 * $1/M + 500 * $2/M = $0.002
    make(tmp_path, api, max_usd=0.003).complete(system="s", prompt="1")
    later = make(tmp_path, api, max_usd=0.003)
    assert later.spent_usd == pytest.approx(0.002)
    later.complete(system="s", prompt="2")
    with pytest.raises(BudgetExceeded):
        later.complete(system="s", prompt="3")
    later.complete(system="s", prompt="1")  # recorded replies are free
    assert len(api.requests) == 2


def test_json_replies_are_validated(tmp_path: Path) -> None:
    parsed, completion = make(tmp_path, FakeApi(reply())).complete_json(
        Answer, system="s", prompt="p"
    )
    assert parsed.year == 1987
    assert completion.output_tokens == 500


def test_code_fences_are_tolerated(tmp_path: Path) -> None:
    api = FakeApi(reply('```json\n{"year": 1987}\n```'))
    assert make(tmp_path, api).complete_json(Answer, system="s", prompt="p")[0].year == 1987


@pytest.mark.parametrize(
    "bad",
    [reply(stop_reason="refusal"), reply(stop_reason="max_tokens"), reply("sorry"), reply("{}")],
)
def test_unusable_replies_fail_and_are_not_retried(tmp_path: Path, bad: Completion) -> None:
    api = FakeApi(bad)
    client = make(tmp_path, api)
    with pytest.raises(BadReply) as caught:
        client.complete_json(Answer, system="s", prompt="p")
    assert caught.value.completion == bad  # the cost still counts
    assert len(api.requests) == 1


def test_the_key_is_never_written_to_the_cache(tmp_path: Path) -> None:
    make(tmp_path, FakeApi(reply()), api_key="secret-value").complete(system="s", prompt="p")
    assert "secret-value" not in "".join(p.read_text() for p in tmp_path.iterdir())


def test_unknown_mode_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="PREBIND_LLM_MODE"):
        make(tmp_path, mode="offline")
