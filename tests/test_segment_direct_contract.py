from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.allocation.segment import (
    build_trade_segment_frame,
    build_trade_windows_from_signals,
    extract_trade_segment,
)
from core.exceptions import DataValidationError, TradeSegmentError


pytestmark = pytest.mark.unit


def _policy(*, buy_timing: str = "next_open", sell_timing: str = "signal_close"):
    return SimpleNamespace(
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _prices(
    directions: list[object] | None = None,
    *,
    include_volume: bool = True,
) -> pd.DataFrame:
    values: dict[str, object] = {
        "trade_date": pd.to_datetime(
            ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
        ),
        "stock_code": ["AAA.SZ"] * 5,
        "open": [10.0, 11.0, 12.0, 13.0, 14.0],
        "close": [10.5, 11.5, 12.5, 13.5, 14.5],
        "high": [11.0, 12.0, 13.0, 14.0, 15.0],
        "low": [9.5, 10.5, 11.5, 12.5, 13.5],
        "direction": directions or ["buy", "", "sell", "", ""],
    }
    if include_volume:
        values["volume"] = [100.0] * 5
    return pd.DataFrame(values)


def test_trade_windows_build_complete_window_and_segment_frame() -> None:
    frame = _prices()
    windows, missing, no_next, suppressed = build_trade_windows_from_signals(
        frame,
        [pd.Timestamp("2024-01-02")],
        execution_policy=_policy(),
        stock_code="AAA.SZ",
    )

    assert missing == no_next == suppressed == []
    assert len(windows) == 1
    row = windows.iloc[0]
    assert row["entry_date"] == pd.Timestamp("2024-01-03")
    assert row["exit_date"] == pd.Timestamp("2024-01-04")
    assert row["trade_return"] == pytest.approx(12.5 / 11.0 - 1.0)

    segment = build_trade_segment_frame(frame, row)
    assert segment["buy_price"].dropna().tolist() == [11.0]
    assert segment["sell_price"].dropna().tolist() == [12.5]
    assert segment["trade_return"].dropna().tolist() == pytest.approx(
        [12.5 / 11.0 - 1.0]
    )
    without_volume = build_trade_segment_frame(frame.drop(columns="volume"), row)
    assert without_volume["volume"].isna().all()


def test_trade_windows_report_missing_terminal_and_suppressed_signals() -> None:
    frame = _prices(["", "", "", "", ""])
    empty, missing, no_next, suppressed = build_trade_windows_from_signals(
        frame,
        [pd.Timestamp("2023-12-29")],
        execution_policy=_policy(),
        stock_code="AAA.SZ",
    )
    assert empty.empty
    assert missing == [pd.Timestamp("2023-12-29")]
    assert no_next == suppressed == []

    terminal, missing, no_next, suppressed = build_trade_windows_from_signals(
        frame,
        [pd.Timestamp("2024-01-08")],
        execution_policy=_policy(),
        stock_code="AAA.SZ",
    )
    assert terminal.empty
    assert missing == suppressed == []
    assert no_next == [pd.Timestamp("2024-01-08")]

    windows, missing, no_next, suppressed = build_trade_windows_from_signals(
        frame,
        [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
        execution_policy=_policy(),
        stock_code="AAA.SZ",
    )
    assert len(windows) == 1
    assert missing == no_next == []
    assert suppressed == [pd.Timestamp("2024-01-03")]


def test_trade_windows_support_terminal_close_sell_flags_and_window_end() -> None:
    frame = _prices(["", "", "", "", ""])
    frame["sell_signal"] = [False, False, True, False, False]
    windows, missing, no_next, suppressed = build_trade_windows_from_signals(
        frame,
        [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-08")],
        execution_policy=_policy(buy_timing="signal_close"),
        stock_code="AAA.SZ",
        window_end=pd.Timestamp("2024-01-08"),
    )
    assert len(windows) == 2
    assert missing == no_next == suppressed == []
    assert windows.iloc[-1]["entry_date"] == pd.Timestamp("2024-01-08")
    assert bool(windows.iloc[-1]["window_end_mark"]) is True

    truncated, *_ = build_trade_windows_from_signals(
        frame,
        [pd.Timestamp("2024-01-02")],
        execution_policy=_policy(),
        stock_code="AAA.SZ",
        window_end=pd.Timestamp("2024-01-04"),
    )
    assert truncated.iloc[0]["exit_date"] == pd.Timestamp("2024-01-04")


def test_trade_windows_handle_none_empty_and_zero_entry_price() -> None:
    frame = _prices(["", "", "sell", "", ""])
    no_signals, missing, no_next, suppressed = build_trade_windows_from_signals(
        frame,
        None,
        execution_policy=_policy(),
    )
    assert no_signals.empty
    assert missing == no_next == suppressed == []
    empty_list, *_ = build_trade_windows_from_signals(
        frame,
        [],
        execution_policy=_policy(),
    )
    assert empty_list.empty

    frame.loc[1, "open"] = 0.0
    windows, *_ = build_trade_windows_from_signals(
        frame,
        [pd.Timestamp("2024-01-02")],
        execution_policy=_policy(),
    )
    assert windows.iloc[0]["trade_return"] == 0.0


def test_trade_windows_reject_invalid_policy_and_frame_contracts() -> None:
    frame = _prices()
    with pytest.raises(TradeSegmentError, match="execution_policy"):
        build_trade_windows_from_signals(frame, [], execution_policy=None)
    with pytest.raises(TradeSegmentError, match="price_df 为空"):
        build_trade_windows_from_signals(None, [], execution_policy=_policy())
    with pytest.raises(TradeSegmentError, match="缺少 trade_date"):
        build_trade_windows_from_signals(
            frame.drop(columns="trade_date"),
            [],
            execution_policy=_policy(),
        )
    with pytest.raises(TradeSegmentError, match="不是 datetime64"):
        build_trade_windows_from_signals(
            frame.assign(trade_date=frame["trade_date"].dt.strftime("%Y%m%d")),
            [],
            execution_policy=_policy(),
            preprocessed=True,
        )
    with pytest.raises(TradeSegmentError, match="存在 NaT"):
        build_trade_windows_from_signals(
            frame.assign(trade_date=pd.NaT),
            [],
            execution_policy=_policy(),
            preprocessed=True,
        )
    with pytest.raises(TradeSegmentError, match="升序排列"):
        build_trade_windows_from_signals(
            frame.iloc[::-1],
            [],
            execution_policy=_policy(),
            preprocessed=True,
        )
    with pytest.raises(TradeSegmentError, match="重复值"):
        duplicated = frame.copy()
        duplicated.loc[1, "trade_date"] = duplicated.loc[0, "trade_date"]
        build_trade_windows_from_signals(
            duplicated,
            [],
            execution_policy=_policy(),
            preprocessed=True,
        )
    with pytest.raises(TradeSegmentError, match="缺少列"):
        build_trade_windows_from_signals(
            frame.drop(columns="high"),
            [],
            execution_policy=_policy(),
        )


def test_trade_windows_preprocessed_non_range_index_is_supported() -> None:
    frame = _prices().set_index(pd.Index([10, 20, 30, 40, 50]))
    windows, *_ = build_trade_windows_from_signals(
        frame,
        [pd.Timestamp("2024-01-02")],
        execution_policy=_policy(),
        preprocessed=True,
    )
    assert len(windows) == 1
    range_windows, *_ = build_trade_windows_from_signals(
        _prices(),
        [pd.Timestamp("2024-01-02")],
        execution_policy=_policy(),
        preprocessed=True,
    )
    assert len(range_windows) == 1


def test_extract_trade_segment_includes_extra_day_after_sell() -> None:
    segment = extract_trade_segment(_prices(), pd.Timestamp("2024-01-02"))
    assert segment["trade_date"].tolist() == pd.to_datetime(
        ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    ).tolist()
    assert pd.isna(segment.iloc[-1]["direction"])


def test_extract_trade_segment_marks_final_valuation_and_adds_missing_volume() -> None:
    frame = _prices(["buy", "", "", "", ""], include_volume=False)
    segment = extract_trade_segment(frame, pd.Timestamp("2024-01-02"))
    assert segment.iloc[-1]["direction"] == ""
    assert bool(segment.iloc[-1]["window_end_mark"]) is True
    assert segment["volume"].isna().all()


def test_extract_trade_segment_keeps_sell_on_final_day_without_extra_row() -> None:
    frame = _prices(["buy", "", "", "", "sell"])
    frame["direction"] = pd.Categorical(frame["direction"])
    frame.index = pd.Index([10, 20, 30, 40, 50])
    segment = extract_trade_segment(
        frame,
        pd.Timestamp("2024-01-02"),
        preprocessed=True,
    )
    assert segment.iloc[-1]["direction"] == "sell"
    assert segment["direction"].dtype == object
    range_segment = extract_trade_segment(
        _prices(["buy", "", "", "", "sell"]),
        pd.Timestamp("2024-01-02"),
        preprocessed=True,
    )
    assert range_segment.iloc[-1]["direction"] == "sell"


def test_extract_trade_segment_rejects_invalid_inputs() -> None:
    frame = _prices()
    with pytest.raises(TradeSegmentError, match="price_df 为空"):
        extract_trade_segment(None, pd.Timestamp("2024-01-02"))
    with pytest.raises(TradeSegmentError, match="缺少 trade_date"):
        extract_trade_segment(frame.drop(columns="trade_date"), pd.Timestamp("2024-01-02"))
    with pytest.raises(TradeSegmentError, match="不是 datetime64"):
        extract_trade_segment(
            frame.assign(trade_date=frame["trade_date"].dt.strftime("%Y%m%d")),
            pd.Timestamp("2024-01-02"),
            preprocessed=True,
        )
    with pytest.raises(TradeSegmentError, match="缺少列"):
        extract_trade_segment(frame.drop(columns="low"), pd.Timestamp("2024-01-02"))
    with pytest.raises(TradeSegmentError, match="没有找到买入信号"):
        extract_trade_segment(frame, pd.Timestamp("2024-01-03"))
    with pytest.raises(TradeSegmentError, match="最后一天"):
        extract_trade_segment(
            _prices(["", "", "", "", "buy"]),
            pd.Timestamp("2024-01-08"),
        )


def test_non_preprocessed_duplicate_dates_remain_a_hard_error() -> None:
    frame = _prices()
    frame.loc[1, "trade_date"] = frame.loc[0, "trade_date"]
    with pytest.raises(DataValidationError, match="trade_date"):
        build_trade_windows_from_signals(
            frame,
            [],
            execution_policy=_policy(),
        )
