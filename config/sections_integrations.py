"""
Integration-oriented config section loaders.
"""
from __future__ import annotations

import configparser
from .loader_utils import pick_bool, pick_env_aliases, pick_float, pick_int, pick_text, split_csv_items
from .models import AIConfig, BacktestConfig, DiagnosticsConfig, FactorsConfig, MysqlConfig, TushareConfig
from .parsing import parse_int


def build_mysql(parser: configparser.ConfigParser) -> MysqlConfig:
    def text_(option: str, *, fallback: str, env: str | None = None) -> str:
        return pick_text(parser, "mysql", option, env=env, fallback=fallback, default=fallback)

    def int_(option: str, *, env: str, fallback: str, default: int) -> int:
        return pick_int(parser, "mysql", option, env=env, fallback=fallback, default=default)

    password_env = pick_text(
        parser,
        "mysql",
        "password_env",
        fallback="MYSQL_PASSWORD",
        default="MYSQL_PASSWORD",
    )
    mysql_password = pick_text(parser, "mysql", "password", env=password_env, fallback="", default="")

    return MysqlConfig(
        host=text_("host", env="MYSQL_HOST", fallback="localhost"),
        port=int_("port", env="MYSQL_PORT", fallback="3306", default=3306),
        user=text_("user", env="MYSQL_USER", fallback="root"),
        password=mysql_password,
        charset=text_("charset", env="MYSQL_CHARSET", fallback="utf8mb4"),
        stock_db=text_("stock_db", fallback="stock_data"),
        index_db=text_("index_db", fallback="index_data"),
        ths_index_db=text_("ths_index_db", env="THS_INDEX_DB", fallback="ths_index_daily"),
        ths_index_member_db=text_("ths_index_member_db", env="THS_INDEX_MEMBER_DB", fallback="ths_index_member"),
        driver=text_("driver", env="MYSQL_DRIVER", fallback="pymysql"),
    )


def build_tushare(parser: configparser.ConfigParser, *, backtest: BacktestConfig) -> TushareConfig:
    def text_(option: str, *, fallback: str, env: str | None = None, default: str | None = None) -> str:
        return pick_text(parser, "tushare", option, env=env, fallback=fallback, default=default or fallback)

    token_cfg = text_("token", fallback="", default="")
    token_env = text_("token_env", fallback="TUSHARE_TOKEN")
    token_env_alt = text_("token_env_alt", fallback="TS_TOKEN")
    token = pick_env_aliases(token_env, token_env_alt, fallback=token_cfg)

    exchange = text_("exchange", env="TUSHARE_EXCHANGE", fallback="", default="")
    cal_start = text_("trade_cal_start", env="TRADE_CAL_START", fallback="", default=backtest.start_time)
    cal_end = text_("trade_cal_end", env="TRADE_CAL_END", fallback="", default=backtest.end_time)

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
    def text_(option: str, *, fallback: str, env: str | None = None, default: str | None = None) -> str:
        return pick_text(parser, "ai", option, env=env, fallback=fallback, default=default or fallback)

    def bool_(option: str, *, env: str, fallback: str, default: bool) -> bool:
        return pick_bool(parser, "ai", option, env=env, fallback=fallback, default=default)

    def int_(option: str, *, env: str, fallback: str, default: int, minimum: int | None = None) -> int:
        return pick_int(parser, "ai", option, env=env, fallback=fallback, default=default, minimum=minimum)

    def float_(option: str, *, env: str, fallback: str, default: float) -> float:
        return pick_float(parser, "ai", option, env=env, fallback=fallback, default=default)

    ai_provider = text_("provider", env="AI_PROVIDER", fallback="qwen")
    default_key_env, default_model, default_base_url = _resolve_ai_provider_defaults(ai_provider)

    ai_key_env = text_("api_key_env", fallback=default_key_env)
    ai_key = text_("api_key", env=ai_key_env, fallback="", default="")
    ai_model = text_("model", env="AI_MODEL", fallback=default_model)
    ai_base_url = text_("base_url", env="AI_BASE_URL", fallback=default_base_url)
    ai_temperature = float_("temperature", env="AI_TEMPERATURE", fallback="0.2", default=0.2)
    ai_max_tokens = int_("max_tokens", env="AI_MAX_TOKENS", fallback="2500", default=2500)
    ai_timeout = int_("timeout_sec", env="AI_TIMEOUT_SEC", fallback="120", default=120)
    ai_max_iters = int_("max_iters", env="AI_MAX_ITERS", fallback="5", default=5)
    ai_candidates_per_iter = int_(
        "candidates_per_iter",
        env="AI_CANDIDATES_PER_ITER",
        fallback="1",
        default=1,
        minimum=1,
    )
    ai_candidate_gen_workers = int_(
        "candidate_gen_workers",
        env="AI_CANDIDATE_GEN_WORKERS",
        fallback="0",
        default=0,
        minimum=0,
    )
    ai_output_dir = text_("output_dir", env="AI_OUTPUT_DIR", fallback="output/ai_runs")
    ai_promote = bool_("promote_on_success", env="AI_PROMOTE_ON_SUCCESS", fallback="0", default=False)
    ai_static_validate = bool_("static_validate", env="AI_STATIC_VALIDATE", fallback="1", default=True)
    ai_min_trades = int_("min_trades", env="AI_MIN_TRADES", fallback="1", default=1, minimum=0)
    ai_min_num_days = int_("min_num_days", env="AI_MIN_NUM_DAYS", fallback="2", default=2, minimum=0)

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
    def bool_(option: str, *, env: str, fallback: str, default: bool) -> bool:
        return pick_bool(parser, "diagnostics", option, env=env, fallback=fallback, default=default)

    def int_(option: str, *, env: str, fallback: str, default: int, minimum: int | None = None) -> int:
        return pick_int(parser, "diagnostics", option, env=env, fallback=fallback, default=default, minimum=minimum)

    def float_(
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
            "diagnostics",
            option,
            env=env,
            fallback=fallback,
            default=default,
            minimum=minimum,
            maximum=maximum,
        )

    return DiagnosticsConfig(
        enabled=bool_("enabled", env="DIAGNOSTICS_ENABLED", fallback="1", default=True),
        multi_start_enabled=bool_("multi_start_enabled", env="DIAGNOSTICS_MULTI_START_ENABLED", fallback="0", default=False),
        multi_start_step_days=int_(
            "multi_start_step_days",
            env="DIAGNOSTICS_MULTI_START_STEP_DAYS",
            fallback="20",
            default=20,
            minimum=1,
        ),
        multi_start_window_days=int_(
            "multi_start_window_days",
            env="DIAGNOSTICS_MULTI_START_WINDOW_DAYS",
            fallback="250",
            default=250,
            minimum=2,
        ),
        multi_start_max_starts=int_(
            "multi_start_max_starts",
            env="DIAGNOSTICS_MULTI_START_MAX_STARTS",
            fallback="8",
            default=8,
            minimum=1,
        ),
        robust_lambda=float_("robust_lambda", env="DIAGNOSTICS_ROBUST_LAMBDA", fallback="0.5", default=0.5),
        robust_gamma=float_("robust_gamma", env="DIAGNOSTICS_ROBUST_GAMMA", fallback="1.0", default=1.0),
        max_top1_profit_share=float_(
            "max_top1_profit_share",
            env="DIAGNOSTICS_MAX_TOP1_PROFIT_SHARE",
            fallback="1.0",
            default=1.0,
            minimum=0.0,
            maximum=1.0,
        ),
        max_trade_return_hhi=float_(
            "max_trade_return_hhi",
            env="DIAGNOSTICS_MAX_TRADE_RETURN_HHI",
            fallback="1.0",
            default=1.0,
            minimum=0.0,
        ),
        min_multi_start_robust_score=float_(
            "min_multi_start_robust_score",
            env="DIAGNOSTICS_MIN_MULTI_START_ROBUST_SCORE",
            fallback="-1000000000",
            default=-1e9,
        ),
    )


def build_factors(parser: configparser.ConfigParser) -> FactorsConfig:
    def text_(option: str, *, env: str, fallback: str) -> str:
        return pick_text(parser, "factors", option, env=env, fallback=fallback, default=fallback)

    def bool_(option: str, *, env: str, fallback: str, default: bool) -> bool:
        return pick_bool(parser, "factors", option, env=env, fallback=fallback, default=default)

    def int_(option: str, *, env: str, fallback: str, default: int) -> int:
        return pick_int(parser, "factors", option, env=env, fallback=fallback, default=default)

    def float_(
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
            "factors",
            option,
            env=env,
            fallback=fallback,
            default=default,
            minimum=minimum,
            maximum=maximum,
        )

    output_dir = text_("output_dir", env="FACTOR_OUTPUT_DIR", fallback="output/factorlab")
    registry_path = text_("registry_path", env="FACTOR_REGISTRY_PATH", fallback="output/factorlab/registry.jsonl")
    horizons_raw = text_("horizons", env="FACTOR_HORIZONS", fallback="1,5,10,20")
    horizons_list: list[int] = []
    for token in split_csv_items(horizons_raw):
        value = parse_int(token, 0)
        if value > 0:
            horizons_list.append(value)
    horizons = tuple(sorted(set(horizons_list))) if horizons_list else (1, 5, 10, 20)
    quantiles = max(
        2,
        int_("quantiles", env="FACTOR_QUANTILES", fallback="5", default=5),
    )
    min_cross_section_size = max(
        2,
        int_("min_cross_section_size", env="FACTOR_MIN_CROSS_SECTION_SIZE", fallback="5", default=5),
    )
    max_stocks_per_run = max(
        0,
        int_("max_stocks_per_run", env="FACTOR_MAX_STOCKS_PER_RUN", fallback="0", default=0),
    )
    neutralize_size = bool_("neutralize_size", env="FACTOR_NEUTRALIZE_SIZE", fallback="0", default=False)
    neutralize_industry = bool_("neutralize_industry", env="FACTOR_NEUTRALIZE_INDUSTRY", fallback="0", default=False)
    min_validation_rankic = float_("min_validation_rankic", env="FACTOR_MIN_VALIDATION_RANKIC", fallback="0.0", default=0.0)
    min_validation_icir = float_("min_validation_icir", env="FACTOR_MIN_VALIDATION_ICIR", fallback="0.0", default=0.0)
    min_coverage_ratio = float_("min_coverage_ratio", env="FACTOR_MIN_COVERAGE_RATIO", fallback="0.0", default=0.0)
    max_corr_with_pool = float_(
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
