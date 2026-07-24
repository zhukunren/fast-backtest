from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if SRC.exists() and str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jshs import Backtest, Broker, Strategy


class CrossSectionalRankStrategy(Strategy):
    def trade_function(self, data):
        df = data.copy()
        df = df.sort_values(["stock_code", "trade_date"], kind="mergesort")
        df["ret_2"] = df.groupby("stock_code")["close"].pct_change(2)
        df["rank"] = df.groupby("trade_date")["ret_2"].rank(method="first", ascending=False)
        df["score"] = df["ret_2"].fillna(-1.0)
        df["buy_signal"] = df["rank"] == 1.0
        df["sell_signal"] = df["rank"] > 1.0
        return df


if __name__ == "__main__":
    result = Backtest(
        strategy=CrossSectionalRankStrategy(),
        data=ROOT / "examples" / "sample_data" / "prices.csv",
        broker=Broker(cash=100_000, max_positions=1),
    ).run()
    print("metrics:", result.summary())
    print("trades:")
    print(result.trades.to_string(index=False))
