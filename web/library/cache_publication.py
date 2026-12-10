"""Materialize and publish immutable Web library cache generations."""

from __future__ import annotations

import json
import math
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TypeVar
from uuid import uuid4

from backtest.artifacts import ArtifactSource
from backtest.reporting.market_state import compute_market_state_from_net_value_payload, summarize_market_state_payload
from backtest.result import CurvePayload, RunResult, TargetWeightExecutionArtifacts
from core.contracts.artifacts import (
    ARTIFACT_SCHEMA_VERSION,
    MARKET_STATE_SCHEMA_VERSION,
    RUN_METADATA_SCHEMA_VERSION,
    artifact_schema_fields,
)
from core.runtime.output_lock import output_run_lock
from web.cache.compatibility import build_projected_meta, copy_projected_artifacts, resolve_compatible_previous_cache
from web.cache.generation import (
    PreparedWebCacheGeneration,
    WebCachePointerIdentity,
    install_prepared_web_cache,
    invalidate_current_web_cache_if_expected,
    prepare_web_cache_generation,
)
from web.domains.library.catalog import invalidate_library_catalog_cache
from web.exporter import (
    build_daily_holdings_payload,
    build_net_value_payload,
    build_position_changes_payload,
    build_positions_cache_payload,
    build_trades_payload,
)
from web.library.benchmark import _build_benchmark_curves
from web.library.metadata import LIBRARY_ROOT, _local_source_file_name
from web.tasks.lease import current_task_lease

_T = TypeVar("_T")
_OUTPUT_PATH_NAMES = (
    "signal_data",
    "stock_data",
    "trade_data",
    "return_date",
    "return_date_with_returns",
    "net_value_unique_date",
)


def _publish_with_task_lease(action: Callable[[], _T], *, failure: bool = False) -> _T:
    lease = current_task_lease()
    return action() if lease is None else lease.publish(action, failure=failure)


def _activate_prepared_cache(
    prepared: PreparedWebCacheGeneration, output_files: tuple[tuple[Path, Path], ...] = (), *, failure: bool = False
) -> None:
    def install() -> None:
        for staged, destination in output_files:
            staged.replace(destination)
        install_prepared_web_cache(prepared)

    with output_run_lock(prepared.strategy_dir, run_id=prepared.generation.generation_id, purpose="web_cache_publish"):
        _publish_with_task_lease(install, failure=failure)
    invalidate_library_catalog_cache()


def _hide_cache_if_unchanged(strategy_dir: Path, expected: WebCachePointerIdentity) -> None:
    with output_run_lock(strategy_dir, purpose="web_cache_hide_failed"):
        hidden = _publish_with_task_lease(
            lambda: invalidate_current_web_cache_if_expected(strategy_dir, expected), failure=True
        )
    if hidden:
        invalidate_library_catalog_cache()


def _write_json_atomic(path: Path, payload: Any, *, default: Any | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, default=default)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{time.time_ns()}.tmp")
    try:
        tmp_path.write_text(text, encoding="utf-8")
        tmp_path.replace(path)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _remove_cache_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _write_json_or_remove(path: Path, payload: Any, *, default: Any | None = None) -> None:
    if payload is None:
        _remove_cache_file(path)
        return
    if isinstance(payload, (list, dict)) and not payload:
        _remove_cache_file(path)
        return
    _write_json_atomic(path, payload, default=default)


def _export_cache(run_result: RunResult, meta: dict[str, Any], cache_dir: Path, *, strategy_name: str = "") -> None:
    """Export one run result into a materialized cache directory."""
    cache_dir.mkdir(parents=True, exist_ok=True)

    # Build the validated net-value artifact once and derive the sparkline from
    # that same data. Reading the raw DataFrame here used to turn NaN values
    # into fake 1.0 points (or serialize Infinity) even when the net-value
    # artifact itself was rejected as invalid.
    nv_data = build_net_value_payload(run_result)
    sparkline = None
    if isinstance(nv_data, dict):
        raw_values = nv_data.get("net_value")
        if isinstance(raw_values, list):
            try:
                values = [float(value) for value in raw_values]
            except (TypeError, ValueError):
                values = []
            if values and all(math.isfinite(value) and value > 0 for value in values):
                arr = [round(value, 6) for value in values]
                step = max(1, len(arr) // 60)
                sparkline = arr[::step]
    meta = {**meta, **artifact_schema_fields("run_metadata", RUN_METADATA_SCHEMA_VERSION)}
    meta["sparkline"] = sparkline
    _write_json_atomic(cache_dir / "meta.json", meta, default=str)

    _write_json_or_remove(cache_dir / "net_value.json", nv_data)
    benchmark = None
    market_state = None
    if isinstance(nv_data, dict):
        benchmark_fields = _build_benchmark_curves(nv_data)
        if benchmark_fields:
            benchmark = {
                **artifact_schema_fields("benchmark_curves", ARTIFACT_SCHEMA_VERSION),
                "dates": nv_data["dates"],
                **benchmark_fields,
            }
        market_state = compute_market_state_from_net_value_payload(
            {**nv_data, **benchmark_fields}, name=strategy_name or cache_dir.parent.name
        )
    _write_json_or_remove(cache_dir / "benchmark.json", benchmark)
    if isinstance(market_state, dict):
        market_state = {**market_state, **artifact_schema_fields("market_state", MARKET_STATE_SCHEMA_VERSION)}
    _write_json_or_remove(cache_dir / "market_state.json", market_state)
    print(summarize_market_state_payload(market_state, name=strategy_name or cache_dir.parent.name))

    trades_data = build_trades_payload(run_result)
    _write_json_or_remove(cache_dir / "trades.json", trades_data)

    initial_asset_hint = (
        meta.get("config", {}).get("portfolio", {}).get("initial_capital") if isinstance(meta, dict) else None
    )
    daily_holdings = build_daily_holdings_payload(run_result, initial_asset_hint=initial_asset_hint)
    _write_json_or_remove(cache_dir / "daily_holdings.json", daily_holdings)

    positions_data = build_positions_cache_payload(run_result)
    _write_json_or_remove(cache_dir / "positions.json", positions_data)
    position_changes = build_position_changes_payload(run_result)
    _write_json_or_remove(cache_dir / "position_changes.json", position_changes)


def _cache_generation_id(meta: dict[str, Any], run_result: RunResult | None = None) -> str:
    run_id = str(meta.get("run_id") or "").strip()
    if not run_id and isinstance(run_result, RunResult):
        run_id = str(run_result.identity.run_id or "").strip()
    if run_id:
        return run_id
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return f"web_{stamp}_{uuid4().hex[:8]}"


def _publish_cache(
    run_result: RunResult, meta: dict[str, Any], strategy_dir: Path, *, output_cfg: Any | None = None
) -> None:
    lease = current_task_lease()
    if lease is not None:
        lease.checkpoint()
    strategy_dir.mkdir(parents=True, exist_ok=True)
    compatibility = resolve_compatible_previous_cache(strategy_dir, meta)
    projected_meta = dict(meta)
    if compatibility is not None:
        cache_config = meta.get("cache_config")
        source = cache_config.get("source") if isinstance(cache_config, dict) else None
        source_sha256 = str(source.get("sha256") or "") if isinstance(source, dict) else ""
        projected_meta = build_projected_meta(
            meta,
            compatibility.previous_meta,
            previous_generation_id=compatibility.snapshot.generation_id,
            strategy_source_sha256=source_sha256,
        )
    with (
        _stage_library_outputs(run_result, output_cfg) as output_files,
        tempfile.TemporaryDirectory(prefix=".web-cache-", dir=strategy_dir) as temp_dir,
    ):
        materialized = Path(temp_dir)
        _export_cache(run_result, projected_meta, materialized, strategy_name=strategy_dir.name)
        if compatibility is not None:
            copy_projected_artifacts(compatibility, materialized)
        # A successful Web run is the result the user just requested.  This
        # includes an explicit date window: the evaluation identity records
        # that it is ad hoc, while the current pointer makes the result
        # visible to the catalog and detail APIs.  Failed results use the
        # separate failure publication path below and replace the current
        # state so stale successful metrics cannot remain visible.
        generation_id = _cache_generation_id(projected_meta, run_result)
        with prepare_web_cache_generation(strategy_dir, generation_id, materialized) as prepared:
            _activate_prepared_cache(prepared, output_files)


def _library_output_paths(cfg: Any) -> dict[str, Path]:
    paths_cfg = getattr(cfg, "paths", None)
    missing_paths = [name for name in _OUTPUT_PATH_NAMES if getattr(paths_cfg, name, None) is None]
    if missing_paths:
        raise ValueError(f"Web output configuration is missing required paths: {', '.join(missing_paths)}")
    paths = {name: Path(getattr(paths_cfg, name)) for name in _OUTPUT_PATH_NAMES}
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    return paths


def _persist_library_outputs(run_result: RunResult, cfg: Any | None) -> tuple[ArtifactSource, ...]:
    if not isinstance(run_result, RunResult) or cfg is None:
        return ()
    from backtest.reporting.artifact_outputs import write_run_result_outputs

    paths = _library_output_paths(cfg)
    backtest_cfg = getattr(cfg, "backtest", None)
    output_cfg = SimpleNamespace(
        backtest=SimpleNamespace(
            benchmark_code=str(getattr(backtest_cfg, "benchmark_code", "399006.SZ") or "399006.SZ"),
            benchmark_name=str(getattr(backtest_cfg, "benchmark_name", "创业板指") or "创业板指"),
            benchmark_source_codes=getattr(backtest_cfg, "benchmark_source_codes", ("399006.SZ", "399006.SH")),
        ),
        run=SimpleNamespace(
            topn_candidate_factor=float(getattr(getattr(cfg, "run", None), "topn_candidate_factor", 1.0) or 1.0)
        ),
        portfolio=SimpleNamespace(engine=str(getattr(getattr(cfg, "portfolio", None), "engine", "legacy"))),
        paths=SimpleNamespace(**paths),
    )
    return write_run_result_outputs(cfg=output_cfg, result=run_result)


@contextmanager
def _stage_library_outputs(run_result: RunResult, cfg: Any | None) -> Iterator[tuple[tuple[Path, Path], ...]]:
    if cfg is None:
        yield ()
        return
    destinations = _library_output_paths(cfg)
    output_root = destinations["signal_data"].parent
    with ExitStack() as stack:
        stage_root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=".web-outputs-", dir=output_root)))
        staging_cfg = SimpleNamespace(
            paths=SimpleNamespace(**{name: stage_root / name for name in destinations}),
            backtest=getattr(cfg, "backtest", None),
            run=getattr(cfg, "run", None),
            portfolio=getattr(cfg, "portfolio", None),
        )
        same_volume_staging: dict[Path, Path] = {}
        replacements: dict[Path, Path] = {}
        for artifact in _persist_library_outputs(run_result, staging_cfg):
            relative = artifact.path.relative_to(stage_root)
            if len(relative.parts) == 1:
                destination = output_root / relative
            else:
                destination = destinations[relative.parts[0]].joinpath(*relative.parts[1:])
            parent = destination.parent
            parent.mkdir(parents=True, exist_ok=True)
            prepared_dir = same_volume_staging.get(parent)
            if prepared_dir is None:
                prepared_dir = Path(
                    stack.enter_context(tempfile.TemporaryDirectory(prefix=".web-outputs-ready-", dir=parent))
                )
                same_volume_staging[parent] = prepared_dir
            staged = prepared_dir / f"{uuid4().hex}-{destination.name}"
            shutil.move(artifact.path, staged)
            replacements[destination] = staged
        yield tuple((staged, destination) for destination, staged in replacements.items())


def _enrich_meta_with_run_result(meta: dict[str, Any], run_result: RunResult, *, status: str) -> dict[str, Any]:
    if not isinstance(meta, dict):
        meta = {}
    extra = meta.get("extra")
    if not isinstance(extra, dict):
        extra = {}
        meta["extra"] = extra
    extra["status"] = status

    if not isinstance(run_result, RunResult):
        raise TypeError("_enrich_meta_with_run_result requires RunResult")

    result = meta.get("result")
    if not isinstance(result, dict):
        result = {}
        meta["result"] = result

    payload = run_result.payload
    metrics = payload.metrics if isinstance(payload, CurvePayload) else None
    if metrics is not None:
        result["final_net_value"] = float(metrics.final_net_value)
        result["cum_return"] = float(metrics.final_net_value) - 1.0
        result["max_drawdown"] = float(metrics.max_drawdown)
        result["actual_segment_trade_count"] = int(metrics.actual_segment_trade_count)
        result["actual_segment_avg_trade_return"] = float(metrics.actual_segment_avg_trade_return)
        result["actual_segment_win_rate"] = float(metrics.actual_segment_win_rate)

    execution = payload.execution if isinstance(payload, CurvePayload) else None
    if isinstance(execution, TargetWeightExecutionArtifacts):
        portfolio_result = {
            "schema_version": 1,
            "mode": "target_weight",
            "engine": str(payload.engine_id),
            "target_row_count": int(len(execution.targets_df)),
            "intent_count": int(len(execution.intents_df)),
            "actual_position_count": int(len(execution.positions_df)),
            "daily_snapshot_count": int(len(execution.daily_position_snapshots)),
            "holdings_projection": "dynamic_portfolio",
        }
        meta["portfolio_result"] = portfolio_result
        result["portfolio_mode"] = portfolio_result["mode"]
        result["portfolio_engine"] = portfolio_result["engine"]

    if meta.get("duration_sec") in (None, "") and run_result.duration_sec is not None:
        meta["duration_sec"] = float(run_result.duration_sec)

    return meta


def _write_failure_cache(
    name: str, *, module: str, status: str, error: str | None, meta: dict[str, Any] | None = None
) -> None:
    strategy_dir = LIBRARY_ROOT / name
    failure_meta = dict(meta or {})
    # A failed attempt is the current Web state.  Do not let metrics copied
    # from an execution context, or an older result nested in metadata, make a
    # failed run look usable to catalog/detail consumers.
    for key in ("result", "sparkline", "equity_curve", "net_value"):
        failure_meta.pop(key, None)
    failure_meta.setdefault("timestamp", datetime.now().isoformat(timespec="seconds"))
    if module:
        failure_meta["strategy_module"] = module
    failure_meta["status"] = status
    extra = failure_meta.get("extra")
    if not isinstance(extra, dict):
        extra = {}
        failure_meta["extra"] = extra
    extra["status"] = status
    if error:
        extra["error"] = str(error)
        failure_meta["error"] = str(error)
    failure_meta.update(artifact_schema_fields("run_metadata", RUN_METADATA_SCHEMA_VERSION))
    strategy_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".web-cache-", dir=str(strategy_dir)) as temp_dir:
        materialized = Path(temp_dir)
        _write_json_atomic(materialized / "meta.json", failure_meta, default=str)
        with prepare_web_cache_generation(strategy_dir, _cache_generation_id(failure_meta), materialized) as prepared:
            _activate_prepared_cache(prepared, failure=True)


def _normalize_library_cache_meta(
    meta: dict[str, Any], *, name: str, module: str, source_path: Path | None
) -> dict[str, Any]:
    meta["strategy_module"] = module
    meta["library_strategy"] = {
        "name": name,
        "module": module,
        "source_file": _local_source_file_name(LIBRARY_ROOT / name, source_path),
    }
    config = meta.get("config")
    if isinstance(config, dict):
        strategy_config = config.get("strategy")
        if isinstance(strategy_config, dict):
            strategy_config["module"] = module
    return meta
