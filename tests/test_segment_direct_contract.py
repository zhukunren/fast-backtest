from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.allocation import extract_trade_segment
from backtest.allocation.trade_extraction import _segment_frame
from backtest.broker.plan import build_trade_plan, ordered_selection_rows
from backtest.panel_native import PricePanel
from core.exceptions import ConfigurationError, DataValidationError, TradeSegmentError
from tests_support.panel_native_fixtures import make_panel_selection

pytestmark = pytest.mark.unit


def _policy(*, buy_timing: str = "next_open", sell_timing: str = "signal_close"):
    return SimpleNamespace(buy_timing=buy_timing, sell_timing=sell_timing, shift_t1_sell=False, allow_intraday=False)


def _prices(directions: list[object] | None = None, *, include_volume: bool = True) -> pd.DataFrame:
    values: dict[str, object] = {
        "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]),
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


def test_extract_trade_segment_includes_extra_day_after_sell() -> None:
    segment = extract_trade_segment(_prices(), pd.Timestamp("2024-01-02"))
    assert (
        segment["trade_date"].tolist()
        == pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]).tolist()
    )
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
    segment = extract_trade_segment(frame, pd.Timestamp("2024-01-02"), preprocessed=True)
    assert segment.iloc[-1]["direction"] == "sell"
    assert segment["direction"].dtype == object
    range_segment = extract_trade_segment(
        _prices(["buy", "", "", "", "sell"]), pd.Timestamp("2024-01-02"), preprocessed=True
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
        extract_trade_segment(_prices(["", "", "", "", "buy"]), pd.Timestamp("2024-01-08"))


def _inputs(frame, signal_dates=()):
    signals = pd.DataFrame(
        {"trade_date": pd.to_datetime(signal_dates), "stock_code": "AAA.SZ", "direction": "buy", "score": 1.0}
    )
    return make_panel_selection({"AAA.SZ": frame}, signals)


def _plans(frame, signal_dates=(), *, policy=None, end=None):
    panel, selection = _inputs(frame, signal_dates)
    days = frame["trade_date"] if end is None else frame.loc[frame["trade_date"] <= end, "trade_date"]
    return build_trade_plan(
        selection, panel.quote_store(), trade_days=days, execution_policy=policy or _policy(), cfg=SimpleNamespace()
    )


def test_actual_trade_plan_and_segment_projection_keep_entry_exit_prices():
    frame = _prices()
    panel, selection = _inputs(frame, [pd.Timestamp("2024-01-02")])
    plan = _plans(frame, [pd.Timestamp("2024-01-02")])[0]
    assert plan.entry_date == pd.Timestamp("2024-01-03")
    assert plan.exit_date == pd.Timestamp("2024-01-04")
    segment, detail = _segment_frame(plan, panel.quote_store(), selection)
    assert segment["buy_price"].dropna().tolist() == [11.0]
    assert segment["sell_price"].dropna().tolist() == [12.5]
    assert detail["trade_return"] == pytest.approx(12.5 / 11.0 - 1.0)


def test_actual_trade_plan_rejects_outside_window_and_drops_terminal_buys():
    frame = _prices(["", "", "", "", ""])
    panel, selection = _inputs(frame, [pd.Timestamp("2024-01-02")])
    with pytest.raises(DataValidationError, match="outside"):
        build_trade_plan(
            selection,
            panel.quote_store(),
            trade_days=frame["trade_date"].iloc[1:],
            execution_policy=_policy(),
            cfg=SimpleNamespace(),
        )
    assert _plans(frame, [pd.Timestamp("2024-01-08")]) == []
    panel, selection = _inputs(frame, [pd.Timestamp("2024-01-08")])
    _, _, dropped, _ = ordered_selection_rows(
        selection, panel.quote_store(), trade_days=frame["trade_date"], buy_timing="next_open"
    )
    assert dropped == 1
    plans = _plans(frame, pd.to_datetime(["2024-01-02", "2024-01-03"]))
    assert len(plans) == 1 and plans[0].signal_date == pd.Timestamp("2024-01-02")


def test_actual_trade_plan_keeps_sell_flags_terminal_marks_and_window_end():
    frame = _prices(["", "", "", "", ""])
    frame["sell_signal"] = [False, False, True, False, False]
    plans = _plans(frame, pd.to_datetime(["2024-01-02", "2024-01-08"]), policy=_policy(buy_timing="signal_close"))
    assert len(plans) == 2
    assert plans[-1].entry_date == pd.Timestamp("2024-01-08") and plans[-1].window_end_mark
    assert _plans(frame, [pd.Timestamp("2024-01-02")], end=pd.Timestamp("2024-01-04"))[0].exit_date == pd.Timestamp(
        "2024-01-04"
    )


def test_actual_trade_plan_handles_empty_signals_and_zero_entry_price():
    frame = _prices()
    assert _plans(frame) == []
    frame.loc[1, "open"] = 0.0
    panel, selection = _inputs(frame, [pd.Timestamp("2024-01-02")])
    plan = _plans(frame, [pd.Timestamp("2024-01-02")])[0]
    _, detail = _segment_frame(plan, panel.quote_store(), selection)
    assert detail["trade_return"] == 0.0


def test_actual_plan_requires_an_execution_policy_and_preserves_nonrange_indexes():
    frame = _prices().set_index(pd.Index([10, 20, 30, 40, 50]))
    panel, selection = _inputs(frame, [pd.Timestamp("2024-01-02")])
    with pytest.raises(ConfigurationError, match="execution_policy"):
        build_trade_plan(selection, panel.quote_store(), trade_days=frame["trade_date"], cfg=SimpleNamespace())
    assert len(_plans(frame, [pd.Timestamp("2024-01-02")])) == 1


@pytest.mark.parametrize("invalid", ["missing_date", "nat", "unsorted", "duplicate"])
def test_actual_panel_rejects_invalid_row_keys(invalid):
    frame = _prices()
    if invalid == "missing_date":
        frame = frame.drop(columns="trade_date")
    elif invalid == "nat":
        frame["trade_date"] = pd.NaT
    elif invalid == "unsorted":
        frame = frame.iloc[::-1]
    else:
        frame.loc[1, "trade_date"] = frame.loc[0, "trade_date"]
    with pytest.raises(DataValidationError):
        PricePanel.from_frame(frame)


def test_public_extraction_still_rejects_duplicate_dates_and_missing_high():
    frame = _prices()
    with pytest.raises(TradeSegmentError, match="缺少列"):
        extract_trade_segment(frame.drop(columns="high"), pd.Timestamp("2024-01-02"))
    frame.loc[1, "trade_date"] = frame.loc[0, "trade_date"]
    with pytest.raises(DataValidationError, match="trade_date"):
        extract_trade_segment(frame, pd.Timestamp("2024-01-02"))
