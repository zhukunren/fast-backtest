"""Panel-only batch signal execution with optional parallelization for large panels."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from backtest.panel_native import (
    ColumnStore,
    PricePanel,
)
from core import resolve_worker_count
from core.exceptions import ConfigurationError, DataValidationError
from core.logging import log_info, log_warn
from core.universe import UniverseResolution, build_config_universe_spec
from data.trade_calendar import compute_trade_date_offset

from .engine_batch_support import (
    _backtest_stock_code_list,
    _load_stock_industry_map,
    _should_attach_industry_to_signals,
    build_backtest_universe_df,
    resolve_backtest_universe,
    resolve_backtest_stock_codes,
)
from .pipeline_result import BatchBacktestResult


_PANEL_SOURCES = frozenset({"parquet"})

# Threshold for considering stock-range partitioning (number of rows)
# Only panels exceeding this size are candidates for parallel partitioning
# Can be overridden via config: cfg.performance.parallel_partition_threshold
_LARGE_PANEL_ROW_THRESHOLD = 100_000

# Maximum number of partitions to bound merge overhead
# Can be overridden via config: cfg.performance.parallel_partition_max
_MAX_PARTITIONS = 32
_PARALLEL_MEMORY_GUARD_ROWS = 1_000_000
_PARALLEL_PARENT_MEMORY_RESERVE = 1 * 1024**3
_PARALLEL_WORKER_MEMORY_RESERVE = 2 * 1024**3


def _memory_safe_kernel_threads(
    panel_row_count: int,
    requested_threads: int,
    *,
    panel_frame: pd.DataFrame | None = None,
    stock_count: int | None = None,
    max_partitions: int | None = None,
) -> tuple[int, str | None]:
    """Limit in-process feature workers when temporary arrays may exhaust RAM.

    Workers share the immutable panel columns, so the estimate reserves the
    parent panel once and budgets temporary feature buffers per partition. It
    deliberately does not multiply the complete panel by the worker count.
    """
    requested = max(1, int(requested_threads))
    if requested <= 1:
        return requested, None
    try:
        import psutil

        available = int(psutil.virtual_memory().available)
    except Exception:
        # psutil is optional for library consumers. Preserve configured
        # behavior when it is unavailable and let the explicit OOM fallback
        # handle the failure.
        return requested, None

    if panel_frame is None:
        if int(panel_row_count) < _PARALLEL_MEMORY_GUARD_ROWS:
            return requested, None
        parent_reserve = _PARALLEL_PARENT_MEMORY_RESERVE
        worker_reserve = _PARALLEL_WORKER_MEMORY_RESERVE // 4
        safe = min(requested, (available - parent_reserve) // worker_reserve)
    else:
        try:
            panel_bytes = max(
                0,
                int(panel_frame.memory_usage(index=True, deep=True).sum()),
            )
        except Exception:
            # A failed footprint probe must not make a valid run fail. The
            # explicit fallback still protects correctness if workers OOM.
            return requested, None
        parent_reserve = (_PARALLEL_PARENT_MEMORY_RESERVE // 2) + panel_bytes
        units = max(1, int(stock_count or requested))
        configured_max = max(2, int(max_partitions or requested))
        safe = 1
        for candidate in range(requested, 1, -1):
            partition_count = max(1, min(candidate, units, configured_max))
            partition_bytes = (panel_bytes + partition_count - 1) // partition_count
            worker_reserve = max(256 * 1024**2, partition_bytes * 2)
            required = parent_reserve + candidate * worker_reserve
            if available >= required:
                safe = candidate
                break

    if safe < 2:
        return 1, (
            "可用内存不足以安全启动 panel worker "
            f"(available_mb={available // 1024**2}, "
            f"required_parent_mb={parent_reserve // 1024**2})"
        )
    if safe < requested:
        return int(safe), (
            f"按可用内存将 panel worker 从 {requested} 限制为 {safe} "
            f"(available_mb={available // 1024**2}, "
            f"reserved_parent_mb={parent_reserve // 1024**2})"
        )
    return requested, None


def panel_source_from_env(cfg=None) -> str:
    from data.market_panel import panel_source_from_env as _impl

    return _impl(cfg)


def panel_path_from_env(*, cfg=None) -> str:
    from data.market_panel import panel_path_from_env as _impl

    return _impl(cfg=cfg)


def preload_panel_ohlcv_result(*args, **kwargs):
    from data.market_panel import preload_panel_ohlcv_result as _impl

    return _impl(*args, **kwargs)


def _record_stage(
    timings: dict[str, float],
    *,
    enabled: bool,
    name: str,
    started: float,
) -> None:
    if enabled:
        timings[name] = timings.get(name, 0.0) + (time.perf_counter() - started)


def _resolve_batch_window(start_time: str, end_time: str, *, cfg, trade_calendar_cache):
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days <= 0:
        return None
    try:
        start_read, end_read = compute_trade_date_offset(
            start_time,
            end_time,
            offset_days,
            cfg=cfg,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code="ALL",
            offset_clamp_log=False,
            calendar_cache=trade_calendar_cache,
        )
        start_eval = pd.to_datetime(start_time, format="%Y%m%d", errors="raise").normalize()
        end_eval = pd.to_datetime(end_time, format="%Y%m%d", errors="raise").normalize()
    except Exception as exc:
        raise ConfigurationError(f"offset_days 总览计算失败: {exc}") from exc
    return start_read, end_read, start_eval, end_eval


def _resolve_batch_universe(ctx, *, cfg) -> tuple[UniverseResolution, pd.DataFrame | None]:
    universe_resolution = getattr(ctx, "universe_resolution", None)
    if universe_resolution is not None:
        return universe_resolution, None
    stock_code_list = getattr(ctx, "stock_code_list", None)
    if stock_code_list is not None:
        return (
            resolve_backtest_universe(
                cfg=cfg,
                stock_code_list=stock_code_list,
                strategy_spec=getattr(ctx, "spec", None),
            ),
            None,
        )

    universe_df = build_backtest_universe_df(cfg=cfg)
    codes = tuple(_backtest_stock_code_list(universe_df))
    return (
        UniverseResolution(
            spec=build_config_universe_spec(
                cfg=cfg,
                strategy_spec=getattr(ctx, "spec", None),
            ),
            stock_code_list=codes,
            source="config.backtest",
            metadata={
                "stock_basic_rows_after_filters": int(len(universe_df)),
                "resolved_count": len(codes),
            },
        ),
        universe_df,
    )


def _validate_panel_context(ctx):
    if ctx is None:
        raise ConfigurationError("run_backtest_all_stocks 需要显式传入 ctx。")
    descriptor = getattr(ctx, "strategy_descriptor", None)
    strategy = getattr(ctx, "strategy", None)
    if descriptor is None or strategy is None:
        raise ConfigurationError("panel batch execution requires strategy and descriptor")
    if getattr(descriptor, "strategy", None) is not strategy:
        raise ConfigurationError(
            "run context strategy must be the strategy owned by strategy_descriptor"
        )
    missing_hooks = [
        name
        for name in ("compute_features", "compute_signals")
        if not callable(getattr(strategy, name, None))
    ]
    if missing_hooks:
        raise ConfigurationError(
            "panel batch execution requires callable hooks: " + ", ".join(missing_hooks)
        )
    if getattr(descriptor, "plan", None) is None:
        raise ConfigurationError("panel batch execution requires a compiled StrategyPlan")
    return descriptor, strategy


def _check_partition_safety(descriptor, spec) -> tuple[bool, str | None]:
    """Check whether a strategy can be split into complete stock histories.

    Args:
        descriptor: Strategy descriptor with advanced features
        spec: Strategy spec with market features flag

    Returns:
        Tuple of (is_safe, reason_if_unsafe)

    Notes:
        A stock partition contains every available row for each assigned stock.
        This preserves grouped ``shift``/``rolling``/``pct_change`` operations.
        Cross-sectional stages are still supported when the executor runs them
        once on the merged full panel; only the feature producer is dispatched
        to workers.
    """
    feature_scope = str(getattr(spec, "feature_scope", "stock") or "stock").strip().casefold()
    if feature_scope != "stock":
        return False, "strategy feature_scope is not stock-local"

    strategy = getattr(descriptor, "strategy", None)
    if strategy is None:
        return False, "strategy descriptor does not own a strategy instance"

    # Worker processes reload a strategy module and therefore cannot preserve
    # mutations made to the parent strategy instance.  The standard panel
    # strategies are stateless; treat any explicit instance state or custom
    # reset lifecycle as a conservative signal to stay on the sequential path.
    try:
        instance_state = vars(strategy)
    except TypeError:
        instance_state = {}
    if instance_state:
        return False, "strategy instance carries mutable runtime state"

    from strategies.base import BaseStrategy

    reset_impl = getattr(type(strategy), "reset_runtime_state", None)
    if reset_impl is not BaseStrategy.reset_runtime_state:
        return False, "strategy defines a custom runtime-state lifecycle"

    if not bool(getattr(getattr(descriptor, "plan", None), "parallel_feature_safe", False)):
        return False, "strategy plan has no explicit pure stock feature kernel"

    return True, None


def _should_use_parallel_partitioning(
    panel_row_count: int,
    kernel_threads: int,
    descriptor,
    spec,
    *,
    cfg,
) -> tuple[bool, str | None]:
    """Determine if panel is safe and large enough for stock partitioning.

    Args:
        panel_row_count: Total number of rows in the panel
        kernel_threads: Number of feature workers configured
        descriptor: Strategy descriptor for safety check
        spec: Strategy spec for safety check
        cfg: Configuration object with performance settings

    Returns:
        Tuple of (should_use_parallel, reason_if_disabled)

    Notes:
        - Only uses parallelization when kernel_threads > 1 and panel exceeds threshold
        - Stock-local features remain eligible when later market/cross-section
          stages are explicitly run on the merged full panel.
    """
    # Get threshold from config
    threshold = int(
        getattr(
            cfg.performance,
            "parallel_partition_threshold",
            _LARGE_PANEL_ROW_THRESHOLD,
        )
    )
    if threshold < 0:
        raise ConfigurationError("parallel_partition_threshold must be >= 0")

    effective_threads = resolve_worker_count(kernel_threads, default=1)
    if effective_threads <= 1:
        return False, "kernel_threads <= 1"
    if panel_row_count < threshold:
        return False, f"panel rows {panel_row_count} below threshold {threshold}"

    is_safe, reason = _check_partition_safety(descriptor, spec)
    if not is_safe:
        return False, reason

    return True, None


def _resolve_partition_count(kernel_threads: int, unique_dates: int, *, cfg) -> int:
    """Resolve effective partition count based on jobs and available units.

    Args:
        kernel_threads: Configured feature worker count (-1 for all cores)
        unique_dates: Number of independent partition units (stocks in the
            production path; the historical name is kept for API compatibility).
        cfg: Configuration object with performance settings

    Returns:
        Effective partition count (between 2 and max_partitions)

    Notes:
        - Uses kernel_threads directly as partition count (one partition per worker)
        - Resolves kernel_threads=-1 to os.cpu_count()
        - Clamps to [2, min(unique_dates, max_partitions)]
    """
    effective_threads = resolve_worker_count(kernel_threads, default=1)
    if effective_threads <= 1 or int(unique_dates) <= 1:
        return 1

    # Use kernel_threads directly as partition count (one partition per worker)
    partition_count = effective_threads

    # Clamp to available dates (can't partition more than dates)
    partition_count = min(partition_count, unique_dates)

    # Get max from config
    max_partitions = int(getattr(cfg.performance, "parallel_partition_max", _MAX_PARTITIONS))
    if max_partitions < 2:
        raise ConfigurationError("parallel_partition_max must be >= 2")
    partition_count = min(partition_count, max_partitions)

    # Ensure at least 2 partitions if parallelizing
    partition_count = max(2, partition_count)

    return partition_count


def _partition_panel_by_stock_ranges(
    panel: PricePanel,
    n_partitions: int,
) -> list[tuple[int, int, int, int]]:
    """Split a sealed panel into contiguous, complete stock ranges.

    Returned values are ``(row_start, row_stop, stock_start, stock_stop)``.
    Tasks use stock bounds to create zero-copy parent-panel views. A stock is
    never split between workers, so all time-series history remains available.
    """
    row_count = int(panel.row_count)
    if row_count == 0 or n_partitions <= 1:
        return [(0, row_count, 0, len(panel.index.stock_codes))]

    stock_offsets = np.asarray(panel.index.stock_offsets, dtype=np.int64)
    stock_count = len(panel.index.stock_codes)
    actual_partitions = min(int(n_partitions), stock_count)
    if actual_partitions <= 1:
        return [(0, row_count, 0, stock_count)]

    # Pick boundaries close to equal row counts while enforcing at least one
    # whole stock per partition.  This is deterministic for a fixed panel.
    boundaries = [0]
    for partition_index in range(1, actual_partitions):
        target_row = row_count * partition_index / actual_partitions
        candidate = int(np.searchsorted(stock_offsets, target_row, side="left"))
        lower = boundaries[-1] + 1
        upper = stock_count - (actual_partitions - partition_index)
        candidate = max(lower, min(candidate, upper))
        boundaries.append(candidate)
    boundaries.append(stock_count)

    partitions: list[tuple[int, int, int, int]] = []
    for index in range(actual_partitions):
        stock_start = int(boundaries[index])
        stock_stop = int(boundaries[index + 1])
        start = int(stock_offsets[stock_start])
        stop = int(stock_offsets[stock_stop])
        partitions.append((start, stop, stock_start, stock_stop))
    return partitions


def _execute_stock_feature_partition(
    task: tuple[int, int, int, int, PricePanel, object, object, object],
) -> tuple[int, int, dict[str, np.ndarray]]:
    """Compute one stock-range feature task in the current process."""
    if len(task) != 8:
        raise DataValidationError("invalid stock feature task payload")
    start, stop, stock_start, stock_stop, panel, descriptor, strategy, task_spec = task
    if not isinstance(panel, PricePanel):
        raise DataValidationError("stock feature task requires a sealed PricePanel")

    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    partition_panel = panel.stock_range(stock_start, stock_stop)
    if partition_panel.row_count != int(stop) - int(start):
        raise DataValidationError("stock feature task row range does not match panel view")
    store = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=strategy,
        spec=task_spec,
        profile_timing=False,
        timings={},
    ).compute_features(partition_panel)
    columns = {
        name: np.asarray(store.columns[name])
        for name in store.names
    }
    return int(start), int(stop), columns


def _merge_stock_feature_partition_results(
    panel: PricePanel,
    partition_results: list[tuple[int, int, dict[str, np.ndarray]]],
) -> ColumnStore:
    """Merge feature-only worker output into the original full panel."""
    if not partition_results:
        raise DataValidationError("parallel feature execution returned no partitions")

    ordered = sorted(partition_results, key=lambda item: item[0])
    expected_start = 0
    first_names = tuple(ordered[0][2])
    for index, (start, stop, columns) in enumerate(ordered):
        start = int(start)
        stop = int(stop)
        if start != expected_start or stop < start:
            raise DataValidationError(
                "parallel feature partitions do not cover a contiguous row space: "
                f"partition={index} start={start} expected={expected_start} stop={stop}"
            )
        if tuple(columns) != first_names:
            raise DataValidationError(
                "parallel feature partitions returned different columns: "
                f"partition={index} expected={first_names} got={tuple(columns)}"
            )
        expected_rows = stop - start
        for name in first_names:
            values = np.asarray(columns[name])
            if values.ndim != 1 or len(values) != expected_rows:
                raise DataValidationError(
                    f"parallel feature {name!r} has invalid partition length: "
                    f"expected={expected_rows} got={values.shape}"
                )
        expected_start = stop

    if expected_start != panel.row_count:
        raise DataValidationError(
            "parallel feature partitions do not cover the full panel: "
            f"covered={expected_start} rows={panel.row_count}"
        )

    merged_arrays = {
        name: np.empty(
            panel.row_count,
            dtype=np.asarray(ordered[0][2][name]).dtype,
        )
        for name in first_names
    }
    for start, stop, columns in ordered:
        for name in first_names:
            merged_arrays[name][int(start) : int(stop)] = np.asarray(columns[name])

    merged_store = ColumnStore(panel)
    for name, values in merged_arrays.items():
        merged_store.register(name, values, owner="parallel_panel")
    return merged_store


def _load_and_seal_panel(
    *,
    requested_codes: list[str],
    start_read: str,
    end_read: str,
    cfg,
    spec,
    descriptor,
    pit_snapshot,
    strategy_data_inputs,
    stock_industry_map,
    universe_df: pd.DataFrame | None,
    source: str,
    profile_timing: bool,
    timings: dict[str, float],
) -> tuple[PricePanel, pd.DataFrame, dict[str, object] | None]:
    from data.market_panel import read_price_panel

    preload_started = time.perf_counter()
    panel_frame = read_price_panel(
        requested_codes,
        start_date=start_read,
        end_date=end_read,
        columns=getattr(spec, "price_columns", None),
        cfg=cfg,
    )
    _record_stage(timings, enabled=profile_timing, name="panel_load", started=preload_started)
    if panel_frame is None or panel_frame.empty:
        raise DataValidationError(f"panel.source={source} 未读取到任何行情")

    if pit_snapshot is not None:
        panel_frame = pit_snapshot.universe_provider().filter_panel(
            panel_frame,
            stock_codes=requested_codes,
        )
        if panel_frame.empty:
            raise DataValidationError("PIT universe filters all panel rows")

    advanced = descriptor.advanced
    if advanced.auxiliary_data or advanced.reference_series:
        from strategies.point_in_time import apply_declared_data_inputs

        if pit_snapshot is not None:
            strategy_data_inputs = pit_snapshot.strategy_data_inputs(advanced)
        started = time.perf_counter()
        panel_frame = apply_declared_data_inputs(
            panel_frame,
            advanced,
            strategy_data_inputs,
        )
        _record_stage(
            timings,
            enabled=profile_timing,
            name="panel_align_declared_inputs",
            started=started,
        )

    if pit_snapshot is not None and _should_attach_industry_to_signals(cfg):
        panel_frame = pit_snapshot.industry_provider().join_panel(panel_frame)
    elif stock_industry_map is not None and "industry" not in panel_frame.columns:
        panel_frame["industry"] = panel_frame["stock_code"].map(stock_industry_map)

    seal_started = time.perf_counter()
    panel = PricePanel.from_frame(panel_frame)
    _record_stage(timings, enabled=profile_timing, name="panel_seal", started=seal_started)
    panel_codes = list(panel.index.stock_codes)
    if not panel_codes:
        raise DataValidationError(f"panel.source={source} 未读取到任何股票")
    missing_codes = sorted(set(requested_codes) - set(panel_codes), key=str.casefold)
    if missing_codes:
        log_warn(
            "panel 未覆盖全部请求股票，已过滤缺行情股票: "
            f"missing={len(missing_codes)} sample={', '.join(missing_codes[:5])}"
        )
    if stock_industry_map is not None:
        stock_industry_map = {
            code: stock_industry_map[code]
            for code in panel_codes
            if code in stock_industry_map
        }
    return panel, panel_frame, stock_industry_map


def _execute_panel_plan(
    *,
    panel: PricePanel,
    panel_frame: pd.DataFrame,
    descriptor,
    strategy,
    spec,
    cfg,
    profile_timing: bool,
    timings: dict[str, float],
) -> tuple[ColumnStore, np.ndarray, np.ndarray, tuple[str, ...]]:
    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    kernel_threads = int(getattr(cfg.performance, "kernel_threads", 1))
    effective_threads = resolve_worker_count(kernel_threads, default=1)
    stock_count = len(panel.index.stock_codes)
    max_partitions = int(getattr(cfg.performance, "parallel_partition_max", _MAX_PARTITIONS))
    if max_partitions < 2:
        raise ConfigurationError("parallel_partition_max must be >= 2")
    memory_safe_threads, memory_reason = _memory_safe_kernel_threads(
        panel.row_count,
        effective_threads,
        panel_frame=panel_frame,
        stock_count=stock_count,
        max_partitions=max_partitions,
    )
    if memory_safe_threads != effective_threads:
        log_warn(
            "panel 并行度已按可用内存调整: "
            f"requested_workers={effective_threads} effective_workers={memory_safe_threads}"
            + (f" reason={memory_reason}" if memory_reason else "")
        )
    effective_threads = memory_safe_threads
    use_parallel, disable_reason = _should_use_parallel_partitioning(
        panel.row_count,
        effective_threads,
        descriptor,
        spec,
        cfg=cfg,
    )
    if not use_parallel and memory_reason and effective_threads <= 1:
        disable_reason = memory_reason
    if stock_count <= 1 and use_parallel:
        use_parallel = False
        disable_reason = "panel contains fewer than two stocks"

    if not use_parallel:
        if kernel_threads != 1:
            log_info(f"并行分区已禁用: {disable_reason}")
        result = DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=strategy,
            spec=spec,
            profile_timing=profile_timing,
            timings=timings,
        ).execute(panel)
        return result.column_store, result.buy_raw, result.sell_raw, result.column_store.names

    partition_count = _resolve_partition_count(effective_threads, stock_count, cfg=cfg)
    partitions = _partition_panel_by_stock_ranges(panel, partition_count)
    worker_count = min(effective_threads, len(partitions))
    log_info(
        f"panel 行数={panel.row_count}，按完整股票历史启用并行特征计算 "
        "（信号阶段回主进程完整 panel） "
        f"(requested_kernel_threads={kernel_threads}, workers={worker_count}, "
        f"partitions={len(partitions)})"
    )
    log_info(f"股票分区完成: 行数分布={[stop - start for start, stop, _, _ in partitions]}")
    tasks = [
        (start, stop, stock_start, stock_stop, panel, descriptor, strategy, spec)
        for start, stop, stock_start, stock_stop in partitions
    ]
    partition_started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="panel-feature") as executor:
        futures = [executor.submit(_execute_stock_feature_partition, task) for task in tasks]
        feature_results = [future.result() for future in futures]
    _record_stage(
        timings,
        enabled=profile_timing,
        name="batch_panel_parallel_execution",
        started=partition_started,
    )

    merge_started = time.perf_counter()
    column_store = _merge_stock_feature_partition_results(panel, feature_results)
    feature_names = column_store.names
    del feature_results, tasks, partitions
    signal_result = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=strategy,
        spec=spec,
        profile_timing=profile_timing,
        timings=timings,
    ).execute_signal_stage(panel, column_store)
    column_store, buy_raw, sell_raw = (
        signal_result.column_store,
        signal_result.buy_raw,
        signal_result.sell_raw,
    )
    _record_stage(
        timings,
        enabled=profile_timing,
        name="batch_panel_merge_partitions",
        started=merge_started,
    )
    log_info(
        f"股票分区合并完成: 总行数={panel.row_count}, "
        f"特征列数={len(column_store.names)}"
    )
    return column_store, buy_raw, sell_raw, feature_names


def run_backtest_all_stocks(
    start_time: str,
    end_time: str,
    *,
    execution_policy=None,
    compute_metrics_override: bool | None = None,
    ctx,
) -> BatchBacktestResult:
    """Build every stock signal from one normalized market panel."""
    descriptor, strategy = _validate_panel_context(ctx)
    # The context spec is the runtime contract used by the parent pipeline.
    # Keep workers on that same object when callers supply an explicitly
    # resolved/overridden spec; ordinary contexts use ``descriptor.spec``.
    spec = getattr(ctx, "spec", None)
    if spec is None:
        spec = descriptor.spec
    cfg = ctx.cfg
    source = panel_source_from_env(cfg)
    if source not in _PANEL_SOURCES:
        raise ConfigurationError(
            "panel batch execution requires panel.source=parquet"
        )

    profile_timing = bool(getattr(cfg.run, "profile_timing", False))
    timings: dict[str, float] = {}
    resolved_window = _resolve_batch_window(
        start_time,
        end_time,
        cfg=cfg,
        trade_calendar_cache=getattr(ctx, "trade_calendar_cache", None),
    )
    start_read = resolved_window[0] if resolved_window is not None else start_time
    end_read = resolved_window[1] if resolved_window is not None else end_time

    universe_resolution, universe_df = _resolve_batch_universe(ctx, cfg=cfg)
    requested_codes = list(universe_resolution.stock_code_list)
    pit_snapshot = getattr(ctx, "pit_snapshot", None)
    stock_industry_map = None
    if _should_attach_industry_to_signals(cfg) and pit_snapshot is None:
        stock_industry_map = _load_stock_industry_map(
            cfg=cfg,
            stock_code_list=requested_codes,
            universe_df=universe_df,
        )

    panel, panel_frame, stock_industry_map = _load_and_seal_panel(
        requested_codes=requested_codes,
        start_read=start_read,
        end_read=end_read,
        cfg=cfg,
        spec=spec,
        descriptor=descriptor,
        pit_snapshot=pit_snapshot,
        strategy_data_inputs=getattr(ctx, "strategy_data_inputs", None),
        stock_industry_map=stock_industry_map,
        universe_df=universe_df,
        source=source,
        profile_timing=profile_timing,
        timings=timings,
    )

    log_info(
        f"panel.source={source} 已加载批量行情: "
        f"stocks={len(panel.index.stock_codes)} rows={panel.row_count}"
    )

    cache_context = None
    if getattr(ctx, "execution_cache", None) is not None:
        from .engine_batch_cache import (
            build_execution_cache_context,
            restore_cached_batch,
        )

        cache_context = build_execution_cache_context(
            ctx,
            panel=panel,
            start_date=start_read,
            end_date=end_read,
            descriptor=descriptor,
            spec=spec,
            sidecar_payload=stock_industry_map,
        )
        cached_batch = restore_cached_batch(
            cache_context,
            panel=panel,
            descriptor=descriptor,
            strategy=strategy,
            spec=spec,
            profile_timing=profile_timing,
            timings=timings,
            resolved_window=resolved_window,
        )
        if cached_batch is not None:
            return cached_batch

    column_store, buy_raw, sell_raw, feature_names = _execute_panel_plan(
        panel=panel,
        panel_frame=panel_frame,
        descriptor=descriptor,
        strategy=strategy,
        spec=spec,
        cfg=cfg,
        profile_timing=profile_timing,
        timings=timings,
    )

    if cache_context is not None:
        from .engine_batch_cache import publish_execution_cache

        publish_execution_cache(
            cache_context,
            panel=panel,
            column_store=column_store,
            feature_names=feature_names,
            buy_raw=buy_raw,
            sell_raw=sell_raw,
        )
    return BatchBacktestResult(
        summaries=[],
        price_panel=panel,
        column_store=column_store,
        buy_raw=buy_raw,
        sell_raw=sell_raw,
        resolved_window=resolved_window,
        summary_df=None,
        stage_timings_sec=timings or None,
    )


__all__ = [
    "build_backtest_universe_df",
    "panel_path_from_env",
    "panel_source_from_env",
    "preload_panel_ohlcv_result",
    "resolve_backtest_stock_codes",
    "run_backtest_all_stocks",
]
