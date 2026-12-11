"""Panel-only batch signal execution for one complete backtest."""

from __future__ import annotations

import os

import pandas as pd

from backtest.context import validate_panel_context
from backtest.pipeline_result import BatchBacktestResult
from backtest.runners.batch_support import (
    _backtest_stock_code_list,
    _load_stock_industry_map,
    _should_attach_industry_to_signals,
    build_backtest_universe_df,
    resolve_backtest_stock_codes,
    resolve_backtest_universe,
)
from backtest.runners.batch_support import execute_panel_plan as _execute_panel_plan
from backtest.runners.batch_support import load_and_seal_panel as _load_and_seal_panel
from core.exceptions import ConfigurationError, DataValidationError
from core.universe import UniverseResolution, build_config_universe_spec
from data.trade_calendar import compute_trade_date_offset

_PANEL_SOURCES = frozenset({"parquet"})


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
                cfg=cfg, stock_code_list=stock_code_list, strategy_spec=getattr(ctx, "spec", None)
            ),
            None,
        )
    universe_df = build_backtest_universe_df(cfg=cfg)
    codes = tuple(_backtest_stock_code_list(universe_df))
    return (
        UniverseResolution(
            spec=build_config_universe_spec(cfg=cfg, strategy_spec=getattr(ctx, "spec", None)),
            stock_code_list=codes,
            source="config.backtest",
            metadata={"stock_basic_rows_after_filters": int(len(universe_df)), "resolved_count": len(codes)},
        ),
        universe_df,
    )


def _prepare_panel_batch(start_time: str, end_time: str, *, requires_signals: bool, ctx):
    """Resolve and seal shared feature inputs before either decision stage."""
    try:
        descriptor, strategy = validate_panel_context(ctx, requires_signals=requires_signals)
    except DataValidationError as exc:
        raise ConfigurationError(str(exc)) from exc
    ctx.check_cancelled()
    spec = getattr(ctx, "spec", None) or descriptor.spec
    cfg = ctx.cfg
    from data.market_panel import panel_source_from_env

    source = panel_source_from_env(cfg)
    if source not in _PANEL_SOURCES:
        raise ConfigurationError("panel batch execution requires panel.source=parquet")
    profile_timing = bool(getattr(cfg.run, "profile_timing", False))
    timings: dict[str, float] = {}
    resolved_window = _resolve_batch_window(
        start_time, end_time, cfg=cfg, trade_calendar_cache=getattr(ctx, "trade_calendar_cache", None)
    )
    start_read = resolved_window[0] if resolved_window is not None else start_time
    end_read = resolved_window[1] if resolved_window is not None else end_time
    universe_resolution, universe_df = _resolve_batch_universe(ctx, cfg=cfg)
    requested_codes = list(universe_resolution.stock_code_list)
    pit_snapshot = getattr(ctx, "pit_snapshot", None)
    stock_industry_map = None
    if _should_attach_industry_to_signals(cfg) and pit_snapshot is None:
        stock_industry_map = _load_stock_industry_map(cfg=cfg, stock_code_list=requested_codes, universe_df=universe_df)
    panel, panel_memory_bytes, stock_industry_map = _load_and_seal_panel(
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
        market_inputs=getattr(ctx, "market_inputs", None),
        coverage=getattr(ctx, "profile_stock_coverage", None) if profile_timing else None,
    )
    ctx.check_cancelled()
    skip_node_cache = os.environ.get("JSHS_FEATURE_NODE_CACHE") == "0"
    execution_cache = None if skip_node_cache else getattr(ctx, "execution_cache", None)
    node_cache_identity = None
    # The resident host supplies the node-capable cache.  Direct legacy
    # callers (including the offline curve smoke) do not, so avoid importing
    # the compatibility cache module on that path while preserving the
    # production identity builder whenever the capability is present.
    if execution_cache is not None and callable(getattr(execution_cache, "get_or_compute_node", None)):
        from backtest.runners.batch_cache import build_node_cache_identity

        node_cache_identity = build_node_cache_identity(
            ctx, panel=panel, start_date=start_read, end_date=end_read, sidecar_payload=stock_industry_map
        )
    return dict(
        panel=panel,
        panel_memory_bytes=panel_memory_bytes,
        descriptor=descriptor,
        strategy=strategy,
        spec=spec,
        cfg=cfg,
        profile_timing=profile_timing,
        timings=timings,
        execution_cache=execution_cache,
        node_cache_identity=node_cache_identity,
        runtime_resources=getattr(ctx, "runtime_resources", None),
        check_cancelled=ctx.check_cancelled,
    ), resolved_window


def run_backtest_all_stocks(
    start_time: str, end_time: str, *, execution_policy=None, compute_metrics_override: bool | None = None, ctx
) -> BatchBacktestResult:
    """Build every stock signal from one normalized market panel."""
    inputs, resolved_window = _prepare_panel_batch(start_time, end_time, ctx=ctx, requires_signals=True)
    column_store, buy_raw, sell_raw, feature_names = _execute_panel_plan(**inputs)
    result = BatchBacktestResult(
        summaries=[],
        price_panel=inputs["panel"],
        column_store=column_store,
        buy_raw=buy_raw,
        sell_raw=sell_raw,
        resolved_window=resolved_window,
        summary_df=None,
        stage_timings_sec=inputs["timings"] or None,
    )
    check = getattr(ctx, "panel_signal_check", None)
    if check is not None:
        check(result)
    return result


def run_target_weight_features(start_time: str, end_time: str, *, ctx):
    """Compute shared features without signals, selection, or account decisions."""
    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    inputs, resolved_window = _prepare_panel_batch(start_time, end_time, ctx=ctx, requires_signals=False)
    executor = DecisionProgramExecutor(
        **{
            key: inputs[key]
            for key in (
                "descriptor",
                "strategy",
                "spec",
                "profile_timing",
                "timings",
                "execution_cache",
                "node_cache_identity",
                "check_cancelled",
            )
        }
    )
    panel = inputs["panel"]
    store = executor.compute_features(panel)
    executor.apply_cross_section_stage(panel, store)
    return panel, store, resolved_window, inputs["timings"]


__all__ = [
    "build_backtest_universe_df",
    "resolve_backtest_stock_codes",
    "run_backtest_all_stocks",
    "run_target_weight_features",
]
