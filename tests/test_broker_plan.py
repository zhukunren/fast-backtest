import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.broker.plan import build_trade_plan
from core.constants import DIRECTION_BUY, DIRECTION_SELL
from core.exceptions import DataValidationError


pytestmark = pytest.mark.integration


def _make_price_df():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tz_localize(None)
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": ["AAA.SZ"] * len(dates),
            "open": [10.0, 11.0, 12.0],
            "high": [10.5, 11.5, 12.5],
            "low": [9.8, 10.8, 11.8],
            "close": [10.2, 11.2, 12.2],
            "direction": [DIRECTION_BUY, DIRECTION_SELL, ""],
        }
    )


def _make_cfg():
    return SimpleNamespace(
        run=SimpleNamespace(fast_pipeline=True),
        portfolio=SimpleNamespace(force_close_mode="force"),
        paths=SimpleNamespace(stock_data=Path(".")),
    )


def _make_policy(
    *,
    buy_timing: str = "next_open",
    sell_timing: str = "signal_close",
    shift_t1_sell: bool = False,
    allow_intraday: bool = False,
):
    return SimpleNamespace(
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        shift_t1_sell=shift_t1_sell,
        allow_intraday=allow_intraday,
    )


def _run_case(
    *,
    buy_timing: str = "next_open",
    sell_timing: str,
    expected_entry_date: str,
    expected_entry_type: str,
    expected_exit_date: str,
    expected_exit_type: str,
) -> None:
    price_frames: dict[str, pd.DataFrame] = {}
    price_df = _make_price_df()
    signal_df = pd.DataFrame(
        {
            "trade_date": [price_df.loc[0, "trade_date"]],
            "stock_code": ["AAA.SZ"],
        }
    )
    trade_days = price_df["trade_date"].tolist()
    cfg = _make_cfg()
    policy = _make_policy(buy_timing=buy_timing, sell_timing=sell_timing)

    with patch("backtest.broker.plan.load_price_df", return_value=price_df):
        plans = build_trade_plan(
            signal_df,
            trade_days=trade_days,
            price_frames=price_frames,
            execution_policy=policy,
            cfg=cfg,
        )

    if len(plans) != 1:
        raise AssertionError(f"expected 1 plan, got {len(plans)}")
    plan = plans[0]
    if str(plan.entry_date.date()) != expected_entry_date:
        raise AssertionError(f"entry_date mismatch: {plan.entry_date}")
    if plan.entry_price_type != expected_entry_type:
        raise AssertionError(f"entry_price_type mismatch: {plan.entry_price_type}")
    if str(plan.exit_date.date()) != expected_exit_date:
        raise AssertionError(f"exit_date mismatch: {plan.exit_date}")
    if plan.exit_price_type != expected_exit_type:
        raise AssertionError(f"exit_price_type mismatch: {plan.exit_price_type}")


def test_build_trade_plan_respects_sell_timing() -> None:
    _run_case(
        sell_timing="signal_close",
        expected_entry_date="2024-01-03",
        expected_entry_type="open",
        expected_exit_date="2024-01-04",
        expected_exit_type="close",
    )
    _run_case(
        sell_timing="next_open",
        expected_entry_date="2024-01-03",
        expected_entry_type="open",
        expected_exit_date="2024-01-04",
        expected_exit_type="open",
    )


def test_build_trade_plan_supports_signal_close_entry() -> None:
    _run_case(
        buy_timing="signal_close",
        sell_timing="signal_close",
        expected_entry_date="2024-01-02",
        expected_entry_type="close",
        expected_exit_date="2024-01-03",
        expected_exit_type="close",
    )


def test_build_trade_plan_dedups_continuous_topn_signals() -> None:
    price_frames: dict[str, pd.DataFrame] = {}
    price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]).tz_localize(None),
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 11.0, 12.0, 13.0],
            "high": [10.5, 11.5, 12.5, 13.5],
            "low": [9.8, 10.8, 11.8, 12.8],
            "close": [10.2, 11.2, 12.2, 13.2],
            "direction": [DIRECTION_BUY, DIRECTION_BUY, "", DIRECTION_SELL],
        }
    )
    signal_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
        }
    )
    with patch("backtest.broker.plan.load_price_df", return_value=price_df):
        plans = build_trade_plan(
            signal_df,
            trade_days=price_df["trade_date"].tolist(),
            price_frames=price_frames,
            execution_policy=_make_policy(),
            cfg=_make_cfg(),
        )

    assert len(plans) == 1
    assert pd.Timestamp(plans[0].signal_date) == pd.Timestamp("2024-01-02")
    assert pd.Timestamp(plans[0].entry_date) == pd.Timestamp("2024-01-03")
    assert pd.Timestamp(plans[0].exit_date) == pd.Timestamp("2024-01-05")


def test_build_trade_plan_invalid_buy_timing_raises() -> None:
    price_frames: dict[str, pd.DataFrame] = {}
    price_df = _make_price_df()
    signal_df = pd.DataFrame(
        {
            "trade_date": [price_df.loc[0, "trade_date"]],
            "stock_code": ["AAA.SZ"],
        }
    )

    with patch("backtest.broker.plan.load_price_df", return_value=price_df), pytest.raises(DataValidationError):
        build_trade_plan(
            signal_df,
            trade_days=price_df["trade_date"].tolist(),
            price_frames=price_frames,
            execution_policy=_make_policy(buy_timing="bad"),
            cfg=_make_cfg(),
        )


def test_build_trade_plan_rejects_signal_dates_outside_trade_days() -> None:
    price_frames: dict[str, pd.DataFrame] = {}
    signal_df = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-05")],
            "stock_code": ["AAA.SZ"],
        }
    )

    with pytest.raises(DataValidationError):
        build_trade_plan(
            signal_df,
            trade_days=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tolist(),
            price_frames=price_frames,
            execution_policy=_make_policy(),
            cfg=_make_cfg(),
        )


def test_build_trade_plan_clips_exit_to_trade_days_window() -> None:
    price_frames: dict[str, pd.DataFrame] = {}
    price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]).tz_localize(None),
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 11.0, 12.0, 13.0],
            "high": [10.5, 11.5, 12.5, 13.5],
            "low": [9.8, 10.8, 11.8, 12.8],
            "close": [10.2, 11.2, 12.2, 13.2],
            "direction": [DIRECTION_BUY, "", "", ""],
        }
    )
    signal_df = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-02")],
            "stock_code": ["AAA.SZ"],
        }
    )

    with patch("backtest.broker.plan.load_price_df", return_value=price_df):
        plans = build_trade_plan(
            signal_df,
            trade_days=pd.to_datetime(["2024-01-02", "2024-01-03"]).tolist(),
            price_frames=price_frames,
            execution_policy=_make_policy(),
            cfg=_make_cfg(),
        )

    assert len(plans) == 1
    assert pd.Timestamp(plans[0].entry_date) == pd.Timestamp("2024-01-03")
    assert pd.Timestamp(plans[0].exit_date) == pd.Timestamp("2024-01-03")


def test_build_trade_plan_marks_forced_window_exit_as_open_when_mark_to_market() -> None:
    price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tz_localize(None),
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 11.0, 12.0],
            "high": [10.5, 11.5, 12.5],
            "low": [9.8, 10.8, 11.8],
            "close": [10.2, 11.2, 12.2],
            "direction": [DIRECTION_BUY, "", ""],
        }
    )
    signal_df = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-02")],
            "stock_code": ["AAA.SZ"],
        }
    )
    cfg = _make_cfg()
    cfg.portfolio.force_close_mode = "mark_to_market"

    with patch("backtest.broker.plan.load_price_df", return_value=price_df):
        plans = build_trade_plan(
            signal_df,
            trade_days=price_df["trade_date"].tolist(),
            price_frames={},
            execution_policy=_make_policy(),
            cfg=cfg,
        )

    assert len(plans) == 1
    assert pd.Timestamp(plans[0].entry_date) == pd.Timestamp("2024-01-03")
    assert plans[0].exit_date is None
    assert plans[0].exit_is_forced is True
