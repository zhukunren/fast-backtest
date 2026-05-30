from __future__ import annotations

import pandas as pd
import pytest

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.api.models import RunSpec
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar, UniverseInfo
from engine_v2.domain import ExecutionTiming, Frequency, IntentSide
from engine_v2.strategy import (
    PanelSignalAdapter,
    convert_panel_signal_frame_to_intents,
    supports_native_panel_signals,
)


pytestmark = pytest.mark.unit


def _make_run_spec(*, start_date: str = "2024-01-02", end_date: str = "2024-01-04") -> RunSpec:
    return RunSpec(
        start_date=start_date,
        end_date=end_date,
        universe=("BBB.SZ", "AAA.SZ"),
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


def test_panel_signal_adapter_calls_strategy_once_with_sorted_full_panel() -> None:
    class PanelStrategy:
        seen_panel: pd.DataFrame | None = None

        def build_v2_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
            self.seen_panel = panel.copy()
            return pd.DataFrame(
                {
                    "trade_date": [
                        pd.Timestamp("2024-01-01"),
                        pd.Timestamp("2024-01-03"),
                        pd.Timestamp("2024-01-02"),
                    ],
                    "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ"],
                    "side": ["long", "exit_long", "short"],
                    "score": [9.9, 0.5, 2.0],
                    "strength": [None, 0.7, 0.2],
                    "bucket": ["warmup", "exit", "entry"],
                }
            )

    strategy = PanelStrategy()
    adapter = PanelSignalAdapter(strategy=strategy)
    intents = adapter.generate_intents(
        run_spec=_make_run_spec(),
        market_data=_make_market_data(
            {
                "BBB.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-02")],
                        "open": [20.0, 19.0],
                    }
                ),
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                        "stock_code": ["", "AAA.SZ"],
                        "open": [10.0, 11.0],
                    }
                ),
            }
        ),
    )

    assert strategy.seen_panel is not None
    assert strategy.seen_panel[["stock_code", "trade_date"]].assign(
        trade_date=strategy.seen_panel["trade_date"].dt.strftime("%Y-%m-%d")
    ).to_dict(orient="records") == [
        {"stock_code": "AAA.SZ", "trade_date": "2024-01-02"},
        {"stock_code": "AAA.SZ", "trade_date": "2024-01-03"},
        {"stock_code": "BBB.SZ", "trade_date": "2024-01-02"},
        {"stock_code": "BBB.SZ", "trade_date": "2024-01-03"},
    ]
    assert [(intent.trade_date, intent.symbol, intent.side) for intent in intents] == [
        ("2024-01-02", "AAA.SZ", IntentSide.SHORT),
        ("2024-01-03", "BBB.SZ", IntentSide.EXIT_LONG),
    ]
    assert intents[0].score == 2.0
    assert intents[0].strength == 0.2
    assert intents[0].metadata["bucket"] == "entry"
    assert intents[0].metadata["native_panel_signal_index"] == 0


def test_panel_signal_adapter_reuses_market_data_metadata_panel_before_frames() -> None:
    class PanelStrategy:
        def build_v2_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
            assert panel["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
            return panel.loc[:, ["trade_date", "stock_code"]].assign(side="long", score=1.0)

    adapter = PanelSignalAdapter(strategy=PanelStrategy())
    intents = adapter.generate_intents(
        run_spec=_make_run_spec(start_date="2024-01-02", end_date="2024-01-02"),
        market_data=MarketDataBundle(
            prices=PricePanel(frames={}),
            calendar=TradingCalendar(("2024-01-02",)),
            universe_info=UniverseInfo(
                symbols=("AAA.SZ", "BBB.SZ"),
                metadata={
                    "price_panel": pd.DataFrame(
                        {
                            "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-02")],
                            "stock_code": ["aaa.sz", "BBB.SZ"],
                        }
                    )
                },
            ),
        ),
    )

    assert [(intent.symbol, intent.side) for intent in intents] == [
        ("AAA.SZ", IntentSide.LONG),
        ("BBB.SZ", IntentSide.LONG),
    ]


def test_convert_panel_signal_frame_accepts_direction_aliases() -> None:
    signals = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "direction": ["buy", "sell", "cover"],
            "score": [1, 2, 3],
        }
    )

    intents = convert_panel_signal_frame_to_intents(signals, run_spec=_make_run_spec())

    assert [(intent.symbol, intent.side, intent.score) for intent in intents] == [
        ("AAA.SZ", IntentSide.LONG, 1.0),
        ("AAA.SZ", IntentSide.EXIT_LONG, 2.0),
        ("BBB.SZ", IntentSide.EXIT_SHORT, 3.0),
    ]


def test_convert_panel_signal_frame_rejects_missing_columns_and_invalid_side() -> None:
    with pytest.raises(InvalidEngineRequestError, match="missing columns"):
        convert_panel_signal_frame_to_intents(
            pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")], "side": ["long"]}),
            run_spec=_make_run_spec(),
        )

    with pytest.raises(InvalidEngineRequestError, match="invalid side"):
        convert_panel_signal_frame_to_intents(
            pd.DataFrame(
                {
                    "trade_date": [pd.Timestamp("2024-01-02")],
                    "stock_code": ["AAA.SZ"],
                    "side": ["rebalance"],
                }
            ),
            run_spec=_make_run_spec(),
        )


def test_supports_native_panel_signals_requires_v2_native_hook_name() -> None:
    class BuildV2Signals:
        def build_v2_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
            return panel

    class BuildSignals:
        def build_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
            return panel

    class LegacyPanelSignalsOnly:
        def build_panel_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
            return panel

    class LegacyTradeFunctionOnly:
        def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
            return df

    assert supports_native_panel_signals(BuildV2Signals())
    assert supports_native_panel_signals(BuildSignals())
    assert not supports_native_panel_signals(LegacyPanelSignalsOnly())
    assert not supports_native_panel_signals(LegacyTradeFunctionOnly())
