"""Versioned measurement scales.

A scale is deliberately split along the boundary that the requirements call
out: the *numeric* side (raw values, gain, offset) and the *unit* side (the
engineering unit label).  A unit rename produces a new scale version but never
touches stored numbers; a signed excerpt keeps a reference to the exact scale
version it was signed under, so reopening it always renders the original unit
even after the live channel has been renamed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import Dict, List, Optional

from .errors import ScaleError


@dataclass(frozen=True)
class Scale:
    """One immutable scale version for a channel.

    ``gain``/``offset`` live on the numeric side: displayed = raw * gain +
    offset.  ``unit`` lives on the unit side and is versioned independently so
    that a unit-only rename cannot alter any numeric reading.
    """

    channel: str
    version: int
    unit: str
    gain: float = 1.0
    offset: float = 0.0
    valid_from: int = 0

    def apply(self, raw: float) -> float:
        return raw * self.gain + self.offset

    def to_dict(self) -> dict:
        return {
            "channel": self.channel,
            "version": self.version,
            "unit": self.unit,
            "gain": self.gain,
            "offset": self.offset,
            "valid_from": self.valid_from,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Scale":
        return cls(
            channel=data["channel"],
            version=data["version"],
            unit=data["unit"],
            gain=data.get("gain", 1.0),
            offset=data.get("offset", 0.0),
            valid_from=data.get("valid_from", 0),
        )


class ScaleRegistry:
    """Holds the full scale history of every channel.

    Scale updates are cut between values and units: ``update_unit`` bumps the
    version and changes only the unit label, while ``update_numeric`` bumps the
    version and changes only gain/offset.  Neither operation mutates a
    previously published scale version, which is what keeps signed excerpts
    stable.
    """

    def __init__(self) -> None:
        self._histories: Dict[str, List[Scale]] = {}
        self._lock = Lock()

    def register_channel(
        self, channel: str, unit: str, *, gain: float = 1.0,
        offset: float = 0.0, valid_from: int = 0,
    ) -> Scale:
        with self._lock:
            if channel in self._histories:
                raise ScaleError(f"channel already registered: {channel}")
            scale = Scale(channel, 1, unit, gain, offset, valid_from)
            self._histories[channel] = [scale]
            return scale

    def _latest(self, channel: str) -> Scale:
        history = self._histories.get(channel)
        if not history:
            raise ScaleError(f"unknown channel: {channel}")
        return history[-1]

    def update_unit(self, channel: str, unit: str, valid_from: int) -> Scale:
        """Unit-side update only: numbers and numeric factors stay untouched."""
        with self._lock:
            current = self._latest(channel)
            if unit == current.unit:
                raise ScaleError(
                    f"unit rename for {channel} must change the unit"
                )
            new = Scale(
                channel, current.version + 1, unit,
                current.gain, current.offset, valid_from,
            )
            self._histories[channel].append(new)
            return new

    def update_numeric(
        self, channel: str, gain: float, offset: float, valid_from: int,
    ) -> Scale:
        """Numeric-side update only: the engineering unit label stays untouched."""
        with self._lock:
            current = self._latest(channel)
            if gain == current.gain and offset == current.offset:
                raise ScaleError(
                    f"numeric update for {channel} must change gain/offset"
                )
            new = Scale(
                channel, current.version + 1, current.unit,
                gain, offset, valid_from,
            )
            self._histories[channel].append(new)
            return new

    def scale_at(self, channel: str, point_in_time: int) -> Scale:
        """Scale in effect for a channel at a given point in time."""
        with self._lock:
            history = self._histories.get(channel)
            if not history:
                raise ScaleError(f"unknown channel: {channel}")
            effective = history[0]
            for scale in history:
                if scale.valid_from <= point_in_time:
                    effective = scale
                else:
                    break
            return effective

    def get_version(self, channel: str, version: int) -> Scale:
        with self._lock:
            history = self._histories.get(channel)
            if not history:
                raise ScaleError(f"unknown channel: {channel}")
            for scale in history:
                if scale.version == version:
                    return scale
            raise ScaleError(
                f"channel {channel} has no scale version {version}"
            )

    def history(self, channel: str) -> List[Scale]:
        with self._lock:
            return list(self._histories.get(channel, ()))

    def channels(self) -> List[str]:
        with self._lock:
            return sorted(self._histories)

    def to_dict(self) -> dict:
        with self._lock:
            return {
                channel: [s.to_dict() for s in history]
                for channel, history in self._histories.items()
            }

    @classmethod
    def from_dict(cls, data: dict) -> "ScaleRegistry":
        registry = cls()
        for channel, scales in data.items():
            registry._histories[channel] = [
                Scale.from_dict(item) for item in scales
            ]
        return registry
