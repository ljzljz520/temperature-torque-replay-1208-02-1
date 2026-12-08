"""Generate fixture data: 20 oracle sheets and the 3x1000 performance set."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replay_console.repository import ExcerptRepository
from scripts.fixtures import (
    generate_original_sheets,
    generate_performance_world,
    write_expected_sheets,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="data/fixtures")
    parser.add_argument("--perf-root", default="data/perf")
    args = parser.parse_args()

    oracle_repo = ExcerptRepository(Path(args.root) / "repo")
    expected = generate_original_sheets(oracle_repo)
    write_expected_sheets(Path(args.root) / "expected_sheets.json", expected)
    print(f"wrote {len(expected)} oracle sign-off sheets under {args.root}")

    perf_repo = ExcerptRepository(Path(args.perf_root) / "repo")
    counts = generate_performance_world(perf_repo)
    for customer, count in counts.items():
        print(f"  {customer}: {count} signed excerpts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
