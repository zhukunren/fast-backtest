from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import backtest.metrics.engine_metrics_trade_ops as trade_ops
from core.constants import DIRECTION_BUY, DIRECTION_NONE, DIRECTION_SELL, SIGNAL_COL_DIRECTION, STOP_LOSS_THRESHOLD
from core.execution_policy import ExecutionPolicy


TRADE_COLUMNS = ["买入日", "买入价", "卖出日", "卖出价", "持仓日", "盈亏", "买入原因", "卖出原因"]


def _policy(
    *,
    buy_timing: str = "next_open",
    sell_timing: str = "signal_close",
    shift_t1_sell: bool = False,
    allow_intraday: bool = False,
) -> ExecutionPolicy:
    return ExecutionPolicy(
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        shift_t1_sell=shift_t1_sell,
        allow_intraday=allow_intraday,
    )


def _price_frame(
    directions: list[str],
    *,
    opens: list[float] | None = None,
    closes: list[float] | None = None,
) -> pd.DataFrame:
    count = len(directions)
    dates = pd.date_range("2026-01-05", periods=count, freq="D")
    if opens is None:
        opens = [10.0 + pos for pos in range(count)]
    if closes is None:
        closes = [10.5 + pos for pos in range(count)]
    return pd.DataFrame(
        {
            "trade_date": dates,
            "open": opens,
            "close": closes,
            SIGNAL_COL_DIRECTION: directions,
        }
    )


def _expected_trade(
    *,
    entry_date: pd.Timestamp,
    entry_price: float,
    exit_date: pd.Timestamp,
    exit_price: float,
    hold_days: int,
    sell_reason: str,
) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "买入日": entry_date,
                "买入价": entry_price,
                "卖出日": exit_date,
                "卖出价": exit_price,
                "持仓日": hold_days,
                "盈亏": exit_price / entry_price - 1.0,
                "买入原因": "signal",
                "卖出原因": sell_reason,
            }
        ],
        columns=TRADE_COLUMNS,
    )


@pytest.mark.parametrize(
    (
        "buy_timing",
        "sell_timing",
        "entry_pos",
        "entry_price",
        "exit_pos",
        "exit_price",
    ),
    [
        pytest.param("next_open", "signal_close", 1, 11.0, 3, 13.5, id="next-open-to-signal-close"),
        pytest.param("next_open", "next_open", 1, 11.0, 4, 14.0, id="next-open-to-next-open"),
        pytest.param("signal_close", "signal_close", 0, 10.5, 3, 13.5, id="signal-close-round-trip"),
        pytest.param("signal_close", "next_open", 0, 10.5, 4, 14.0, id="signal-close-to-next-open"),
    ],
)
def test_trade_result_characterizes_all_execution_timing_pairs(
    buy_timing: str,
    sell_timing: str,
    entry_pos: int,
    entry_price: float,
    exit_pos: int,
    exit_price: float,
) -> None:
    frame = _price_frame([DIRECTION_BUY, DIRECTION_NONE, DIRECTION_NONE, DIRECTION_SELL, DIRECTION_NONE])
    dates = frame["trade_date"]

    result = trade_ops.build_trades_result_from_signals(
        frame,
        stock_code="TIMING",
        execution_policy=_policy(buy_timing=buy_timing, sell_timing=sell_timing),
    )

    expected = _expected_trade(
        entry_date=dates.iloc[entry_pos],
        entry_price=entry_price,
        exit_date=dates.iloc[exit_pos],
        exit_price=exit_price,
        hold_days=exit_pos - entry_pos,
        sell_reason="signal",
    )
    pd.testing.assert_frame_equal(result.trades_df, expected)
    assert result.direction_override is None


def test_trade_result_sorts_input_and_returns_stable_schema_and_trade_order() -> None:
    sorted_frame = _price_frame(
        [DIRECTION_BUY, DIRECTION_NONE, DIRECTION_SELL, DIRECTION_BUY, DIRECTION_NONE, DIRECTION_SELL]
    )
    dates = sorted_frame["trade_date"].reset_index(drop=True)
    frame = sorted_frame.iloc[[4, 0, 5, 2, 1, 3]].reset_index(drop=True)

    result = trade_ops.build_trades_result_from_signals(
        frame,
        stock_code="SORTED",
        execution_policy=_policy(buy_timing="signal_close", sell_timing="signal_close"),
    )

    expected = pd.concat(
        [
            _expected_trade(
                entry_date=dates.iloc[0],
                entry_price=10.5,
                exit_date=dates.iloc[2],
                exit_price=12.5,
                hold_days=2,
                sell_reason="signal",
            ),
            _expected_trade(
                entry_date=dates.iloc[3],
                entry_price=13.5,
                exit_date=dates.iloc[5],
                exit_price=15.5,
                hold_days=2,
                sell_reason="signal",
            ),
        ],
        ignore_index=True,
    )
    pd.testing.assert_frame_equal(result.trades_df, expected)
    assert result.trades_df.columns.tolist() == TRADE_COLUMNS
    assert result.trades_df["买入日"].is_monotonic_increasing


def test_t1_sell_moves_entry_day_sell_to_next_session() -> None:
    frame = _price_frame([DIRECTION_BUY, DIRECTION_SELL, DIRECTION_NONE, DIRECTION_NONE])
    dates = frame["trade_date"]

    result = trade_ops.build_trades_result_from_signals(
        frame,
        stock_code="T1",
        execution_policy=_policy(shift_t1_sell=True, allow_intraday=True),
    )

    expected = _expected_trade(
        entry_date=dates.iloc[1],
        entry_price=11.0,
        exit_date=dates.iloc[2],
        exit_price=12.5,
        hold_days=1,
        sell_reason="signal",
    )
    pd.testing.assert_frame_equal(result.trades_df, expected)


def test_terminal_signal_close_buy_is_settled_on_the_terminal_close() -> None:
    frame = _price_frame([DIRECTION_NONE, DIRECTION_NONE, DIRECTION_BUY])
    terminal_date = frame["trade_date"].iloc[-1]

    result = trade_ops.build_trades_result_from_signals(
        frame,
        stock_code="TERMINAL_CLOSE",
        execution_policy=_policy(buy_timing="signal_close", sell_timing="signal_close"),
    )

    expected = _expected_trade(
        entry_date=terminal_date,
        entry_price=12.5,
        exit_date=terminal_date,
        exit_price=12.5,
        hold_days=0,
        sell_reason="final_exit",
    )
    pd.testing.assert_frame_equal(result.trades_df, expected)


def test_unclosed_next_open_position_uses_final_close_and_forced_reason() -> None:
    frame = _price_frame([DIRECTION_BUY, DIRECTION_NONE, DIRECTION_NONE, DIRECTION_NONE])
    dates = frame["trade_date"]

    result = trade_ops.build_trades_result_from_signals(
        frame,
        stock_code="UNCLOSED",
        execution_policy=_policy(sell_timing="next_open"),
    )

    expected = _expected_trade(
        entry_date=dates.iloc[1],
        entry_price=11.0,
        exit_date=dates.iloc[3],
        exit_price=13.5,
        hold_days=2,
        sell_reason="forced_final_exit",
    )
    pd.testing.assert_frame_equal(result.trades_df, expected)


def test_terminal_next_open_buy_and_orphan_sells_report_exact_diagnostic_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frame = _price_frame([DIRECTION_NONE] * 4)
    warnings: list[str] = []
    monkeypatch.setattr(trade_ops, "log_warn", warnings.append)

    result = trade_ops.build_trades_result_from_signals(
        frame,
        stock_code="DIAGNOSTIC",
        use_stop_loss=True,
        execution_policy=_policy(),
        buy_trade=np.array([False, False, False, True], dtype=bool),
        sell_trade=np.array([True, True, False, False], dtype=bool),
    )

    assert result.trades_df.empty
    assert result.direction_override is None
    assert warnings == [
        "[WARN] build_trades_from_signals: 末日买信号无法T+1执行 1; 无持仓卖信号 2 stock=DIAGNOSTIC"
    ]


def test_stop_loss_threshold_emits_override_at_signal_bar_not_next_open_exit() -> None:
    assert STOP_LOSS_THRESHOLD == -0.07
    sorted_frame = _price_frame(
        [DIRECTION_BUY, DIRECTION_NONE, DIRECTION_NONE, DIRECTION_NONE],
        opens=[100.0, 99.0, 94.0, 91.0],
        closes=[100.0, 93.0001, 92.9999, 92.0],
    )
    dates = pd.DatetimeIndex(sorted_frame["trade_date"], name="trade_date")
    frame = sorted_frame.iloc[[2, 0, 3, 1]].reset_index(drop=True).rename(columns={"direction": "Direction"})

    result = trade_ops.build_trades_result_from_signals(
        frame,
        stock_code="STOP",
        use_stop_loss=True,
        execution_policy=_policy(buy_timing="signal_close", sell_timing="next_open"),
    )

    expected = _expected_trade(
        entry_date=dates[0],
        entry_price=100.0,
        exit_date=dates[3],
        exit_price=91.0,
        hold_days=3,
        sell_reason="stop_loss",
    )
    pd.testing.assert_frame_equal(result.trades_df, expected)

    override = result.direction_override
    assert override is not None
    assert override.name == SIGNAL_COL_DIRECTION
    assert len(override) == len(sorted_frame)
    pd.testing.assert_index_equal(override.index, dates)
    assert override.tolist() == [DIRECTION_BUY, DIRECTION_NONE, DIRECTION_SELL, DIRECTION_NONE]
    assert override.index[2] != result.trades_df.loc[0, "卖出日"]


def test_stop_loss_mode_omits_direction_override_when_no_stop_fires() -> None:
    frame = _price_frame(
        [DIRECTION_BUY, DIRECTION_NONE, DIRECTION_NONE, DIRECTION_SELL],
        opens=[10.0, 11.0, 12.0, 13.0],
        closes=[10.0, 11.5, 12.5, 13.5],
    )

    result = trade_ops.build_trades_result_from_signals(
        frame,
        stock_code="NO_STOP",
        use_stop_loss=True,
        execution_policy=_policy(buy_timing="signal_close", sell_timing="signal_close"),
    )

    assert result.trades_df["卖出原因"].tolist() == ["signal"]
    assert result.direction_override is None
