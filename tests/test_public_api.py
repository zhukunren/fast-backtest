from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jshs import Backtest, BacktestResult, Broker, DataError, Strategy, StrategyError, load_prices
import jshs.doctor as doctor


class BuyFirstDayStrategy(Strategy):
    def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        first_date = df["trade_date"].min()
        df["buy_signal"] = df["trade_date"] == first_date
        df["sell_signal"] = False
        df["score"] = 1.0
        return df


def test_public_api_executes_signal_at_next_open() -> None:
    data = pd.DataFrame(
        [
            {"trade_date": "2024-01-02", "stock_code": "AAA.SZ", "open": 10.0, "high": 10.2, "low": 9.9, "close": 10.1, "volume": 1000},
            {"trade_date": "2024-01-03", "stock_code": "AAA.SZ", "open": 11.0, "high": 11.2, "low": 10.9, "close": 11.1, "volume": 1000},
        ]
    )

    result = Backtest(
        strategy=BuyFirstDayStrategy(),
        data=data,
        broker=Broker(cash=1_000.0, commission_rate=0.0, stamp_duty_rate=0.0, lot_size=1, max_positions=1),
    ).run()

    assert len(result.trades) == 1
    trade = result.trades.iloc[0]
    assert trade["trade_date"] == pd.Timestamp("2024-01-03")
    assert trade["side"] == "buy"
    assert trade["price"] == 11.0
    assert trade["quantity"] == 90
    assert result.metrics["trades"] == 1.0


def test_public_api_keeps_position_when_sell_execution_bar_is_missing() -> None:
    class SparseSellStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            df = data.copy()
            dates = sorted(df["trade_date"].unique())
            df["buy_signal"] = df["trade_date"] == dates[0]
            df["sell_signal"] = df["trade_date"] == dates[1]
            df["score"] = 1.0
            return df

    data = pd.DataFrame(
        [
            {"trade_date": "2024-01-02", "stock_code": "AAA.SZ", "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0, "volume": 1000},
            {"trade_date": "2024-01-03", "stock_code": "AAA.SZ", "open": 11.0, "high": 12.0, "low": 11.0, "close": 12.0, "volume": 1000},
            {"trade_date": "2024-01-04", "stock_code": "BBB.SZ", "open": 5.0, "high": 5.0, "low": 5.0, "close": 5.0, "volume": 1000},
        ]
    )

    result = Backtest(
        strategy=SparseSellStrategy(),
        data=data,
        broker=Broker(cash=1_000.0, commission_rate=0.0, stamp_duty_rate=0.0, lot_size=1, max_positions=1),
    ).run()

    assert result.trades[["side", "quantity"]].to_dict("records") == [{"side": "buy", "quantity": 90}]
    assert result.positions.to_dict("records") == [
        {"stock_code": "AAA.SZ", "quantity": 90, "avg_price": 11.0}
    ]
    assert result.equity_curve.iloc[-1]["positions_value"] == pytest.approx(1_080.0)
    assert result.equity_curve.iloc[-1]["equity"] == pytest.approx(1_090.0)


def test_load_prices_requires_public_price_contract() -> None:
    bad = pd.DataFrame([{"trade_date": "2024-01-02", "stock_code": "AAA.SZ"}])

    try:
        load_prices(bad)
    except DataError as exc:
        assert "missing required price columns" in str(exc)
    else:  # pragma: no cover - assertion branch
        raise AssertionError("expected DataError")


def test_load_prices_accepts_csv_and_rejects_nulls(tmp_path: Path) -> None:
    csv_path = tmp_path / "prices.csv"
    pd.DataFrame(
        [
            {"trade_date": "2024-01-03", "stock_code": "BBB.SZ", "open": 2.0, "high": 2.1, "low": 1.9, "close": 2.0, "volume": 200},
            {"trade_date": "2024-01-02", "stock_code": "AAA.SZ", "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0, "volume": 100},
        ]
    ).to_csv(csv_path, index=False)

    loaded = load_prices(csv_path)

    assert list(loaded["stock_code"]) == ["AAA.SZ", "BBB.SZ"]
    assert loaded["trade_date"].tolist() == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]

    null_data = loaded.copy()
    null_data.loc[0, "open"] = None
    with pytest.raises(DataError, match="contains nulls"):
        load_prices(null_data)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"cash": 0.0}, "cash must be positive"),
        ({"commission_rate": -0.1}, "cost rates"),
        ({"stamp_duty_rate": -0.1}, "cost rates"),
        ({"lot_size": 0}, "lot_size"),
        ({"max_positions": 0}, "max_positions"),
    ],
)
def test_broker_validates_public_inputs(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Broker(**kwargs)


@pytest.mark.parametrize("field", ["cash", "commission_rate", "stamp_duty_rate", "slippage_bps"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_broker_rejects_non_finite_numeric_settings(field: str, value: float) -> None:
    with pytest.raises(ValueError, match=rf"{field} must be finite"):
        Broker(**{field: value})


def test_broker_applies_slippage_costs_and_lot_rounding() -> None:
    broker = Broker(
        cash=10_000.0,
        commission_rate=0.001,
        stamp_duty_rate=0.002,
        slippage_bps=10.0,
        lot_size=100,
        max_positions=1,
    )

    assert broker.buy_price(10.0) == pytest.approx(10.01)
    assert broker.sell_price(10.0) == pytest.approx(9.99)
    assert broker.buy_cost(10.0, 100) == pytest.approx((1001.0, 1.0))
    assert broker.sell_proceeds(10.0, 100) == pytest.approx((997.0, 3.0))
    assert broker.round_buy_quantity(1_005.0, 10.0) == 100
    assert broker.round_buy_quantity(0.0, 10.0) == 0
    assert broker.round_buy_quantity(1_000.0, 0.0) == 0


def test_backtest_rejects_invalid_strategy_outputs() -> None:
    class NonFrameStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> object:
            return []

    class DroppingStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            return data.iloc[:0].copy()

    class MissingSignalStrategy(Strategy):
        def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
            return data.copy()

    data = pd.DataFrame(
        [
            {"trade_date": "2024-01-02", "stock_code": "AAA.SZ", "open": 10.0, "high": 10.2, "low": 9.9, "close": 10.1, "volume": 1000},
        ]
    )

    with pytest.raises(StrategyError, match="must return"):
        Backtest(strategy=NonFrameStrategy(), data=data).run()
    with pytest.raises(StrategyError, match="preserve input row count"):
        Backtest(strategy=DroppingStrategy(), data=data).run()
    with pytest.raises(StrategyError, match="missing required columns"):
        Backtest(strategy=MissingSignalStrategy(), data=data).run()


def test_result_summary_returns_metrics_copy() -> None:
    result = BacktestResult(
        equity_curve=pd.DataFrame([{"trade_date": pd.Timestamp("2024-01-02"), "equity": 100.0}]),
        trades=pd.DataFrame(),
        positions=pd.DataFrame(),
        metrics={"total_return": 0.1},
    )

    summary = result.summary()
    summary["total_return"] = -1.0

    assert result.metrics["total_return"] == 0.1


def test_doctor_reports_current_environment(capsys: pytest.CaptureFixture[str]) -> None:
    checks = doctor.check()

    assert ("python", True, sys.version.split()[0]) in checks
    assert any(name == "dependency:numpy" and passed for name, passed, _ in checks)
    assert any(name == "dependency:pandas" and passed for name, passed, _ in checks)
    assert doctor.main() == 0
    assert "[OK] python:" in capsys.readouterr().out


@pytest.mark.parametrize(
    "script_name",
    ["quickstart.py", "custom_strategy.py", "cross_sectional_rank.py"],
)
def test_public_examples_run(script_name: str) -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "examples" / script_name)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )

    assert "metrics:" in completed.stdout
    assert "trades:" in completed.stdout
