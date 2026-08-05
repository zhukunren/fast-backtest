"""Panel-only batch signal execution."""
from __future__ import annotations

import time

import pandas as pd

from core.exceptions import ConfigurationError, DataValidationError
from core.logging import log_info, log_warn
from core.universe import UniverseResolution, build_config_universe_spec
from data.trade_calendar import compute_trade_date_offset

from .engine_batch_panel import build_panel_signal_batch_result
from .engine_batch_support import (
    _backtest_stock_code_list,
    _load_stock_industry_map,
    _normalized_nonempty_stock_codes,
    _should_attach_industry_to_signals,
    build_backtest_universe_df,
    resolve_backtest_universe,
    resolve_backtest_stock_codes,
)
from .pipeline_result import BatchBacktestResult


_PANEL_SOURCES = frozenset({"auto", "parquet", "summary_table"})


def panel_source_from_env(cfg=None) -> str:
    from data.market_panel import panel_source_from_env as _impl

    return _impl(cfg)


def summary_table_from_env(*, cfg=None) -> str:
    from data.market_panel import summary_table_from_env as _impl

    return _impl(cfg=cfg)


def panel_path_from_env(*, cfg=None) -> str:
    from data.market_panel import panel_path_from_env as _impl

    return _impl(cfg=cfg)


def panel_batch_codes_from_env(*, cfg=None) -> int:
    from data.market_panel import panel_batch_codes_from_env as _impl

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


def _merge_stage_timings(
    timings: dict[str, float],
    values: dict[str, float] | None,
    *,
    enabled: bool,
) -> None:
    if not enabled or not isinstance(values, dict):
        return
    for name, value in sorted(values.items(), key=lambda item: item[0].casefold()):
        timings[name] = timings.get(name, 0.0) + float(value)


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
        for name in ("build_panel_features", "build_panel_signals")
        if not callable(getattr(strategy, name, None))
    ]
    if missing_hooks:
        raise ConfigurationError(
            "panel batch execution requires callable hooks: " + ", ".join(missing_hooks)
        )
    if getattr(ctx, "price_cache", None) is not None:
        raise ConfigurationError(
            "panel batch execution reads its configured full panel source; "
            "per-stock price_cache is not supported"
        )
    return descriptor, strategy


def _apply_strategy_panel_stages(
    panel: pd.DataFrame,
    *,
    descriptor,
    strategy,
    strategy_data_inputs,
    stock_code_list: list[str],
    spec,
    profile_timing: bool,
    timings: dict[str, float],
) -> pd.DataFrame:
    from backtest.market_rank import (
        attach_market_rank_columns_to_panel,
        build_market_rank_store_from_feature_panel,
    )
    from data.market_panel import _normalize_panel_frame
    from strategies.api import (
        apply_cross_section_stage,
        apply_declared_data_inputs,
        apply_panel_features,
        apply_panel_signals,
    )

    advanced = descriptor.advanced
    if advanced.auxiliary_data or advanced.reference_series:
        started = time.perf_counter()
        panel = apply_declared_data_inputs(panel, advanced, strategy_data_inputs)
        _record_stage(
            timings,
            enabled=profile_timing,
            name="batch_panel_apply_declared_data_inputs",
            started=started,
        )

    started = time.perf_counter()
    panel = apply_panel_features(
        panel,
        strategy=strategy,
        normalize_panel=_normalize_panel_frame,
    )
    _record_stage(
        timings,
        enabled=profile_timing,
        name="batch_panel_build_features",
        started=started,
    )

    if bool(getattr(spec, "use_market_features", False)):
        started = time.perf_counter()
        rank_store = build_market_rank_store_from_feature_panel(
            feature_panel=panel,
            stock_code_list=stock_code_list,
            spec=spec,
        )
        if rank_store is None:
            raise DataValidationError(
                "panel strategy declares market features but build_panel_features "
                "did not produce the declared source columns"
            )
        panel = attach_market_rank_columns_to_panel(panel, rank_store=rank_store)
        _record_stage(
            timings,
            enabled=profile_timing,
            name="batch_panel_prepare_market_features",
            started=started,
        )

    if advanced.cross_section_transforms:
        started = time.perf_counter()
        panel = apply_cross_section_stage(
            panel,
            specs=advanced.cross_section_transforms,
            normalize_panel=_normalize_panel_frame,
        )
        _record_stage(
            timings,
            enabled=profile_timing,
            name="batch_panel_cross_section_transforms",
            started=started,
        )

    started = time.perf_counter()
    signal_panel = apply_panel_signals(
        panel,
        strategy=strategy,
        normalize_panel=_normalize_panel_frame,
    )
    _record_stage(
        timings,
        enabled=profile_timing,
        name="batch_panel_build_signals",
        started=started,
    )
    return signal_panel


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
    cfg = ctx.cfg
    source = panel_source_from_env(cfg)
    if source not in _PANEL_SOURCES:
        raise ConfigurationError(
            "panel batch execution requires panel.source to be one of: "
            "auto, parquet, summary_table"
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
    stock_industry_map = None
    if _should_attach_industry_to_signals(cfg):
        stock_industry_map = _load_stock_industry_map(
            cfg=cfg,
            stock_code_list=requested_codes,
            universe_df=universe_df,
        )

    preload_started = time.perf_counter()
    preload = preload_panel_ohlcv_result(
        requested_codes,
        start_date=start_read,
        end_date=end_read,
        columns=getattr(ctx.spec, "price_columns", None),
        table_name=summary_table_from_env(cfg=cfg),
        batch_codes=panel_batch_codes_from_env(cfg=cfg),
        split_frames=False,
        cfg=cfg,
    )
    _record_stage(
        timings,
        enabled=profile_timing,
        name="batch_panel_preload_call",
        started=preload_started,
    )
    _merge_stage_timings(
        timings,
        getattr(preload, "stage_timings_sec", None),
        enabled=profile_timing,
    )

    panel = preload.panel
    if panel is None or panel.empty:
        raise DataValidationError(f"panel.source={source} 未读取到任何行情")
    panel_codes = _normalized_nonempty_stock_codes(panel["stock_code"].dropna().unique())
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

    log_info(
        f"panel.source={source} 已加载批量行情: "
        f"stocks={len(panel_codes)} rows={len(panel)}"
    )
    signal_panel = _apply_strategy_panel_stages(
        panel,
        descriptor=descriptor,
        strategy=strategy,
        strategy_data_inputs=getattr(ctx, "strategy_data_inputs", None),
        stock_code_list=panel_codes,
        spec=ctx.spec,
        profile_timing=profile_timing,
        timings=timings,
    )
    return build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock=None,
        price_panel=panel,
        stock_code_list=panel_codes,
        stock_industry_map=stock_industry_map,
        compute_metrics=(
            bool(cfg.run.compute_metrics)
            if compute_metrics_override is None
            else bool(compute_metrics_override)
        ),
        execution_policy=(
            execution_policy if execution_policy is not None else ctx.execution_policy
        ),
        resolved_window=resolved_window,
        spec=ctx.spec,
        cfg=cfg,
        base_stage_timings=timings,
        trade_state_runtime=getattr(ctx, "trade_state_runtime", None),
    )


__all__ = [
    "build_backtest_universe_df",
    "panel_batch_codes_from_env",
    "panel_path_from_env",
    "panel_source_from_env",
    "preload_panel_ohlcv_result",
    "resolve_backtest_stock_codes",
    "run_backtest_all_stocks",
    "summary_table_from_env",
]
