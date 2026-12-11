from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.runners.one_stock import backtest_one_stock
from backtest.runners.one_stock_signals import _apply_single_signal_builder
from core.constants import DIRECTION_BUY
from core.exceptions import DataValidationError
from strategies.protocol import StrategyPlan

pytestmark = pytest.mark.unit


def _make_cfg() -> SimpleNamespace:
    return SimpleNamespace(
        run=SimpleNamespace(fast_pipeline=True, quiet=True, check_trade_calendar=False),
        backtest=SimpleNamespace(offset_days=0),
        strategy=SimpleNamespace(module=""),
    )


def _make_policy() -> SimpleNamespace:
    return SimpleNamespace(
        buy_timing="next_open", sell_timing="signal_close", shift_t1_sell=False, allow_intraday=False
    )


def _make_spec() -> SimpleNamespace:
    return SimpleNamespace(sort_spec=[("score", False)], use_index_timing=False)


def _raw_price_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 10.5, 11.0],
            "high": [10.2, 10.7, 11.2],
            "low": [9.8, 10.3, 10.8],
            "close": [10.1, 10.6, 11.1],
            "volume": [1000.0, 1100.0, 1200.0],
        }
    )


def _run_single_contract(signal_builder) -> None:
    _apply_single_signal_builder(
        _raw_price_frame(),
        signal_builder=signal_builder,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        cfg=_make_cfg(),
        stock_code="AAA.SZ",
        offset_days=0,
        start_eval=None,
        end_eval=None,
    )


def test_single_stock_engine_rejects_builder_that_drops_price_rows() -> None:
    def builder(df: pd.DataFrame) -> pd.DataFrame:
        out = df.iloc[1:].copy()
        out["score"] = 0.0
        out["buy_signal_raw"] = False
        out["sell_signal_raw"] = False
        return out

    with pytest.raises(DataValidationError, match="preserve input row count"):
        _run_single_contract(builder)


def test_single_stock_engine_rejects_builder_that_rewrites_close() -> None:
    def builder(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out["close"] = 999.0
        out["score"] = 0.0
        out["buy_signal_raw"] = False
        out["sell_signal_raw"] = False
        return out

    with pytest.raises(DataValidationError, match="preserve input OHLCV"):
        _run_single_contract(builder)


def test_backtest_one_stock_uses_explicit_single_signal_builder() -> None:
    seen: list[pd.DataFrame] = []

    def builder(df: pd.DataFrame) -> pd.DataFrame:
        seen.append(df)
        out = df.copy()
        out["score"] = [2.0, 1.0, 0.0]
        out["buy_signal_raw"] = [True, False, False]
        out["sell_signal_raw"] = [False, True, False]
        return out

    strategy = SimpleNamespace(build_single_signals=builder)
    with patch("backtest.runners.one_stock._read_price_df", return_value=(_raw_price_frame(), 0.0)):
        result = backtest_one_stock(
            stock_code="AAA.SZ",
            start_time="20240102",
            end_time="20240104",
            strategy=strategy,
            strategy_plan=StrategyPlan.compile(module_path="test.single", strategy=strategy, execution_mode="single"),
            execution_policy=_make_policy(),
            cfg=_make_cfg(),
            spec=_make_spec(),
            compute_metrics=False,
            return_payload=True,
        )

    assert len(seen) == 1
    assert result is not None
    assert result["summary"]["买入信号数"] == 1
    assert result["summary"]["卖出信号数"] == 1
    assert result["signal_df"]["direction"].tolist() == [DIRECTION_BUY]
    assert result["price_df"] is not None


def test_backtest_one_stock_requires_a_loaded_plan() -> None:
    with pytest.raises(Exception, match="loaded single-mode StrategyPlan"):
        backtest_one_stock(
            stock_code="AAA.SZ",
            start_time="20240102",
            end_time="20240104",
            strategy=SimpleNamespace(),
            execution_policy=_make_policy(),
            cfg=_make_cfg(),
            spec=_make_spec(),
            compute_metrics=False,
        )
