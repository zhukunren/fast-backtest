from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.metrics.engine_metrics import _backtest_results_summary_only_fastpath, backtest_results
from core.constants import SIGNAL_COL_BUY, SIGNAL_COL_SELL
from core.execution_policy import ExecutionPolicy


pytestmark = pytest.mark.unit


def test_backtest_results_summary_only_matches_full_metrics() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
            ),
            "open": [10.0, 10.5, 11.0, 10.8, 11.2],
            "high": [10.2, 10.8, 11.2, 11.0, 11.5],
            "low": [9.8, 10.3, 10.9, 10.6, 11.0],
            "close": [10.1, 10.7, 11.1, 10.7, 11.4],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell", "buy", ""],
        }
    )
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )

    full_metrics, full_trades, full_curve = backtest_results(
        df,
        execution_policy=policy,
        return_details=True,
    )
    fast_metrics, fast_trades, fast_curve = backtest_results(
        df,
        execution_policy=policy,
        return_details=False,
    )

    assert isinstance(full_trades, pd.DataFrame) and not full_trades.empty
    assert isinstance(full_curve, pd.DataFrame) and not full_curve.empty
    assert isinstance(fast_trades, pd.DataFrame) and fast_trades.empty
    assert isinstance(fast_curve, pd.DataFrame) and fast_curve.empty

    metric_keys = [
        "同期标的涨跌幅",
        "累计收益率",
        "超额收益率",
        "单笔交易最大收益",
        "单笔交易最低收益",
        "单笔平均收益率",
        "收益率为正的交易笔数",
        "收益率为负的交易笔数",
        "收益率为0的交易笔数",
        "持仓天数",
        "空仓天数",
        "交易笔数",
        "胜率",
        "最大回撤",
        "年化夏普比率",
        "年化波动率",
        "信息比率",
        "贝塔系数",
        "单笔平均收益率*交易笔数",
    ]
    for key in metric_keys:
        left = full_metrics[key]
        right = fast_metrics[key]
        if pd.isna(left):
            assert pd.isna(right), key
        elif isinstance(left, (int, float)) and isinstance(right, (int, float)):
            assert abs(float(left) - float(right)) < 1e-12, key
        else:
            assert left == right, key


def test_backtest_results_summary_only_fastpath_matches_full_metrics() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
            ),
            "open": [10.0, 10.5, 11.0, 10.8, 11.2],
            "high": [10.2, 10.8, 11.2, 11.0, 11.5],
            "low": [9.8, 10.3, 10.9, 10.6, 11.0],
            "close": [10.1, 10.7, 11.1, 10.7, 11.4],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell", "buy", ""],
            SIGNAL_COL_BUY: [True, False, False, True, False],
            SIGNAL_COL_SELL: [False, False, True, False, False],
        }
    )
    df.attrs["_normalized_price_frame"] = True
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )

    full_metrics, full_trades, full_curve = backtest_results(
        df,
        execution_policy=policy,
        return_details=True,
    )
    fast_metrics, fast_trades, fast_curve = backtest_results(
        df,
        execution_policy=policy,
        return_details=False,
    )

    assert isinstance(full_trades, pd.DataFrame) and not full_trades.empty
    assert isinstance(full_curve, pd.DataFrame) and not full_curve.empty
    assert isinstance(fast_trades, pd.DataFrame) and fast_trades.empty
    assert isinstance(fast_curve, pd.DataFrame) and fast_curve.empty

    for key, left in full_metrics.items():
        right = fast_metrics[key]
        if pd.isna(left):
            assert pd.isna(right), key
        elif isinstance(left, (int, float)) and isinstance(right, (int, float)):
            assert abs(float(left) - float(right)) < 1e-12, key
        else:
            assert left == right, key


def test_backtest_results_summary_only_fastpath_supports_direction_only() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
            ),
            "open": [10.0, 10.5, 11.0, 10.8, 11.2],
            "high": [10.2, 10.8, 11.2, 11.0, 11.5],
            "low": [9.8, 10.3, 10.9, 10.6, 11.0],
            "close": [10.1, 10.7, 11.1, 10.7, 11.4],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell", "buy", ""],
        }
    )
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )

    fast_result = _backtest_results_summary_only_fastpath(
        df,
        stock_code=None,
        execution_policy=policy,
        initial_capital=1.0,
    )
    assert fast_result is not None
    fast_metrics, fast_trades, fast_curve = fast_result
    full_metrics, _, _ = backtest_results(
        df,
        execution_policy=policy,
        return_details=True,
    )

    assert fast_trades.empty
    assert fast_curve.empty
    for key, left in full_metrics.items():
        right = fast_metrics[key]
        if pd.isna(left):
            assert pd.isna(right), key
        elif isinstance(left, (int, float)) and isinstance(right, (int, float)):
            assert abs(float(left) - float(right)) < 1e-12, key
        else:
            assert left == right, key
