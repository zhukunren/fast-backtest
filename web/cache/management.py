"""Health inspection and retention operations for Web cache generations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backtest.artifacts.generation_pruning import plan_generation_prune, prune_artifact_generations
from core.runtime.output_lock import output_run_lock
from web.cache.generation import invalidate_web_cache_snapshot_cache, read_web_cache_state, web_cache_output_root


def inspect_current_web_cache(strategy_dir: Path) -> dict[str, Any]:
    state = read_web_cache_state(strategy_dir, force_validate=True)
    return {**state.generation_fields(), **state.attempt_fields()}


def plan_web_cache_prune(
    strategy_dir: Path,
    *,
    keep_last: int = 3,
    pinned_generation_ids: tuple[str, ...] = (),
    stale_staging_seconds: float = 24 * 60 * 60,
    now: float | None = None,
) -> dict[str, Any]:
    report = plan_generation_prune(
        web_cache_output_root(strategy_dir),
        keep_last=keep_last,
        pinned_generation_ids=pinned_generation_ids,
        stale_staging_seconds=stale_staging_seconds,
        now=now,
    )
    report["strategy_dir"] = str(Path(strategy_dir).resolve())
    return report


def prune_web_cache_generations(
    strategy_dir: Path,
    *,
    keep_last: int = 3,
    pinned_generation_ids: tuple[str, ...] = (),
    stale_staging_seconds: float = 24 * 60 * 60,
    apply: bool = False,
    now: float | None = None,
) -> dict[str, Any]:
    if not apply:
        return plan_web_cache_prune(
            strategy_dir,
            keep_last=keep_last,
            pinned_generation_ids=pinned_generation_ids,
            stale_staging_seconds=stale_staging_seconds,
            now=now,
        )
    with output_run_lock(strategy_dir, purpose="web_cache_prune"):
        report = prune_artifact_generations(
            web_cache_output_root(strategy_dir),
            keep_last=keep_last,
            pinned_generation_ids=pinned_generation_ids,
            stale_staging_seconds=stale_staging_seconds,
            apply=True,
            now=now,
        )
        invalidate_web_cache_snapshot_cache(strategy_dir)
    report["strategy_dir"] = str(Path(strategy_dir).resolve())
    return report


__all__ = ["inspect_current_web_cache", "plan_web_cache_prune", "prune_web_cache_generations"]
