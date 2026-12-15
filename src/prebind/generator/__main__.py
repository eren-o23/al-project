"""Read a case next to its answer key: python -m prebind.generator --seed 3"""

import argparse
from collections.abc import Sequence

from prebind.generator import HELD_OUT_SEEDS, Case, dataset_case


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m prebind.generator", description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--json", action="store_true", help="print the whole case as JSON")
    args = parser.parse_args(argv)
    if args.seed in HELD_OUT_SEEDS:
        parser.error(
            "that seed is held out: reading it would let the test set influence the design"
        )
    case = dataset_case(args.seed)
    print(case.model_dump_json(indent=2) if args.json else describe(case))


def describe(case: Case) -> str:
    lines = []
    for d in case.documents:
        lines += [f"===== {d.doc_id}: {d.title} ({d.dated}) =====", d.text]
    lines += ["===== ANSWER KEY (never shown to agents) ====="]
    lines += [f"{name}: {value}" for name, value in case.truth.model_dump(mode="json").items()]
    lines += ["", "Defects:" if case.defects else "Defects: none"]
    for defect in case.defects:
        where = ", ".join(defect.doc_ids) or "no document"
        about = defect.field or "no single field"
        lines.append(f"- {defect.type} ({about}; {where}) -> {defect.expected_response}")
    if case.client_unknown:
        lines.append(f"The client does not know: {', '.join(case.client_unknown)}")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
