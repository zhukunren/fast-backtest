"""Runtime bridge from reporting output paths to generation publication."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .generation import (
    GenerationSnapshot,
    publish_artifact_generation,
    stage_artifact_generation,
)
from .sources import sources_from_output_paths


def stage_run_result_artifacts(
    *,
    cfg,
    run_id: str,
    written_paths: Iterable[Path],
    defer_publish: bool,
) -> GenerationSnapshot | None:
    sources = sources_from_output_paths(cfg, tuple(Path(path) for path in written_paths))
    if not sources:
        return None
    output_root = Path(cfg.paths.signal_data).parent
    stage_artifact_generation(output_root, run_id, sources)
    if defer_publish:
        return None
    return publish_artifact_generation(output_root, run_id)


def write_run_result_artifacts(*, cfg, result, defer_publish: bool) -> GenerationSnapshot | None:
    from backtest.reporting.artifact_outputs import write_run_result_outputs

    written_paths = write_run_result_outputs(cfg=cfg, result=result)
    return stage_run_result_artifacts(
        cfg=cfg,
        run_id=result.identity.run_id,
        written_paths=written_paths,
        defer_publish=defer_publish,
    )


__all__ = ["stage_run_result_artifacts", "write_run_result_artifacts"]
