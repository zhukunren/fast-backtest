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
    debug_stock_list = parse_bool(
        pick_env("DEBUG_STOCK_LIST", parser.get("performance", "debug_stock_list", fallback="0")),
        False,
    )
    state_machine_jit = parse_bool(
        pick_env("STATE_MACHINE_JIT", parser.get("performance", "state_machine_jit", fallback="1")),
        True,
    )
    net_value_jit = parse_bool(
        pick_env("NET_VALUE_JIT", parser.get("performance", "net_value_jit", fallback="1")),
        True,
    )
    return PerformanceConfig(
        debug_stock_list=debug_stock_list,
        state_machine_jit=state_machine_jit,
        net_value_jit=net_value_jit,
    )


def build_strategy(parser: configparser.ConfigParser) -> StrategyConfig:
    strategy_module = pick_env("STRATEGY_MODULE", parser.get("strategy", "module", fallback="")).strip()
    if not strategy_module:
        strategy_module = "strategies.builtin.breakout_20"
    return StrategyConfig(module=strategy_module)


def build_mysql(parser: configparser.ConfigParser) -> MysqlConfig:
    mysql_host = pick_env("MYSQL_HOST", parser.get("mysql", "host", fallback="localhost")).strip() or "localhost"
    mysql_port = parse_int(pick_env("MYSQL_PORT", parser.get("mysql", "port", fallback="3306")), 3306)
    mysql_user = pick_env("MYSQL_USER", parser.get("mysql", "user", fallback="root")).strip() or "root"

    password_env = parser.get("mysql", "password_env", fallback="MYSQL_PASSWORD").strip() or "MYSQL_PASSWORD"
    mysql_password = pick_env(password_env, parser.get("mysql", "password", fallback=""))
    mysql_charset = pick_env("MYSQL_CHARSET", parser.get("mysql", "charset", fallback="utf8mb4")).strip() or "utf8mb4"
    stock_db = parser.get("mysql", "stock_db", fallback="stock_data").strip() or "stock_data"
    index_db = parser.get("mysql", "index_db", fallback="index_data").strip() or "index_data"
    ths_index_db = pick_env(
        "THS_INDEX_DB",
        parser.get("mysql", "ths_index_db", fallback="ths_index_daily"),
    ).strip() or "ths_index_daily"
    ths_index_member_db = pick_env(
        "THS_INDEX_MEMBER_DB",
        parser.get("mysql", "ths_index_member_db", fallback="ths_index_member"),
    ).strip() or "ths_index_member"
    mysql_driver = pick_env("MYSQL_DRIVER", parser.get("mysql", "driver", fallback="pymysql")).strip() or "pymysql"

    return MysqlConfig(
        host=mysql_host,
        port=mysql_port,
        user=mysql_user,
        password=mysql_password,
        charset=mysql_charset,
        stock_db=stock_db,
        index_db=index_db,
        ths_index_db=ths_index_db,
        ths_index_member_db=ths_index_member_db,
        driver=mysql_driver,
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
    ai_output_dir = pick_env("AI_OUTPUT_DIR", parser.get("ai", "output_dir", fallback="ai/output/ai_runs")).strip()
    if not ai_output_dir:
        ai_output_dir = "ai/output/ai_runs"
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
    enabled = parse_bool(
        pick_env("DIAGNOSTICS_ENABLED", parser.get("diagnostics", "enabled", fallback="1")),
        True,
    )
    multi_start_enabled = parse_bool(
        pick_env("DIAGNOSTICS_MULTI_START_ENABLED", parser.get("diagnostics", "multi_start_enabled", fallback="0")),
        False,
    )
    multi_start_step_days = parse_int(
        pick_env("DIAGNOSTICS_MULTI_START_STEP_DAYS", parser.get("diagnostics", "multi_start_step_days", fallback="20")),
        20,
    )
    multi_start_step_days = max(multi_start_step_days, 1)
    multi_start_window_days = parse_int(
        pick_env(
            "DIAGNOSTICS_MULTI_START_WINDOW_DAYS",
            parser.get("diagnostics", "multi_start_window_days", fallback="250"),
        ),
        250,
    )
    multi_start_window_days = max(multi_start_window_days, 2)
    multi_start_max_starts = parse_int(
        pick_env(
            "DIAGNOSTICS_MULTI_START_MAX_STARTS",
            parser.get("diagnostics", "multi_start_max_starts", fallback="8"),
        ),
        8,
    )
    multi_start_max_starts = max(multi_start_max_starts, 1)
    robust_lambda = parse_float(
        pick_env("DIAGNOSTICS_ROBUST_LAMBDA", parser.get("diagnostics", "robust_lambda", fallback="0.5")),
        0.5,
    )
    robust_gamma = parse_float(
        pick_env("DIAGNOSTICS_ROBUST_GAMMA", parser.get("diagnostics", "robust_gamma", fallback="1.0")),
        1.0,
    )
    max_top1_profit_share = parse_float(
        pick_env(
            "DIAGNOSTICS_MAX_TOP1_PROFIT_SHARE",
            parser.get("diagnostics", "max_top1_profit_share", fallback="1.0"),
        ),
        1.0,
    )
    max_top1_profit_share = min(max(max_top1_profit_share, 0.0), 1.0)
    max_trade_return_hhi = parse_float(
        pick_env(
            "DIAGNOSTICS_MAX_TRADE_RETURN_HHI",
            parser.get("diagnostics", "max_trade_return_hhi", fallback="1.0"),
        ),
        1.0,
    )
    max_trade_return_hhi = max(max_trade_return_hhi, 0.0)
    min_multi_start_robust_score = parse_float(
        pick_env(
            "DIAGNOSTICS_MIN_MULTI_START_ROBUST_SCORE",
            parser.get("diagnostics", "min_multi_start_robust_score", fallback="-1000000000"),
        ),
        -1e9,
    )

    return DiagnosticsConfig(
        enabled=enabled,
        multi_start_enabled=multi_start_enabled,
        multi_start_step_days=multi_start_step_days,
        multi_start_window_days=multi_start_window_days,
        multi_start_max_starts=multi_start_max_starts,
        robust_lambda=robust_lambda,
        robust_gamma=robust_gamma,
        max_top1_profit_share=max_top1_profit_share,
        max_trade_return_hhi=max_trade_return_hhi,
        min_multi_start_robust_score=min_multi_start_robust_score,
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
    tc_enable = parse_bool(pick_env("TC_ENABLE", parser.get("transaction_cost", "enable", fallback="0")), False)
    tc_commission = parse_float(
        pick_env("TC_COMMISSION_RATE", parser.get("transaction_cost", "commission_rate", fallback="0.0003")),
        0.0003,
    )
    tc_min_commission = parse_float(
        pick_env("TC_MIN_COMMISSION", parser.get("transaction_cost", "min_commission", fallback="5")),
        5.0,
    )
    tc_stamp = parse_float(
        pick_env("TC_STAMP_DUTY_RATE", parser.get("transaction_cost", "stamp_duty_rate", fallback="0.001")),
        0.001,
    )
    tc_slippage = parse_float(
        pick_env("TC_SLIPPAGE_BPS", parser.get("transaction_cost", "slippage_bps", fallback="5")),
        5.0,
    )
    tc_buy_comm = parse_bool(
        pick_env("TC_INCLUDE_BUY_COMMISSION", parser.get("transaction_cost", "include_buy_commission", fallback="1")),
        True,
    )
    tc_sell_comm = parse_bool(
        pick_env("TC_INCLUDE_SELL_COMMISSION", parser.get("transaction_cost", "include_sell_commission", fallback="1")),
        True,
    )

    return TransactionCostConfig(
        enable=tc_enable,
        commission_rate=tc_commission,
        min_commission=tc_min_commission,
        stamp_duty_rate=tc_stamp,
        slippage_bps=tc_slippage,
        include_buy_commission=tc_buy_comm,
        include_sell_commission=tc_sell_comm,
    )


def build_portfolio(parser: configparser.ConfigParser) -> PortfolioConfig:
    engine = pick_env("PORTFOLIO_ENGINE", parser.get("portfolio", "engine", fallback="legacy")).strip().lower()
    if not engine:
        engine = "legacy"
    empty_reentry_mode = pick_env(
        "PORTFOLIO_EMPTY_REENTRY_MODE",
        parser.get("portfolio", "empty_reentry_mode", fallback="fill_all"),
    ).strip().lower() or "fill_all"
    slot_assignment_mode = pick_env(
        "PORTFOLIO_SLOT_ASSIGNMENT_MODE",
        parser.get("portfolio", "slot_assignment_mode", fallback="fixed"),
    ).strip().lower() or "fixed"
    enable_group_diversify = parse_bool(
        pick_env(
            "PORTFOLIO_ENABLE_GROUP_DIVERSIFY",
            parser.get("portfolio", "enable_group_diversify", fallback="0"),
        ),
        False,
    )
    diversify_group_by = pick_env(
        "PORTFOLIO_DIVERSIFY_GROUP_BY",
        parser.get("portfolio", "diversify_group_by", fallback="none"),
    ).strip() or "none"
    max_per_group_per_day = parse_int(
        pick_env(
            "PORTFOLIO_MAX_PER_GROUP_PER_DAY",
            parser.get("portfolio", "max_per_group_per_day", fallback="0"),
        ),
        0,
    )
    group_cap_fallback = pick_env(
        "PORTFOLIO_GROUP_CAP_FALLBACK",
        parser.get("portfolio", "group_cap_fallback", fallback="relax"),
    ).strip().lower() or "relax"
    initial_capital = parse_float(
        pick_env("PORTFOLIO_INITIAL_CAPITAL", parser.get("portfolio", "initial_capital", fallback="1000000")),
        1000000.0,
    )
    position_size_method = pick_env(
        "PORTFOLIO_POSITION_SIZE_METHOD",
        parser.get("portfolio", "position_size_method", fallback="equal"),
    ).strip().lower() or "equal"
    max_positions = parse_int(
        pick_env("PORTFOLIO_MAX_POSITIONS", parser.get("portfolio", "max_positions", fallback="0")),
        0,
    )
    max_single_position_pct = parse_float(
        pick_env(
            "PORTFOLIO_MAX_SINGLE_POSITION_PCT",
            parser.get("portfolio", "max_single_position_pct", fallback="0.25"),
        ),
        0.25,
    )
    max_gross_exposure = parse_float(
        pick_env(
            "PORTFOLIO_MAX_GROSS_EXPOSURE",
            parser.get("portfolio", "max_gross_exposure", fallback="1.0"),
        ),
        1.0,
    )
    cash_buffer_pct = parse_float(
        pick_env("PORTFOLIO_CASH_BUFFER_PCT", parser.get("portfolio", "cash_buffer_pct", fallback="0.05")),
        0.05,
    )
    allow_partial_fill = parse_bool(
        pick_env("PORTFOLIO_ALLOW_PARTIAL_FILL", parser.get("portfolio", "allow_partial_fill", fallback="1")),
        True,
    )
    lot_size = parse_int(pick_env("PORTFOLIO_LOT_SIZE", parser.get("portfolio", "lot_size", fallback="100")), 100)

    return PortfolioConfig(
        engine=engine,
        empty_reentry_mode=empty_reentry_mode,
        slot_assignment_mode=slot_assignment_mode,
        enable_group_diversify=enable_group_diversify,
        diversify_group_by=diversify_group_by,
        max_per_group_per_day=max_per_group_per_day,
        group_cap_fallback=group_cap_fallback,
        initial_capital=initial_capital,
        position_size_method=position_size_method,
        max_positions=max_positions,
        max_single_position_pct=max_single_position_pct,
        max_gross_exposure=max_gross_exposure,
        cash_buffer_pct=cash_buffer_pct,
        allow_partial_fill=allow_partial_fill,
        lot_size=lot_size,
    )


def build_trade_constraints(parser: configparser.ConfigParser) -> TradeConstraintConfig:
    tc_enable_no_trade = parse_bool(
        pick_env("TC_NO_TRADE_DAY", parser.get("trade_constraints", "enable_no_trade_day", fallback="1")),
        True,
    )
    tc_enable_limit = parse_bool(
        pick_env("TC_LIMIT_ENABLE", parser.get("trade_constraints", "enable_limit", fallback="1")),
        True,
    )
    tc_limit_up = parse_float(
        pick_env("TC_LIMIT_UP_PCT", parser.get("trade_constraints", "limit_up_pct", fallback="0.098")),
        0.098,
    )
    tc_limit_down = parse_float(
        pick_env("TC_LIMIT_DOWN_PCT", parser.get("trade_constraints", "limit_down_pct", fallback="0.098")),
        0.098,
    )
    tc_enable_volume = parse_bool(
        pick_env("TC_VOLUME_LIMIT", parser.get("trade_constraints", "enable_volume_limit", fallback="0")),
        False,
    )
    tc_participation = parse_float(
        pick_env("TC_MAX_PARTICIPATION", parser.get("trade_constraints", "max_participation_rate", fallback="0.05")),
        0.05,
    )
    tc_require_next_bar = parse_bool(
        pick_env("TC_REQUIRE_NEXT_BAR", parser.get("trade_constraints", "require_next_bar", fallback="1")),
        True,
    )

    return TradeConstraintConfig(
        enable_no_trade_day=tc_enable_no_trade,
        enable_limit=tc_enable_limit,
        limit_up_pct=tc_limit_up,
        limit_down_pct=tc_limit_down,
        enable_volume_limit=tc_enable_volume,
        max_participation_rate=tc_participation,
        require_next_bar=tc_require_next_bar,
    )
