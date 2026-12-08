"""Delivery packages handed to a customer.

A package bundles signed excerpts plus a manifest, but sealing it re-checks the
range-completeness gate for every involved channel: if any referenced channel's
range statement has not fully arrived, sealing fails and none of its excerpts
enter the package.  Packages are written atomically and can later be reopened
from disk without consulting any live registry.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Sequence

from .errors import DeliveryError, RangeError
from .excerpts import Excerpt, ExcerptService, Reading
from .ranges import RangeRegistry
from .repository import _atomic_write_json


@dataclass
class DeliveryPackage:
    package_id: str
    customer: str
    excerpt_ids: List[str]
    sealed_at: int
    manifest: dict


class DeliveryService:
    def __init__(self, ranges: RangeRegistry, out_root: str | os.PathLike) -> None:
        self.ranges = ranges
        self.out_root = Path(out_root)
        self.out_root.mkdir(parents=True, exist_ok=True)

    def seal(
        self, package_id: str, customer: str, excerpts: Sequence[Excerpt],
    ) -> Path:
        if not excerpts:
            raise DeliveryError("cannot seal an empty delivery package")
        seen = set()
        for excerpt in excerpts:
            if excerpt.customer != customer:
                raise DeliveryError(
                    f"excerpt {excerpt.excerpt_id} belongs to "
                    f"{excerpt.customer}, not {customer}"
                )
            if not excerpt.signed:
                raise DeliveryError(
                    f"excerpt {excerpt.excerpt_id} is unsigned"
                )
            if excerpt.excerpt_id in seen:
                raise DeliveryError(
                    f"duplicate excerpt in package: {excerpt.excerpt_id}"
                )
            seen.add(excerpt.excerpt_id)
            # Second gate: a range statement that has not fully arrived can
            # never enter any deliverable, even if the excerpt was built
            # earlier through another path.
            try:
                self.ranges.require_complete(excerpt.channel)
            except RangeError as exc:
                raise DeliveryError(str(exc)) from exc

        manifest = {
            "package_id": package_id,
            "customer": customer,
            "sealed_at": time.time_ns(),
            "channels": sorted({e.channel for e in excerpts}),
            "items": [
                {
                    "excerpt_id": e.excerpt_id,
                    "channel": e.channel,
                    "unit": e.unit,
                    "scale_version": e.scale_version,
                    "lower": e.lower,
                    "upper": e.upper,
                    "first_point": list(e.first_point),
                    "last_point": list(e.last_point),
                    "digest": e.digest,
                }
                for e in excerpts
            ],
        }
        package = {
            "manifest": manifest,
            "excerpts": [e.to_dict() for e in excerpts],
        }
        target = self.out_root / f"{package_id}.json"
        _atomic_write_json(target, package)
        return target

    @staticmethod
    def open_package(path: str | os.PathLike) -> List[List[Reading]]:
        """Reopen every excerpt of a sealed package from its frozen payload."""
        with Path(path).open(encoding="utf-8") as handle:
            package = json.load(handle)
        results: List[List[Reading]] = []
        for item in package["excerpts"]:
            excerpt = Excerpt.from_dict(item)
            results.append(ExcerptService.reopen(excerpt))
        return results
