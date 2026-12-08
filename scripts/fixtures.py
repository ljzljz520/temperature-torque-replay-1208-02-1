"""Deterministic fixture generation.

Produces the 20 original sign-off sheets used as the item-by-item oracle for
reopen fidelity, and the 3 customers x 1000 ten-point segments used for the
four-core/two-second performance target.  Everything is seeded, so reruns
recreate byte-identical fixtures.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Dict, List, Tuple

from replay_console.excerpts import EXCERPT_POINT_COUNT, ExcerptService
from replay_console.ranges import Range, RangeRegistry
from replay_console.repository import ExcerptRepository
from replay_console.scales import ScaleRegistry
from replay_console.excerpts import StreamStore

ORIGINAL_SHEET_COUNT = 20
CUSTOMERS = ("customer-a", "customer-b", "customer-c")
PERF_SEGMENTS_PER_CUSTOMER = 1000

CHANNELS = ("temp-1", "pressure-2", "flow-3", "vibration-4")
# Channel -> (initial unit, gain, offset, lower, upper)
CHANNEL_SPECS: Dict[str, Tuple[str, float, float, float, float]] = {
    "temp-1": ("degC", 1.0, 0.0, -20.0, 120.0),
    "pressure-2": ("kPa", 0.5, 10.0, 0.0, 250.0),
    "flow-3": ("L/s", 2.0, -5.0, 0.0, 400.0),
    "vibration-4": ("mm/s", 0.1, 0.0, 0.0, 50.0),
}


def _seeded_raw(rng: random.Random, lower: float, upper: float,
                gain: float, offset: float) -> float:
    # Pick an in-range displayed value and back out the raw sample so every
    # generated point is guaranteed inside the declared span.
    value = rng.uniform(lower + 1.0, upper - 1.0)
    return (value - offset) / gain


def build_world() -> Tuple[StreamStore, ScaleRegistry, RangeRegistry]:
    scales = ScaleRegistry()
    ranges = RangeRegistry()
    store = StreamStore()
    for channel, (unit, gain, offset, lower, upper) in CHANNEL_SPECS.items():
        scales.register_channel(channel, unit, gain=gain, offset=offset)
        ranges.expect(channel, 1)
        ranges.declare(Range(channel, 1, lower, upper))
    return store, scales, ranges


def generate_original_sheets(repo: ExcerptRepository) -> List[dict]:
    """Create and sign the 20 oracle sheets, returning their expected records."""
    store, scales, ranges = build_world()
    repo.save_scales(scales)
    repo.save_ranges(ranges)
    service = ExcerptService(store, scales, ranges)

    rng = random.Random(20261208)
    expected: List[dict] = []
    for index in range(ORIGINAL_SHEET_COUNT):
        channel = CHANNELS[index % len(CHANNELS)]
        unit, gain, offset, lower, upper = CHANNEL_SPECS[channel]
        start = index * EXCERPT_POINT_COUNT
        end = start + EXCERPT_POINT_COUNT - 1
        samples = [
            (start + i, _seeded_raw(rng, lower, upper, gain, offset))
            for i in range(EXCERPT_POINT_COUNT)
        ]
        store.load(channel, samples)
        excerpt = service.sign("oracle", channel, start, end)
        repo.save(excerpt)
        readings = excerpt.render()
        expected.append({
            "excerpt_id": excerpt.excerpt_id,
            "channel": channel,
            "scale_version": 1,
            "unit": unit,
            "lower": lower,
            "upper": upper,
            "first_point": list(excerpt.first_point),
            "last_point": list(excerpt.last_point),
            "readings": [r.to_dict() for r in readings],
            "digest": excerpt.digest,
        })
    return expected


def generate_performance_world(
    repo: ExcerptRepository,
) -> Dict[str, int]:
    """Sign 1000 ten-point excerpts for each of the three customers."""
    store, scales, ranges = build_world()
    service = ExcerptService(store, scales, ranges)
    rng = random.Random(77001)
    customer_offset = {customer: k * 1_000_000 for k, customer in enumerate(CUSTOMERS)}

    counts = {customer: 0 for customer in CUSTOMERS}
    for customer in CUSTOMERS:
        for segment in range(PERF_SEGMENTS_PER_CUSTOMER):
            channel = CHANNELS[segment % len(CHANNELS)]
            _, gain, offset, lower, upper = CHANNEL_SPECS[channel]
            base = customer_offset[customer] + segment * EXCERPT_POINT_COUNT
            start = base
            end = start + EXCERPT_POINT_COUNT - 1
            samples = [
                (start + i, _seeded_raw(rng, lower, upper, gain, offset))
                for i in range(EXCERPT_POINT_COUNT)
            ]
            store.load(channel, samples)
            excerpt = service.sign(customer, channel, start, end)
            repo.save(excerpt)
            counts[customer] += 1

    repo.save_scales(scales)
    repo.save_ranges(ranges)
    return counts


def write_expected_sheets(path: Path, expected: List[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(expected, handle, ensure_ascii=False, indent=2, sort_keys=True)
