"""Domain tests: preview/sign flow and the range-completeness gate."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replay_console.delivery import DeliveryService
from replay_console.errors import DeliveryError, ExcerptError, RangeError
from replay_console.excerpts import EXCERPT_POINT_COUNT, ExcerptService, StreamStore
from replay_console.ranges import Range, RangeRegistry
from replay_console.repository import ExcerptRepository
from replay_console.scales import ScaleRegistry


def _scales_and_ranges(declare: bool = True):
    scales = ScaleRegistry()
    scales.register_channel("ch-a", "V", gain=1.0, offset=0.0)
    ranges = RangeRegistry()
    ranges.expect("ch-a", 1)
    if declare:
        ranges.declare(Range("ch-a", 1, 0.0, 10.0))
    return scales, ranges


class PreviewAndSignTest(unittest.TestCase):
    def _store(self) -> StreamStore:
        store = StreamStore()
        store.load("ch-a", [(i, float(i)) for i in range(10)])
        return store

    def test_preview_is_unsigned_and_sign_freezes_snapshot(self) -> None:
        scales, ranges = _scales_and_ranges()
        service = ExcerptService(self._store(), scales, ranges)
        preview = service.preview("cust", "ch-a", 0, 9)
        self.assertFalse(preview.signed)
        self.assertEqual(preview.unit, "V")
        self.assertEqual(len(preview.render()), EXCERPT_POINT_COUNT)

        signed = service.sign("cust", "ch-a", 0, 9)
        self.assertTrue(signed.signed)
        self.assertIsNotNone(signed.digest)
        self.assertEqual(signed.fingerprint(), signed.digest)

    def test_reopen_refuses_unsigned_and_detects_tampering(self) -> None:
        scales, ranges = _scales_and_ranges()
        service = ExcerptService(self._store(), scales, ranges)
        preview = service.preview("cust", "ch-a", 0, 9)
        with self.assertRaises(ExcerptError):
            ExcerptService.reopen(preview)

        signed = service.sign("cust", "ch-a", 0, 9)
        signed.unit = "tampered"
        with self.assertRaises(ExcerptError):
            ExcerptService.reopen(signed)

    def test_segments_must_hold_ten_points(self) -> None:
        scales, ranges = _scales_and_ranges()
        service = ExcerptService(self._store(), scales, ranges)
        with self.assertRaises(ExcerptError):
            service.preview("cust", "ch-a", 0, 8)

    def test_reading_outside_limits_is_rejected(self) -> None:
        store = StreamStore()
        store.load("ch-a", [(i, float(i) + 100.0) for i in range(10)])
        scales, ranges = _scales_and_ranges()
        service = ExcerptService(store, scales, ranges)
        with self.assertRaises(RangeError):
            service.sign("cust", "ch-a", 0, 9)


class RangeGateTest(unittest.TestCase):
    def _store(self) -> StreamStore:
        store = StreamStore()
        store.load("ch-a", [(i, float(i)) for i in range(10)])
        return store

    def test_incomplete_range_blocks_preview_and_sign(self) -> None:
        scales, ranges = _scales_and_ranges(declare=False)
        service = ExcerptService(self._store(), scales, ranges)
        self.assertFalse(ranges.is_complete("ch-a"))
        with self.assertRaises(RangeError):
            service.preview("cust", "ch-a", 0, 9)
        # An outstanding expectation still cannot unblock anything.
        self.assertFalse(ranges.is_complete("ch-a"))
        with self.assertRaises(RangeError):
            service.sign("cust", "ch-a", 0, 9)

    def test_incomplete_range_blocks_delivery_even_for_built_excerpt(self) -> None:
        scales, ranges = _scales_and_ranges()
        service = ExcerptService(self._store(), scales, ranges)
        excerpt = service.sign("cust", "ch-a", 0, 9)

        # Simulate a second channel whose statement has not fully arrived.
        scales.register_channel("ch-b", "A")
        ranges.expect("ch-b", 1)
        store = StreamStore()
        store.load("ch-b", [(i, float(i) / 10.0) for i in range(10)])
        blocked = ExcerptService(store, scales, ranges)
        # Build a signed excerpt for ch-b while its statement is complete,
        # then make its statement incomplete again by expecting more.
        ranges.declare(Range("ch-b", 1, 0.0, 1.0))
        pending = blocked.sign("cust", "ch-b", 0, 9)
        ranges.expect("ch-b", 2)  # a further statement is now outstanding

        with tempfile.TemporaryDirectory() as tmp:
            delivery = DeliveryService(ranges, Path(tmp) / "out")
            with self.assertRaises(DeliveryError):
                delivery.seal("pkg-1", "cust", [excerpt, pending])
            self.assertEqual(list((Path(tmp) / "out").glob("*.json")), [])

    def test_duplicate_and_overflow_declarations_are_rejected(self) -> None:
        ranges = RangeRegistry()
        ranges.expect("ch-a", 1)
        ranges.declare(Range("ch-a", 1, 0.0, 1.0))
        with self.assertRaises(RangeError):
            ranges.declare(Range("ch-a", 1, 0.0, 2.0))


class RepositoryTest(unittest.TestCase):
    def test_signed_excerpts_are_immutable_on_disk(self) -> None:
        scales, ranges = _scales_and_ranges()
        store = StreamStore()
        store.load("ch-a", [(i, float(i)) for i in range(10)])
        service = ExcerptService(store, scales, ranges)
        excerpt = service.sign("cust", "ch-a", 0, 9)
        with tempfile.TemporaryDirectory() as tmp:
            repo = ExcerptRepository(Path(tmp) / "repo")
            repo.save(excerpt)
            with self.assertRaises(ExcerptError):
                repo.save(excerpt)
            reopened = repo.load(excerpt.excerpt_id)
            self.assertEqual(reopened.digest, excerpt.digest)
            self.assertEqual(reopened.unit, "V")


if __name__ == "__main__":
    unittest.main()
