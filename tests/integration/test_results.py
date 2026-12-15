"""The published results must be what the recorded model replies produce."""

from collections.abc import Callable
from pathlib import Path

import pytest

from prebind.eval import adversarial, runner

ROOT = Path(__file__).parents[2]


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for line in (ROOT / ".env.example").read_text().splitlines():
        if line and not line.startswith("#"):
            name, value = line.split("=", 1)
            monkeypatch.setenv(name, value)


@pytest.mark.parametrize(
    "run",
    [
        lambda: runner.main(
            "--seed 10001 --n 200 --systems b0 b1 a2a a2a-no-detector".split(),
        ),
        lambda: adversarial.main([]),
    ],
)
def test_published_numbers_can_be_replayed(
    run: Callable[[], None], capsys: pytest.CaptureFixture[str]
) -> None:
    run()
    printed = capsys.readouterr().out.split("Routing by defect")[0]
    lines = [x for x in printed.splitlines() if x.startswith(("| ", "Routing, "))]
    published = (ROOT / "docs/RESULTS.md").read_text().splitlines()
    assert len(lines) > 10
    assert [x for x in lines if x not in published] == []
