"""Benchmark: reopen all 3000 signed excerpts with a four-worker pool."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replay_console.reopening import FOUR_CORE_WORKERS, reopen_all
from replay_console.repository import ExcerptRepository
from scripts.fixtures import CUSTOMERS, PERF_SEGMENTS_PER_CUSTOMER


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--perf-root", default="data/perf/repo")
    parser.add_argument("--workers", type=int, default=FOUR_CORE_WORKERS)
    args = parser.parse_args()

    repo = ExcerptRepository(args.perf_root)
    expected_total = len(CUSTOMERS) * PERF_SEGMENTS_PER_CUSTOMER

    start = time.perf_counter()
    results = reopen_all(repo, workers=args.workers)
    elapsed = time.perf_counter() - start

    assert len(results) == expected_total, (
        f"reopened {len(results)}, expected {expected_total}"
    )
    by_customer = {customer: 0 for customer in CUSTOMERS}
    for result in results:
        by_customer[result.customer] += 1
        assert len(result.readings) == 10

    print(f"reopened {len(results)} excerpts using {args.workers} workers")
    for customer in CUSTOMERS:
        print(f"  {customer}: {by_customer[customer]}")
    print(f"elapsed: {elapsed:.3f}s (budget 2.000s)")
    print("PASS" if elapsed < 2.0 and all(
        by_customer[c] == PERF_SEGMENTS_PER_CUSTOMER for c in CUSTOMERS
    ) else "FAIL")
    return 0 if elapsed < 2.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
