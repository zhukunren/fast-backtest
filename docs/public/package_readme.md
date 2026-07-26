# JSHS

JSHS is a small, offline-first Python package for daily, long-only backtests.
It provides a deliberately narrow public API:

```python
from jshs import Backtest, Broker, Strategy
```

The base install depends only on NumPy and pandas. It does not require a
database, a market-data token, a Web server, or private configuration.

## Install

```powershell
python -m pip install jshs
python -m jshs.doctor
```

For a source checkout:

```powershell
python -m pip install -e ".[dev]"
python examples\quickstart.py
```

## Example

```python
from jshs import Backtest, Broker, Strategy


class MomentumStrategy(Strategy):
    def trade_function(self, data):
        frame = data.copy()
        frame = frame.sort_values(["stock_code", "trade_date"], kind="mergesort")
        momentum = frame.groupby("stock_code")["close"].pct_change(2)
        frame["score"] = momentum.fillna(-1.0)
        frame["buy_signal"] = momentum > 0.02
        frame["sell_signal"] = momentum < -0.02
        return frame


result = Backtest(
    strategy=MomentumStrategy(),
    data="examples/sample_data/prices.csv",
    broker=Broker(cash=100_000, max_positions=2),
).run()

print(result.summary())
print(result.trades)
```

Signals produced on day `t` execute at the next available day `t+1` open.
Input rows and OHLCV values are owned by the engine and must be preserved by
the strategy.

## Scope

The current alpha supports daily OHLCV data, long-only positions, next-open
execution, lot-size rounding, commission, stamp duty, slippage, and a maximum
position count. It does not include live trading, minute bars, vendor data, or
the full internal workspace.
