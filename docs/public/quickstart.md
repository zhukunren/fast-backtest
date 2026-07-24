# Quickstart

The alpha package runs fully offline with synthetic sample data.

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -e .[dev]
python examples\quickstart.py
python -m jshs.doctor
```

Minimal usage:

```python
from jshs import Backtest, Broker, Strategy


class MyStrategy(Strategy):
    def trade_function(self, data):
        df = data.copy()
        df["score"] = 0.0
        df["buy_signal"] = False
        df["sell_signal"] = False
        return df


result = Backtest(
    strategy=MyStrategy(),
    data="examples/sample_data/prices.csv",
    broker=Broker(cash=100_000),
).run()

print(result.summary())
```

Signals are generated on day `t` and executed at day `t+1` open.
