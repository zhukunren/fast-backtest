"""
Integration-oriented config section loaders.
"""
from __future__ import annotations

import configparser

from .loader_utils import pick_bool, pick_env_aliases, pick_float, pick_int, pick_text, split_csv_items
from .models import AIConfig, BacktestConfig, DiagnosticsConfig, FactorsConfig, MysqlConfig, TushareConfig
from .parsing import parse_int


def _pick_section_text(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    fallback: str,
    env: str | None = None,
    default: str | None = None,
) -> str:
    return pick_text(
        parser,
        section,
        option,
        env=env,
        fallback=fallback,
        default=fallback if default is None else default,
    )


def _pick_section_bool(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str,
    fallback: str,
    default: bool,
) -> bool:
    return pick_bool(parser, section, option, env=env, fallback=fallback, default=default)


def _pick_section_int(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str,
    fallback: str,
    default: int,
    minimum: int | None = None,
) -> int:
    return pick_int(parser, section, option, env=env, fallback=fallback, default=default, minimum=minimum)


def _pick_section_float(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    *,
    env: str,
    fallback: str,
    default: float,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    return pick_float(
        parser,
        section,
        option,
        env=env,
        fallback=fallback,
        default=default,
        minimum=minimum,
        maximum=maximum,
    )


def build_mysql(parser: configparser.ConfigParser) -> MysqlConfig:
    password_env = _pick_section_text(
        parser,
        "mysql",
        "password_env",
        fallback="MYSQL_PASSWORD",
        default="MYSQL_PASSWORD",
    )
    mysql_password = _pick_section_text(parser, "mysql", "password", env=password_env, fallback="", default="")

    return MysqlConfig(
        host=_pick_section_text(parser, "mysql", "host", env="MYSQL_HOST", fallback="localhost"),
        port=_pick_section_int(parser, "mysql", "port", env="MYSQL_PORT", fallback="3306", default=3306),
        user=_pick_section_text(parser, "mysql", "user", env="MYSQL_USER", fallback="root"),
        password=mysql_password,
        charset=_pick_section_text(parser, "mysql", "charset", env="MYSQL_CHARSET", fallback="utf8mb4"),
        stock_db=_pick_section_text(parser, "mysql", "stock_db", fallback="stock_data"),
        index_db=_pick_section_text(parser, "mysql", "index_db", fallback="index_data"),
        ths_index_db=_pick_section_text(
            parser, "mysql", "ths_index_db", env="THS_INDEX_DB", fallback="ths_index_daily"
        ),
        ths_index_member_db=_pick_section_text(
            parser,
            "mysql",
            "ths_index_member_db",
            env="THS_INDEX_MEMBER_DB",
            fallback="ths_index_member",
        ),
        driver=_pick_section_text(parser, "mysql", "driver", env="MYSQL_DRIVER", fallback="pymysql"),
        daily_fields=split_csv_items(
            pick_env_aliases(
                "MYSQL_DAILY_FIELDS",
                "DAILY_FIELDS",
                fallback=parser.get("mysql", "daily_fields", fallback=""),
            )
        ),
    )


def build_tushare(parser: configparser.ConfigParser, *, backtest: BacktestConfig) -> TushareConfig:
    token_cfg = _pick_section_text(parser, "tushare", "token", fallback="", default="")
    token_env = _pick_section_text(parser, "tushare", "token_env", fallback="TUSHARE_TOKEN")
    token_env_alt = _pick_section_text(parser, "tushare", "token_env_alt", fallback="TS_TOKEN")
    token = pick_env_aliases(token_env, token_env_alt, fallback=token_cfg)

    exchange = _pick_section_text(parser, "tushare", "exchange", env="TUSHARE_EXCHANGE", fallback="", default="")
    cal_start = _pick_section_text(
        parser,
        "tushare",
        "trade_cal_start",
        env="TRADE_CAL_START",
        fallback="",
        default=backtest.start_time,
    )
    cal_end = _pick_section_text(
        parser,
        "tushare",
        "trade_cal_end",
        env="TRADE_CAL_END",
        fallback="",
        default=backtest.end_time,
    )

    return TushareConfig(
        token=token,
        exchange=exchange,
        trade_cal_start=cal_start,
        trade_cal_end=cal_end,
    )


def _resolve_ai_provider_defaults(provider: str) -> tuple[str, str, str]:
    provider_norm = provider.lower()
    if provider_norm in {"anthropic", "claude"}:
        return (
            "ANTHROPIC_API_KEY",
            "claude-sonnet-4-20250514",
            "https://api.anthropic.com",
        )
    if provider_norm in {"openai", "codex"}:
        return (
            "OPENAI_API_KEY",
            "gpt-4o-mini",
            "https://api.openai.com/v1",
        )
    return (
        "QWEN_API_KEY",
        "qwen-plus",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    )


def build_ai(parser: configparser.ConfigParser) -> AIConfig:
    ai_provider = _pick_section_text(parser, "ai", "provider", env="AI_PROVIDER", fallback="qwen")
    default_key_env, default_model, default_base_url = _resolve_ai_provider_defaults(ai_provider)

    ai_key_env = _pick_section_text(parser, "ai", "api_key_env", fallback=default_key_env)
    ai_key = _pick_section_text(parser, "ai", "api_key", env=ai_key_env, fallback="", default="")
    ai_model = _pick_section_text(parser, "ai", "model", env="AI_MODEL", fallback=default_model)
    ai_base_url = _pick_section_text(parser, "ai", "base_url", env="AI_BASE_URL", fallback=default_base_url)
    ai_temperature = _pick_section_float(parser, "ai", "temperature", env="AI_TEMPERATURE", fallback="0.2", default=0.2)
    ai_max_tokens = _pick_section_int(parser, "ai", "max_tokens", env="AI_MAX_TOKENS", fallback="2500", default=2500)
    ai_timeout = _pick_section_int(parser, "ai", "timeout_sec", env="AI_TIMEOUT_SEC", fallback="120", default=120)
    ai_max_iters = _pick_section_int(parser, "ai", "max_iters", env="AI_MAX_ITERS", fallback="5", default=5)
    ai_candidates_per_iter = _pick_section_int(
        parser,
        "ai",
        "candidates_per_iter",
        env="AI_CANDIDATES_PER_ITER",
        fallback="1",
        default=1,
        minimum=1,
    )
    ai_candidate_gen_workers = _pick_section_int(
        parser,
        "ai",
        "candidate_gen_workers",
        env="AI_CANDIDATE_GEN_WORKERS",
        fallback="0",
        default=0,
        minimum=0,
    )
    ai_output_dir = _pick_section_text(parser, "ai", "output_dir", env="AI_OUTPUT_DIR", fallback="output/ai_runs")
    ai_promote = _pick_section_bool(
        parser, "ai", "promote_on_success", env="AI_PROMOTE_ON_SUCCESS", fallback="0", default=False
    )
    ai_static_validate = _pick_section_bool(
        parser, "ai", "static_validate", env="AI_STATIC_VALIDATE", fallback="1", default=True
    )
    ai_min_trades = _pick_section_int(parser, "ai", "min_trades", env="AI_MIN_TRADES", fallback="1", default=1, minimum=0)
    ai_min_num_days = _pick_section_int(
        parser, "ai", "min_num_days", env="AI_MIN_NUM_DAYS", fallback="2", default=2, minimum=0
    )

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
        enabled=_pick_section_bool(parser, "diagnostics", "enabled", env="DIAGNOSTICS_ENABLED", fallback="1", default=True),
        multi_start_enabled=_pick_section_bool(
            parser,
            "diagnostics",
            "multi_start_enabled",
            env="DIAGNOSTICS_MULTI_START_ENABLED",
            fallback="0",
            default=False,
        ),
        multi_start_step_days=_pick_section_int(
            parser,
            "diagnostics",
            "multi_start_step_days",
            env="DIAGNOSTICS_MULTI_START_STEP_DAYS",
            fallback="20",
            default=20,
            minimum=1,
        ),
        multi_start_window_days=_pick_section_int(
            parser,
            "diagnostics",
            "multi_start_window_days",
            env="DIAGNOSTICS_MULTI_START_WINDOW_DAYS",
            fallback="250",
            default=250,
            minimum=2,
        ),
        multi_start_max_starts=_pick_section_int(
            parser,
            "diagnostics",
            "multi_start_max_starts",
            env="DIAGNOSTICS_MULTI_START_MAX_STARTS",
            fallback="8",
            default=8,
            minimum=1,
        ),
        robust_lambda=_pick_section_float(
            parser, "diagnostics", "robust_lambda", env="DIAGNOSTICS_ROBUST_LAMBDA", fallback="0.5", default=0.5
        ),
        robust_gamma=_pick_section_float(
            parser, "diagnostics", "robust_gamma", env="DIAGNOSTICS_ROBUST_GAMMA", fallback="1.0", default=1.0
        ),
        max_top1_profit_share=_pick_section_float(
            parser,
            "diagnostics",
            "max_top1_profit_share",
            env="DIAGNOSTICS_MAX_TOP1_PROFIT_SHARE",
            fallback="1.0",
            default=1.0,
            minimum=0.0,
            maximum=1.0,
        ),
        max_trade_return_hhi=_pick_section_float(
            parser,
            "diagnostics",
            "max_trade_return_hhi",
            env="DIAGNOSTICS_MAX_TRADE_RETURN_HHI",
            fallback="1.0",
            default=1.0,
            minimum=0.0,
        ),
        min_multi_start_robust_score=_pick_section_float(
            parser,
            "diagnostics",
            "min_multi_start_robust_score",
            env="DIAGNOSTICS_MIN_MULTI_START_ROBUST_SCORE",
            fallback="-1000000000",
            default=-1e9,
        ),
    )


def build_factors(parser: configparser.ConfigParser) -> FactorsConfig:
    output_dir = _pick_section_text(
        parser,
        "factors",
        "output_dir",
        env="FACTOR_OUTPUT_DIR",
        fallback="projects/factor_research/output",
    )
    registry_path = _pick_section_text(
        parser,
        "factors",
        "registry_path",
        env="FACTOR_REGISTRY_PATH",
        fallback="projects/factor_research/output/registry.jsonl",
    )
    horizons_raw = _pick_section_text(parser, "factors", "horizons", env="FACTOR_HORIZONS", fallback="1,5,10,20")
    horizons_list: list[int] = []
    for token in split_csv_items(horizons_raw):
        value = parse_int(token, 0)
        if value > 0:
            horizons_list.append(value)
    horizons = tuple(sorted(set(horizons_list))) if horizons_list else (1, 5, 10, 20)
    quantiles = max(
        2,
        _pick_section_int(parser, "factors", "quantiles", env="FACTOR_QUANTILES", fallback="5", default=5),
    )
    min_cross_section_size = max(
        2,
        _pick_section_int(
            parser,
            "factors",
            "min_cross_section_size",
            env="FACTOR_MIN_CROSS_SECTION_SIZE",
            fallback="5",
            default=5,
        ),
    )
    max_stocks_per_run = max(
        0,
        _pick_section_int(parser, "factors", "max_stocks_per_run", env="FACTOR_MAX_STOCKS_PER_RUN", fallback="0", default=0),
    )
    neutralize_size = _pick_section_bool(
        parser, "factors", "neutralize_size", env="FACTOR_NEUTRALIZE_SIZE", fallback="0", default=False
    )
    neutralize_industry = _pick_section_bool(
        parser, "factors", "neutralize_industry", env="FACTOR_NEUTRALIZE_INDUSTRY", fallback="0", default=False
    )
    min_validation_rankic = _pick_section_float(
        parser, "factors", "min_validation_rankic", env="FACTOR_MIN_VALIDATION_RANKIC", fallback="0.0", default=0.0
    )
    min_validation_icir = _pick_section_float(
        parser, "factors", "min_validation_icir", env="FACTOR_MIN_VALIDATION_ICIR", fallback="0.0", default=0.0
    )
    min_coverage_ratio = _pick_section_float(
        parser, "factors", "min_coverage_ratio", env="FACTOR_MIN_COVERAGE_RATIO", fallback="0.0", default=0.0
    )
    max_corr_with_pool = _pick_section_float(
        parser,
        "factors",
        "max_corr_with_pool",
        env="FACTOR_MAX_CORR_WITH_POOL",
        fallback="0.95",
        default=0.95,
        minimum=0.0,
        maximum=1.0,
    )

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


__all__ = [
    "build_ai",
    "build_diagnostics",
    "build_factors",
    "build_mysql",
    "build_tushare",
]
