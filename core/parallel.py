"""Multi-core parallelization utilities using joblib.

This module provides utilities for parallelizing backtest operations across multiple cores.
It uses joblib for robust parallel execution with proper error handling and progress tracking.

Usage:
    from core.parallel import parallel_apply

    results = parallel_apply(
        func=my_backtest_function,
        items=strategy_list,
        n_jobs=24,
        desc="Running backtests"
    )
"""
from __future__ import annotations

from typing import Callable, Iterable, TypeVar

T = TypeVar("T")
R = TypeVar("R")


def parallel_apply(
    func: Callable[[T], R],
    items: Iterable[T],
    *,
    n_jobs: int = 1,
    desc: str = "Processing",
    backend: str = "loky",
    verbose: int = 0,
) -> list[R]:
    """Apply a function to items in parallel using joblib.

    Args:
        func: Function to apply to each item. Must be picklable.
        items: Iterable of items to process.
        n_jobs: Number of parallel jobs. 1 means sequential (no parallelization).
               -1 means use all available cores.
        desc: Description for progress bar (only shown if tqdm available and n_jobs > 1).
        backend: Joblib backend ('loky', 'threading', 'multiprocessing').
               'loky' is default and recommended for CPU-bound tasks.
        verbose: Joblib verbosity level (0-50). 0 = silent.

    Returns:
        List of results in the same order as input items.

    Notes:
        - When n_jobs=1, executes sequentially without joblib overhead.
        - Input data should be read-only to ensure thread safety.
        - Use 'loky' backend for isolated processes (default).
        - Use 'threading' backend if sharing large numpy arrays (GIL-limited).
        - Progress tracking requires tqdm to be installed.

    Example:
        >>> def process_strategy(module: str) -> dict:
        ...     return run_backtest(module)
        >>>
        >>> results = parallel_apply(
        ...     func=process_strategy,
        ...     items=["strat_a", "strat_b", "strat_c"],
        ...     n_jobs=3,
        ...     desc="Backtesting strategies"
        ... )
    """
    effective_n_jobs = get_effective_n_jobs(n_jobs, default=1)
    items_list = list(items)
    if not items_list:
        return []

    # Sequential execution when n_jobs=1 (backward compatibility for debugging)
    if effective_n_jobs == 1:
        return [func(item) for item in items_list]

    # Parallel execution using joblib
    try:
        from joblib import Parallel, delayed
    except ImportError as exc:
        raise ImportError(
            "joblib is required for parallel execution. "
            "Install it with: pip install joblib"
        ) from exc

    # Build progress wrapper if tqdm is available
    progress_wrapper = _build_progress_wrapper(
        len(items_list),
        desc,
        effective_n_jobs,
    )

    results = Parallel(n_jobs=effective_n_jobs, backend=backend, verbose=verbose)(
        delayed(func)(item) for item in progress_wrapper(items_list)
    )

    return results


def _build_progress_wrapper(total: int, desc: str, n_jobs: int):
    """Build a progress wrapper if tqdm is available, otherwise return identity function."""
    if n_jobs <= 1:
        return lambda x: x

    try:
        from tqdm import tqdm
        return lambda items: tqdm(items, total=total, desc=desc, unit="item")
    except ImportError:
        # tqdm not available, return identity function
        return lambda x: x


def get_effective_n_jobs(n_jobs: int | None, *, default: int = 1) -> int:
    """Resolve n_jobs parameter to an effective number of parallel workers.

    Args:
        n_jobs: Requested number of jobs. None uses default. -1 uses all cores.
        default: Default value when n_jobs is None.

    Returns:
        Effective number of jobs (>= 1).
    """
    if n_jobs is None:
        resolved_default = int(default)
        if resolved_default <= 0:
            raise ValueError("default n_jobs must be >= 1")
        return resolved_default

    if n_jobs == -1:
        try:
            import os
            return max(1, os.cpu_count() or 1)
        except Exception:
            return 1

    resolved = int(n_jobs)
    if resolved == 0 or resolved < -1:
        raise ValueError("n_jobs must be >= 1 or -1")
    return resolved


__all__ = [
    "parallel_apply",
    "get_effective_n_jobs",
]
