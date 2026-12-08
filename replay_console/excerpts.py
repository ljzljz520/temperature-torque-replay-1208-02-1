"""Measurement excerpts: preview, sign-off and frozen reopen.

The cut between numeric values and units is enforced here as well: an excerpt
stores the *raw* samples verbatim and only references a scale version for
display.  Signing freezes three things together — the ten raw points, the scale
version (hence its unit and gain/offset) and the range bounds in force at sign
time.  Reopening renders through that frozen scale, so a later channel/unit
rename cannot change a signed package.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

from .errors import ExcerptError, RangeError
from .ranges import Range, RangeRegistry
from .scales import Scale, ScaleRegistry

EXCERPT_POINT_COUNT = 10


@dataclass(frozen=True)
class Reading:
    timestamp: int
    raw: float
    value: float
    unit: str
    within_limits: bool

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "raw": self.raw,
            "value": self.value,
            "unit": self.unit,
            "within_limits": self.within_limits,
        }


@dataclass
class Excerpt:
    excerpt_id: str
    customer: str
    channel: str
    start: int
    end: int
    scale_version: int
    unit: str
    gain: float
    offset: float
    lower: float
    upper: float
    points: List[Tuple[int, float]]
    signed: bool = False
    signed_at: int | None = None
    digest: str | None = None

    @property
    def first_point(self) -> Tuple[int, float]:
        return self.points[0]

    @property
    def last_point(self) -> Tuple[int, float]:
        return self.points[-1]

    def scale(self) -> Scale:
        return Scale(
            self.channel, self.scale_version, self.unit,
            self.gain, self.offset,
        )

    def render(self) -> List[Reading]:
        scale = self.scale()
        return [
            Reading(
                timestamp=ts,
                raw=raw,
                value=scale.apply(raw),
                unit=self.unit,
                within_limits=self.lower <= scale.apply(raw) <= self.upper,
            )
            for ts, raw in self.points
        ]

    def fingerprint(self) -> str:
        """Stable hash over every frozen field of the signed package."""
        payload = repr((
            self.excerpt_id, self.customer, self.channel,
            self.start, self.end, self.scale_version,
            self.unit, self.gain, self.offset,
            self.lower, self.upper, self.points,
        ))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        return {
            "excerpt_id": self.excerpt_id,
            "customer": self.customer,
            "channel": self.channel,
            "start": self.start,
            "end": self.end,
            "scale_version": self.scale_version,
            "unit": self.unit,
            "gain": self.gain,
            "offset": self.offset,
            "lower": self.lower,
            "upper": self.upper,
            "points": [[ts, raw] for ts, raw in self.points],
            "signed": self.signed,
            "signed_at": self.signed_at,
            "digest": self.digest,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Excerpt":
        return cls(
            excerpt_id=data["excerpt_id"],
            customer=data["customer"],
            channel=data["channel"],
            start=data["start"],
            end=data["end"],
            scale_version=data["scale_version"],
            unit=data["unit"],
            gain=data["gain"],
            offset=data["offset"],
            lower=data["lower"],
            upper=data["upper"],
            points=[(p[0], p[1]) for p in data["points"]],
            signed=data.get("signed", False),
            signed_at=data.get("signed_at"),
            digest=data.get("digest"),
        )


class StreamStore:
    """In-memory raw sample archive keyed by channel and timestamp."""

    def __init__(self) -> None:
        self._samples: Dict[str, List[Tuple[int, float]]] = {}

    def append(self, channel: str, timestamp: int, raw: float) -> None:
        series = self._samples.setdefault(channel, [])
        series.append((timestamp, raw))
        series.sort(key=lambda item: item[0])

    def load(self, channel: str, samples: Sequence[Tuple[int, float]]) -> None:
        series = self._samples.setdefault(channel, [])
        series.extend(samples)
        series.sort(key=lambda item: item[0])

    def window(self, channel: str, start: int, end: int) -> List[Tuple[int, float]]:
        if end - start + 1 != EXCERPT_POINT_COUNT:
            raise ExcerptError(
                f"short segment must hold exactly {EXCERPT_POINT_COUNT} points, "
                f"got {end - start + 1}"
            )
        series = self._samples.get(channel, [])
        wanted = {start + i for i in range(EXCERPT_POINT_COUNT)}
        points = [(ts, raw) for ts, raw in series if ts in wanted]
        if len(points) != EXCERPT_POINT_COUNT:
            missing = sorted(wanted - {ts for ts, _ in points})
            raise ExcerptError(
                f"channel {channel} missing samples at {missing[:3]}..."
            )
        return points


class ExcerptService:
    def __init__(
        self,
        store: StreamStore,
        scales: ScaleRegistry,
        ranges: RangeRegistry,
    ) -> None:
        self.store = store
        self.scales = scales
        self.ranges = ranges

    def preview(
        self, customer: str, channel: str, start: int, end: int,
    ) -> Excerpt:
        """Build an unsigned excerpt exactly as sign-off would freeze it."""
        return self._build(customer, channel, start, end)

    def sign(
        self, customer: str, channel: str, start: int, end: int,
    ) -> Excerpt:
        excerpt = self._build(customer, channel, start, end)
        excerpt.signed = True
        excerpt.signed_at = time.time_ns()
        excerpt.digest = excerpt.fingerprint()
        return excerpt

    def _build(
        self, customer: str, channel: str, start: int, end: int,
    ) -> Excerpt:
        # Gate: no deliverable may reference a range statement that has not
        # fully arrived.
        self.ranges.require_complete(channel)
        points = self.store.window(channel, start, end)
        scale = self.scales.scale_at(channel, start)
        rng = self.ranges.range_for_version(channel, scale.version)

        # Cross-check that every reading sits inside the declared span.
        rendered = [scale.apply(raw) for _, raw in points]
        for value in rendered:
            if not rng.contains(value):
                raise RangeError(
                    f"reading {value} outside {rng.lower}..{rng.upper} on "
                    f"{channel}"
                )

        return Excerpt(
            excerpt_id=uuid.uuid4().hex,
            customer=customer,
            channel=channel,
            start=start,
            end=end,
            scale_version=scale.version,
            unit=scale.unit,
            gain=scale.gain,
            offset=scale.offset,
            lower=rng.lower,
            upper=rng.upper,
            points=points,
        )

    @staticmethod
    def reopen(excerpt: Excerpt) -> List[Reading]:
        """Render a signed excerpt from its frozen snapshot alone."""
        if not excerpt.signed:
            raise ExcerptError(
                f"excerpt {excerpt.excerpt_id} is not signed; cannot reopen"
            )
        if excerpt.fingerprint() != excerpt.digest:
            raise ExcerptError(
                f"excerpt {excerpt.excerpt_id} digest mismatch: frozen "
                "package was tampered with"
            )
        return excerpt.render()
