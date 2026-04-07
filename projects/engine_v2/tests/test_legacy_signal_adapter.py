from __future__ import annotations

import pandas as pd
import pytest

from engine_v2.api.models import RunSpec
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionTiming, Frequency, IntentSide
from engine_v2.strategy import LegacySignalAdapter
from engine_v2.strategy.legacy_signal_adapter import convert_legacy_trade_frame_to_intents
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


def test_legacy_signal_adapter_filters_window_and_supplies_symbol_and_default_score() -> None:
    class LegacyStrategy:
        def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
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

    adapter = LegacySignalAdapter(legacy_strategy=LegacyStrategy())
    intents = adapter.generate_intents(
        run_spec=_make_run_spec(start_date="2024-01-01", end_date="2024-01-10"),
        market_data=_make_market_data({"AAA.SZ": frame_aaa, "BBB.SZ": frame_bbb}),
    )

    assert len(intents) == 1
    assert intents[0].trade_date == "2024-01-02"
    assert intents[0].symbol == "AAA.SZ"
    assert intents[0].score == 1.0
    assert intents[0].side == IntentSide.LONG
    assert intents[0].metadata["alpha"] == 0.8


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
