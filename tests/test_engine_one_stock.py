from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_one_stock import backtest_one_stock
from backtest.engine_one_stock_signals import _apply_trade_func_and_state_machine
from backtest.market_rank import MarketRankStore
from core.constants import DIRECTION_BUY, DIRECTION_SELL
from core.exceptions import DataValidationError
from core.strategy_spec import MarketRankSpec


pytestmark = pytest.mark.unit


def _make_cfg():
    return SimpleNamespace(
        run=SimpleNamespace(
            fast_pipeline=True,
            quiet=True,
            check_trade_calendar=False,
            apply_timing_in_trade_function=False,
        ),
        backtest=SimpleNamespace(offset_days=0),
        strategy=SimpleNamespace(module="strategy_library.builtin.offline_smoke"),
    )


def _make_policy():
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _make_spec():
    return SimpleNamespace(sort_spec=[("score", False)])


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


def _run_trade_contract(trade_func) -> None:
    _apply_trade_func_and_state_machine(
        _raw_price_frame(),
        trade_func=trade_func,
        spec=SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)]),
        execution_policy=_make_policy(),
        cfg=None,
        stock_code="AAA.SZ",
        offset_days=0,
        start_eval=None,
        end_eval=None,
    )


def test_single_stock_engine_rejects_strategy_that_drops_price_rows() -> None:
    def _trade(df: pd.DataFrame) -> pd.DataFrame:
        out = df.iloc[1:].copy()
        out["score"] = 0.0
        out["buy_signal_raw"] = False
        out["sell_signal_raw"] = False
        return out

    with pytest.raises(DataValidationError, match="preserve input row count"):
        _run_trade_contract(_trade)


def test_single_stock_engine_rejects_strategy_that_rewrites_close() -> None:
    def _trade(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out["close"] = 999.0
        out["score"] = 0.0
        out["buy_signal_raw"] = False
        out["sell_signal_raw"] = False
        return out

    with pytest.raises(DataValidationError, match="preserve input OHLCV"):
        _run_trade_contract(_trade)


def test_backtest_one_stock_skips_strategy_resolution_when_trade_func_is_callable():
    raw_price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.5],
            "high": [10.1, 10.6],
            "low": [9.9, 10.4],
            "close": [10.0, 10.5],
            "volume": [1000.0, 1200.0],
        }
    )
    processed_df = raw_price_df.copy()
    processed_df["direction"] = ["", DIRECTION_BUY]
    signal_payload = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03"]),
            "stock_code": ["AAA.SZ"],
            "direction": [DIRECTION_BUY],
            "score": [1.0],
        }
    )

    def _trade_func(df):
        return df

    with patch("backtest.engine_one_stock.resolve_strategy", side_effect=AssertionError("should not resolve strategy")), patch(
        "backtest.engine_one_stock.resolve_trade_callable",
        side_effect=AssertionError("should not resolve callable"),
    ), patch(
        "backtest.engine_one_stock._read_price_df",
        return_value=(raw_price_df, 0.0),
    ), patch(
        "backtest.engine_one_stock._apply_trade_func_and_state_machine",
        return_value=(processed_df, 0.0, 0.0, {"shift": 0, "shift_fail": 0}, None),
    ), patch(
        "backtest.engine_one_stock._build_signal_payload",
        return_value=(signal_payload, signal_payload),
    ), patch(
        "backtest.engine_one_stock.write_single_stock_outputs",
    ), patch(
        "backtest.engine_one_stock.backtest_results",
        return_value=({"收益率": 0.1}, None, None),
    ):
        result = backtest_one_stock(
            stock_code="AAA.SZ",
            start_time="20240102",
            end_time="20240131",
            trade_func=_trade_func,
            execution_policy=_make_policy(),
            cfg=_make_cfg(),
            spec=_make_spec(),
        )

    assert result is not None
    assert result["stock_code"] == "AAA.SZ"
    assert result["代码"] == "AAA.SZ"


def test_backtest_one_stock_fast_payload_keeps_price_frame_when_buy_row_direction_is_sell():
    raw_price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.5],
            "high": [10.1, 10.6],
            "low": [9.9, 10.4],
            "close": [10.0, 10.5],
            "volume": [1000.0, 1200.0],
        }
    )
    processed_df = raw_price_df.copy()
    processed_df["score"] = [2.0, 1.0]
    processed_df["buy_signal_raw"] = [True, False]
    processed_df["sell_signal_raw"] = [True, False]
    processed_df["buy_signal"] = [True, False]
    processed_df["sell_signal"] = [True, False]
    processed_df["direction"] = [DIRECTION_SELL, ""]

    def _trade_func(df):
        return df

    with patch("backtest.engine_one_stock._read_price_df", return_value=(raw_price_df, 0.0)), patch(
        "backtest.engine_one_stock._apply_trade_func_and_state_machine",
        return_value=(processed_df, 0.0, 0.0, {"shift": 0, "shift_fail": 0}, None),
    ), patch(
        "backtest.engine_one_stock.write_single_stock_outputs",
    ):
        result = backtest_one_stock(
            stock_code="AAA.SZ",
            start_time="20240102",
            end_time="20240103",
            trade_func=_trade_func,
            execution_policy=_make_policy(),
            cfg=_make_cfg(),
            spec=_make_spec(),
            compute_metrics=False,
            return_payload=True,
        )

    assert result is not None
    assert result["summary"]["买入信号数"] == 1
    assert result["price_df"] is not None
    assert result["signal_df"]["direction"].tolist() == [DIRECTION_BUY]


def test_backtest_one_stock_attaches_market_rank_before_trade_func():
    raw_price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.5],
            "high": [10.1, 10.6],
            "low": [9.9, 10.4],
            "close": [10.0, 10.5],
            "volume": [1000.0, 1200.0],
        }
    )
    rank_store = MarketRankStore(
        frames_by_stock={
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                    "score": [10.0, 10.5],
                    "market_rank": [2, 1],
                    "market_pct_rank": [1.0, 0.5],
                    "market_rank_count": [2, 2],
                }
            )
        },
        rank_specs=(
            MarketRankSpec(
                feature_col="score",
                rank_col="market_rank",
                pct_col="market_pct_rank",
                count_col="market_rank_count",
                ascending=False,
            ),
        ),
        feature_cols=("score",),
        rank_output_cols=("market_rank", "market_pct_rank", "market_rank_count"),
        merge_value_cols=("score", "market_rank", "market_pct_rank", "market_rank_count"),
        row_count=2,
        stock_count=1,
        date_count=2,
    )
    seen: dict[str, list] = {}
    processed_df = raw_price_df.copy()
    processed_df["score"] = [10.0, 10.5]
    processed_df["market_rank"] = [2, 1]
    processed_df["direction"] = ["", DIRECTION_BUY]
    signal_payload = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03"]),
            "stock_code": ["AAA.SZ"],
            "direction": [DIRECTION_BUY],
            "market_rank": [1],
        }
    )

    def _trade_func(df):
        seen["market_rank"] = df["market_rank"].tolist()
        seen["score"] = df["score"].tolist()
        return df

    with patch("backtest.engine_one_stock._read_price_df", return_value=(raw_price_df, 0.0)), patch(
        "backtest.engine_one_stock._apply_trade_func_and_state_machine",
        side_effect=lambda df, **kwargs: (
            _trade_func(df).assign(direction=["", DIRECTION_BUY]),
            0.0,
            0.0,
            {"shift": 0, "shift_fail": 0},
            None,
        ),
    ), patch(
        "backtest.engine_one_stock._build_signal_payload",
        return_value=(signal_payload, signal_payload),
    ), patch(
        "backtest.engine_one_stock.write_single_stock_outputs",
    ), patch(
        "backtest.engine_one_stock.backtest_results",
        return_value=({"收益率": 0.1}, None, None),
    ):
        result = backtest_one_stock(
            stock_code="AAA.SZ",
            start_time="20240102",
            end_time="20240103",
            trade_func=_trade_func,
            execution_policy=_make_policy(),
            cfg=_make_cfg(),
            spec=SimpleNamespace(sort_spec=[("market_rank", True)]),
            market_rank_store=rank_store,
        )

    assert result is not None
    assert seen["market_rank"] == [2, 1]
    assert seen["score"] == [10.0, 10.5]
