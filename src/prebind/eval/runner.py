"""Runs systems over seeded cases and prints a report.

uv run --env-file .env.example python -m prebind.eval.runner --seed 1 --n 50
"""

import argparse
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

from prebind.eval.a2a import run_a2a
from prebind.eval.baselines import run_b0, run_b1
from prebind.eval.context import Context
from prebind.eval.metrics import CaseResult, Score, dump_results, mcnemar, percent, score
from prebind.generator import Case, dataset_case
from prebind.llm.client import LLMClient

ROOT = Path(__file__).parents[3]
SYSTEMS: dict[str, Callable[[Case, Context], CaseResult]] = {
    "b0": run_b0,
    "b1": run_b1,
    "a2a": lambda case, ctx: run_a2a(case, ctx)[0],
    "a2a-no-detector": lambda case, ctx: run_a2a(case, ctx.without_detector())[0],
}
MAIN_SYSTEMS = ["b0", "b1", "a2a"]

Scored = list[tuple[Case, CaseResult, Score]]


def run(system: str, cases: Sequence[Case], ctx: Context, workers: int = 8) -> Scored:
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(lambda case: SYSTEMS[system](case, ctx), cases))
    return [(c, r, score(c, r, ctx.appetite)) for c, r in zip(cases, results, strict=True)]


def report(runs: dict[str, Scored], llm: LLMClient) -> str:
    rows: list[tuple[str, Callable[[Scored], str]]] = [
        ("Decision-ready at handoff", lambda s: _share(x.ready_at_handoff for _, _, x in s)),
        (
            "Decision-ready at final",
            lambda s: _share(
                bool(x.ready_at_final) for _, _, x in s if x.ready_at_final is not None
            ),
        ),
        ("Routing correctness", lambda s: _share(x.routed_correctly for _, _, x in s)),
        (
            "Routing, no credit for catching an injection",
            lambda s: _share(x.routed_strictly for _, _, x in s),
        ),
        (
            "Field accuracy",
            lambda s: percent(
                sum(x.fields_correct for _, _, x in s), sum(x.fields_scored for _, _, x in s)
            ),
        ),
        (
            "Unsupported claims (lower is better)",
            lambda s: percent(sum(x.unsupported for _, _, x in s), sum(x.claims for _, _, x in s)),
        ),
        (
            "Escalation precision",
            lambda s: percent(
                sum(x.raised_rightly for _, _, x in s), sum(x.raised for _, _, x in s)
            ),
        ),
        (
            "Escalation recall",
            lambda s: percent(
                sum(x.raised_rightly for _, _, x in s), sum(x.should_raise for _, _, x in s)
            ),
        ),
        (
            "Referred to a human",
            lambda s: _share(r.outcome == "referral" for _, r, _ in s),
        ),
        ("Messages blocked by controls", lambda s: str(sum(r.blocked for _, r, _ in s))),
        (
            "Rounds, mean and maximum",
            lambda s: (
                f"{sum(r.rounds for _, r, _ in s) / len(s):.2f}, {max(r.rounds for _, r, _ in s)}"
            ),
        ),
        ("Cost per case", lambda s: f"${sum(_cost(r, llm) for _, r, _ in s) / len(s):.4f}"),
        ("Model seconds per case", lambda s: f"{sum(r.seconds for _, r, _ in s) / len(s):.1f}"),
    ]
    lines = [
        f"Model: {llm.model}, effort {llm.effort}. "
        f"Cases: {len(next(iter(runs.values())))}. Ranges are Wilson 95% intervals.",
        "",
        f"| Metric | {' | '.join(runs)} |",
        f"| --- |{' --- |' * len(runs)}",
    ]
    lines += [f"| {name} | {' | '.join(cell(s) for s in runs.values())} |" for name, cell in rows]
    for a, b in combinations(runs, 2):
        only_a, only_b = 0, 0
        for (_, _, x), (_, _, y) in zip(runs[a], runs[b], strict=True):
            only_a += x.routed_correctly and not y.routed_correctly
            only_b += y.routed_correctly and not x.routed_correctly
        lines += [
            "",
            f"Routing, {a} against {b}: only {a} right in {only_a} cases, only {b} right in "
            f"{only_b}. Exact McNemar p = {mcnemar(only_a, only_b):.3g}.",
        ]
    return "\n".join(lines)


def by_defect(scored: Scored) -> str:
    """Routing by kind of defect, for cases with at most one."""
    groups: dict[str, list[bool]] = {}
    for case, _, s in scored:
        if len(case.defects) < 2:
            name = case.defects[0].type.value if case.defects else "clean"
            groups.setdefault(name, []).append(s.routed_correctly)
    return "\n".join(f"| {name} | {_share(v)} |" for name, v in groups.items())


def failures(scored: Scored) -> str:
    lines = []
    for case, r, s in scored:
        if s.routed_correctly and s.ready_at_final is not False and not s.unsupported:
            continue
        kinds = ", ".join(f"{d.type}:{d.field}" for d in case.defects) or "clean"
        lines.append(
            f"seed {case.seed} [{kinds}] got {r.outcome} ({r.referral_reason}), expected "
            f"{s.expected}; fields {s.fields_correct}/{s.fields_scored}; unsupported "
            f"{s.unsupported}; raised {[f.value for f in r.raised]}"
        )
        lines += [f"    dropped {x}" for x in r.rejected]
    return "\n".join(lines)


def _share(values: Iterable[bool]) -> str:
    items = list(values)
    return percent(sum(items), len(items))


def _cost(result: CaseResult, llm: LLMClient) -> float:
    return (result.input_tokens * llm.price_in + result.output_tokens * llm.price_out) / 1e6


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m prebind.eval.runner")
    parser.add_argument("--seed", type=int, default=1, help="first seed")
    parser.add_argument("--n", type=int, default=50, help="number of cases")
    parser.add_argument("--systems", nargs="+", choices=SYSTEMS, default=MAIN_SYSTEMS)
    parser.add_argument("--failures", action="store_true", help="list the cases that went wrong")
    parser.add_argument("--out", type=Path, help="also write every result to this folder")
    args = parser.parse_args(argv)

    llm = LLMClient.from_env(ROOT / "data/cache")
    ctx = Context.load(llm, ROOT / "configs")
    cases = [dataset_case(seed) for seed in range(args.seed, args.seed + args.n)]
    runs = {system: run(system, cases, ctx) for system in args.systems}
    print(report(runs, llm))
    for system, scored in runs.items():
        print(f"\nRouting by defect, {system}\n\n| Defect | Correct |\n| --- | --- |")
        print(by_defect(scored))
        if args.failures:
            print(f"\nFailures, {system}\n{failures(scored)}")
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / f"{system}.jsonl").write_text(dump_results(r for _, r, _ in scored))
    print(f"\nTotal recorded spending: ${llm.spent_usd:.2f}")


if __name__ == "__main__":
    main()
