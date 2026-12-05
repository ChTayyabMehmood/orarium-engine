"""Convert a Studio dataset or exported snapshot to canonical Problem JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orarium_engine.studio_dataset import convert


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
    problem = convert(raw.get("dataset", raw))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    problem.save(out)
    print(f"Converted {problem.problem_id}: {len(problem.sections)} sections, "
          f"{len(problem.courses)} courses, {len(problem.teachers)} teachers, "
          f"{len(problem.rooms)} rooms, {len(problem.offerings)} offerings, "
          f"{sum(len(o.block_pattern) for o in problem.offerings)} blocks -> {out}")
    if problem.source.get("diagnostics"):
        print(f"Unsupported studio features recorded: {len(problem.source['diagnostics'])}")


if __name__ == "__main__":
    main()
