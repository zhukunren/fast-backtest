from __future__ import annotations

import pandas as pd
import pytest

from engine_v2.api.models import RunSpec
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionTiming, Frequency, IntentSide
from engine_v2.strategy import LegacySignalAdapter
from engine_v2.strategy.legacy_signal_adapter import (
    build_legacy_state_machine_signal_frame,
    convert_legacy_trade_frame_to_intents,
)
from engine_v2.api.errors import InvalidEngineRequestError


pytestmark = pytest.mark.unit


def _make_run_spec(*, start_date: str = "2024-01-01", end_date: str = "2024-01-31") -> RunSpec:
    return RunSpec(
        start_date=start_date,
        end_date=end_date,
        universe=("AAA.SZ", "BBB.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=1_000_000.0,
    )


def _make_market_data(frames: dict[str, pd.DataFrame]) -> MarketDataBundle:
    return MarketDataBundle(
        prices=PricePanel(frames=frames),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )


def test_legacy_signal_adapter_converts_trade_function_rows_to_sorted_intents() -> None:
    frame_aaa = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-02")],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "direction": ["sell", "buy"],
            "score": [0.1, 2.5],
            "strength": [0.2, 0.9],
            "bucket": ["exit", "entry"],
            "buy_signal_raw": [False, True],
        }
    )
    frame_bbb = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-04")],
            "stock_code": ["BBB.SZ", "BBB.SZ"],
            "direction": ["", "buy"],
            "score": [9.9, 1.2],
            "strength": [None, 0.4],
            "bucket": ["skip", "late"],
        }
    )

    adapter = LegacySignalAdapter(legacy_strategy=lambda df: df)
    intents = adapter.generate_intents(
        run_spec=_make_run_spec(),
        market_data=_make_market_data({"AAA.SZ": frame_aaa, "BBB.SZ": frame_bbb}),
    )

    assert [(intent.trade_date, intent.symbol, intent.side) for intent in intents] == [
        ("2024-01-02", "AAA.SZ", IntentSide.LONG),
        ("2024-01-03", "AAA.SZ", IntentSide.EXIT_LONG),
        ("2024-01-04", "BBB.SZ", IntentSide.LONG),
    ]
    assert intents[0].score == 2.5
    assert intents[0].strength == 0.9
    assert intents[0].metadata["bucket"] == "entry"
    assert intents[0].metadata["buy_signal_raw"] is True
    assert intents[0].metadata["legacy_direction"] == "buy"


def test_legacy_signal_adapter_keeps_warmup_input_and_filters_output_window() -> None:
    class LegacyStrategy:
        seen_trade_dates: list[str] = []

        def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
            self.seen_trade_dates = df["trade_date"].dt.strftime("%Y-%m-%d").tolist()
            out = df.loc[:, ["trade_date", "alpha"]].copy()
            out["direction"] = ["buy"] * len(out)
            return out

    frame_aaa = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2023-12-29"), pd.Timestamp("2024-01-02")],
            "alpha": [0.1, 0.8],
        }
    )
    frame_bbb = pd.DataFrame(columns=["trade_date", "alpha"])

    strategy = LegacyStrategy()
    adapter = LegacySignalAdapter(legacy_strategy=strategy)
    intents = adapter.generate_intents(
        run_spec=_make_run_spec(start_date="2024-01-01", end_date="2024-01-10"),
        market_data=_make_market_data({"AAA.SZ": frame_aaa, "BBB.SZ": frame_bbb}),
    )

    assert strategy.seen_trade_dates == ["2023-12-29", "2024-01-02"]
    assert len(intents) == 1
    assert intents[0].trade_date == "2024-01-02"
    assert intents[0].symbol == "AAA.SZ"
    assert intents[0].score == 1.0
    assert intents[0].side == IntentSide.LONG
    assert intents[0].metadata["alpha"] == 0.8


def test_legacy_signal_adapter_prefers_raw_signal_state_machine_over_direction() -> None:
    class LegacyStrategy:
        STRATEGY_META = {"use_index_timing": True}

        def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
            out = df.loc[:, ["trade_date", "stock_code", "score", "time_ok"]].copy()
            out["buy_signal_raw"] = [True, False, False, False]
            out["sell_signal_raw"] = [False, True, True, False]
            out["direction"] = ["sell", "sell", "sell", "sell"]
            return out

    frame_aaa = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["AAA.SZ"] * 4,
            "score": [4.0, 3.0, 2.0, 1.0],
            "time_ok": [True, True, True, True],
        }
    )
    adapter = LegacySignalAdapter(legacy_strategy=LegacyStrategy())
    intents = adapter.generate_intents(
        run_spec=_make_run_spec(start_date="2024-01-02", end_date="2024-01-05"),
        market_data=_make_market_data({"AAA.SZ": frame_aaa, "BBB.SZ": frame_aaa.iloc[0:0].copy()}),
    )

    assert [(intent.trade_date, intent.side) for intent in intents] == [
        ("2024-01-02", IntentSide.LONG),
        ("2024-01-03", IntentSide.EXIT_LONG),
    ]
    assert intents[0].metadata["legacy_direction_source"] == "raw_state_machine"


def test_legacy_signal_adapter_applies_external_index_timing_when_output_has_no_time_ok() -> None:
    class LegacyStrategy:
        STRATEGY_META = {"use_index_timing": True}

        def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
            out = df.loc[:, ["trade_date", "stock_code", "score"]].copy()
            out["buy_signal_raw"] = [True, True, True, False]
            out["sell_signal_raw"] = [False, False, False, True]
            out["direction"] = ["buy", "buy", "buy", "sell"]
            return out

        def build_time_ok(self, stock_code: str) -> pd.DataFrame:
            assert stock_code == "AAA.SZ"
            return pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                    "time_ok": [False, True, False, True],
                }
            )

    frame_aaa = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["AAA.SZ"] * 4,
            "score": [4.0, 3.0, 2.0, 1.0],
        }
    )
    adapter = LegacySignalAdapter(legacy_strategy=LegacyStrategy())
    intents = adapter.generate_intents(
        run_spec=_make_run_spec(start_date="2024-01-02", end_date="2024-01-05"),
        market_data=_make_market_data({"AAA.SZ": frame_aaa, "BBB.SZ": frame_aaa.iloc[0:0].copy()}),
    )

    assert [(intent.trade_date, intent.side) for intent in intents] == [
        ("2024-01-03", IntentSide.LONG),
        ("2024-01-05", IntentSide.EXIT_LONG),
    ]
    assert intents[0].metadata["time_ok"] is True
    assert intents[0].metadata["legacy_direction_source"] == "raw_state_machine"


def test_build_legacy_state_machine_signal_frame_filters_time_ok_and_window_end_buy() -> None:
    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 3,
            "buy_signal_raw": [True, True, True],
            "sell_signal_raw": [False, False, False],
            "time_ok": [False, True, True],
            "score": [3.0, 2.0, 1.0],
        }
    )

    out = build_legacy_state_machine_signal_frame(
        frame,
        start_date="2024-01-02",
        end_date="2024-01-04",
        apply_time_ok=True,
        allow_terminal_buy=False,
    )

    assert out["direction"].tolist() == ["", "buy", ""]
    assert out["buy_signal"].tolist() == [False, True, False]


def test_build_legacy_state_machine_signal_frame_uses_calendar_terminal_date() -> None:
    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-30", "2024-01-31"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "buy_signal_raw": [True, True],
            "sell_signal_raw": [False, False],
            "score": [2.0, 1.0],
        }
    )

    out = build_legacy_state_machine_signal_frame(
        frame,
        start_date="2024-01-30",
        end_date="2024-02-01",
        calendar_trade_dates=("2024-01-30", "2024-01-31"),
        allow_terminal_buy=False,
    )

    assert out["direction"].tolist() == ["buy", ""]


def test_convert_legacy_trade_frame_to_intents_rejects_invalid_direction() -> None:
    frame = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-02")],
            "stock_code": ["AAA.SZ"],
            "direction": ["hold"],
            "score": [1.0],
        }
    )

    with pytest.raises(InvalidEngineRequestError, match="invalid direction"):
        convert_legacy_trade_frame_to_intents(frame)
