import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engines import ENGINE_REGISTRY
from core.contracts.config_validation import validate_config as _validate_config

pytestmark = pytest.mark.unit


def validate_config(cfg):
    return _validate_config(cfg, engine_catalog=ENGINE_REGISTRY)


def _assert_contains(items, keyword: str) -> None:
    if not any(keyword in str(x) for x in items):
        raise AssertionError(f"expected keyword {keyword!r} in {items}")


def _make_cfg():
    return SimpleNamespace(
        backtest=SimpleNamespace(
            start_time="2024-01-10", end_time="2024-01-01", universe_prefixes=("300", "301", "688")
        ),
        tushare=SimpleNamespace(token=""),
        run=SimpleNamespace(
            plot_net_value=False,
            build_topn_trade_segments_report=False,
            topn_candidate_factor=0.0,
            signal_available_at="after_close",
            exec_buy_timing="next_open",
            exec_sell_timing="signal_close",
            exec_allow_after_hours_fixed_price_sell=False,
            exec_shift_t1=False,
            exec_allow_intraday=False,
        ),
        transaction_cost=SimpleNamespace(
            commission_rate=-0.1, stamp_duty_rate=0.0, slippage_bps=0.0, min_commission=-1.0, enable=False
        ),
        portfolio=SimpleNamespace(
            engine="bad",
            empty_reentry_mode="bad",
            slot_assignment_mode="bad",
            enable_group_diversify=False,
            diversify_group_by="none",
            max_per_group_per_day=-1,
            group_cap_fallback="bad",
            force_close_mode="bad",
            initial_capital=0,
            cash_buffer_pct=1.5,
            max_gross_exposure=2.0,
            max_single_position_pct=0.0,
        ),
        performance=SimpleNamespace(
            outer_workers=1, kernel_threads=1, parallel_partition_threshold=100_000, parallel_partition_max=32
        ),
        trade_constraints=SimpleNamespace(limit_up_pct=-0.1, limit_down_pct=-0.1, max_participation_rate=2.0),
    )


def main():
    cfg = _make_cfg()
    errors, warnings = validate_config(cfg)

    _assert_contains(errors, "start_time > end_time")
    _assert_contains(errors, "transaction_cost rates must be non-negative")
    _assert_contains(errors, "transaction_cost min_commission")
    _assert_contains(errors, "portfolio.engine invalid")
    _assert_contains(errors, "portfolio.empty_reentry_mode invalid")
    _assert_contains(errors, "portfolio.slot_assignment_mode invalid")
    _assert_contains(errors, "portfolio.group_cap_fallback invalid")
    _assert_contains(errors, "portfolio.force_close_mode invalid")
    _assert_contains(errors, "portfolio.max_per_group_per_day must be >= 0.")
    _assert_contains(errors, "portfolio.initial_capital must be positive")
    _assert_contains(errors, "portfolio.cash_buffer_pct must be in [0,1).")
    _assert_contains(errors, "portfolio.max_gross_exposure must be in (0,1].")
    _assert_contains(errors, "portfolio.max_single_position_pct must be in (0,1].")
    _assert_contains(errors, "trade_constraints limit pct must be non-negative")
    _assert_contains(errors, "run.topn_candidate_factor must be >= 1.0.")

    _assert_contains(warnings, "trade_constraints max_participation_rate")

    print("[OK] config_validation basic")


def test_validate_config_rejects_candidate_factor_below_one():
    cfg = _make_cfg()
    errors, _warnings = validate_config(cfg)
    _assert_contains(errors, "run.topn_candidate_factor must be >= 1.0.")


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker", "fixed_rebalance", "target_weight"])
@pytest.mark.parametrize("mode", ["curve", "assess", "single"])
def test_reentry_rebalance_requires_cash_slot_curve(engine, mode):
    cfg = _make_cfg()
    cfg.portfolio.engine = engine
    cfg.portfolio.rebalance_on_reentry = True
    cfg.run.run_mode = mode
    errors, _ = validate_config(cfg)
    relevant = [error for error in errors if "rebalance_on_reentry" in error]
    assert bool(relevant) is (engine not in {"slot", "slot_broker"} or mode != "curve")


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker", "fixed_rebalance", "target_weight"])
@pytest.mark.parametrize("run_mode", ["curve", "single"])
def test_adjusted_price_config_does_not_feed_synthetic_prices_into_cash_ledgers(engine, run_mode):
    cfg = _make_cfg()
    cfg.panel = SimpleNamespace(price_adjustment="hfq")
    cfg.portfolio.engine = engine
    cfg.run.run_mode = run_mode
    errors, _ = validate_config(cfg)
    errors = [value for value in errors if "price_adjustment" in value]
    assert bool(errors) is (engine != "legacy" and run_mode != "single")


def test_adjusted_price_config_rejects_raw_share_volume_capacity():
    cfg = _make_cfg()
    cfg.panel = SimpleNamespace(price_adjustment="hfq")
    cfg.portfolio.engine = "legacy"
    cfg.trade_constraints.enable_volume_limit = True
    errors, _ = validate_config(cfg)
    _assert_contains(errors, "price_adjustment=hfq requires trade_constraints.enable_volume_limit=0")


@pytest.mark.parametrize("field_name", ["outer_workers", "kernel_threads"])
@pytest.mark.parametrize("worker_count", [0, -2])
def test_validate_config_rejects_invalid_parallel_worker_count(field_name: str, worker_count: int) -> None:
    cfg = _make_cfg()
    setattr(cfg.performance, field_name, worker_count)

    errors, _warnings = validate_config(cfg)

    _assert_contains(errors, f"performance.{field_name} must be >= 1 or -1")


def test_validate_config_rejects_invalid_parallel_partition_limits() -> None:
    cfg = _make_cfg()
    cfg.performance.parallel_partition_threshold = -1
    cfg.performance.parallel_partition_max = 1

    errors, _warnings = validate_config(cfg)

    _assert_contains(errors, "performance.parallel_partition_threshold must be >= 0.")
    _assert_contains(errors, "performance.parallel_partition_max must be >= 2.")


@pytest.mark.parametrize("check_trade_calendar", [False, True])
def test_validate_config_allows_missing_tushare_token_at_runtime(check_trade_calendar: bool) -> None:
    cfg = _make_cfg()
    cfg.run.check_trade_calendar = check_trade_calendar

    errors, warnings = validate_config(cfg)

    assert not any("tushare.token" in str(item) for item in errors)
    assert not any("tushare.token is empty" in str(item) for item in warnings)


def test_validate_config_rejects_invalid_portfolio_caps():
    cfg = _make_cfg()
    errors, _warnings = validate_config(cfg)
    _assert_contains(errors, "portfolio.max_gross_exposure must be in (0,1].")
    _assert_contains(errors, "portfolio.max_single_position_pct must be in (0,1].")


def test_validate_config_reports_portfolio_type_errors_as_errors() -> None:
    cfg = _make_cfg()
    cfg.portfolio.initial_capital = "bad"

    errors, warnings = validate_config(cfg)

    _assert_contains(errors, "portfolio config invalid")
    assert not any("portfolio config invalid" in str(item) for item in warnings)


def test_validate_config_rejects_invalid_group_cap_settings():
    cfg = _make_cfg()
    errors, _warnings = validate_config(cfg)
    _assert_contains(errors, "portfolio.group_cap_fallback invalid")
    _assert_contains(errors, "portfolio.max_per_group_per_day must be >= 0.")


def test_validate_config_warns_when_group_diversify_switch_is_off_but_suboptions_are_set():
    cfg = _make_cfg()
    cfg.portfolio.enable_group_diversify = False
    cfg.portfolio.diversify_group_by = "cluster_id"
    cfg.portfolio.max_per_group_per_day = 1
    _errors, warnings = validate_config(cfg)
    _assert_contains(
        warnings,
        "portfolio.enable_group_diversify=0; diversify_group_by/max_per_group_per_day/group_cap_fallback are ignored.",
    )


@pytest.mark.parametrize(
    ("max_per_group_per_day", "message"), [(1, "diversify_group_by=none"), (0, "max_per_group_per_day=0")]
)
def test_validate_config_warns_when_enabled_group_cap_is_disabled(max_per_group_per_day: int, message: str) -> None:
    cfg = _make_cfg()
    cfg.portfolio.enable_group_diversify = True
    cfg.portfolio.diversify_group_by = "none"
    cfg.portfolio.max_per_group_per_day = max_per_group_per_day

    _errors, warnings = validate_config(cfg)

    _assert_contains(warnings, message)


def test_validate_config_rejects_removed_builtin_group_modes():
    cfg = _make_cfg()
    cfg.portfolio.enable_group_diversify = True
    cfg.portfolio.diversify_group_by = "code_prefix"
    cfg.portfolio.max_per_group_per_day = 1
    errors, _warnings = validate_config(cfg)
    _assert_contains(errors, "portfolio.diversify_group_by no longer supports")


def test_validate_config_accepts_slot_broker_engine():
    cfg = _make_cfg()
    cfg.portfolio.engine = "slot_broker"
    cfg.portfolio.empty_reentry_mode = "fill_all"
    cfg.portfolio.slot_assignment_mode = "fixed"
    cfg.portfolio.group_cap_fallback = "relax"
    cfg.portfolio.force_close_mode = "mark_to_market"
    cfg.portfolio.max_per_group_per_day = 0
    cfg.portfolio.initial_capital = 1000000
    cfg.portfolio.cash_buffer_pct = 0.0
    cfg.portfolio.max_gross_exposure = 1.0
    cfg.portfolio.max_single_position_pct = 1.0
    errors, _warnings = validate_config(cfg)
    assert not any("portfolio.engine invalid" in str(item) for item in errors)


def test_validate_config_accepts_fixed_rebalance_engine():
    cfg = _make_cfg()
    cfg.backtest.start_time = "2024-01-01"
    cfg.backtest.end_time = "2024-01-31"
    cfg.run.topn_candidate_factor = 1.0
    cfg.transaction_cost.commission_rate = 0.0003
    cfg.transaction_cost.min_commission = 0.0
    cfg.portfolio.engine = "fixed_rebalance"
    cfg.portfolio.empty_reentry_mode = "fill_all"
    cfg.portfolio.slot_assignment_mode = "fixed"
    cfg.portfolio.group_cap_fallback = "relax"
    cfg.portfolio.force_close_mode = "mark_to_market"
    cfg.portfolio.max_per_group_per_day = 0
    cfg.portfolio.initial_capital = 1000000
    cfg.portfolio.cash_buffer_pct = 0.0
    cfg.portfolio.max_gross_exposure = 1.0
    cfg.portfolio.max_single_position_pct = 1.0
    cfg.trade_constraints.limit_up_pct = 0.098
    cfg.trade_constraints.limit_down_pct = 0.098
    cfg.trade_constraints.max_participation_rate = 0.05
    cfg.fixed_rebalance = SimpleNamespace(
        target_weights='{"159919.SZ": 1.0}',
        symbol_type="etf",
        rebalance_frequency="month_start",
        rebalance_dates="",
        buy_price_col="open",
        sell_price_col="open",
        mark_price_col="close",
    )

    errors, _warnings = validate_config(cfg)

    assert not any("portfolio.engine invalid" in str(item) for item in errors)
    assert not any("fixed_rebalance." in str(item) for item in errors)


def test_validate_config_rejects_fixed_rebalance_without_weights():
    cfg = _make_cfg()
    cfg.portfolio.engine = "fixed_rebalance"
    cfg.fixed_rebalance = SimpleNamespace(
        target_weights="",
        symbol_type="etf",
        rebalance_frequency="month_start",
        rebalance_dates="",
        buy_price_col="open",
        sell_price_col="open",
        mark_price_col="close",
    )

    errors, _warnings = validate_config(cfg)

    _assert_contains(errors, "fixed_rebalance.target_weights is required")


@pytest.mark.parametrize("field_name", ["buy_price_col", "sell_price_col"])
def test_validate_config_rejects_noncausal_fixed_rebalance_execution_columns(field_name: str) -> None:
    cfg = _make_cfg()
    cfg.portfolio.engine = "fixed_rebalance"
    cfg.fixed_rebalance = SimpleNamespace(
        target_weights='{"159919.SZ": 1.0}',
        symbol_type="etf",
        rebalance_frequency="month_start",
        rebalance_dates="",
        buy_price_col="open",
        sell_price_col="open",
        mark_price_col="close",
    )
    setattr(cfg.fixed_rebalance, field_name, "high")

    errors, _warnings = validate_config(cfg)

    _assert_contains(errors, f"fixed_rebalance.{field_name} invalid: expected open/close")


def test_validate_config_rejects_non_mark_to_market_mode():
    cfg = _make_cfg()
    cfg.portfolio.engine = "broker"
    cfg.portfolio.empty_reentry_mode = "fill_all"
    cfg.portfolio.slot_assignment_mode = "fixed"
    cfg.portfolio.group_cap_fallback = "relax"
    cfg.portfolio.force_close_mode = "close_at_end"
    cfg.portfolio.max_per_group_per_day = 0
    cfg.portfolio.initial_capital = 1000000
    cfg.portfolio.cash_buffer_pct = 0.0
    cfg.portfolio.max_gross_exposure = 1.0
    cfg.portfolio.max_single_position_pct = 1.0

    errors, warnings = validate_config(cfg)

    _assert_contains(errors, "portfolio.force_close_mode invalid")
    assert not any("force_close_mode" in str(item) for item in warnings)


@pytest.mark.parametrize("run_mode", ["curve", "assess"])
def test_validate_config_accepts_dynamic_target_weight_without_fixed_weights(run_mode):
    cfg = _make_cfg()
    cfg.portfolio.engine = "target_weight"
    cfg.run.run_mode = run_mode
    cfg.run.exec_sell_timing = "next_open"
    cfg.run.exec_shift_t1 = True
    cfg.run.exec_allow_after_hours_fixed_price_sell = False

    errors, _warnings = validate_config(cfg)

    assert not any("portfolio.engine invalid" in str(item) for item in errors)
    assert not any("target_weight requires" in str(item) for item in errors)
    assert not any("fixed_rebalance." in str(item) for item in errors)


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("run_mode", "single", "curve/assess"),
        ("signal_available_at", "before_close", "after_close"),
        ("exec_buy_timing", "signal_close", "next_open"),
        ("exec_sell_timing", "signal_close", "next_open"),
        ("exec_allow_intraday", True, "0"),
        ("exec_shift_t1", False, "1"),
        ("exec_allow_after_hours_fixed_price_sell", True, "0"),
    ],
)
def test_dynamic_target_weight_rejects_unsupported_execution_protocol(name, value, expected):
    cfg = _make_cfg()
    cfg.portfolio.engine = "target_weight"
    cfg.run.run_mode = "curve"
    cfg.run.exec_sell_timing = "next_open"
    cfg.run.exec_allow_after_hours_fixed_price_sell = True
    setattr(cfg.run, name, value)

    errors, _warnings = validate_config(cfg)

    _assert_contains(errors, f"target_weight requires run.{name}={expected}")


def test_force_close_mode_defaults_to_mark_to_market() -> None:
    cfg = _make_cfg()
    cfg.portfolio = SimpleNamespace(
        engine="legacy",
        initial_capital=1000.0,
        cash_buffer_pct=0.0,
        max_gross_exposure=1.0,
        max_single_position_pct=1.0,
    )
    errors, _warnings = validate_config(cfg)
    assert not any(error.startswith(("portfolio.", "portfolio config invalid")) for error in errors)


def test_validate_config_rejects_signal_close_buy_for_after_close_signal():
    cfg = _make_cfg()
    cfg.run.topn_candidate_factor = 1.0
    cfg.run.exec_buy_timing = "signal_close"
    cfg.run.signal_available_at = "after_close"

    errors, _warnings = validate_config(cfg)

    _assert_contains(errors, "exec_buy_timing/exec_sell_timing=signal_close requires")


def test_validate_config_accepts_signal_close_buy_for_before_close_signal():
    cfg = _make_cfg()
    cfg.run.topn_candidate_factor = 1.0
    cfg.run.exec_buy_timing = "signal_close"
    cfg.run.signal_available_at = "before_close"

    errors, _warnings = validate_config(cfg)

    assert not any("exec_buy_timing/exec_sell_timing=signal_close requires" in str(item) for item in errors)


def test_validate_config_rejects_signal_close_sell_for_after_close_signal():
    cfg = _make_cfg()
    cfg.run.topn_candidate_factor = 1.0
    cfg.run.exec_buy_timing = "next_open"
    cfg.run.exec_sell_timing = "signal_close"
    cfg.run.signal_available_at = "after_close"

    errors, _warnings = validate_config(cfg)

    _assert_contains(errors, "exec_buy_timing/exec_sell_timing=signal_close requires")


def test_validate_config_accepts_after_close_signal_close_sell_for_board_universe():
    cfg = _make_cfg()
    cfg.run.topn_candidate_factor = 1.0
    cfg.run.exec_buy_timing = "next_open"
    cfg.run.exec_sell_timing = "signal_close"
    cfg.run.signal_available_at = "after_close"
    cfg.run.exec_allow_after_hours_fixed_price_sell = True

    errors, _warnings = validate_config(cfg)

    assert not any("signal_close" in str(item) for item in errors)


@pytest.mark.parametrize("prefixes", [("000", "300"), (), ("300", "688", "000")])
def test_validate_config_rejects_after_hours_sell_for_unrestricted_or_mixed_universe(prefixes):
    cfg = _make_cfg()
    cfg.run.topn_candidate_factor = 1.0
    cfg.run.exec_buy_timing = "next_open"
    cfg.run.exec_sell_timing = "signal_close"
    cfg.run.signal_available_at = "after_close"
    cfg.run.exec_allow_after_hours_fixed_price_sell = True
    cfg.backtest.universe_prefixes = prefixes

    errors, _warnings = validate_config(cfg)

    _assert_contains(errors, "backtest.universe_prefixes subset of 300,301,688")


def test_validate_config_rejects_invalid_signal_available_at():
    cfg = _make_cfg()
    cfg.run.signal_available_at = "intraday"

    errors, _warnings = validate_config(cfg)

    _assert_contains(errors, "run.signal_available_at invalid")


if __name__ == "__main__":
    main()
