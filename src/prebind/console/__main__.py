"""Serves the console, filled with example threads replayed from the recorded model calls.

uv run --env-file .env.example python -m prebind.console
"""

import argparse
from pathlib import Path

import uvicorn

from prebind.console.app import create_app
from prebind.console.store import Store
from prebind.eval.a2a import run_a2a
from prebind.eval.context import Context
from prebind.generator import dataset_case
from prebind.llm.client import LLMClient

ROOT = Path(__file__).parents[3]
# Development cases that between them end in a quote, a decline and each common referral.
EXAMPLES = range(1, 13)


def fill(store: Store) -> None:
    ctx = Context.load(LLMClient.from_env(ROOT / "data/cache"), ROOT / "configs")
    for seed in EXAMPLES:
        store.save(run_a2a(dataset_case(seed), ctx)[1])


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m prebind.console")
    parser.add_argument("--db", type=Path, default=ROOT / "data/threads.db")
    parser.add_argument("--host", default="127.0.0.1", help="there is no login: keep this local")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    store = Store(args.db)
    if not store.ids():
        fill(store)
    uvicorn.run(create_app(store), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
