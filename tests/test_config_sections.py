from __future__ import annotations

import configparser
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.sections import (
    build_ai,
    build_backtest,
    build_diagnostics,
    build_factors,
    build_joblib,
    build_mysql,
    build_panel,
    build_paths,
    build_performance,
    build_portfolio,
    build_run,
    build_strategy,
    build_transaction_cost,
    build_trade_constraints,
    build_tushare,
)
from config.config_cache import TRACKED_CONFIG_ENV_KEYS


pytestmark = pytest.mark.unit


def _parser(data: dict[str, dict[str, str]]) -> configparser.ConfigParser:
    parser = configparser.ConfigParser()
    parser.read_dict(data)
    return parser


def test_build_paths_resolves_output_dirs_from_data_root(tmp_path: Path, monkeypatch) -> None:
    for name in (
        "DATA_ROOT",
        "SIGNAL_DATA_DIR",
        "STOCK_DATA_DIR",
        "TRADE_DATA_DIR",
        "RETURN_DATE_DIR",
        "RETURN_DATE_WITH_RETURNS_DIR",
        "NET_VALUE_UNIQUE_DATE_DIR",
    ):
        monkeypatch.delenv(name, raising=False)

    cfg = build_paths(
        _parser(
            {
                "paths": {
                    "data_root": "runtime_data",
                    "signal_data": "signals",
                    "stock_data": "stocks",
                    "trade_data": "trades",
                    "return_date": "returns",
                    "return_date_with_returns": "returns_wr",
                    "net_value_unique_date": "nv",
                }
            }
        ),
        repo_root=tmp_path,
    )

    assert cfg.data_root == (tmp_path / "runtime_data").resolve()
    assert cfg.signal_data == (cfg.data_root / "signals").resolve()
    assert cfg.stock_data == (cfg.data_root / "stocks").resolve()
    assert cfg.trade_data == (cfg.data_root / "trades").resolve()


def test_build_run_prefers_env_override_and_normalizes_alias(monkeypatch) -> None:
    monkeypatch.setenv("RUN_MODE", "signal")
    run_cfg = build_run(_parser({"run": {"run_mode": "curve"}}))
    assert run_cfg.run_mode == "single"


def test_build_run_defaults_to_v2_engine() -> None:
    run_cfg = build_run(_parser({"run": {}}))

    assert run_cfg.engine == "v2"
    assert run_cfg.v2_runner_mode == "interleaved"
    assert run_cfg.v2_rule_module == ""


def test_build_run_supports_v2_engine_env_override(monkeypatch) -> None:
    monkeypatch.setenv("RUN_ENGINE", "v2")

    run_cfg = build_run(_parser({"run": {"engine": "v1"}}))

    assert run_cfg.engine == "v2"


def test_build_run_supports_v1_engine_env_rollback(monkeypatch) -> None:
    monkeypatch.setenv("RUN_ENGINE", "v1")

    run_cfg = build_run(_parser({"run": {"engine": "v2"}}))

    assert run_cfg.engine == "v1"


def test_run_engine_env_is_tracked_for_config_cache_invalidation() -> None:
    assert "RUN_ENGINE" in TRACKED_CONFIG_ENV_KEYS
    assert "RUN_V2_RUNNER_MODE" in TRACKED_CONFIG_ENV_KEYS
    assert "V2_RULE_MODULE" in TRACKED_CONFIG_ENV_KEYS


def test_build_run_supports_v2_runner_mode_env_override(monkeypatch) -> None:
    monkeypatch.setenv("RUN_V2_RUNNER_MODE", "BATCH")

    run_cfg = build_run(_parser({"run": {"v2_runner_mode": "interleaved"}}))

    assert run_cfg.v2_runner_mode == "batch"


def test_build_run_supports_v2_rule_module_env_override(monkeypatch) -> None:
    monkeypatch.setenv("V2_RULE_MODULE", "strategies.templates.v2_rule_template")

    run_cfg = build_run(_parser({"run": {"v2_rule_module": ""}}))

    assert run_cfg.v2_rule_module == "strategies.templates.v2_rule_template"


def test_build_run_falls_back_to_v2_for_unknown_engine() -> None:
    run_cfg = build_run(_parser({"run": {"engine": "unknown"}}))

    assert run_cfg.engine == "v2"


def test_build_run_keeps_pydantic_validation_disabled_by_default() -> None:
    run_cfg = build_run(_parser({"run": {}}))

    assert run_cfg.pydantic_validate is False
    assert run_cfg.pydantic_validate_sample == 200


def test_build_run_supports_pydantic_validation_env_overrides(monkeypatch) -> None:
    monkeypatch.setenv("PYDANTIC_VALIDATE", "1")
    monkeypatch.setenv("PYDANTIC_VALIDATE_SAMPLE", "0")

    run_cfg = build_run(_parser({"run": {"pydantic_validate": "0", "pydantic_validate_sample": "200"}}))

    assert run_cfg.pydantic_validate is True
    assert run_cfg.pydantic_validate_sample == 0


def test_build_strategy_prefers_env_override(monkeypatch) -> None:
    monkeypatch.setenv("STRATEGY_MODULE", "strategies.builtin.offline_smoke")

    cfg = build_strategy(_parser({"strategy": {"module": "strategies.builtin.breakout_20"}}))

    assert cfg.module == "strategies.builtin.offline_smoke"


def test_build_backtest_prefers_offset_days_env_over_lookback(monkeypatch) -> None:
    parser = _parser({"backtest": {"offset_days": "3"}})
    monkeypatch.setenv("LOOKBACK_DAYS", "9")
    monkeypatch.setenv("OFFSET_DAYS", "11")

    cfg = build_backtest(parser)

    assert cfg.offset_days == 11


def test_build_backtest_uses_lookback_when_offset_env_absent(monkeypatch) -> None:
    parser = _parser({"backtest": {"offset_days": "3"}})
    monkeypatch.delenv("OFFSET_DAYS", raising=False)
    monkeypatch.setenv("LOOKBACK_DAYS", "9")

    cfg = build_backtest(parser)

    assert cfg.offset_days == 9


def test_build_backtest_trims_universe_prefixes(monkeypatch) -> None:
    monkeypatch.delenv("OFFSET_DAYS", raising=False)
    monkeypatch.delenv("LOOKBACK_DAYS", raising=False)

    cfg = build_backtest(
        _parser(
            {
                "backtest": {
                    "universe_prefixes": " 300, , 688 ,301 ,, ",
                }
            }
        )
    )

    assert cfg.universe_prefixes == ("300", "688", "301")


def test_build_mysql_uses_custom_password_env(monkeypatch) -> None:
    monkeypatch.setenv("CUSTOM_DB_PASSWORD", "secret-from-env")
    cfg = build_mysql(
        _parser(
            {
                "mysql": {
                    "password_env": "CUSTOM_DB_PASSWORD",
                    "password": "fallback-password",
                }
            }
        )
    )

    assert cfg.password == "secret-from-env"


def test_build_ai_uses_provider_specific_defaults(monkeypatch) -> None:
    monkeypatch.delenv("AI_MODEL", raising=False)
    monkeypatch.delenv("AI_BASE_URL", raising=False)
    cfg = build_ai(_parser({"ai": {"provider": "openai"}}))

    assert cfg.model == "gpt-4o-mini"
    assert cfg.base_url == "https://api.openai.com/v1"


def test_build_ai_honors_custom_api_key_env(monkeypatch) -> None:
    monkeypatch.setenv("CUSTOM_AI_KEY", "key-from-custom-env")

    cfg = build_ai(
        _parser(
            {
                "ai": {
                    "api_key_env": "CUSTOM_AI_KEY",
                    "api_key": "fallback-key",
                }
            }
        )
    )

    assert cfg.api_key == "key-from-custom-env"


def test_build_tushare_prefers_alt_env_token_and_backtest_window(monkeypatch) -> None:
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    monkeypatch.setenv("TS_TOKEN", "token-from-alt-env")
    backtest_cfg = build_backtest(
        _parser(
            {
                "backtest": {
                    "start_time": "20240115",
                    "end_time": "20240215",
                }
            }
        )
    )

    cfg = build_tushare(
        _parser({"tushare": {"token": "fallback-token"}}),
        backtest=backtest_cfg,
    )

    assert cfg.token == "token-from-alt-env"
    assert cfg.trade_cal_start == "20240115"
    assert cfg.trade_cal_end == "20240215"


def test_build_tushare_prefers_primary_env_token_over_alt(monkeypatch) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "token-from-primary-env")
    monkeypatch.setenv("TS_TOKEN", "token-from-alt-env")
    backtest_cfg = build_backtest(
        _parser(
            {
                "backtest": {
                    "start_time": "20240115",
                    "end_time": "20240215",
                }
            }
        )
    )

    cfg = build_tushare(
        _parser({"tushare": {"token": "fallback-token"}}),
        backtest=backtest_cfg,
    )

    assert cfg.token == "token-from-primary-env"


def test_build_tushare_honors_custom_env_alias_names(monkeypatch) -> None:
    monkeypatch.setenv("CUSTOM_TS_PRIMARY", "token-from-custom-primary")
    monkeypatch.setenv("CUSTOM_TS_SECONDARY", "token-from-custom-secondary")
    backtest_cfg = build_backtest(
        _parser(
            {
                "backtest": {
                    "start_time": "20240115",
                    "end_time": "20240215",
                }
            }
        )
    )

    cfg = build_tushare(
        _parser(
            {
                "tushare": {
                    "token": "fallback-token",
                    "token_env": "CUSTOM_TS_PRIMARY",
                    "token_env_alt": "CUSTOM_TS_SECONDARY",
                }
            }
        ),
        backtest=backtest_cfg,
    )

    assert cfg.token == "token-from-custom-primary"


def test_build_joblib_reads_env_override_and_keeps_auto_batch_size(monkeypatch) -> None:
    monkeypatch.setenv("N_JOBS", "3")
    monkeypatch.setenv("JOBLIB_BATCH_SIZE", "auto")

    cfg = build_joblib(_parser({"joblib": {"n_jobs": "1", "batch_size": "8"}}))

    assert cfg.n_jobs == 3
    assert cfg.batch_size == "auto"


def test_build_performance_honors_env_override(monkeypatch) -> None:
    monkeypatch.setenv("DEBUG_STOCK_LIST", "1")
    monkeypatch.setenv("NET_VALUE_JIT", "0")

    cfg = build_performance(_parser({"performance": {"debug_stock_list": "0", "net_value_jit": "1"}}))

    assert cfg.debug_stock_list is True
    assert cfg.net_value_jit is False


def test_build_panel_normalizes_source_and_env_overrides(monkeypatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "panel")
    monkeypatch.setenv("PRICE_PANEL_TABLE", "stock_daily_all_test")
    monkeypatch.setenv("PRICE_PANEL_PATH", "data/panel_cache/test_stock_daily")
    monkeypatch.setenv("PRICE_PANEL_BATCH_CODES", "500")
    monkeypatch.setenv("PRICE_PANEL_READ_WORKERS", "4")
    monkeypatch.setenv("PRICE_PANEL_INJECT_MARKET_RANK", "1")

    cfg = build_panel(_parser({"panel": {"source": "off", "table": "stock_daily_all"}}))

    assert cfg.source == "summary_table"
    assert cfg.table == "stock_daily_all_test"
    assert cfg.path == "data/panel_cache/test_stock_daily"
    assert cfg.batch_codes == 500
    assert cfg.read_workers == 4
    assert cfg.inject_market_rank is True


def test_price_panel_env_is_tracked_for_config_cache_invalidation() -> None:
    assert "PRICE_PANEL_SOURCE" in TRACKED_CONFIG_ENV_KEYS
    assert "PRICE_PANEL_TABLE" in TRACKED_CONFIG_ENV_KEYS
    assert "PRICE_PANEL_PATH" in TRACKED_CONFIG_ENV_KEYS
    assert "PRICE_PANEL_BATCH_CODES" in TRACKED_CONFIG_ENV_KEYS
    assert "PRICE_PANEL_READ_WORKERS" in TRACKED_CONFIG_ENV_KEYS
    assert "PRICE_PANEL_INJECT_MARKET_RANK" in TRACKED_CONFIG_ENV_KEYS


def test_build_panel_accepts_parquet_source() -> None:
    cfg = build_panel(_parser({"panel": {"source": "parquet", "path": "data/panel_cache/stock_daily"}}))

    assert cfg.source == "parquet"
    assert cfg.path == "data/panel_cache/stock_daily"


def test_build_diagnostics_honors_env_override_and_minimums(monkeypatch) -> None:
    monkeypatch.setenv("DIAGNOSTICS_ENABLED", "0")
    monkeypatch.setenv("DIAGNOSTICS_MULTI_START_STEP_DAYS", "0")
    monkeypatch.setenv("DIAGNOSTICS_MULTI_START_WINDOW_DAYS", "1")
    monkeypatch.setenv("DIAGNOSTICS_MULTI_START_MAX_STARTS", "0")
    monkeypatch.setenv("DIAGNOSTICS_MAX_TOP1_PROFIT_SHARE", "2.0")
    monkeypatch.setenv("DIAGNOSTICS_MAX_TRADE_RETURN_HHI", "-0.5")

    cfg = build_diagnostics(_parser({"diagnostics": {}}))

    assert cfg.enabled is False
    assert cfg.multi_start_step_days == 1
    assert cfg.multi_start_window_days == 2
    assert cfg.multi_start_max_starts == 1
    assert cfg.max_top1_profit_share == 1.0
    assert cfg.max_trade_return_hhi == 0.0


def test_build_factors_sorts_horizons_and_clamps_bounds(monkeypatch) -> None:
    for name in (
        "FACTOR_HORIZONS",
        "FACTOR_QUANTILES",
        "FACTOR_MIN_CROSS_SECTION_SIZE",
        "FACTOR_MAX_CORR_WITH_POOL",
        "FACTOR_NEUTRALIZE_SIZE",
    ):
        monkeypatch.delenv(name, raising=False)

    cfg = build_factors(
        _parser(
            {
                "factors": {
                    "horizons": "20,5,5,1,0",
                    "quantiles": "1",
                    "min_cross_section_size": "1",
                    "max_corr_with_pool": "1.5",
                    "neutralize_size": "1",
                }
            }
        )
    )

    assert cfg.horizons == (1, 5, 20)
    assert cfg.quantiles == 2
    assert cfg.min_cross_section_size == 2
    assert cfg.max_corr_with_pool == 1.0
    assert cfg.neutralize_size is True


def test_build_factors_reads_env_bool_and_float_overrides(monkeypatch) -> None:
    monkeypatch.setenv("FACTOR_NEUTRALIZE_INDUSTRY", "1")
    monkeypatch.setenv("FACTOR_MIN_VALIDATION_RANKIC", "0.12")
    monkeypatch.setenv("FACTOR_MAX_CORR_WITH_POOL", "-1.0")

    cfg = build_factors(_parser({"factors": {}}))

    assert cfg.neutralize_industry is True
    assert cfg.min_validation_rankic == 0.12
    assert cfg.max_corr_with_pool == 0.0


def test_build_portfolio_normalizes_lowercase_fields_and_env_overrides(monkeypatch) -> None:
    monkeypatch.setenv("PORTFOLIO_ENGINE", "BROKER")
    monkeypatch.setenv("PORTFOLIO_ALLOW_PARTIAL_FILL", "0")

    cfg = build_portfolio(
        _parser(
            {
                "portfolio": {
                    "engine": "legacy",
                },
                "portfolio_signal_allocation": {
                    "slot_assignment_mode": "ROUND_ROBIN",
                    "group_cap_fallback": "RELAX",
                },
            }
        )
    )

    assert cfg.engine == "broker"
    assert cfg.slot_assignment_mode == "round_robin"
    assert cfg.group_cap_fallback == "relax"
    assert cfg.allow_partial_fill is False


def test_build_portfolio_signal_allocation_falls_back_to_legacy_portfolio_section() -> None:
    cfg = build_portfolio(
        _parser(
            {
                "portfolio": {
                    "slot_assignment_mode": "ROUND_ROBIN",
                    "enable_group_diversify": "1",
                    "diversify_group_by": "industry",
                    "max_per_group_per_day": "2",
                    "group_cap_fallback": "STRICT",
                }
            }
        )
    )

    assert cfg.slot_assignment_mode == "round_robin"
    assert cfg.enable_group_diversify is True
    assert cfg.diversify_group_by == "industry"
    assert cfg.max_per_group_per_day == 2
    assert cfg.group_cap_fallback == "strict"


def test_build_trade_constraints_honors_env_override_for_next_bar(monkeypatch) -> None:
    monkeypatch.setenv("TC_REQUIRE_NEXT_BAR", "0")

    cfg = build_trade_constraints(
        _parser(
            {
                "trade_constraints": {
                    "enable_limit": "1",
                    "require_next_bar": "1",
                }
            }
        )
    )

    assert cfg.enable_limit is True
    assert cfg.require_next_bar is False


def test_build_transaction_cost_honors_env_override(monkeypatch) -> None:
    monkeypatch.setenv("TC_COMMISSION_RATE", "0.0008")
    monkeypatch.setenv("TC_INCLUDE_SELL_COMMISSION", "0")

    cfg = build_transaction_cost(_parser({"transaction_cost": {"commission_rate": "0.0003"}}))

    assert cfg.commission_rate == 0.0008
    assert cfg.include_sell_commission is False
