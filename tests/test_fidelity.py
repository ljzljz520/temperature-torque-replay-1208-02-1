"""Item-by-item fidelity check against the 20 original sign-off sheets.

For every oracle sheet we reopen the persisted package and verify, point by
point, that limits, unit and first/last points are exactly the signed version —
then rename the channel's unit and confirm the reopened package still renders
the original unit while the live registry shows the new one.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replay_console.excerpts import ExcerptService
from replay_console.repository import ExcerptRepository
from scripts.fixtures import (
    CHANNEL_SPECS,
    ORIGINAL_SHEET_COUNT,
    generate_original_sheets,
)


class OriginalSheetFidelityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        cls.repo = ExcerptRepository(Path(cls.temp.name) / "repo")
        cls.expected = generate_original_sheets(cls.repo)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp.cleanup()

    def test_twenty_sheets_present(self) -> None:
        self.assertEqual(len(self.expected), ORIGINAL_SHEET_COUNT)
        self.assertEqual(len(self.repo.list_ids()), ORIGINAL_SHEET_COUNT)

    def test_every_sheet_reopens_with_signed_limits_unit_and_endpoints(self) -> None:
        for record in self.expected:
            excerpt = self.repo.load(record["excerpt_id"])
            readings = ExcerptService.reopen(excerpt)

            # Limits and unit must be the signed version.
            self.assertEqual(excerpt.lower, record["lower"])
            self.assertEqual(excerpt.upper, record["upper"])
            self.assertEqual(excerpt.unit, record["unit"])

            # First and last points frozen verbatim.
            self.assertEqual(list(excerpt.first_point), record["first_point"])
            self.assertEqual(list(excerpt.last_point), record["last_point"])

            # All ten points, values and units match point by point.
            self.assertEqual(len(readings), 10)
            for reading, expected in zip(readings, record["readings"]):
                self.assertEqual(reading.timestamp, expected["timestamp"])
                self.assertEqual(reading.raw, expected["raw"])
                self.assertEqual(reading.value, expected["value"])
                self.assertEqual(reading.unit, expected["unit"])
                self.assertTrue(reading.within_limits)

    def test_unit_rename_does_not_touch_signed_packages(self) -> None:
        scales = self.repo.load_scales()
        # Rename every channel's unit on the live registry.
        renamed = {
            channel: f"{CHANNEL_SPECS[channel][0]}-renamed"
            for channel in scales.channels()
        }
        for channel, new_unit in renamed.items():
            scales.update_unit(channel, new_unit, valid_from=10**9)

        for record in self.expected:
            excerpt = self.repo.load(record["excerpt_id"])
            readings = ExcerptService.reopen(excerpt)
            # Signed package keeps the original unit and numeric values.
            self.assertEqual(excerpt.unit, record["unit"])
            self.assertNotEqual(excerpt.unit, renamed[excerpt.channel])
            for reading, expected in zip(readings, record["readings"]):
                self.assertEqual(reading.unit, record["unit"])
                self.assertEqual(reading.value, expected["value"])

            # The live scale history really did move to a new version.
            live = scales.scale_at(excerpt.channel, 10**9 + 1)
            self.assertEqual(live.unit, renamed[excerpt.channel])
            self.assertEqual(live.version, 2)
            self.assertEqual(live.gain, excerpt.gain)
            self.assertEqual(live.offset, excerpt.offset)

    def test_numeric_and_unit_updates_are_separate_versions(self) -> None:
        scales = self.repo.load_scales()
        channel = "temp-1"
        before = scales.scale_at(channel, 0)
        numeric = scales.update_numeric(channel, 2.0, 5.0, 2_000_000)
        self.assertEqual(numeric.unit, before.unit)
        self.assertEqual(numeric.version, before.version + 1)
        unit = scales.update_unit(channel, "degF", 3_000_000)
        self.assertEqual(unit.gain, numeric.gain)
        self.assertEqual(unit.offset, numeric.offset)
        self.assertEqual(unit.unit, "degF")
        self.assertEqual(unit.version, numeric.version + 1)


if __name__ == "__main__":
    unittest.main()
