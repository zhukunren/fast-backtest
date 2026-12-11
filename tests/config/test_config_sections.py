from __future__ import annotations

import configparser
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import EngineId as LegacyEngineId
from config import RunMode as LegacyRunMode
from config.config_cache import TRACKED_CONFIG_ENV_KEYS
from config.sections import (
    build_backtest,
    build_diagnostics,
    build_panel,
    build_paths,
    build_performance,
    build_portfolio,
    build_run,
    build_strategy,
    build_trade_constraints,
    build_transaction_cost,
    build_tushare,
)
from core.enums import EngineId, RunMode

pytestmark = pytest.mark.unit


def _parser(data: dict[str, dict[str, str]]) -> configparser.ConfigParser:
    parser = configparser.ConfigParser()
    parser.read_dict(data)
    return parser


def test_public_engine_enum_shares_runtime_values_and_keeps_legacy_text() -> None:
    names = ("LEGACY", "SLOT", "SLOT_BROKER", "BROKER", "FIXED_REBALANCE", "TARGET_WEIGHT")
    assert tuple((member.name, member.value) for member in LegacyEngineId) == tuple(
        (name, EngineId[name].value) for name in names
    )
    assert [str(member) for member in LegacyEngineId] == [f"EngineId.{name}" for name in names]


def test_public_run_mode_enum_keeps_historical_members_and_text() -> None:
    expected = (
        ("CURVE", RunMode.CURVE.value),
        ("SINGLE", RunMode.SINGLE.value),
        ("ASSESS", RunMode.ASSESS.value),
        ("FIXED_REBALANCE", EngineId.FIXED_REBALANCE.value),
    )
    assert tuple((member.name, member.value) for member in LegacyRunMode) == expected
    assert [str(member) for member in LegacyRunMode] == [f"RunMode.{name}" for name, _ in expected]


def test_slot_reentry_rebalance_defaults_ini_env_and_cache_tracking(monkeypatch):
    key = "PORTFOLIO_REBALANCE_ON_REENTRY"
    monkeypatch.delenv(key, raising=False)
    assert build_portfolio(_parser({})).rebalance_on_reentry is False
    parser = _parser({"portfolio": {"rebalance_on_reentry": "1"}})
    assert build_portfolio(parser).rebalance_on_reentry is True
    monkeypatch.setenv(key, "0")
    assert build_portfolio(parser).rebalance_on_reentry is False
    assert key in TRACKED_CONFIG_ENV_KEYS
    monkeypatch.setenv(key, "invalid")
    with pytest.raises(ValueError, match="bool"):
        build_portfolio(parser)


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


def test_build_paths_defaults_to_pipeline_output_root(tmp_path: Path, monkeypatch) -> None:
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

    cfg = build_paths(_parser({"paths": {}}), repo_root=tmp_path)

    assert cfg.signal_data == (tmp_path / "output" / "pipeline" / "signal_data").resolve()
    assert cfg.stock_data == (tmp_path / "output" / "pipeline" / "stock_data").resolve()
    assert cfg.trade_data == (tmp_path / "output" / "pipeline" / "trade_data").resolve()
    assert cfg.return_date == (tmp_path / "output" / "pipeline" / "return_date").resolve()
    assert cfg.return_date_with_returns == (tmp_path / "output" / "pipeline" / "return_date_with_returns").resolve()
    assert cfg.net_value_unique_date == (tmp_path / "output" / "pipeline" / "net_value_unique_date").resolve()


def test_build_run_prefers_canonical_env_override(monkeypatch) -> None:
    monkeypatch.setenv("RUN_MODE", "single")
    run_cfg = build_run(_parser({"run": {"run_mode": "curve"}}))
    assert run_cfg.run_mode == RunMode.SINGLE or run_cfg.run_mode == "single"


@pytest.mark.parametrize("run_mode", ["signal", "single_stock", "fixed_rebalance", "unknown"])
def test_build_run_rejects_noncanonical_modes(run_mode: str) -> None:
    with pytest.raises(ValueError, match="run.run_mode invalid"):
        build_run(_parser({"run": {"run_mode": run_mode}}))


def test_build_run_has_no_engine_selector_fields() -> None:
    run_cfg = build_run(_parser({"run": {}}))

    assert not hasattr(run_cfg, "engine")
    assert not hasattr(run_cfg, "v2_runner_mode")
    assert not hasattr(run_cfg, "v2_rule_module")


def test_build_run_ignores_removed_engine_selector_env(monkeypatch) -> None:
    monkeypatch.setenv("RUN_ENGINE", "v2")
    monkeypatch.setenv("RUN_V2_RUNNER_MODE", "BATCH")
    monkeypatch.setenv("V2_RULE_MODULE", "strategies.templates.v2_rule_template")

    run_cfg = build_run(
        _parser(
            {
                "run": {
                    "engine": "v1",
                    "v2_runner_mode": "interleaved",
                    "v2_rule_module": "strategies.templates.v2_rule_template",
                }
            }
        )
    )

    assert not hasattr(run_cfg, "engine")
    assert not hasattr(run_cfg, "v2_runner_mode")
    assert not hasattr(run_cfg, "v2_rule_module")


def test_removed_engine_selector_env_is_not_tracked_for_config_cache_invalidation() -> None:
    assert "RUN_ENGINE" not in TRACKED_CONFIG_ENV_KEYS
    assert "RUN_V2_RUNNER_MODE" not in TRACKED_CONFIG_ENV_KEYS
    assert "V2_RULE_MODULE" not in TRACKED_CONFIG_ENV_KEYS


def test_build_run_keeps_pydantic_validation_disabled_by_default() -> None:
    run_cfg = build_run(_parser({"run": {}}))

    assert run_cfg.pydantic_validate is False
    assert run_cfg.pydantic_validate_sample == 200
    assert run_cfg.signal_available_at == "after_close"
    assert run_cfg.exec_buy_timing == "next_open"
    assert run_cfg.exec_sell_timing == "next_open"
    assert run_cfg.exec_allow_after_hours_fixed_price_sell is False


def test_build_run_supports_signal_available_at_env_override(monkeypatch) -> None:
    monkeypatch.setenv("SIGNAL_AVAILABLE_AT", "BEFORE_CLOSE")

    run_cfg = build_run(_parser({"run": {"signal_available_at": "after_close"}}))

    assert run_cfg.signal_available_at == "before_close"
    assert "SIGNAL_AVAILABLE_AT" in TRACKED_CONFIG_ENV_KEYS


def test_build_run_supports_after_hours_fixed_price_sell_env_override(monkeypatch) -> None:
    monkeypatch.setenv("EXEC_ALLOW_AFTER_HOURS_FIXED_PRICE_SELL", "1")

    run_cfg = build_run(_parser({"run": {"exec_allow_after_hours_fixed_price_sell": "0"}}))

    assert run_cfg.exec_allow_after_hours_fixed_price_sell is True
    assert "EXEC_ALLOW_AFTER_HOURS_FIXED_PRICE_SELL" in TRACKED_CONFIG_ENV_KEYS


def test_build_run_supports_pydantic_validation_env_overrides(monkeypatch) -> None:
    monkeypatch.setenv("PYDANTIC_VALIDATE", "1")
    monkeypatch.setenv("PYDANTIC_VALIDATE_SAMPLE", "0")

    run_cfg = build_run(_parser({"run": {"pydantic_validate": "0", "pydantic_validate_sample": "200"}}))

    assert run_cfg.pydantic_validate is True
    assert run_cfg.pydantic_validate_sample == 0


def test_build_strategy_prefers_env_override(monkeypatch) -> None:
    monkeypatch.setenv("STRATEGY_MODULE", "strategy_library.builtin.offline_smoke")

    cfg = build_strategy(_parser({"strategy": {"module": "strategy_library.builtin.breakout_20"}}))

    assert cfg.module == "strategy_library.builtin.offline_smoke"


def test_build_backtest_uses_canonical_offset_days_env(monkeypatch) -> None:
    parser = _parser({"backtest": {"offset_days": "3"}})
    monkeypatch.setenv("LOOKBACK_DAYS", "9")
    monkeypatch.setenv("OFFSET_DAYS", "11")

    cfg = build_backtest(parser)

    assert cfg.offset_days == 11


def test_build_backtest_ignores_retired_lookback_env(monkeypatch) -> None:
    parser = _parser({"backtest": {"offset_days": "3"}})
    monkeypatch.delenv("OFFSET_DAYS", raising=False)
    monkeypatch.setenv("LOOKBACK_DAYS", "9")

    cfg = build_backtest(parser)

    assert cfg.offset_days == 3


def test_build_backtest_trims_universe_prefixes(monkeypatch) -> None:
    monkeypatch.delenv("OFFSET_DAYS", raising=False)
    monkeypatch.delenv("LOOKBACK_DAYS", raising=False)

    cfg = build_backtest(_parser({"backtest": {"universe_prefixes": " 300, , 688 ,301 ,, "}}))

    assert cfg.universe_prefixes == ("300", "688", "301")


def test_build_tushare_prefers_environment_token_and_backtest_window(monkeypatch) -> None:
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    monkeypatch.setenv("TS_TOKEN", "token-from-alt-env")
    backtest_cfg = build_backtest(_parser({"backtest": {"start_time": "20240115", "end_time": "20240215"}}))

    cfg = build_tushare(_parser({"tushare": {"token": "fallback-token"}}), backtest=backtest_cfg)

    assert cfg.token == "token-from-alt-env"
    assert cfg.trade_cal_start == "20240115"
    assert cfg.trade_cal_end == "20240215"


def test_build_tushare_prefers_primary_env_token_over_alt(monkeypatch) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "token-from-primary-env")
    monkeypatch.setenv("TS_TOKEN", "token-from-alt-env")
    backtest_cfg = build_backtest(_parser({"backtest": {"start_time": "20240115", "end_time": "20240215"}}))

    cfg = build_tushare(_parser({"tushare": {"token": "fallback-token"}}), backtest=backtest_cfg)

    assert cfg.token == "token-from-primary-env"


def test_build_tushare_honors_custom_env_alias_names(monkeypatch) -> None:
    monkeypatch.setenv("CUSTOM_TS_PRIMARY", "token-from-custom-primary")
    monkeypatch.setenv("CUSTOM_TS_SECONDARY", "token-from-custom-secondary")
    backtest_cfg = build_backtest(_parser({"backtest": {"start_time": "20240115", "end_time": "20240215"}}))

    cfg = build_tushare(
        _parser({"tushare": {"token": "", "token_env": "CUSTOM_TS_PRIMARY", "token_env_alt": "CUSTOM_TS_SECONDARY"}}),
        backtest=backtest_cfg,
    )

    assert cfg.token == "token-from-custom-primary"


def test_build_performance_honors_env_override(monkeypatch) -> None:
    monkeypatch.setenv("DEBUG_STOCK_LIST", "1")
    monkeypatch.setenv("NET_VALUE_JIT", "0")

    cfg = build_performance(_parser({"performance": {"debug_stock_list": "0", "net_value_jit": "1"}}))

    assert cfg.debug_stock_list is True
    assert cfg.net_value_jit is False


def test_build_panel_normalizes_source_and_env_overrides(monkeypatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "parquet")
    monkeypatch.setenv("PRICE_PANEL_PATH", "data/panel_cache/test_stock_daily")
    monkeypatch.setenv("PRICE_PANEL_INCOMPLETE_OHLCV_POLICY", "reject")

    cfg = build_panel(_parser({"panel": {"source": "parquet"}}))

    assert cfg.source == "parquet"
    assert cfg.path == "data/panel_cache/test_stock_daily"
    assert cfg.incomplete_ohlcv_policy == "reject"


@pytest.mark.parametrize("source", ["off", "panel", "mysql", "hot"])
def test_build_panel_rejects_removed_source_aliases(source: str) -> None:
    with pytest.raises(ValueError, match="panel.source only supports parquet"):
        build_panel(_parser({"panel": {"source": source}}))


def test_price_panel_env_is_tracked_for_config_cache_invalidation() -> None:
    assert "PRICE_PANEL_SOURCE" in TRACKED_CONFIG_ENV_KEYS
    assert "PRICE_PANEL_PATH" in TRACKED_CONFIG_ENV_KEYS
    assert "PRICE_PANEL_INCOMPLETE_OHLCV_POLICY" in TRACKED_CONFIG_ENV_KEYS


def test_build_panel_rejects_unknown_incomplete_ohlcv_policy() -> None:
    with pytest.raises(ValueError, match="incomplete_ohlcv_policy"):
        build_panel(_parser({"panel": {"incomplete_ohlcv_policy": "silent_drop"}}))


def test_panel_price_adjustment_config_env_and_cache_identity(monkeypatch) -> None:
    assert build_panel(_parser({})).price_adjustment == "none"
    parser = _parser({"panel": {"price_adjustment": "HFQ"}})
    assert build_panel(parser).price_adjustment == "hfq"
    monkeypatch.setenv("PRICE_PANEL_ADJUSTMENT", "none")
    assert build_panel(parser).price_adjustment == "none"
    assert "PRICE_PANEL_ADJUSTMENT" in TRACKED_CONFIG_ENV_KEYS
    monkeypatch.setenv("PRICE_PANEL_ADJUSTMENT", "qfq")
    with pytest.raises(ValueError, match="price_adjustment"):
        build_panel(parser)


def test_build_panel_accepts_parquet_source() -> None:
    cfg = build_panel(_parser({"panel": {"source": "parquet", "path": "data/panel_cache/stock_daily"}}))

    assert cfg.source == "parquet"
    assert cfg.path == "data/panel_cache/stock_daily"


def test_build_panel_daily_fields_prefers_its_environment_override(monkeypatch) -> None:
    parser = _parser({"panel": {"daily_fields": "amount, net_mf_amount"}})
    assert build_panel(parser).daily_fields == ("amount", "net_mf_amount")
    monkeypatch.setenv("PRICE_PANEL_DAILY_FIELDS", "amount,float_share")
    assert build_panel(parser).daily_fields == ("amount", "float_share")
    assert "PRICE_PANEL_DAILY_FIELDS" in TRACKED_CONFIG_ENV_KEYS
    assert "MYSQL_DAILY_FIELDS" not in TRACKED_CONFIG_ENV_KEYS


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


def test_build_portfolio_normalizes_lowercase_fields_and_env_overrides(monkeypatch) -> None:
    monkeypatch.setenv("PORTFOLIO_ENGINE", "BROKER")
    monkeypatch.setenv("PORTFOLIO_ALLOW_PARTIAL_FILL", "0")
    monkeypatch.setenv("PORTFOLIO_FORCE_CLOSE_MODE", "MARK_TO_MARKET")

    cfg = build_portfolio(
        _parser(
            {
                "portfolio": {"engine": "legacy"},
                "portfolio_signal_allocation": {"slot_assignment_mode": "ROUND_ROBIN", "group_cap_fallback": "RELAX"},
            }
        )
    )

    assert cfg.engine == "broker"
    assert cfg.slot_assignment_mode == "round_robin"
    assert cfg.group_cap_fallback == "relax"
    assert cfg.allow_partial_fill is False
    assert cfg.force_close_mode == "mark_to_market"


def test_build_portfolio_defaults_to_slot_broker_engine() -> None:
    cfg = build_portfolio(_parser({"portfolio": {}}))

    assert cfg.engine == "slot_broker"
    assert cfg.force_close_mode == "mark_to_market"


def test_build_portfolio_signal_allocation_reads_legacy_published_keys() -> None:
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

    cfg = build_trade_constraints(_parser({"trade_constraints": {"enable_limit": "1", "require_next_bar": "1"}}))

    assert cfg.enable_limit is True
    assert cfg.require_next_bar is False


def test_execution_limits_default_to_real_bands_without_research_buffer(monkeypatch) -> None:
    for key in ("TC_LIMIT_UP_PCT", "TC_LIMIT_DOWN_PCT", "TC_LIMIT_BUFFER_PCT", "TC_REQUIRE_PRE_CLOSE"):
        monkeypatch.delenv(key, raising=False)
    cfg = build_trade_constraints(_parser({"trade_constraints": {}}))
    assert (cfg.limit_up_pct, cfg.limit_down_pct, cfg.limit_buffer_pct, cfg.require_pre_close) == (0.1, 0.1, 0.0, True)
    monkeypatch.setenv("TC_LIMIT_BUFFER_PCT", "0.002")
    monkeypatch.setenv("TC_REQUIRE_PRE_CLOSE", "0")
    cfg = build_trade_constraints(_parser({"trade_constraints": {}}))
    assert cfg.limit_buffer_pct == 0.002 and cfg.require_pre_close is False


def test_build_transaction_cost_honors_env_override(monkeypatch) -> None:
    monkeypatch.setenv("TC_COMMISSION_RATE", "0.0008")
    monkeypatch.setenv("TC_INCLUDE_SELL_COMMISSION", "0")

    cfg = build_transaction_cost(_parser({"transaction_cost": {"commission_rate": "0.0003"}}))

    assert cfg.commission_rate == 0.0008
    assert cfg.include_sell_commission is False
