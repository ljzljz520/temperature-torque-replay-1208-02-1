"""Parallel reopening of signed excerpts.

The performance target is three customers x 1000 ten-point excerpts each, all
reopened within two seconds on a four-core box.  Reopening is independent per
excerpt, so we fan out across a pool capped at four workers and verify each
frozen digest while rendering.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Dict, List, Sequence

from .excerpts import Excerpt, ExcerptService, Reading
from .repository import ExcerptRepository

FOUR_CORE_WORKERS = 4


@dataclass
class ReopenResult:
    excerpt_id: str
    customer: str
    readings: List[Reading]


def _reopen_one(excerpt: Excerpt) -> ReopenResult:
    readings = ExcerptService.reopen(excerpt)
    return ReopenResult(
        excerpt_id=excerpt.excerpt_id,
        customer=excerpt.customer,
        readings=readings,
    )


def reopen_all(
    repository: ExcerptRepository,
    *,
    customer: str | None = None,
    workers: int = FOUR_CORE_WORKERS,
) -> List[ReopenResult]:
    """Reopen every signed excerpt (optionally one customer's) in parallel."""
    if workers < 1:
        raise ValueError("workers must be >= 1")
    excerpts = repository.load_all(customer)
    if not excerpts:
        return []
    results: List[ReopenResult] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_reopen_one, excerpt) for excerpt in excerpts]
        for future in as_completed(futures):
            results.append(future.result())
    results.sort(key=lambda r: r.excerpt_id)
    return results


def reopen_by_customer(
    repository: ExcerptRepository,
    customers: Sequence[str],
    *,
    workers: int = FOUR_CORE_WORKERS,
) -> Dict[str, List[ReopenResult]]:
    grouped: Dict[str, List[ReopenResult]] = {}
    for customer in customers:
        grouped[customer] = reopen_all(
            repository, customer=customer, workers=workers
        )
    return grouped
