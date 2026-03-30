"""
Section loaders for app config.
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path

from .models import (
    AIConfig,
    BacktestConfig,
    DiagnosticsConfig,
    FactorsConfig,
    JoblibConfig,
    MysqlConfig,
    PathConfig,
    PerformanceConfig,
    PortfolioConfig,
    RunConfig,
    StrategyConfig,
    TradeConstraintConfig,
    TransactionCostConfig,
    TushareConfig,
)
from .parsing import parse_bool, parse_float, parse_int, pick_env, resolve_path


def _pick_raw(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str | None = None,
    fallback: str,
) -> str:
    raw = parser.get(section, option, fallback=fallback)
    return pick_env(env, raw) if env else raw


def _pick_text(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str | None = None,
    fallback: str,
    default: str | None = None,
    lower: bool = False,
) -> str:
    value = str(_pick_raw(parser, section, option, env=env, fallback=fallback)).strip()
    if lower:
        value = value.lower()
    if default is not None and not value:
        return default
    return value


def _pick_bool(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str | None = None,
    fallback: str,
    default: bool,
) -> bool:
    return parse_bool(_pick_raw(parser, section, option, env=env, fallback=fallback), default)


def _pick_int(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str | None = None,
    fallback: str,
    default: int,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    value = parse_int(_pick_raw(parser, section, option, env=env, fallback=fallback), default)
    if minimum is not None:
        value = max(value, minimum)
    if maximum is not None:
        value = min(value, maximum)
    return value


def _pick_float(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str | None = None,
    fallback: str,
    default: float,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    value = parse_float(_pick_raw(parser, section, option, env=env, fallback=fallback), default)
    if minimum is not None:
        value = max(value, minimum)
    if maximum is not None:
        value = min(value, maximum)
    return value


def build_paths(parser: configparser.ConfigParser, *, repo_root: Path) -> PathConfig:
    data_root_raw = pick_env("DATA_ROOT", parser.get("paths", "data_root", fallback="."))
    data_root = resolve_path(repo_root, data_root_raw or ".")

    signal_dir_raw = pick_env(
        "SIGNAL_DATA_DIR",
        parser.get("paths", "signal_data", fallback="output/signal_data"),
    )
    stock_dir_raw = pick_env(
        "STOCK_DATA_DIR",
        parser.get("paths", "stock_data", fallback="output/stock_data"),
    )
    trade_dir_raw = pick_env(
        "TRADE_DATA_DIR",
        parser.get("paths", "trade_data", fallback="output/trade_data"),
    )
    return_dir_raw = pick_env(
        "RETURN_DATE_DIR",
        parser.get("paths", "return_date", fallback="output/return_date"),
    )
    return_wr_raw = pick_env(
        "RETURN_DATE_WITH_RETURNS_DIR",
        parser.get("paths", "return_date_with_returns", fallback="output/return_date_with_returns"),
    )
    net_value_raw = pick_env(
        "NET_VALUE_UNIQUE_DATE_DIR",
        parser.get("paths", "net_value_unique_date", fallback="output/net_value_unique_date"),
    )

    return PathConfig(
        repo_root=repo_root,
        data_root=data_root,
        signal_data=resolve_path(data_root, signal_dir_raw),
        stock_data=resolve_path(data_root, stock_dir_raw),
        trade_data=resolve_path(data_root, trade_dir_raw),
        return_date=resolve_path(data_root, return_dir_raw),
        return_date_with_returns=resolve_path(data_root, return_wr_raw),
        net_value_unique_date=resolve_path(data_root, net_value_raw),
    )


def build_backtest(parser: configparser.ConfigParser) -> BacktestConfig:
    default_stock_code = pick_env(
        "DEFAULT_STOCK_CODE",
        parser.get("backtest", "default_stock_code", fallback="688766.SH"),
    ).strip() or "688766.SH"
    start_time = pick_env("START_TIME", parser.get("backtest", "start_time", fallback="20240101")).strip() or "20240101"
    end_time = pick_env("END_TIME", parser.get("backtest", "end_time", fallback="20251231")).strip() or "20251231"
    offset_raw = parser.get("backtest", "offset_days", fallback="0")
    if "OFFSET_DAYS" in os.environ:
        offset_raw = os.environ.get("OFFSET_DAYS", "0")
    elif "LOOKBACK_DAYS" in os.environ:
        offset_raw = os.environ.get("LOOKBACK_DAYS", "0")
    offset_days = parse_int(str(offset_raw).strip() or "0", 0)

    prefixes_raw = parser.get("backtest", "universe_prefixes", fallback="300,301,688")
    prefixes = tuple([p.strip() for p in str(prefixes_raw).split(",") if p.strip()])
    exclude_bj = parse_bool(pick_env("EXCLUDE_BJ", parser.get("backtest", "exclude_bj", fallback="1")), True)
    exclude_st = parse_bool(pick_env("EXCLUDE_ST", parser.get("backtest", "exclude_st", fallback="1")), True)

    return BacktestConfig(
        default_stock_code=default_stock_code,
        start_time=start_time,
        end_time=end_time,
        offset_days=offset_days,
        universe_prefixes=prefixes,
        exclude_bj=exclude_bj,
        exclude_st=exclude_st,
    )


def build_run(parser: configparser.ConfigParser) -> RunConfig:
    run_mode = pick_env("RUN_MODE", parser.get("run", "run_mode", fallback="curve")).strip().lower()
    if run_mode in {"signal", "single_stock"}:
        run_mode = "single"
    if run_mode not in {"curve", "assess", "single"}:
        run_mode = "curve"
    return RunConfig(
        run_mode=run_mode,
        clear_outputs=parse_bool(pick_env("CLEAR_OUTPUTS", parser.get("run", "clear_outputs", fallback="0")), False),
        clear_all_tables=parse_bool(
            pick_env("CLEAR_ALL_TABLES", parser.get("run", "clear_all_tables", fallback="0")),
            False,
        ),
        plot_net_value=parse_bool(pick_env("PLOT_NET_VALUE", parser.get("run", "plot_net_value", fallback="1")), True),
        compute_metrics=parse_bool(pick_env("COMPUTE_METRICS", parser.get("run", "compute_metrics", fallback="1")), True),
        fast_pipeline=parse_bool(pick_env("FAST_PIPELINE", parser.get("run", "fast_pipeline", fallback="1")), True),
        build_topn_trade_segments_report=parse_bool(
            pick_env(
                "BUILD_TOPN_TRADE_SEGMENTS_REPORT",
                parser.get("run", "build_topn_trade_segments_report", fallback="0"),
            ),
            False,
        ),
        profile_timing=parse_bool(pick_env("PROFILE_TIMING", parser.get("run", "profile_timing", fallback="0")), False),
        quiet=parse_bool(pick_env("RUN_QUIET", parser.get("run", "quiet", fallback="0")), False),
        apply_timing_in_trade_function=parse_bool(
            pick_env(
                "APPLY_TIMING_IN_TRADE_FUNCTION",
                parser.get("run", "apply_timing_in_trade_function", fallback="0"),
            ),
            False,
        ),
        precheck_tradable_topn=parse_bool(
            pick_env("PRECHECK_TRADABLE_TOPN", parser.get("run", "precheck_tradable_topn", fallback="0")),
            False,
        ),
        topn_candidate_factor=parse_float(
            pick_env("TOPN_CANDIDATE_FACTOR", parser.get("run", "topn_candidate_factor", fallback="1.0")),
            1.0,
        ),
        signal_read_fail_ratio=parse_float(
            pick_env("SIGNAL_READ_FAIL_RATIO", parser.get("run", "signal_read_fail_ratio", fallback="0.0")),
            0.0,
        ),
        exec_buy_timing=pick_env("EXEC_BUY_TIMING", parser.get("run", "exec_buy_timing", fallback="next_open")).strip().lower() or "next_open",
        exec_sell_timing=pick_env("EXEC_SELL_TIMING", parser.get("run", "exec_sell_timing", fallback="signal_close")).strip().lower() or "signal_close",
        exec_shift_t1=parse_bool(pick_env("EXEC_SHIFT_T1", parser.get("run", "exec_shift_t1", fallback="1")), True),
        exec_allow_intraday=parse_bool(
            pick_env("EXEC_ALLOW_INTRADAY", parser.get("run", "exec_allow_intraday", fallback="0")),
            False,
        ),
        check_trade_calendar=parse_bool(
            pick_env("CHECK_TRADE_CALENDAR", parser.get("run", "check_trade_calendar", fallback="0")),
            False,
        ),
        trade_calendar_missing_warn_ratio=parse_float(
            pick_env(
                "TRADE_CALENDAR_MISSING_WARN_RATIO",
                parser.get("run", "trade_calendar_missing_warn_ratio", fallback="0.05"),
            ),
            0.05,
        ),
        pydantic_validate=parse_bool(
            pick_env("PYDANTIC_VALIDATE", parser.get("run", "pydantic_validate", fallback="0")),
            False,
        ),
        pydantic_validate_sample=parse_int(
            pick_env("PYDANTIC_VALIDATE_SAMPLE", parser.get("run", "pydantic_validate_sample", fallback="200")),
            200,
        ),
        allow_missing_stock_data=parse_bool(
            pick_env("ALLOW_MISSING_STOCK_DATA", parser.get("run", "allow_missing_stock_data", fallback="0")),
            False,
        ),
    )


def build_joblib(parser: configparser.ConfigParser) -> JoblibConfig:
    n_jobs_raw = pick_env("N_JOBS", parser.get("joblib", "n_jobs", fallback="auto")).strip().lower()
    if n_jobs_raw in {"", "auto"}:
        n_jobs = os.cpu_count() or 1
    else:
        n_jobs = parse_int(n_jobs_raw, os.cpu_count() or 1)

    batch_raw = pick_env("JOBLIB_BATCH_SIZE", parser.get("joblib", "batch_size", fallback="auto")).strip().lower()
    batch_size: object
    if batch_raw in {"", "auto"}:
        batch_size = "auto"
    else:
        batch_size = parse_int(batch_raw, 1)

    return JoblibConfig(n_jobs=n_jobs, batch_size=batch_size)


def build_performance(parser: configparser.ConfigParser) -> PerformanceConfig:
    return PerformanceConfig(
        debug_stock_list=_pick_bool(
            parser,
            "performance",
            "debug_stock_list",
            env="DEBUG_STOCK_LIST",
            fallback="0",
            default=False,
        ),
        state_machine_jit=_pick_bool(
            parser,
            "performance",
            "state_machine_jit",
            env="STATE_MACHINE_JIT",
            fallback="1",
            default=True,
        ),
        net_value_jit=_pick_bool(
            parser,
            "performance",
            "net_value_jit",
            env="NET_VALUE_JIT",
            fallback="1",
            default=True,
        ),
    )


def build_strategy(parser: configparser.ConfigParser) -> StrategyConfig:
    return StrategyConfig(
        module=_pick_text(
            parser,
            "strategy",
            "module",
            env="STRATEGY_MODULE",
            fallback="",
            default="strategies.builtin.breakout_20",
        )
    )


def build_mysql(parser: configparser.ConfigParser) -> MysqlConfig:
    password_env = _pick_text(
        parser,
        "mysql",
        "password_env",
        fallback="MYSQL_PASSWORD",
        default="MYSQL_PASSWORD",
    )
    mysql_password = pick_env(password_env, parser.get("mysql", "password", fallback=""))

    return MysqlConfig(
        host=_pick_text(parser, "mysql", "host", env="MYSQL_HOST", fallback="localhost", default="localhost"),
        port=_pick_int(parser, "mysql", "port", env="MYSQL_PORT", fallback="3306", default=3306),
        user=_pick_text(parser, "mysql", "user", env="MYSQL_USER", fallback="root", default="root"),
        password=mysql_password,
        charset=_pick_text(parser, "mysql", "charset", env="MYSQL_CHARSET", fallback="utf8mb4", default="utf8mb4"),
        stock_db=_pick_text(parser, "mysql", "stock_db", fallback="stock_data", default="stock_data"),
        index_db=_pick_text(parser, "mysql", "index_db", fallback="index_data", default="index_data"),
        ths_index_db=_pick_text(
            parser,
            "mysql",
            "ths_index_db",
            env="THS_INDEX_DB",
            fallback="ths_index_daily",
            default="ths_index_daily",
        ),
        ths_index_member_db=_pick_text(
            parser,
            "mysql",
            "ths_index_member_db",
            env="THS_INDEX_MEMBER_DB",
            fallback="ths_index_member",
            default="ths_index_member",
        ),
        driver=_pick_text(parser, "mysql", "driver", env="MYSQL_DRIVER", fallback="pymysql", default="pymysql"),
    )


def build_tushare(parser: configparser.ConfigParser, *, backtest: BacktestConfig) -> TushareConfig:
    token_cfg = parser.get("tushare", "token", fallback="").strip()
    token_env = parser.get("tushare", "token_env", fallback="TUSHARE_TOKEN").strip() or "TUSHARE_TOKEN"
    token_env_alt = parser.get("tushare", "token_env_alt", fallback="TS_TOKEN").strip() or "TS_TOKEN"
    token = os.environ.get(token_env) or os.environ.get(token_env_alt) or token_cfg

    exchange = pick_env("TUSHARE_EXCHANGE", parser.get("tushare", "exchange", fallback="")).strip()
    cal_start = pick_env("TRADE_CAL_START", parser.get("tushare", "trade_cal_start", fallback="")).strip() or backtest.start_time
    cal_end = pick_env("TRADE_CAL_END", parser.get("tushare", "trade_cal_end", fallback="")).strip() or backtest.end_time

    return TushareConfig(
        token=token,
        exchange=exchange,
        trade_cal_start=cal_start,
        trade_cal_end=cal_end,
    )


def build_ai(parser: configparser.ConfigParser) -> AIConfig:
    ai_provider = pick_env("AI_PROVIDER", parser.get("ai", "provider", fallback="qwen")).strip() or "qwen"
    provider_norm = ai_provider.lower()
    if provider_norm in {"anthropic", "claude"}:
        default_key_env = "ANTHROPIC_API_KEY"
        default_model = "claude-sonnet-4-20250514"
        default_base_url = "https://api.anthropic.com"
    elif provider_norm in {"openai", "codex"}:
        default_key_env = "OPENAI_API_KEY"
        default_model = "gpt-4o-mini"
        default_base_url = "https://api.openai.com/v1"
    else:
        default_key_env = "QWEN_API_KEY"
        default_model = "qwen-plus"
        default_base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"

    ai_key_env = parser.get("ai", "api_key_env", fallback=default_key_env).strip() or default_key_env
    ai_key = pick_env(ai_key_env, parser.get("ai", "api_key", fallback="")).strip()
    ai_model = pick_env("AI_MODEL", parser.get("ai", "model", fallback=default_model)).strip() or default_model
    ai_base_url = pick_env("AI_BASE_URL", parser.get("ai", "base_url", fallback=default_base_url)).strip() or default_base_url
    ai_temperature = parse_float(pick_env("AI_TEMPERATURE", parser.get("ai", "temperature", fallback="0.2")), 0.2)
    ai_max_tokens = parse_int(pick_env("AI_MAX_TOKENS", parser.get("ai", "max_tokens", fallback="2500")), 2500)
    ai_timeout = parse_int(pick_env("AI_TIMEOUT_SEC", parser.get("ai", "timeout_sec", fallback="120")), 120)
    ai_max_iters = parse_int(pick_env("AI_MAX_ITERS", parser.get("ai", "max_iters", fallback="5")), 5)
    ai_candidates_per_iter = parse_int(
        pick_env("AI_CANDIDATES_PER_ITER", parser.get("ai", "candidates_per_iter", fallback="1")),
        1,
    )
    ai_candidates_per_iter = max(1, ai_candidates_per_iter)
    ai_candidate_gen_workers = parse_int(
        pick_env("AI_CANDIDATE_GEN_WORKERS", parser.get("ai", "candidate_gen_workers", fallback="0")),
        0,
    )
    ai_candidate_gen_workers = max(0, ai_candidate_gen_workers)
    ai_output_dir = pick_env("AI_OUTPUT_DIR", parser.get("ai", "output_dir", fallback="output/ai_runs")).strip()
    if not ai_output_dir:
        ai_output_dir = "output/ai_runs"
    ai_promote = parse_bool(pick_env("AI_PROMOTE_ON_SUCCESS", parser.get("ai", "promote_on_success", fallback="0")), False)
    ai_static_validate = parse_bool(pick_env("AI_STATIC_VALIDATE", parser.get("ai", "static_validate", fallback="1")), True)
    ai_min_trades = parse_int(pick_env("AI_MIN_TRADES", parser.get("ai", "min_trades", fallback="1")), 1)
    ai_min_trades = max(ai_min_trades, 0)
    ai_min_num_days = parse_int(pick_env("AI_MIN_NUM_DAYS", parser.get("ai", "min_num_days", fallback="2")), 2)
    ai_min_num_days = max(ai_min_num_days, 0)

    return AIConfig(
        provider=ai_provider,
        api_key=ai_key,
        model=ai_model,
        base_url=ai_base_url,
        temperature=ai_temperature,
        max_tokens=ai_max_tokens,
        timeout_sec=ai_timeout,
        max_iters=ai_max_iters,
        candidates_per_iter=ai_candidates_per_iter,
        candidate_gen_workers=ai_candidate_gen_workers,
        output_dir=ai_output_dir,
        promote_on_success=ai_promote,
        static_validate=ai_static_validate,
        min_trades=ai_min_trades,
        min_num_days=ai_min_num_days,
    )


def build_diagnostics(parser: configparser.ConfigParser) -> DiagnosticsConfig:
    return DiagnosticsConfig(
        enabled=_pick_bool(parser, "diagnostics", "enabled", env="DIAGNOSTICS_ENABLED", fallback="1", default=True),
        multi_start_enabled=_pick_bool(
            parser,
            "diagnostics",
            "multi_start_enabled",
            env="DIAGNOSTICS_MULTI_START_ENABLED",
            fallback="0",
            default=False,
        ),
        multi_start_step_days=_pick_int(
            parser,
            "diagnostics",
            "multi_start_step_days",
            env="DIAGNOSTICS_MULTI_START_STEP_DAYS",
            fallback="20",
            default=20,
            minimum=1,
        ),
        multi_start_window_days=_pick_int(
            parser,
            "diagnostics",
            "multi_start_window_days",
            env="DIAGNOSTICS_MULTI_START_WINDOW_DAYS",
            fallback="250",
            default=250,
            minimum=2,
        ),
        multi_start_max_starts=_pick_int(
            parser,
            "diagnostics",
            "multi_start_max_starts",
            env="DIAGNOSTICS_MULTI_START_MAX_STARTS",
            fallback="8",
            default=8,
            minimum=1,
        ),
        robust_lambda=_pick_float(
            parser,
            "diagnostics",
            "robust_lambda",
            env="DIAGNOSTICS_ROBUST_LAMBDA",
            fallback="0.5",
            default=0.5,
        ),
        robust_gamma=_pick_float(
            parser,
            "diagnostics",
            "robust_gamma",
            env="DIAGNOSTICS_ROBUST_GAMMA",
            fallback="1.0",
            default=1.0,
        ),
        max_top1_profit_share=_pick_float(
            parser,
            "diagnostics",
            "max_top1_profit_share",
            env="DIAGNOSTICS_MAX_TOP1_PROFIT_SHARE",
            fallback="1.0",
            default=1.0,
            minimum=0.0,
            maximum=1.0,
        ),
        max_trade_return_hhi=_pick_float(
            parser,
            "diagnostics",
            "max_trade_return_hhi",
            env="DIAGNOSTICS_MAX_TRADE_RETURN_HHI",
            fallback="1.0",
            default=1.0,
            minimum=0.0,
        ),
        min_multi_start_robust_score=_pick_float(
            parser,
            "diagnostics",
            "min_multi_start_robust_score",
            env="DIAGNOSTICS_MIN_MULTI_START_ROBUST_SCORE",
            fallback="-1000000000",
            default=-1e9,
        ),
    )


def build_factors(parser: configparser.ConfigParser) -> FactorsConfig:
    output_dir = pick_env(
        "FACTOR_OUTPUT_DIR",
        parser.get("factors", "output_dir", fallback="output/factorlab"),
    ).strip() or "output/factorlab"
    registry_path = pick_env(
        "FACTOR_REGISTRY_PATH",
        parser.get("factors", "registry_path", fallback="output/factorlab/registry.jsonl"),
    ).strip() or "output/factorlab/registry.jsonl"
    horizons_raw = pick_env(
        "FACTOR_HORIZONS",
        parser.get("factors", "horizons", fallback="1,5,10,20"),
    ).strip()
    horizons_list: list[int] = []
    for token in str(horizons_raw).split(","):
        token = str(token).strip()
        if not token:
            continue
        value = parse_int(token, 0)
        if value > 0:
            horizons_list.append(value)
    horizons = tuple(sorted(set(horizons_list))) if horizons_list else (1, 5, 10, 20)
    quantiles = max(
        2,
        parse_int(
            pick_env("FACTOR_QUANTILES", parser.get("factors", "quantiles", fallback="5")),
            5,
        ),
    )
    min_cross_section_size = max(
        2,
        parse_int(
            pick_env(
                "FACTOR_MIN_CROSS_SECTION_SIZE",
                parser.get("factors", "min_cross_section_size", fallback="5"),
            ),
            5,
        ),
    )
    max_stocks_per_run = max(
        0,
        parse_int(
            pick_env(
                "FACTOR_MAX_STOCKS_PER_RUN",
                parser.get("factors", "max_stocks_per_run", fallback="0"),
            ),
            0,
        ),
    )
    neutralize_size = parse_bool(
        pick_env("FACTOR_NEUTRALIZE_SIZE", parser.get("factors", "neutralize_size", fallback="0")),
        False,
    )
    neutralize_industry = parse_bool(
        pick_env(
            "FACTOR_NEUTRALIZE_INDUSTRY",
            parser.get("factors", "neutralize_industry", fallback="0"),
        ),
        False,
    )
    min_validation_rankic = parse_float(
        pick_env(
            "FACTOR_MIN_VALIDATION_RANKIC",
            parser.get("factors", "min_validation_rankic", fallback="0.0"),
        ),
        0.0,
    )
    min_validation_icir = parse_float(
        pick_env(
            "FACTOR_MIN_VALIDATION_ICIR",
            parser.get("factors", "min_validation_icir", fallback="0.0"),
        ),
        0.0,
    )
    min_coverage_ratio = parse_float(
        pick_env(
            "FACTOR_MIN_COVERAGE_RATIO",
            parser.get("factors", "min_coverage_ratio", fallback="0.0"),
        ),
        0.0,
    )
    max_corr_with_pool = parse_float(
        pick_env(
            "FACTOR_MAX_CORR_WITH_POOL",
            parser.get("factors", "max_corr_with_pool", fallback="0.95"),
        ),
        0.95,
    )
    max_corr_with_pool = min(max(max_corr_with_pool, 0.0), 1.0)

    return FactorsConfig(
        output_dir=output_dir,
        registry_path=registry_path,
        horizons=horizons,
        quantiles=quantiles,
        min_cross_section_size=min_cross_section_size,
        max_stocks_per_run=max_stocks_per_run,
        neutralize_size=neutralize_size,
        neutralize_industry=neutralize_industry,
        min_validation_rankic=min_validation_rankic,
        min_validation_icir=min_validation_icir,
        min_coverage_ratio=min_coverage_ratio,
        max_corr_with_pool=max_corr_with_pool,
    )


def build_transaction_cost(parser: configparser.ConfigParser) -> TransactionCostConfig:
    return TransactionCostConfig(
        enable=_pick_bool(parser, "transaction_cost", "enable", env="TC_ENABLE", fallback="0", default=False),
        commission_rate=_pick_float(
            parser,
            "transaction_cost",
            "commission_rate",
            env="TC_COMMISSION_RATE",
            fallback="0.0003",
            default=0.0003,
        ),
        min_commission=_pick_float(
            parser,
            "transaction_cost",
            "min_commission",
            env="TC_MIN_COMMISSION",
            fallback="5",
            default=5.0,
        ),
        stamp_duty_rate=_pick_float(
            parser,
            "transaction_cost",
            "stamp_duty_rate",
            env="TC_STAMP_DUTY_RATE",
            fallback="0.001",
            default=0.001,
        ),
        slippage_bps=_pick_float(
            parser,
            "transaction_cost",
            "slippage_bps",
            env="TC_SLIPPAGE_BPS",
            fallback="5",
            default=5.0,
        ),
        include_buy_commission=_pick_bool(
            parser,
            "transaction_cost",
            "include_buy_commission",
            env="TC_INCLUDE_BUY_COMMISSION",
            fallback="1",
            default=True,
        ),
        include_sell_commission=_pick_bool(
            parser,
            "transaction_cost",
            "include_sell_commission",
            env="TC_INCLUDE_SELL_COMMISSION",
            fallback="1",
            default=True,
        ),
    )


def build_portfolio(parser: configparser.ConfigParser) -> PortfolioConfig:
    return PortfolioConfig(
        engine=_pick_text(parser, "portfolio", "engine", env="PORTFOLIO_ENGINE", fallback="legacy", default="legacy", lower=True),
        empty_reentry_mode=_pick_text(
            parser,
            "portfolio",
            "empty_reentry_mode",
            env="PORTFOLIO_EMPTY_REENTRY_MODE",
            fallback="fill_all",
            default="fill_all",
            lower=True,
        ),
        slot_assignment_mode=_pick_text(
            parser,
            "portfolio",
            "slot_assignment_mode",
            env="PORTFOLIO_SLOT_ASSIGNMENT_MODE",
            fallback="fixed",
            default="fixed",
            lower=True,
        ),
        enable_group_diversify=_pick_bool(
            parser,
            "portfolio",
            "enable_group_diversify",
            env="PORTFOLIO_ENABLE_GROUP_DIVERSIFY",
            fallback="0",
            default=False,
        ),
        diversify_group_by=_pick_text(
            parser,
            "portfolio",
            "diversify_group_by",
            env="PORTFOLIO_DIVERSIFY_GROUP_BY",
            fallback="none",
            default="none",
        ),
        max_per_group_per_day=_pick_int(
            parser,
            "portfolio",
            "max_per_group_per_day",
            env="PORTFOLIO_MAX_PER_GROUP_PER_DAY",
            fallback="0",
            default=0,
        ),
        group_cap_fallback=_pick_text(
            parser,
            "portfolio",
            "group_cap_fallback",
            env="PORTFOLIO_GROUP_CAP_FALLBACK",
            fallback="relax",
            default="relax",
            lower=True,
        ),
        initial_capital=_pick_float(
            parser,
            "portfolio",
            "initial_capital",
            env="PORTFOLIO_INITIAL_CAPITAL",
            fallback="1000000",
            default=1000000.0,
        ),
        position_size_method=_pick_text(
            parser,
            "portfolio",
            "position_size_method",
            env="PORTFOLIO_POSITION_SIZE_METHOD",
            fallback="equal",
            default="equal",
            lower=True,
        ),
        max_positions=_pick_int(
            parser,
            "portfolio",
            "max_positions",
            env="PORTFOLIO_MAX_POSITIONS",
            fallback="0",
            default=0,
        ),
        max_single_position_pct=_pick_float(
            parser,
            "portfolio",
            "max_single_position_pct",
            env="PORTFOLIO_MAX_SINGLE_POSITION_PCT",
            fallback="0.25",
            default=0.25,
        ),
        max_gross_exposure=_pick_float(
            parser,
            "portfolio",
            "max_gross_exposure",
            env="PORTFOLIO_MAX_GROSS_EXPOSURE",
            fallback="1.0",
            default=1.0,
        ),
        cash_buffer_pct=_pick_float(
            parser,
            "portfolio",
            "cash_buffer_pct",
            env="PORTFOLIO_CASH_BUFFER_PCT",
            fallback="0.05",
            default=0.05,
        ),
        allow_partial_fill=_pick_bool(
            parser,
            "portfolio",
            "allow_partial_fill",
            env="PORTFOLIO_ALLOW_PARTIAL_FILL",
            fallback="1",
            default=True,
        ),
        lot_size=_pick_int(
            parser,
            "portfolio",
            "lot_size",
            env="PORTFOLIO_LOT_SIZE",
            fallback="100",
            default=100,
        ),
    )


def build_trade_constraints(parser: configparser.ConfigParser) -> TradeConstraintConfig:
    return TradeConstraintConfig(
        enable_no_trade_day=_pick_bool(
            parser,
            "trade_constraints",
            "enable_no_trade_day",
            env="TC_NO_TRADE_DAY",
            fallback="1",
            default=True,
        ),
        enable_limit=_pick_bool(
            parser,
            "trade_constraints",
            "enable_limit",
            env="TC_LIMIT_ENABLE",
            fallback="1",
            default=True,
        ),
        limit_up_pct=_pick_float(
            parser,
            "trade_constraints",
            "limit_up_pct",
            env="TC_LIMIT_UP_PCT",
            fallback="0.098",
            default=0.098,
        ),
        limit_down_pct=_pick_float(
            parser,
            "trade_constraints",
            "limit_down_pct",
            env="TC_LIMIT_DOWN_PCT",
            fallback="0.098",
            default=0.098,
        ),
        enable_volume_limit=_pick_bool(
            parser,
            "trade_constraints",
            "enable_volume_limit",
            env="TC_VOLUME_LIMIT",
            fallback="0",
            default=False,
        ),
        max_participation_rate=_pick_float(
            parser,
            "trade_constraints",
            "max_participation_rate",
            env="TC_MAX_PARTICIPATION",
            fallback="0.05",
            default=0.05,
        ),
        require_next_bar=_pick_bool(
            parser,
            "trade_constraints",
            "require_next_bar",
            env="TC_REQUIRE_NEXT_BAR",
            fallback="1",
            default=True,
        ),
    )
