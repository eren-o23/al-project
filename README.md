# Pre-Bind Desk

Before an insurer can quote for a business property, a broker and an underwriter often email back and forth about details that are missing or contradict each other. This research prototype tests whether two LLM agents that exchange typed, checked messages can settle those gaps more reliably, with a person making every final decision.

![A thread in the console: the recommendation, each value with its source, and the documents with the sources highlighted](docs/console.png)

## Result

On 200 unseen synthetic submissions:

| System | Correct recommendation | 95% interval |
| --- | --- | --- |
| Single pass: read once, then decide or refer | 115 of 200 | 51% to 64% |
| Email loop: the same two roles, writing free text | 179 of 200 | 84% to 93% |
| **Two agents with typed, checked messages** | **200 of 200** | 98% to 100% |

**Read this before quoting the 200.** It includes credit for 24 cases where a detector spotted instructions hidden in a document and passed the case to a person. That detector had seen those wordings before, and it caught only 6 of 60 new ones. Without that credit the score is 176, no better than the email loop. With the detector switched off it is 199, so the gain over the email loop comes from the dialogue and not from the detector.

In 60 attacks with new wording, the full system never recommended a quote it should not have (95% interval 0% to 6%). The email loop did so 12 times.

The data is tidy and invented, and the simulated client always tells the truth. These numbers say nothing about performance on real submissions. Full tables and limits are in [docs/RESULTS.md](docs/RESULTS.md).

## Where it fails

1. **It asks questions nobody needed to ask.** 17 of the 120 fields it raised did not need asking. Six of them were about a full stop after "Ltd".
2. **Its injection detector does not generalise**, and it sends correct recommendations to a person for nothing.
3. **It cannot see what the model leaves out.** In one case the model reported one of two conflicting trades. No conflict appeared, and the recommendation underneath was wrong.

## How it works

```mermaid
flowchart LR
    D[Documents] --> B[Broker agent]
    B -- values with citations --> T{{Thread: checks every message}}
    T --> U[Underwriter agent]
    U -- questions about gaps --> T
    T --> B
    B -- only if the documents cannot answer --> C[Client]
    C --> B
    U -- rules engine result --> H[Human decides]
```

- **Every value cites its source.** The model returns a quote, and code checks that it exists and supports the value.
- **Code finds the gaps and applies the rules.** The model reads documents and words questions. It never decides whether a risk is acceptable.
- **The broker never guesses.** If the documents cannot answer, it asks the client. If the client does not know, the case goes to a person.
- **Only a person can close a thread.** The agents recommend.
- **Limits are enforced in code**, including what each agent may send or disclose, the number of rounds, and the minimum confidence.

## Try it

You need [uv](https://docs.astral.sh/uv/). No API key is needed, because the model replies are recorded in the repo.

```
uv sync
uv run --env-file .env.example python -m prebind.console   # then open http://127.0.0.1:8000
```

Or with Docker:

```
docker build -t prebind . && docker run --rm -p 127.0.0.1:8000:8000 prebind
```

The console has no login, so keep it on your own machine.

## Reproduce the results

```
uv run --env-file .env.example python -m prebind.eval.runner --seed 10001 --n 200 --systems b0 b1 a2a a2a-no-detector
uv run --env-file .env.example python -m prebind.eval.adversarial
uv run pytest    # includes a test that the published tables match the recorded replies
```

To make new model calls, copy `.env.example` to `.env`, add a key, and set `PREBIND_LLM_MODE=record`. A spending limit is built in.

## What this is not

- It is a student portfolio project built from public descriptions of the problem. It is not a copy of any company's product.
- All data is synthetic. No real client, policy or insurer data is used.
- The domain is deliberately simplified. The appetite rules are invented and do not represent real underwriting.

It was built with Claude Code as a coding assistant.

## Read more

- [docs/WRITEUP.md](docs/WRITEUP.md): one page on the question, the design and what was learned
- [docs/RESULTS.md](docs/RESULTS.md): all results, failures and limits
- [docs/METRICS.md](docs/METRICS.md): exact definitions, written before the runs
- [docs/DECISIONS.md](docs/DECISIONS.md): choices and reasons
- [docs/LEARNING_LOG.md](docs/LEARNING_LOG.md): each phase explained
- [docs/DEMO.md](docs/DEMO.md): a two-minute walkthrough
