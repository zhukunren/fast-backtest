from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jshs import Backtest, Broker, DataError, Strategy, StrategyError, load_prices


PRICE_COLUMNS = ["trade_date", "stock_code", "open", "high", "low", "close", "volume"]


def _prices() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "trade_date": "2024-01-02",
                "stock_code": "AAA.SZ",
                "open": 10.0,
                "high": 10.8,
                "low": 9.8,
                "close": 10.5,
                "volume": 1000,
            },
            {
                "trade_date": "2024-01-02",
                "stock_code": "BBB.SZ",
                "open": 20.0,
                "high": 20.5,
                "low": 19.8,
                "close": 20.2,
                "volume": 2000,
            },
            {
                "trade_date": "2024-01-03",
                "stock_code": "AAA.SZ",
                "open": 11.0,
                "high": 11.3,
                "low": 10.9,
                "close": 11.1,
                "volume": 1100,
            },
            {
                "trade_date": "2024-01-03",
                "stock_code": "BBB.SZ",
                "open": 21.0,
                "high": 21.5,
                "low": 20.8,
                "close": 21.2,
                "volume": 2100,
            },
        ]
    )


def _single_stock_prices(days: int = 3) -> pd.DataFrame:
    rows = []
    for index in range(days):
        price = 10.0 + index
        rows.append(
            {
                "trade_date": pd.Timestamp("2024-01-02") + pd.Timedelta(days=index),
                "stock_code": "AAA.SZ",
                "open": price,
                "high": price + 0.3,
                "low": price - 0.2,
                "close": price + 0.1,
                "volume": 1000 + index,
            }
        )
    return pd.DataFrame(rows)


def test_load_prices_preserves_extra_columns_and_sorts_by_public_key() -> None:
    data = _prices().iloc[::-1].reset_index(drop=True)
    data["sector"] = ["beta", "alpha", "beta", "alpha"]

    loaded = load_prices(data)

    assert list(loaded[["trade_date", "stock_code"]].itertuples(index=False, name=None)) == [
        (pd.Timestamp("2024-01-02"), "AAA.SZ"),
        (pd.Timestamp("2024-01-02"), "BBB.SZ"),
        (pd.Timestamp("2024-01-03"), "AAA.SZ"),
        (pd.Timestamp("2024-01-03"), "BBB.SZ"),
    ]
    assert "sector" in loaded.columns


def test_load_prices_accepts_yyyymmdd_integer_trade_dates() -> None:
    data = _prices()
    data["trade_date"] = [20240102, 20240102, 20240103, 20240103]

    loaded = load_prices(data)

    assert loaded["trade_date"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-03"),
    ]


def test_load_prices_rejects_empty_price_data() -> None:
    empty = pd.DataFrame(columns=PRICE_COLUMNS)

    with pytest.raises(DataError, match="at least one row"):
        load_prices(empty)


def test_load_prices_rejects_duplicate_trade_date_stock_code_rows() -> None:
    data = _prices()
    data.loc[1, "stock_code"] = "AAA.SZ"

    with pytest.raises(DataError, match="duplicate trade_date/stock_code"):
        load_prices(data)


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("trade_date", "not-a-date", "invalid trade_date"),
        ("stock_code", "   ", "empty stock_code"),
        ("open", 0.0, "non-positive OHLC"),
        ("close", float("inf"), "non-finite OHLCV"),
        ("volume", -1.0, "negative volume"),
        ("high", 9.0, "inconsistent OHLC"),
        ("close", "not-a-number", "contains nulls"),
    ],
)
def test_load_prices_rejects_invalid_public_price_values(column: str, value: object, message: str) -> None:
    data = _prices()
    if isinstance(value, str):
        data[column] = data[column].astype(object)
    data.loc[0, column] = value

    with pytest.raises(DataError, match=message):
        load_prices(data)


class BuyFirstDayStrategy(Strategy):
    def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        first_date = df["trade_date"].min()
        df["buy_signal"] = df["trade_date"] == first_date
        df["sell_signal"] = False
        return df


class BuyEveryDayStrategy(Strategy):
    def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        df["buy_signal"] = True
        df["sell_signal"] = False
        return df


def test_backtest_result_schema_is_stable_when_no_order_can_execute() -> None:
    result = Backtest(
        strategy=BuyFirstDayStrategy(),
        data=_single_stock_prices(days=1),
        broker=Broker(cash=1_000.0, commission_rate=0.0, stamp_duty_rate=0.0, lot_size=1, max_positions=1),
    ).run()

    assert list(result.equity_curve.columns) == [
        "trade_date",
        "cash",
        "positions_value",
        "equity",
        "return",
        "drawdown",
    ]
    assert list(result.trades.columns) == ["trade_date", "stock_code", "side", "price", "quantity", "value", "fee"]
    assert list(result.positions.columns) == ["stock_code", "quantity", "avg_price"]
    assert result.trades.empty
    assert result.positions.empty
    assert result.metrics == {"total_return": 0.0, "max_drawdown": 0.0, "trades": 0.0}


def test_backtest_does_not_buy_when_cash_cannot_fill_lot() -> None:
    result = Backtest(
        strategy=BuyFirstDayStrategy(),
        data=_single_stock_prices(days=2),
        broker=Broker(cash=50.0, commission_rate=0.0, stamp_duty_rate=0.0, lot_size=100, max_positions=1),
    ).run()

    assert result.trades.empty
    assert result.metrics["trades"] == 0.0


def test_backtest_skips_duplicate_buy_signals_for_existing_position() -> None:
    result = Backtest(
        strategy=BuyEveryDayStrategy(),
        data=_single_stock_prices(days=3),
        broker=Broker(cash=1_000.0, commission_rate=0.0, stamp_duty_rate=0.0, lot_size=1, max_positions=1),
    ).run()

    assert result.trades["side"].tolist() == ["buy"]
    assert result.trades["trade_date"].tolist() == [pd.Timestamp("2024-01-03")]
    assert result.positions["stock_code"].tolist() == ["AAA.SZ"]


def test_backtest_ignores_sell_without_position_and_does_not_buy_same_row_sell_intent() -> None:
    class SellOnlyStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            df = data.copy()
            first_date = df["trade_date"].min()
            df["buy_signal"] = df["trade_date"] == first_date
            df["sell_signal"] = df["trade_date"] == first_date
            return df

    result = Backtest(
        strategy=SellOnlyStrategy(),
        data=_single_stock_prices(days=2),
        broker=Broker(cash=1_000.0, commission_rate=0.0, stamp_duty_rate=0.0, lot_size=1, max_positions=1),
    ).run()

    assert result.trades.empty


def test_backtest_uses_zero_score_and_stock_code_tie_break_when_score_is_missing() -> None:
    result = Backtest(
        strategy=BuyFirstDayStrategy(),
        data=_prices(),
        broker=Broker(cash=1_000.0, commission_rate=0.0, stamp_duty_rate=0.0, lot_size=1, max_positions=1),
    ).run()

    assert result.trades["stock_code"].tolist() == ["AAA.SZ"]


def test_backtest_rejects_strategy_that_drops_required_price_columns() -> None:
    class DropsOpenStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            df = data.copy().drop(columns=["open"])
            df["buy_signal"] = False
            df["sell_signal"] = False
            return df

    with pytest.raises(StrategyError, match="missing required columns"):
        Backtest(strategy=DropsOpenStrategy(), data=_single_stock_prices()).run()


def test_backtest_rejects_strategy_that_changes_input_rows() -> None:
    class MutatesKeyStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            df = data.copy()
            df.loc[df.index[0], "stock_code"] = "ZZZ.SZ"
            df["buy_signal"] = False
            df["sell_signal"] = False
            return df

    with pytest.raises(StrategyError, match="preserve input trade_date/stock_code rows"):
        Backtest(strategy=MutatesKeyStrategy(), data=_single_stock_prices()).run()


@pytest.mark.parametrize("column", ["open", "high", "low", "close", "volume"])
def test_backtest_rejects_strategy_that_changes_input_ohlcv(column: str) -> None:
    class MutatesPriceStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            df = data.iloc[::-1].copy()
            df.loc[df.index[0], column] += 1.0
            df["buy_signal"] = False
            df["sell_signal"] = False
            return df

    with pytest.raises(StrategyError, match=rf"preserve input OHLCV.*{column}"):
        Backtest(strategy=MutatesPriceStrategy(), data=_single_stock_prices()).run()


def test_backtest_allows_strategy_to_reorder_preserved_price_rows() -> None:
    class ReordersRowsStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            df = data.iloc[::-1].copy()
            df["buy_signal"] = False
            df["sell_signal"] = False
            return df

    result = Backtest(strategy=ReordersRowsStrategy(), data=_single_stock_prices()).run()

    assert result.trades.empty
    assert result.equity_curve["trade_date"].is_monotonic_increasing


def test_backtest_rejects_strategy_with_non_boolean_signal_values() -> None:
    class BadSignalStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            df = data.copy()
            df["buy_signal"] = "later"
            df["sell_signal"] = False
            return df

    with pytest.raises(StrategyError, match="boolean-compatible"):
        Backtest(strategy=BadSignalStrategy(), data=_single_stock_prices()).run()


def test_backtest_accepts_documented_boolean_compatible_signal_values() -> None:
    class CompatibleSignalStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            df = data.copy()
            first_date = df["trade_date"].min()
            df["buy_signal"] = (df["trade_date"] == first_date).astype(int)
            df["sell_signal"] = None
            return df

    result = Backtest(
        strategy=CompatibleSignalStrategy(),
        data=_single_stock_prices(days=2),
        broker=Broker(cash=1_000.0, commission_rate=0.0, stamp_duty_rate=0.0, lot_size=1, max_positions=1),
    ).run()

    assert result.trades["side"].tolist() == ["buy"]
