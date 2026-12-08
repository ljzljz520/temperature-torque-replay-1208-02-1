"""End-to-end demo of the replay console workflow.

Flow: register scale/range -> customer picks channel and range -> preview ->
sign -> seal delivery -> rename the channel's unit -> reopen the exact signed
version with its original unit and limits intact.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replay_console import (
    DeliveryService,
    ExcerptRepository,
    ExcerptService,
    Range,
    RangeRegistry,
    ScaleRegistry,
    StreamStore,
    reopen_all,
)


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        scales = ScaleRegistry()
        scales.register_channel("temp-1", "degC", gain=1.0)
        ranges = RangeRegistry()
        ranges.expect("temp-1", 1)

        store = StreamStore()
        store.load("temp-1", [(i, 20.0 + i * 0.5) for i in range(10)])
        service = ExcerptService(store, scales, ranges)

        # Range statement has not arrived: preview must be refused.
        try:
            service.preview("cust-1", "temp-1", 0, 9)
        except Exception as exc:
            print(f"[gate] preview blocked: {exc}")

        ranges.declare(Range("temp-1", 1, -20.0, 120.0))

        preview = service.preview("cust-1", "temp-1", 0, 9)
        print(f"[preview] {preview.channel} {preview.lower}..{preview.upper} "
              f"{preview.unit}, {len(preview.render())} points")

        signed = service.sign("cust-1", "temp-1", 0, 9)
        repo = ExcerptRepository(root / "repo")
        repo.save(signed)
        repo.save_scales(scales)
        repo.save_ranges(ranges)

        delivery = DeliveryService(ranges, root / "deliveries")
        path = delivery.seal("pkg-001", "cust-1", [signed])
        print(f"[sealed] {path.name}")

        # Customer reopens the version they received.
        readings = DeliveryService.open_package(path)
        print(f"[reopen] first={readings[0][0].value} {readings[0][0].unit} "
              f"last={readings[0][-1].value} {readings[0][-1].unit}")

        # Later the same-named channel changes unit on the live side.
        scales.update_unit("temp-1", "degF", valid_from=10_000)
        repo.save_scales(scales)
        live = scales.scale_at("temp-1", 10_001)
        print(f"[rename] live unit is now {live.unit} (v{live.version})")

        frozen = repo.load(signed.excerpt_id)
        frozen_readings = ExcerptService.reopen(frozen)
        units = {r.unit for r in frozen_readings}
        print(f"[reopen after rename] unit={units} limits="
              f"{frozen.lower}..{frozen.upper} first/last preserved="
              f"{frozen.first_point == signed.first_point and frozen.last_point == signed.last_point}")
        assert units == {"degC"}
        assert (frozen.lower, frozen.upper) == (-20.0, 120.0)

        results = reopen_all(repo)
        print(f"[parallel] reopened {len(results)} package(s) with 4 workers")
        print("DEMO OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
