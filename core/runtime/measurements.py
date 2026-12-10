"""Units for non-duration measurements emitted by the panel profiler."""

from collections.abc import Iterable
from typing import TypedDict

_COUNT_FIELDS = frozenset(
    {
        "batch_shared_feature_node_count",
        "batch_shared_parallel_date_batches",
        "batch_shared_parallel_date_tasks",
        "batch_shared_parallel_stock_batches",
        "batch_shared_parallel_stock_tasks",
        "panel_parallel_cpu_tokens",
        "panel_parallel_requested_workers",
        "panel_parallel_workers",
    }
)


def profile_unit(name: str) -> str:
    if name in _COUNT_FIELDS:
        return "count"
    return "bytes" if name == "panel_parallel_scratch_bytes" else "seconds"


class StockCoverage(TypedDict):
    requested_stock_count: int
    loaded_stock_count: int
    missing_stock_count: int
    missing_stock_codes: list[str]


def stock_coverage(requested: Iterable[str], loaded: Iterable[str]) -> StockCoverage:
    requested_set = set(requested)
    missing = sorted(requested_set.difference(loaded), key=str.casefold)
    return {
        "requested_stock_count": len(requested_set),
        "loaded_stock_count": len(requested_set) - len(missing),
        "missing_stock_count": len(missing),
        "missing_stock_codes": missing,
    }
