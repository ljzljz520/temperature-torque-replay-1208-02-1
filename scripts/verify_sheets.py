"""Cross-check persisted sheets against the 20 original sign-off records."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replay_console.excerpts import ExcerptService
from replay_console.repository import ExcerptRepository
from scripts.fixtures import ORIGINAL_SHEET_COUNT


def main() -> int:
    root = Path("data/fixtures")
    repo = ExcerptRepository(root / "repo")
    expected = json.loads((root / "expected_sheets.json").read_text(encoding="utf-8"))
    assert len(expected) == ORIGINAL_SHEET_COUNT

    checked = 0
    for record in expected:
        excerpt = repo.load(record["excerpt_id"])
        assert excerpt.fingerprint() == excerpt.digest, "digest mismatch"
        readings = ExcerptService.reopen(excerpt)
        assert excerpt.lower == record["lower"]
        assert excerpt.upper == record["upper"]
        assert excerpt.unit == record["unit"]
        assert list(excerpt.first_point) == record["first_point"]
        assert list(excerpt.last_point) == record["last_point"]
        assert len(readings) == 10
        for reading, want in zip(readings, record["readings"]):
            assert reading.to_dict() == want
        checked += 1
    print(f"cross-checked {checked}/{ORIGINAL_SHEET_COUNT} original sheets: "
          "limits, unit, first/last points and all ten readings match")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
