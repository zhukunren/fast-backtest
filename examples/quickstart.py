from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if SRC.exists() and str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jshs import Backtest, Broker, Strategy


class MomentumStrategy(Strategy):
    def trade_function(self, data):
        df = data.copy()
        df = df.sort_values(["stock_code", "trade_date"], kind="mergesort")
        close_by_stock = df.groupby("stock_code")["close"]
        df["momentum_2"] = close_by_stock.pct_change(2)
        df["score"] = df["momentum_2"].fillna(-1.0)
        df["buy_signal"] = df["momentum_2"] > 0.02
        df["sell_signal"] = df["momentum_2"] < -0.02
        return df


if __name__ == "__main__":
    data_path = ROOT / "examples" / "sample_data" / "prices.csv"
    result = Backtest(
        strategy=MomentumStrategy(),
        data=data_path,
        broker=Broker(cash=100_000, lot_size=100, max_positions=2),
    ).run()

    print("metrics:", result.summary())
    print("trades:")
    print(result.trades.to_string(index=False))
