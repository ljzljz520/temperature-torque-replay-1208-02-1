"""File-backed repository for signed excerpts and their supporting registries.

Every write lands via a temporary file + atomic rename so a crash cannot leave
a half-written sign-off.  Signed excerpts are immutable on disk: replacing one
is refused unless the caller explicitly retracts it first.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Dict, List

from .errors import ExcerptError
from .excerpts import Excerpt
from .ranges import RangeRegistry
from .scales import ScaleRegistry


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        os.unlink(tmp_name)
        raise


class ExcerptRepository:
    def __init__(self, root: str | os.PathLike) -> None:
        self.root = Path(root)
        self.excerpt_dir = self.root / "excerpts"
        self.scales_path = self.root / "scales.json"
        self.ranges_path = self.root / "ranges.json"
        self.excerpt_dir.mkdir(parents=True, exist_ok=True)

    def _path_for(self, excerpt_id: str) -> Path:
        return self.excerpt_dir / f"{excerpt_id}.json"

    def save(self, excerpt: Excerpt) -> None:
        if not excerpt.signed:
            raise ExcerptError(
                f"excerpt {excerpt.excerpt_id} must be signed before filing"
            )
        target = self._path_for(excerpt.excerpt_id)
        if target.exists():
            raise ExcerptError(
                f"signed excerpt {excerpt.excerpt_id} is immutable"
            )
        _atomic_write_json(target, excerpt.to_dict())

    def load(self, excerpt_id: str) -> Excerpt:
        target = self._path_for(excerpt_id)
        if not target.exists():
            raise ExcerptError(f"unknown excerpt: {excerpt_id}")
        with target.open(encoding="utf-8") as handle:
            return Excerpt.from_dict(json.load(handle))

    def list_ids(self, customer: str | None = None) -> List[str]:
        ids: List[str] = []
        for path in sorted(self.excerpt_dir.glob("*.json")):
            if customer is None:
                ids.append(path.stem)
                continue
            with path.open(encoding="utf-8") as handle:
                if json.load(handle).get("customer") == customer:
                    ids.append(path.stem)
        return ids

    def load_all(self, customer: str | None = None) -> List[Excerpt]:
        return [self.load(excerpt_id) for excerpt_id in self.list_ids(customer)]

    def save_scales(self, scales: ScaleRegistry) -> None:
        _atomic_write_json(self.scales_path, scales.to_dict())

    def load_scales(self) -> ScaleRegistry:
        with self.scales_path.open(encoding="utf-8") as handle:
            return ScaleRegistry.from_dict(json.load(handle))

    def save_ranges(self, ranges: RangeRegistry) -> None:
        _atomic_write_json(self.ranges_path, ranges.to_dict())

    def load_ranges(self) -> RangeRegistry:
        with self.ranges_path.open(encoding="utf-8") as handle:
            return RangeRegistry.from_dict(json.load(handle))
