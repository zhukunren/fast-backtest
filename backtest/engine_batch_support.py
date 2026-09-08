"""Universe and industry helpers for panel batch execution."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import time
from typing import Iterable

import numpy as np
import pandas as pd

from backtest.panel_native import ColumnStore, PricePanel
from core import resolve_worker_count
from core.caching.price_frame import normalize_price_cache_code
from core.exceptions import ConfigurationError, DataValidationError
from core.logging import log_info, log_warn
from core.universe import (
    UniverseResolution,
    build_config_universe_spec,
    build_runtime_symbols_universe_spec,
)
from data import get_all_stocks
from trading.market_rules import is_st_name


def _normalize_stock_code_key(value: object) -> str:
    return normalize_price_cache_code(value)


def _normalized_nonempty_stock_codes(values: Iterable[object]) -> list[str]:
    out: list[str] = []
    for value in values:
        code = _normalize_stock_code_key(value)
        if code:
            out.append(code)
    return out


def _st_stock_mask(stock_name_series: pd.Series) -> pd.Series:
    return stock_name_series.map(is_st_name)


def _should_attach_industry_to_signals(cfg) -> bool:
    portfolio_cfg = getattr(cfg, "portfolio", None)
    if portfolio_cfg is None:
        return False
    if not bool(getattr(portfolio_cfg, "enable_group_diversify", False)):
        return False
    group_by = str(
        getattr(portfolio_cfg, "diversify_group_by", "none") or ""
    ).strip().lower()
    return group_by == "industry"


def _normalize_stock_industry_frame(
    universe_df: pd.DataFrame,
) -> pd.DataFrame | None:
    if universe_df is None or universe_df.empty:
        return None
    if "stock_code" not in universe_df.columns or "industry" not in universe_df.columns:
        return None

    work_df = universe_df.loc[:, ["stock_code", "industry"]].copy()
    work_df["stock_code"] = work_df["stock_code"].map(_normalize_stock_code_key)
    work_df = work_df.loc[work_df["stock_code"].ne("")]
    return None if work_df.empty else work_df


def _build_stock_industry_map_from_df(
    universe_df: pd.DataFrame,
    *,
    stock_code_list: list[str] | None = None,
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
        for stock_code, industry in work_df[["stock_code", "industry"]].itertuples(
            index=False,
            name=None,
        )
    }


def _load_stock_industry_map(
    *,
    cfg,
    stock_code_list: list[str],
    universe_df: pd.DataFrame | None = None,
) -> dict[str, object]:
    if not stock_code_list:
        return {}
    source = get_all_stocks(cfg=cfg) if universe_df is None else universe_df
    return _build_stock_industry_map_from_df(
        source,
        stock_code_list=stock_code_list,
    )


def _record_stage(
    timings: dict[str, float],
    *,
    enabled: bool,
    name: str,
    started: float,
) -> None:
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
        panel_frame = pit_snapshot.universe_provider().annotate_panel(
            panel_frame,
            stock_codes=requested_codes,
            exclude_st=bool(cfg.backtest.exclude_st),
        )
    elif "stock_name" not in panel_frame.columns:
        names_frame = get_all_stocks(cfg=cfg) if universe_df is None else universe_df
        if "stock_name" in names_frame.columns:
            names = names_frame.assign(
                stock_code=names_frame["stock_code"].map(_normalize_stock_code_key)
            ).drop_duplicates("stock_code").set_index("stock_code")["stock_name"]
            panel_frame["stock_name"] = panel_frame["stock_code"].map(names)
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


def execute_panel_plan(
    *,
    panel: PricePanel,
    panel_frame: pd.DataFrame,
    descriptor,
    strategy,
    spec,
    cfg,
    profile_timing: bool,
    timings: dict[str, float],
    partition_worker=None,
) -> tuple[ColumnStore, np.ndarray, np.ndarray, tuple[str, ...]]:
    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    kernel_threads = int(getattr(cfg.performance, "kernel_threads", 1))
    effective_threads = resolve_worker_count(kernel_threads, default=1)
    if effective_threads <= 1:
        result = DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=strategy,
            spec=spec,
            profile_timing=profile_timing,
            timings=timings,
        ).execute(panel)
        return result.column_store, result.buy_raw, result.sell_raw, result.feature_names

    from .engine_batch_parallel_support import (
        _LARGE_PANEL_ROW_THRESHOLD,
        _MAX_PARTITIONS,
        _execute_stock_feature_partition,
        _memory_safe_kernel_threads,
        _merge_stock_feature_partition_results,
        _partition_panel_by_stock_ranges,
        _resolve_partition_count,
        _should_use_parallel_partitioning,
    )

    stock_count = len(panel.index.stock_codes)
    date_count = len(panel.index.date_offsets) - 1
    max_partitions = int(getattr(cfg.performance, "parallel_partition_max", _MAX_PARTITIONS))
    if max_partitions < 2:
        raise ConfigurationError("parallel_partition_max must be >= 2")
    plan = getattr(descriptor, "plan", None)
    feature_graph = getattr(plan, "feature_graph", None)
    scratch_bytes_per_row = (
        sum(max(0, int(getattr(node, "scratch_bytes_per_row", 0))) for node in feature_graph.nodes)
        if feature_graph is not None
        else 0
    )
    memory_safe_threads, memory_reason = _memory_safe_kernel_threads(
        panel.row_count,
        effective_threads,
        panel_frame=panel_frame,
        stock_count=max(stock_count, date_count),
        max_partitions=max_partitions,
        scratch_bytes_per_row=scratch_bytes_per_row,
    )
    if memory_safe_threads != effective_threads:
        log_warn(
            "panel 并行度已按可用内存调整: "
            f"requested_workers={effective_threads} effective_workers={memory_safe_threads}"
            + (f" reason={memory_reason}" if memory_reason else "")
        )
    effective_threads = memory_safe_threads
    use_feature_parallel, feature_disable_reason = _should_use_parallel_partitioning(
        panel.row_count,
        effective_threads,
        descriptor,
        spec,
        cfg=cfg,
    )
    if not use_feature_parallel and memory_reason and effective_threads <= 1:
        feature_disable_reason = memory_reason
    if stock_count <= 1 and use_feature_parallel:
        use_feature_parallel = False
        feature_disable_reason = "panel contains fewer than two stocks"
    advanced = getattr(descriptor, "advanced", None)
    cross_section_transforms = getattr(advanced, "cross_section_transforms", ())
    graph_parallel = bool(
        feature_graph is not None
        and any(
            bool(getattr(node, "deterministic", False))
            and bool(getattr(node, "parallel_safe", False))
            for node in feature_graph.nodes
        )
    )
    signal_kernel = getattr(plan, "signal_kernel", None)
    signal_kernel_parallel = bool(
        signal_kernel is not None
        and bool(getattr(signal_kernel, "deterministic", False))
        and bool(getattr(signal_kernel, "parallel_safe", False))
    )
    graph_signal_parallel = bool(
        feature_graph is not None
        and any(
            str(getattr(node, "scope", "")).strip().casefold()
            in {"date", "date_group", "row"}
            for node in feature_graph.nodes
        )
    )
    threshold = int(
        getattr(cfg.performance, "parallel_partition_threshold", _LARGE_PANEL_ROW_THRESHOLD)
    )
    stage_parallel_candidate = (
        effective_threads > 1
        and panel.row_count >= threshold
        and date_count > 1
        and bool(
            getattr(spec, "use_market_features", False)
            or cross_section_transforms
            or graph_parallel
            or signal_kernel_parallel
        )
    ) or (
        effective_threads > 1
        and panel.row_count >= threshold
        and (stock_count > 1 or date_count > 1 or panel.row_count > 1)
        and (graph_parallel or signal_kernel_parallel)
    )
    use_signal_stage_parallel = bool(stage_parallel_candidate)
    if not use_feature_parallel and not use_signal_stage_parallel:
        if kernel_threads != 1:
            log_info(f"并行计算已禁用: {feature_disable_reason}")
        result = DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=strategy,
            spec=spec,
            profile_timing=profile_timing,
            timings=timings,
        ).execute(panel)
        return result.column_store, result.buy_raw, result.sell_raw, result.feature_names
    if use_feature_parallel:
        partition_count = _resolve_partition_count(effective_threads, stock_count, cfg=cfg)
        partitions = _partition_panel_by_stock_ranges(panel, partition_count)
        worker_count = min(effective_threads, len(partitions))
    else:
        partitions = []
        worker_count = min(effective_threads, max_partitions, max(stock_count, date_count, panel.row_count))
    worker_count = max(2, int(worker_count))
    log_info(
        "panel 纯计算阶段启用受控并行 "
        f"(requested_kernel_threads={kernel_threads}, workers={worker_count}, "
        f"stock_feature_parallel={use_feature_parallel}, "
        f"cross_section_parallel={use_signal_stage_parallel})"
    )
    if partitions:
        log_info(f"股票分区完成: 行数分布={[stop - start for start, stop, _, _ in partitions]}")
    executor_context = ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="panel-kernel")
    worker = partition_worker or _execute_stock_feature_partition
    with executor_context as executor:
        if use_feature_parallel:
            tasks = [
                (start, stop, stock_start, stock_stop, panel, descriptor, strategy, spec)
                for start, stop, stock_start, stock_stop in partitions
            ]
            partition_started = time.perf_counter()
            futures = [executor.submit(worker, task) for task in tasks]
            feature_results = [future.result() for future in futures]
            _record_stage(
                timings,
                enabled=profile_timing,
                name="batch_panel_parallel_execution",
                started=partition_started,
            )
            merge_started = time.perf_counter()
            column_store = _merge_stock_feature_partition_results(panel, feature_results)
            _record_stage(
                timings,
                enabled=profile_timing,
                name="batch_panel_merge_partitions",
                started=merge_started,
            )
            del feature_results, tasks, partitions
            log_info(
                f"股票分区合并完成: 总行数={panel.row_count}, "
                f"特征列数={len(column_store.names)}"
            )
        else:
            column_store = None
        executor_runner = DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=strategy,
            spec=spec,
            profile_timing=profile_timing,
            timings=timings,
            parallel_executor=executor,
            parallel_workers=worker_count,
            parallel_signal_stages=bool(graph_signal_parallel or signal_kernel_parallel or not feature_graph),
        )
        result = (
            executor_runner.execute(panel)
            if column_store is None
            else executor_runner.execute_signal_stage(panel, column_store)
        )
        column_store, buy_raw, sell_raw = result.column_store, result.buy_raw, result.sell_raw
    return column_store, buy_raw, sell_raw, result.feature_names


def build_backtest_universe_df(*, cfg) -> pd.DataFrame:
    all_stocks = get_all_stocks(cfg=cfg)
    st_mask: pd.Series | None = None
    stock_code_series = all_stocks["stock_code"].astype(str)

    if "stock_name" in all_stocks.columns:
        st_mask = _st_stock_mask(all_stocks["stock_name"])

    cond = pd.Series(True, index=all_stocks.index)
    if cfg.backtest.exclude_bj:
        cond &= ~stock_code_series.str.contains("BJ", na=False)
    if cfg.backtest.exclude_st:
        if st_mask is None:
            log_warn("exclude_st=1 但股票池缺少 stock_name 列，已跳过名称 ST 过滤。")
        else:
            cond &= ~st_mask
    if cfg.backtest.universe_prefixes:
        cond &= stock_code_series.str.startswith(cfg.backtest.universe_prefixes)
    return all_stocks.loc[cond].reset_index(drop=True)


def _backtest_stock_code_list(universe_df: pd.DataFrame) -> list[str]:
    return universe_df["stock_code"].astype(str).tolist()


def resolve_backtest_stock_codes(*, cfg) -> list[str]:
    return list(resolve_backtest_universe(cfg=cfg).stock_code_list)


def resolve_backtest_universe(
    *,
    cfg,
    stock_code_list: Iterable[object] | None = None,
    strategy_spec: object | None = None,
) -> UniverseResolution:
    if stock_code_list is not None:
        raw_codes = list(stock_code_list)
        normalized_codes = tuple(_normalized_nonempty_stock_codes(raw_codes))
        return UniverseResolution(
            spec=build_runtime_symbols_universe_spec(
                symbols=normalized_codes,
                cfg=cfg,
                strategy_spec=strategy_spec,
            ),
            stock_code_list=normalized_codes,
            source="runtime.stock_code_list",
            metadata={
                "input_count": len(raw_codes),
                "resolved_count": len(normalized_codes),
            },
        )

    universe_df = build_backtest_universe_df(cfg=cfg)
    stock_codes = tuple(_backtest_stock_code_list(universe_df))
    return UniverseResolution(
        spec=build_config_universe_spec(cfg=cfg, strategy_spec=strategy_spec),
        stock_code_list=stock_codes,
        source="config.backtest",
        metadata={
            "stock_basic_rows_after_filters": int(len(universe_df)),
            "resolved_count": len(stock_codes),
        },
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
