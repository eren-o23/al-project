# Pre-Bind Desk

A research prototype in which two LLM agents, a broker agent and an underwriter agent, work through a commercial property submission by exchanging typed, validated messages. A human approves every decision.

**Status:** phase 1 (schemas, configs and the synthetic data generator). There are no agents and no results yet.

## What this is not

- It is a student portfolio project built from public descriptions of the problem. It is not a copy of any company's product.
- All data is synthetic. No real client, policy or insurer data is used.
- The domain is deliberately simplified. The appetite rules are invented and do not represent real underwriting.

## Development

```
uv sync
uv run pytest
uv run ruff check . && uv run mypy src
uv run python -m prebind.generator --seed 3   # read a synthetic case next to its answer key
```

Some tests are marked as expected failures. They describe components that later phases will build.

Design choices are recorded in [docs/DECISIONS.md](docs/DECISIONS.md), and [docs/LEARNING_LOG.md](docs/LEARNING_LOG.md) explains each phase.
