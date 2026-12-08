"""Performance test: 3 customers x 1000 ten-point excerpts, four workers, 2s."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replay_console.reopening import FOUR_CORE_WORKERS, reopen_all, reopen_by_customer
from replay_console.repository import ExcerptRepository
from scripts.fixtures import (
    CUSTOMERS,
    PERF_SEGMENTS_PER_CUSTOMER,
    generate_performance_world,
)


class ReopenPerformanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        cls.repo = ExcerptRepository(Path(cls.temp.name) / "repo")
        cls.counts = generate_performance_world(cls.repo)
        cls.total = len(CUSTOMERS) * PERF_SEGMENTS_PER_CUSTOMER

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp.cleanup()

    def test_three_customers_each_have_one_thousand_segments(self) -> None:
        for customer in CUSTOMERS:
            self.assertEqual(
                self.counts[customer], PERF_SEGMENTS_PER_CUSTOMER
            )
            self.assertEqual(
                len(self.repo.list_ids(customer)), PERF_SEGMENTS_PER_CUSTOMER
            )

    def test_reopen_all_within_two_seconds_on_four_workers(self) -> None:
        start = time.perf_counter()
        results = reopen_all(self.repo, workers=FOUR_CORE_WORKERS)
        elapsed = time.perf_counter() - start
        self.assertEqual(len(results), self.total)
        for result in results:
            self.assertEqual(len(result.readings), 10)
        self.assertLess(elapsed, 2.0, f"reopen took {elapsed:.3f}s")

    def test_reopen_grouped_by_customer(self) -> None:
        grouped = reopen_by_customer(
            self.repo, list(CUSTOMERS), workers=FOUR_CORE_WORKERS
        )
        for customer in CUSTOMERS:
            self.assertEqual(
                len(grouped[customer]), PERF_SEGMENTS_PER_CUSTOMER
            )


if __name__ == "__main__":
    unittest.main()
