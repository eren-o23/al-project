"""Project rules that can be checked by reading the source."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
CLIENT = ROOT / "src/prebind/llm/client.py"


def test_only_the_llm_client_imports_the_sdk() -> None:
    pattern = re.compile(r"^\s*(import|from)\s+anthropic\b", re.MULTILINE)
    sources = list((ROOT / "src").rglob("*.py"))
    assert sources
    assert [p for p in sources if p != CLIENT and pattern.search(p.read_text())] == []


def test_no_hard_coded_model_names() -> None:
    files = [*(ROOT / "src").rglob("*.py"), *(ROOT / "configs").glob("*.yaml")]
    assert [p for p in files if re.search(r"claude-\w|accounts/", p.read_text())] == []
