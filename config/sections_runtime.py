"""
Runtime-oriented config section loaders.
"""

from __future__ import annotations

import configparser
from pathlib import Path

from core.enums import RunMode

from .loader_utils import pick_bool, pick_float, pick_int, pick_text, split_csv_items
from .models import BacktestConfig, PanelConfig, PathConfig, PerformanceConfig, RunConfig, StrategyConfig
from .parsing import resolve_path


def build_paths(parser: configparser.ConfigParser, *, repo_root: Path) -> PathConfig:
    data_root = resolve_path(repo_root, pick_text(parser, "paths", "data_root", env="DATA_ROOT", default="."))

    def output_dir(option: str, env: str) -> Path:
        raw = pick_text(parser, "paths", option, env=env, default=f"output/pipeline/{option}")
        return resolve_path(data_root, raw)

    return PathConfig(
        repo_root=repo_root,
        data_root=data_root,
        signal_data=output_dir("signal_data", "SIGNAL_DATA_DIR"),
        stock_data=output_dir("stock_data", "STOCK_DATA_DIR"),
        trade_data=output_dir("trade_data", "TRADE_DATA_DIR"),
        return_date=output_dir("return_date", "RETURN_DATE_DIR"),
        return_date_with_returns=output_dir("return_date_with_returns", "RETURN_DATE_WITH_RETURNS_DIR"),
        net_value_unique_date=output_dir("net_value_unique_date", "NET_VALUE_UNIQUE_DATE_DIR"),
    )


def build_backtest(parser: configparser.ConfigParser) -> BacktestConfig:
    default_stock_code = pick_text(
        parser, "backtest", "default_stock_code", env="DEFAULT_STOCK_CODE", default="688766.SH"
    )
    start_time = pick_text(parser, "backtest", "start_time", env="START_TIME", default="20240101")
    end_time = pick_text(parser, "backtest", "end_time", env="END_TIME", default="20251231")
    offset_days = pick_int(parser, "backtest", "offset_days", env="OFFSET_DAYS", default=0)

    prefixes = split_csv_items(parser.get("backtest", "universe_prefixes", fallback="300,301,688"))
    exclude_bj = pick_bool(parser, "backtest", "exclude_bj", env="EXCLUDE_BJ", default=True)
    exclude_st = pick_bool(parser, "backtest", "exclude_st", env="EXCLUDE_ST", default=True)
    benchmark_code = pick_text(parser, "backtest", "benchmark_code", env="BENCHMARK_CODE", default="399006.SZ")
    benchmark_name = pick_text(parser, "backtest", "benchmark_name", env="BENCHMARK_NAME", default="创业板指")
    benchmark_source_codes = split_csv_items(
        pick_text(
            parser, "backtest", "benchmark_source_codes", env="BENCHMARK_SOURCE_CODES", default="399006.SZ,399006.SH"
        )
    )

    return BacktestConfig(
        default_stock_code=default_stock_code,
        start_time=start_time,
        end_time=end_time,
        offset_days=offset_days,
        universe_prefixes=prefixes,
        exclude_bj=exclude_bj,
        exclude_st=exclude_st,
        benchmark_code=benchmark_code,
        benchmark_name=benchmark_name,
        benchmark_source_codes=benchmark_source_codes,
    )


def build_run(parser: configparser.ConfigParser) -> RunConfig:
    run_mode_str = pick_text(parser, "run", "run_mode", env="RUN_MODE", lower=True, default="curve")
    try:
        run_mode = RunMode(run_mode_str)
    except ValueError:
        raise ValueError(f"run.run_mode invalid: {run_mode_str!r} (expected curve/assess/single)") from None

    return RunConfig(
        run_mode=run_mode,
        clear_outputs=pick_bool(parser, "run", "clear_outputs", env="CLEAR_OUTPUTS", default=False),
        clear_all_tables=pick_bool(parser, "run", "clear_all_tables", env="CLEAR_ALL_TABLES", default=False),
        plot_net_value=pick_bool(parser, "run", "plot_net_value", env="PLOT_NET_VALUE", default=True),
        compute_metrics=pick_bool(parser, "run", "compute_metrics", env="COMPUTE_METRICS", default=True),
        build_topn_trade_segments_report=pick_bool(
            parser, "run", "build_topn_trade_segments_report", env="BUILD_TOPN_TRADE_SEGMENTS_REPORT", default=False
        ),
        profile_timing=pick_bool(parser, "run", "profile_timing", env="PROFILE_TIMING", default=False),
        panel_debug_stock=pick_text(parser, "run", "panel_debug_stock", env="PANEL_DEBUG_STOCK").upper(),
        quiet=pick_bool(parser, "run", "quiet", env="RUN_QUIET", default=False),
        topn_candidate_factor=pick_float(
            parser, "run", "topn_candidate_factor", env="TOPN_CANDIDATE_FACTOR", default=1.0
        ),
        signal_read_fail_ratio=pick_float(
            parser, "run", "signal_read_fail_ratio", env="SIGNAL_READ_FAIL_RATIO", default=0.0
        ),
        signal_available_at=pick_text(
            parser, "run", "signal_available_at", env="SIGNAL_AVAILABLE_AT", lower=True, default="after_close"
        ),
        exec_buy_timing=pick_text(
            parser, "run", "exec_buy_timing", env="EXEC_BUY_TIMING", lower=True, default="next_open"
        ),
        exec_sell_timing=pick_text(
            parser, "run", "exec_sell_timing", env="EXEC_SELL_TIMING", lower=True, default="next_open"
        ),
        exec_allow_after_hours_fixed_price_sell=pick_bool(
            parser,
            "run",
            "exec_allow_after_hours_fixed_price_sell",
            env="EXEC_ALLOW_AFTER_HOURS_FIXED_PRICE_SELL",
            default=False,
        ),
        exec_shift_t1=pick_bool(parser, "run", "exec_shift_t1", env="EXEC_SHIFT_T1", default=True),
        exec_allow_intraday=pick_bool(parser, "run", "exec_allow_intraday", env="EXEC_ALLOW_INTRADAY", default=False),
        check_trade_calendar=pick_bool(
            parser, "run", "check_trade_calendar", env="CHECK_TRADE_CALENDAR", default=False
        ),
        trade_calendar_missing_warn_ratio=pick_float(
            parser, "run", "trade_calendar_missing_warn_ratio", env="TRADE_CALENDAR_MISSING_WARN_RATIO", default=0.05
        ),
        pydantic_validate=pick_bool(parser, "run", "pydantic_validate", env="PYDANTIC_VALIDATE", default=False),
        pydantic_validate_sample=pick_int(
            parser, "run", "pydantic_validate_sample", env="PYDANTIC_VALIDATE_SAMPLE", default=200
        ),
        allow_missing_stock_data=pick_bool(
            parser, "run", "allow_missing_stock_data", env="ALLOW_MISSING_STOCK_DATA", default=False
        ),
    )


def build_performance(parser: configparser.ConfigParser) -> PerformanceConfig:
    return PerformanceConfig(
        debug_stock_list=pick_bool(parser, "performance", "debug_stock_list", env="DEBUG_STOCK_LIST", default=False),
        state_machine_jit=pick_bool(parser, "performance", "state_machine_jit", env="STATE_MACHINE_JIT", default=True),
        net_value_jit=pick_bool(parser, "performance", "net_value_jit", env="NET_VALUE_JIT", default=True),
        outer_workers=pick_int(parser, "performance", "outer_workers", env="OUTER_WORKERS", default=1),
        kernel_threads=pick_int(parser, "performance", "kernel_threads", env="KERNEL_THREADS", default=1),
        parallel_partition_threshold=pick_int(
            parser, "performance", "parallel_partition_threshold", env="PARALLEL_PARTITION_THRESHOLD", default=100_000
        ),
        parallel_partition_max=pick_int(
            parser, "performance", "parallel_partition_max", env="PARALLEL_PARTITION_MAX", default=32
        ),
    )


def build_panel(parser: configparser.ConfigParser) -> PanelConfig:
    source = pick_text(parser, "panel", "source", env="PRICE_PANEL_SOURCE", lower=True, default="parquet")
    path = pick_text(parser, "panel", "path", env="PRICE_PANEL_PATH", default="data/panel_cache/stock_daily.parquet")
    incomplete_ohlcv_policy = pick_text(
        parser, "panel", "incomplete_ohlcv_policy", env="PRICE_PANEL_INCOMPLETE_OHLCV_POLICY", default="drop_warn"
    ).casefold()
    if incomplete_ohlcv_policy not in {"drop_warn", "reject"}:
        raise ValueError("panel.incomplete_ohlcv_policy must be one of: drop_warn, reject")
    return PanelConfig(
        source=source,
        path=path,
        price_adjustment=pick_text(
            parser, "panel", "price_adjustment", env="PRICE_PANEL_ADJUSTMENT", lower=True, default="none"
        ),
        daily_fields=split_csv_items(pick_text(parser, "panel", "daily_fields", env="PRICE_PANEL_DAILY_FIELDS")),
        incomplete_ohlcv_policy=incomplete_ohlcv_policy,
        pit_snapshot_root=pick_text(parser, "panel", "pit_snapshot_root", env="PIT_SNAPSHOT_ROOT"),
        pit_snapshot_id=pick_text(parser, "panel", "pit_snapshot_id", env="PIT_SNAPSHOT_ID"),
        pit_snapshot_version=pick_text(parser, "panel", "pit_snapshot_version", env="PIT_SNAPSHOT_VERSION"),
    )


def build_strategy(parser: configparser.ConfigParser) -> StrategyConfig:
    return StrategyConfig(
        module=pick_text(
            parser, "strategy", "module", env="STRATEGY_MODULE", default="strategy_library.builtin.breakout_20"
        )
    )


__all__ = ["build_backtest", "build_panel", "build_paths", "build_performance", "build_run", "build_strategy"]
