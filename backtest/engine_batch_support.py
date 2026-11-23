"""Universe and industry helpers for panel batch execution."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Iterable

import numpy as np
import pandas as pd

from backtest.panel_native import ColumnStore, PricePanel
from core import resolve_worker_count
from core.caching.price_frame import normalize_price_cache_code
from core.exceptions import ConfigurationError, DataValidationError
from core.logging import log_info, log_warn
from core.panel_storage import frame_memory_bytes
from core.universe import UniverseResolution, build_config_universe_spec, build_runtime_symbols_universe_spec
from data import get_all_stocks
from data.universe_utils import annotate_historical_st, historical_st_columns


def _normalize_stock_code_key(value: object) -> str:
    return normalize_price_cache_code(value)


def _normalized_nonempty_stock_codes(values: Iterable[object]) -> list[str]:
    out: list[str] = []
    for value in values:
        code = _normalize_stock_code_key(value)
        if code:
            out.append(code)
    return out


def _should_attach_industry_to_signals(cfg) -> bool:
    portfolio_cfg = getattr(cfg, "portfolio", None)
    if portfolio_cfg is None:
        return False
    if not bool(getattr(portfolio_cfg, "enable_group_diversify", False)):
        return False
    group_by = str(getattr(portfolio_cfg, "diversify_group_by", "none") or "").strip().lower()
    return group_by == "industry"


def _normalize_stock_industry_frame(universe_df: pd.DataFrame) -> pd.DataFrame | None:
    if universe_df is None or universe_df.empty:
        return None
    if "stock_code" not in universe_df.columns or "industry" not in universe_df.columns:
        return None

    work_df = universe_df.loc[:, ["stock_code", "industry"]].copy()
    work_df["stock_code"] = work_df["stock_code"].map(_normalize_stock_code_key)
    work_df = work_df.loc[work_df["stock_code"].ne("")]
    return None if work_df.empty else work_df


def _build_stock_industry_map_from_df(
    universe_df: pd.DataFrame, *, stock_code_list: list[str] | None = None
) -> dict[str, object]:
    work_df = _normalize_stock_industry_frame(universe_df)
    if work_df is None:
        return {}
    if stock_code_list:
        keep_codes = set(_normalized_nonempty_stock_codes(stock_code_list))
        work_df = work_df.loc[work_df["stock_code"].isin(keep_codes)]
    if work_df.empty:
        return {}

    work_df = work_df.drop_duplicates(subset=["stock_code"], keep="first")
    return {
        stock_code: industry
        for stock_code, industry in work_df[["stock_code", "industry"]].itertuples(index=False, name=None)
    }


def _load_stock_industry_map(
    *, cfg, stock_code_list: list[str], universe_df: pd.DataFrame | None = None
) -> dict[str, object]:
    if not stock_code_list:
        return {}
    source = get_all_stocks(cfg=cfg) if universe_df is None else universe_df
    return _build_stock_industry_map_from_df(source, stock_code_list=stock_code_list)


def _record_stage(timings: dict[str, float], *, enabled: bool, name: str, started: float) -> None:
    if enabled:
        timings[name] = timings.get(name, 0.0) + (time.perf_counter() - started)


def load_and_seal_panel(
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
    market_inputs=None,
) -> tuple[PricePanel, int, dict[str, object] | None]:
    from data.market_panel import read_price_panel

    preload_started = time.perf_counter()
    advanced = descriptor.advanced
    daily_st = pit_snapshot is None and bool(getattr(getattr(cfg, "backtest", None), "exclude_st", False))
    require_buy_eligibility = daily_st or pit_snapshot is not None
    price_columns = getattr(spec, "price_columns", None)
    if market_inputs is not None:
        shared = market_inputs.load(
            cfg=cfg,
            stock_codes=requested_codes,
            start_date=start_read,
            end_date=end_read,
            columns=price_columns,
            daily_st=daily_st,
        )
        if pit_snapshot is None and not (advanced.auxiliary_data or advanced.reference_series):
            _record_stage(timings, enabled=profile_timing, name="panel_load", started=preload_started)
            annotation_started = time.perf_counter()
            panel = market_inputs.annotate(shared, cfg=cfg, industry_map=stock_industry_map)
            _record_stage(timings, enabled=profile_timing, name="panel_seal", started=annotation_started)
            memory_bytes = sum(array.nbytes for array in panel.columns.values()) + sum(
                getattr(panel.index, name).nbytes
                for name in (
                    "stock_id_by_row",
                    "stock_offsets",
                    "date_id_by_row",
                    "rows_by_date",
                    "date_offsets",
                    "next_row_by_row",
                )
            )
            return _finish_panel_load(
                panel,
                memory_bytes,
                stock_industry_map,
                requested_codes,
                source,
                require_buy_eligibility=require_buy_eligibility,
            )
        panel_frame = market_inputs.frame(shared)
    else:
        panel_frame = read_price_panel(
            requested_codes,
            start_date=start_read,
            end_date=end_read,
            columns=historical_st_columns(price_columns) if daily_st else price_columns,
            cfg=cfg,
        )
    _record_stage(timings, enabled=profile_timing, name="panel_load", started=preload_started)
    if panel_frame is None or panel_frame.empty:
        raise DataValidationError(f"panel.source={source} 未读取到任何行情")
    if pit_snapshot is not None:
        panel_frame = pit_snapshot.universe_provider().annotate_panel(
            panel_frame, stock_codes=requested_codes, exclude_st=bool(cfg.backtest.exclude_st)
        )
    elif daily_st and market_inputs is None:
        panel_frame = annotate_historical_st(panel_frame)
    elif "stock_name" not in panel_frame.columns:
        names_frame = get_all_stocks(cfg=cfg) if universe_df is None else universe_df
        if "stock_name" in names_frame.columns:
            names = (
                names_frame.assign(stock_code=names_frame["stock_code"].map(_normalize_stock_code_key))
                .drop_duplicates("stock_code")
                .set_index("stock_code")["stock_name"]
            )
            panel_frame["stock_name"] = panel_frame["stock_code"].map(names)
    if advanced.auxiliary_data or advanced.reference_series:
        from strategies.point_in_time import apply_declared_data_inputs

        if pit_snapshot is not None:
            strategy_data_inputs = pit_snapshot.strategy_data_inputs(advanced)
        started = time.perf_counter()
        panel_frame = apply_declared_data_inputs(panel_frame, advanced, strategy_data_inputs)
        _record_stage(timings, enabled=profile_timing, name="panel_align_declared_inputs", started=started)
    if pit_snapshot is not None and _should_attach_industry_to_signals(cfg):
        panel_frame = pit_snapshot.industry_provider().join_panel(panel_frame)
    elif stock_industry_map is not None and "industry" not in panel_frame.columns:
        panel_frame["industry"] = panel_frame["stock_code"].map(stock_industry_map)
    seal_started = time.perf_counter()
    panel = PricePanel.from_frame(panel_frame)
    panel_memory_bytes = frame_memory_bytes(panel_frame) + sum(
        getattr(panel.index, name).nbytes
        for name in (
            "stock_id_by_row",
            "stock_offsets",
            "date_id_by_row",
            "rows_by_date",
            "date_offsets",
            "next_row_by_row",
        )
    )
    _record_stage(timings, enabled=profile_timing, name="panel_seal", started=seal_started)
    return _finish_panel_load(
        panel,
        panel_memory_bytes,
        stock_industry_map,
        requested_codes,
        source,
        require_buy_eligibility=require_buy_eligibility,
    )


def _finish_panel_load(
    panel, panel_memory_bytes, stock_industry_map, requested_codes, source, *, require_buy_eligibility
):
    panel_codes = list(panel.index.stock_codes)
    if not panel_codes:
        raise DataValidationError(f"panel.source={source} 未读取到任何股票")
    if require_buy_eligibility and panel.universe_eligible is None:
        raise DataValidationError("the configured universe requires buy eligibility on the sealed market panel")
    missing_codes = sorted(set(requested_codes) - set(panel_codes), key=str.casefold)
    if missing_codes:
        log_warn(
            "panel 未覆盖全部请求股票，已过滤缺行情股票: "
            f"missing={len(missing_codes)} sample={', '.join(missing_codes[:5])}"
        )
    if stock_industry_map is not None:
        stock_industry_map = {code: stock_industry_map[code] for code in panel_codes if code in stock_industry_map}
    return panel, int(panel_memory_bytes), stock_industry_map


def execute_panel_plan(
    *,
    panel: PricePanel,
    panel_memory_bytes: int,
    descriptor,
    strategy,
    spec,
    cfg,
    profile_timing: bool,
    timings: dict[str, float],
    execution_cache=None,
    node_cache_identity=None,
    runtime_resources=None,
    check_cancelled: Callable[[], None] | None = None,
) -> tuple[ColumnStore, np.ndarray, np.ndarray, tuple[str, ...]]:
    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    kernel_threads = getattr(cfg.performance, "kernel_threads", 1)
    auto_mode = isinstance(kernel_threads, str) and kernel_threads.strip().casefold() == "auto"
    try:
        requested_threads = resolve_worker_count(-1 if auto_mode else int(kernel_threads), default=1)
    except (TypeError, ValueError):
        raise ConfigurationError("performance.kernel_threads must be an integer, -1, or auto") from None
    effective_threads = requested_threads
    if effective_threads <= 1:
        result = DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=strategy,
            spec=spec,
            profile_timing=profile_timing,
            timings=timings,
            execution_cache=execution_cache,
            node_cache_identity=node_cache_identity,
            check_cancelled=check_cancelled,
        ).execute(panel)
        return result.column_store, result.buy_raw, result.sell_raw, result.feature_names

    from .engine_batch_parallel_common import (
        _LARGE_PANEL_ROW_THRESHOLD,
        _MAX_PARTITIONS,
        _reserve_parallel_execution_plan,
        _resolve_parallel_execution_plan,
    )
    from .engine_batch_parallel_support import _check_partition_safety, _execute_stock_feature_partitions

    stock_count = len(panel.index.stock_codes)
    date_count = len(panel.index.date_offsets) - 1
    max_partitions = int(getattr(cfg.performance, "parallel_partition_max", _MAX_PARTITIONS))
    if max_partitions < 2:
        raise ConfigurationError("parallel_partition_max must be >= 2")
    plan = getattr(descriptor, "plan", None)
    feature_plan = getattr(plan, "feature_plan", None)
    if feature_plan is None:
        shared_plan = getattr(plan, "shared_plan", None)
        feature_plan = getattr(shared_plan, "feature_plan", None)
    feature_nodes = tuple(getattr(feature_plan, "nodes", ()))
    scratch_bytes_per_row = sum(max(0, int(getattr(node, "scratch_bytes_per_row", 0))) for node in feature_nodes)
    schedule = _resolve_parallel_execution_plan(
        requested_threads,
        panel_row_count=panel.row_count,
        units=max(stock_count, date_count, panel.row_count),
        panel_memory_bytes=panel_memory_bytes,
        auto_mode=auto_mode,
        max_partitions=max_partitions,
        scratch_bytes_per_row=scratch_bytes_per_row,
        threshold=int(getattr(cfg.performance, "parallel_partition_threshold", _LARGE_PANEL_ROW_THRESHOLD)),
        runtime_resources=runtime_resources,
    )
    effective_threads = schedule.actual_workers
    memory_reason = schedule.reason
    if effective_threads != requested_threads:
        log_warn(
            "panel 并行度已按统一调度器调整: "
            f"requested_workers={schedule.requested_workers} effective_workers={effective_threads}"
            + (f" reason={memory_reason}" if memory_reason else "")
        )
    if effective_threads <= 1:
        result = DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=strategy,
            spec=spec,
            profile_timing=profile_timing,
            timings=timings,
            parallel_signal_stages=False,
            execution_cache=execution_cache,
            node_cache_identity=node_cache_identity,
            check_cancelled=check_cancelled,
        ).execute(panel)
        return result.column_store, result.buy_raw, result.sell_raw, result.feature_names
    advanced = getattr(descriptor, "advanced", None)
    cross_section_specs = getattr(advanced, "cross_section_specs", ())
    signal_kernel = getattr(plan, "signal_kernel", None)
    signal_kernel_parallel = bool(
        signal_kernel is not None
        and bool(getattr(signal_kernel, "deterministic", False))
        and bool(getattr(signal_kernel, "parallel_safe", False))
    )
    threshold = int(getattr(cfg.performance, "parallel_partition_threshold", _LARGE_PANEL_ROW_THRESHOLD))
    stock_partition_safe, partition_reason = _check_partition_safety(descriptor, spec)
    stock_partition_candidate = bool(
        effective_threads > 1 and panel.row_count >= threshold and stock_count > 1 and stock_partition_safe
    )
    shared_feature_parallel = bool(
        panel.row_count >= threshold
        and max(stock_count, date_count) > 1
        and bool(getattr(feature_plan, "partition_parallel_safe", False))
    )
    stage_parallel_candidate = bool(
        effective_threads > 1
        and panel.row_count >= threshold
        and date_count > 1
        and bool(cross_section_specs or signal_kernel_parallel)
    )
    if not (stock_partition_candidate or stage_parallel_candidate or shared_feature_parallel):
        if requested_threads != 1 and memory_reason:
            log_info(f"共享 panel 计算保持串行: {memory_reason}")
        elif requested_threads != 1 and partition_reason:
            log_info(f"共享 panel 计算保持串行: {partition_reason}")
        result = DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=strategy,
            spec=spec,
            profile_timing=profile_timing,
            timings=timings,
            parallel_signal_stages=False,
            execution_cache=execution_cache,
            node_cache_identity=node_cache_identity,
            check_cancelled=check_cancelled,
        ).execute(panel)
        return result.column_store, result.buy_raw, result.sell_raw, result.feature_names
    worker_count = min(effective_threads, max_partitions, max(stock_count, date_count, panel.row_count))
    worker_count = max(2, int(worker_count))
    _reserve_parallel_execution_plan(schedule, runtime_resources)
    if profile_timing:
        timings["panel_parallel_requested_workers"] = float(schedule.requested_workers)
        timings["panel_parallel_workers"] = float(worker_count)
        timings["panel_parallel_cpu_tokens"] = float(schedule.cpu_tokens)
        timings["panel_parallel_scratch_bytes"] = float(schedule.scratch_bytes)
    log_info(
        "shared panel feature/signal stages enabled by unified budget scheduler "
        f"(requested_kernel_threads={schedule.requested_workers}, workers={worker_count}, "
        f"cpu_tokens={schedule.cpu_tokens}, scratch_bytes={schedule.scratch_bytes}, "
        f"cross_section_parallel={stage_parallel_candidate}"
        + f", shared_feature_parallel={shared_feature_parallel}"
        + (f", limited_reason={schedule.reason}" if schedule.reason else "")
        + ")"
    )
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="panel-signal") as executor:
        parallel_started = time.perf_counter()
        executor_kwargs = {
            "descriptor": descriptor,
            "strategy": strategy,
            "spec": spec,
            "profile_timing": profile_timing,
            "timings": timings,
            "parallel_executor": executor if stage_parallel_candidate or shared_feature_parallel else None,
            "parallel_workers": worker_count if stage_parallel_candidate or shared_feature_parallel else 1,
            "parallel_signal_stages": stage_parallel_candidate,
            "execution_cache": execution_cache,
            "node_cache_identity": node_cache_identity,
            "check_cancelled": check_cancelled,
        }
        if stock_partition_candidate and not shared_feature_parallel:
            feature_store = _execute_stock_feature_partitions(
                panel=panel,
                descriptor=descriptor,
                strategy=strategy,
                spec=spec,
                worker_count=worker_count,
                executor=executor,
            )
            _record_stage(timings, enabled=profile_timing, name="batch_panel_build_features", started=parallel_started)
            result = DecisionProgramExecutor(**executor_kwargs).execute_signal_stage(panel, feature_store)
        else:
            result = DecisionProgramExecutor(**executor_kwargs).execute(panel)
        _record_stage(timings, enabled=profile_timing, name="batch_panel_parallel_execution", started=parallel_started)
    column_store, buy_raw, sell_raw = result.column_store, result.buy_raw, result.sell_raw
    return column_store, buy_raw, sell_raw, result.feature_names


def build_backtest_universe_df(*, cfg) -> pd.DataFrame:
    """Resolve the load set; ST status is evaluated per panel row after reading prices."""
    all_stocks = get_all_stocks(cfg=cfg)
    stock_code_series = all_stocks["stock_code"].astype(str)

    cond = pd.Series(True, index=all_stocks.index)
    if cfg.backtest.exclude_bj:
        cond &= ~stock_code_series.str.contains("BJ", na=False)
    if cfg.backtest.universe_prefixes:
        cond &= stock_code_series.str.startswith(cfg.backtest.universe_prefixes)
    return all_stocks.loc[cond].reset_index(drop=True)


def _backtest_stock_code_list(universe_df: pd.DataFrame) -> list[str]:
    return universe_df["stock_code"].astype(str).tolist()


def resolve_backtest_stock_codes(*, cfg) -> list[str]:
    return list(resolve_backtest_universe(cfg=cfg).stock_code_list)


def resolve_backtest_universe(
    *, cfg, stock_code_list: Iterable[object] | None = None, strategy_spec: object | None = None
) -> UniverseResolution:
    if stock_code_list is not None:
        raw_codes = list(stock_code_list)
        normalized_codes = tuple(_normalized_nonempty_stock_codes(raw_codes))
        return UniverseResolution(
            spec=build_runtime_symbols_universe_spec(symbols=normalized_codes, cfg=cfg, strategy_spec=strategy_spec),
            stock_code_list=normalized_codes,
            source="runtime.stock_code_list",
            metadata={"input_count": len(raw_codes), "resolved_count": len(normalized_codes)},
        )

    universe_df = build_backtest_universe_df(cfg=cfg)
    stock_codes = tuple(_backtest_stock_code_list(universe_df))
    return UniverseResolution(
        spec=build_config_universe_spec(cfg=cfg, strategy_spec=strategy_spec),
        stock_code_list=stock_codes,
        source="config.backtest",
        metadata={"stock_basic_rows_after_filters": int(len(universe_df)), "resolved_count": len(stock_codes)},
    )


__all__ = [
    "_backtest_stock_code_list",
    "_build_stock_industry_map_from_df",
    "_load_stock_industry_map",
    "_normalized_nonempty_stock_codes",
    "_should_attach_industry_to_signals",
    "build_backtest_universe_df",
    "execute_panel_plan",
    "get_all_stocks",
    "load_and_seal_panel",
    "resolve_backtest_stock_codes",
    "resolve_backtest_universe",
]
