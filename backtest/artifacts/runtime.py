"""Runtime bridge from reporting output paths to generation publication."""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Iterable, Protocol

from core.exceptions import DataValidationError

from .generation import ArtifactSource, GenerationSnapshot, publish_artifact_generation, stage_artifact_generation

if TYPE_CHECKING:
    from backtest.result import RunResult
    from strategies.descriptor import LoadedStrategyDescriptor


class _PublicationControl(Protocol):
    def check_cancelled(self) -> None: ...

    def begin_completion(self) -> None: ...


def project_run_result_artifacts(
    *,
    cfg,
    result: RunResult,
    strategy_descriptor: LoadedStrategyDescriptor | None,
    control: _PublicationControl,
    defer_publish: bool,
    logger=None,
) -> RunResult:
    """Project an already computed result under the output owner's lock."""
    from backtest.reporting.single_stock_outputs import plot_single_stock_result
    from backtest.result import CurvePayload, SinglePayload
    from core.runtime.output_lock import output_run_lock
    from strategies.spec import write_complete_strategy_spec

    from .generation import abort_pending_generation

    if result.identity.strategy_name is not None and strategy_descriptor is None:
        raise DataValidationError("strategy output requires the loaded strategy descriptor")
    control.check_cancelled()
    started_at = time.perf_counter()
    timings = dict(result.timings_sec)
    output_root = Path(cfg.paths.signal_data).parent
    with output_run_lock(output_root, run_id=result.identity.run_id, purpose="result_publication"):
        control.check_cancelled()
        try:
            if not defer_publish:
                control.begin_completion()
            if strategy_descriptor is not None:
                contract_path = Path(cfg.paths.signal_data) / "strategy_spec.json"
                contract_path.parent.mkdir(parents=True, exist_ok=True)
                write_complete_strategy_spec(contract_path, strategy_descriptor.contract)
            if bool(cfg.run.plot_net_value):
                plot_started = time.perf_counter()
                payload = result.payload
                if isinstance(payload, SinglePayload):
                    plot_single_stock_result(cfg=cfg, payload=payload, logger=logger)
                elif isinstance(payload, CurvePayload) and payload.equity_curve is not None:
                    from backtest.netvalue.plot import plot_net_value

                    if not payload.equity_curve.empty:
                        plot_net_value(payload.equity_curve)
                if bool(cfg.run.profile_timing):
                    timings["plot_net_value"] = time.perf_counter() - plot_started
            write_run_result_artifacts(cfg=cfg, result=result, defer_publish=defer_publish)
        except Exception as exc:
            try:
                abort_pending_generation(output_root, result.identity.run_id)
            except Exception as cleanup_error:
                exc.add_note(f"result projection cleanup failed: {cleanup_error}")
            raise
    elapsed = time.perf_counter() - started_at
    if bool(cfg.run.profile_timing):
        timings["artifact_projection"] = elapsed
    return replace(
        result, timings_sec=MappingProxyType(timings), duration_sec=float(result.duration_sec or 0.0) + elapsed
    )


def stage_run_result_artifacts(
    *, cfg, run_id: str, sources: Iterable[ArtifactSource], defer_publish: bool
) -> GenerationSnapshot | None:
    sources = tuple(sources)
    if not sources:
        return None
    output_root = Path(cfg.paths.signal_data).parent
    stage_artifact_generation(output_root, run_id, sources)
    if defer_publish:
        return None
    return publish_artifact_generation(output_root, run_id)


def write_run_result_artifacts(*, cfg, result, defer_publish: bool) -> GenerationSnapshot | None:
    from backtest.reporting.artifact_outputs import write_run_result_outputs
    from core.runtime.output_lock import output_run_lock

    output_root = Path(cfg.paths.signal_data).parent
    with output_run_lock(output_root, run_id=result.identity.run_id, purpose="artifact_projection"):
        sources = write_run_result_outputs(cfg=cfg, result=result)
        return stage_run_result_artifacts(
            cfg=cfg, run_id=result.identity.run_id, sources=sources, defer_publish=defer_publish
        )


__all__ = ["project_run_result_artifacts", "stage_run_result_artifacts", "write_run_result_artifacts"]
