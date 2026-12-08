"""Range declarations and their completeness gate.

A range is a declared (lower, upper) span of displayed engineering values for a
channel, tied to the scale version under which it was declared.  A declaration
only becomes *complete* once every declared range for a channel has arrived;
excerpts and deliveries refuse to reference anything before that point so an
incomplete range statement can never enter a deliverable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from .errors import RangeError


@dataclass(frozen=True)
class Range:
    channel: str
    scale_version: int
    lower: float
    upper: float

    def __post_init__(self) -> None:
        if self.lower > self.upper:
            raise RangeError(
                f"range for {self.channel}: lower {self.lower} > upper "
                f"{self.upper}"
            )

    def contains(self, value: float) -> bool:
        return self.lower <= value <= self.upper

    def to_dict(self) -> dict:
        return {
            "channel": self.channel,
            "scale_version": self.scale_version,
            "lower": self.lower,
            "upper": self.upper,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Range":
        return cls(
            channel=data["channel"],
            scale_version=data["scale_version"],
            lower=data["lower"],
            upper=data["upper"],
        )


class RangeRegistry:
    """Collects range declarations per channel and tracks completeness.

    A channel declares the number of ranges it expects up front.  The registry
    is incomplete until that many declarations have arrived; nothing downstream
    may consume a channel's ranges while ``is_complete`` is False.
    """

    def __init__(self, expected: Dict[str, int] | None = None) -> None:
        self._expected: Dict[str, int] = dict(expected or {})
        self._ranges: Dict[str, List[Range]] = {}

    def expect(self, channel: str, count: int) -> None:
        if count <= 0:
            raise RangeError(f"expected range count must be positive: {channel}")
        self._expected[channel] = count

    def declare(self, rng: Range) -> None:
        expected = self._expected.get(rng.channel)
        if expected is None:
            raise RangeError(
                f"no range expectation registered for {rng.channel}"
            )
        existing = self._ranges.setdefault(rng.channel, [])
        if len(existing) >= expected:
            raise RangeError(
                f"range declarations for {rng.channel} already complete"
            )
        for other in existing:
            if other.scale_version == rng.scale_version:
                raise RangeError(
                    f"duplicate range declaration for {rng.channel} scale "
                    f"version {rng.scale_version}"
                )
        existing.append(rng)

    def is_complete(self, channel: str) -> bool:
        expected = self._expected.get(channel)
        return expected is not None and len(
            self._ranges.get(channel, ())
        ) == expected

    def require_complete(self, channel: str) -> None:
        if not self.is_complete(channel):
            have = len(self._ranges.get(channel, ()))
            need = self._expected.get(channel, 0)
            raise RangeError(
                f"range declaration for {channel} incomplete: {have}/{need}"
            )

    def ranges_for(self, channel: str) -> Tuple[Range, ...]:
        self.require_complete(channel)
        return tuple(self._ranges[channel])

    def range_for_version(self, channel: str, scale_version: int) -> Range:
        """Range that was in force for a signed scale version.

        For reopen fidelity we match on the exact scale version; if no
        per-version declaration exists we fall back to the latest declaration
        not newer than the requested version.
        """
        ranges = self.ranges_for(channel)
        exact = [r for r in ranges if r.scale_version == scale_version]
        if exact:
            return exact[0]
        candidates = [r for r in ranges if r.scale_version <= scale_version]
        if not candidates:
            raise RangeError(
                f"no range declaration for {channel} at scale version "
                f"{scale_version}"
            )
        return max(candidates, key=lambda r: r.scale_version)

    def to_dict(self) -> dict:
        return {
            "expected": dict(self._expected),
            "ranges": {
                channel: [r.to_dict() for r in items]
                for channel, items in self._ranges.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RangeRegistry":
        registry = cls(data.get("expected", {}))
        for channel, items in data.get("ranges", {}).items():
            registry._ranges[channel] = [Range.from_dict(i) for i in items]
        return registry
