import sys
from pathlib import Path
from types import SimpleNamespace

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config_validator import validate_config


def _assert_contains(items, keyword: str) -> None:
    if not any(keyword in str(x) for x in items):
        raise AssertionError(f"expected keyword {keyword!r} in {items}")


def _make_cfg():
    return SimpleNamespace(
        backtest=SimpleNamespace(start_time="2024-01-10", end_time="2024-01-01"),
        tushare=SimpleNamespace(token=""),
        run=SimpleNamespace(
            plot_net_value=False,
            build_topn_trade_segments_report=False,
            topn_candidate_factor=0.0,
            exec_buy_timing="next_open",
            exec_sell_timing="signal_close",
            exec_shift_t1=False,
            exec_allow_intraday=False,
        ),
        mysql=SimpleNamespace(driver="py mysql"),
        joblib=SimpleNamespace(n_jobs=0),
        transaction_cost=SimpleNamespace(
            commission_rate=-0.1,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
            min_commission=-1.0,
            enable=False,
        ),
        portfolio=SimpleNamespace(
            engine="bad",
            empty_reentry_mode="bad",
            initial_capital=0,
            cash_buffer_pct=1.5,
            max_gross_exposure=2.0,
            max_single_position_pct=0.0,
        ),
        trade_constraints=SimpleNamespace(
            limit_up_pct=-0.1,
            limit_down_pct=-0.1,
            max_participation_rate=2.0,
        ),
    )


def main():
    cfg = _make_cfg()
    errors, warnings = validate_config(cfg)

    _assert_contains(errors, "start_time > end_time")
    _assert_contains(errors, "transaction_cost rates must be non-negative")
    _assert_contains(errors, "transaction_cost min_commission")
    _assert_contains(errors, "portfolio.engine invalid")
    _assert_contains(errors, "portfolio.empty_reentry_mode invalid")
    _assert_contains(errors, "portfolio.initial_capital must be positive")
    _assert_contains(errors, "portfolio.cash_buffer_pct must be in [0,1).")
    _assert_contains(errors, "portfolio.max_gross_exposure must be in (0,1].")
    _assert_contains(errors, "portfolio.max_single_position_pct must be in (0,1].")
    _assert_contains(errors, "trade_constraints limit pct must be non-negative")
    _assert_contains(errors, "run.topn_candidate_factor must be >= 1.0.")

    _assert_contains(warnings, "tushare.token is empty")
    _assert_contains(warnings, "mysql.driver contains whitespace")
    _assert_contains(warnings, "n_jobs=0 is non-positive")
    _assert_contains(warnings, "trade_constraints max_participation_rate")

    print("[OK] config_validation basic")


def test_validate_config_rejects_candidate_factor_below_one():
    cfg = _make_cfg()
    errors, _warnings = validate_config(cfg)
    _assert_contains(errors, "run.topn_candidate_factor must be >= 1.0.")


def test_validate_config_rejects_invalid_portfolio_caps():
    cfg = _make_cfg()
    errors, _warnings = validate_config(cfg)
    _assert_contains(errors, "portfolio.max_gross_exposure must be in (0,1].")
    _assert_contains(errors, "portfolio.max_single_position_pct must be in (0,1].")


if __name__ == "__main__":
    main()
