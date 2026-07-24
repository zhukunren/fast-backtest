from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if SRC.exists() and str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jshs import Backtest, Broker, Strategy


class MovingAverageStrategy(Strategy):
    def trade_function(self, data):
        df = data.copy()
        df = df.sort_values(["stock_code", "trade_date"], kind="mergesort")
        grouped = df.groupby("stock_code")["close"]
        df["ma_2"] = grouped.transform(lambda s: s.rolling(2, min_periods=2).mean())
        df["ma_3"] = grouped.transform(lambda s: s.rolling(3, min_periods=3).mean())
        df["score"] = (df["ma_2"] / df["ma_3"] - 1.0).fillna(-1.0)
        df["buy_signal"] = df["score"] > 0.005
        df["sell_signal"] = df["score"] < -0.005
        return df


if __name__ == "__main__":
    result = Backtest(
        strategy=MovingAverageStrategy(),
        data=ROOT / "examples" / "sample_data" / "prices.csv",
        broker=Broker(cash=100_000, max_positions=2),
    ).run()
    print("metrics:", result.summary())
    print("trades:")
    print(result.trades.to_string(index=False))
