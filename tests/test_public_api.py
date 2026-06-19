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

from jshs import Backtest, Broker, DataError, Strategy, load_prices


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


def test_load_prices_requires_public_price_contract() -> None:
    bad = pd.DataFrame([{"trade_date": "2024-01-02", "stock_code": "AAA.SZ"}])

    try:
        load_prices(bad)
    except DataError as exc:
        assert "missing required price columns" in str(exc)
    else:  # pragma: no cover - assertion branch
        raise AssertionError("expected DataError")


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
