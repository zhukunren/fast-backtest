import sys
from pathlib import Path

import pandas as pd

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backtest.net_value_processor import add_position_and_returns_close, add_position_and_returns


def _assert_same_order(df_in, df_out, label):
    if df_in["stock_code"].tolist() != df_out["stock_code"].tolist():
        raise AssertionError(f"{label}: stock_code order changed")
    if pd.to_datetime(df_in["trade_date"]).tolist() != pd.to_datetime(df_out["trade_date"]).tolist():
        raise AssertionError(f"{label}: trade_date order changed")


def main():
    df = pd.DataFrame({
        "trade_date": ["2024-05-06", "2024-05-06", "2024-05-07"],
        "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ"],
        "open": [10.0, 20.0, 10.5],
        "close": [10.2, 19.8, 10.7],
        "high": [10.3, 20.1, 10.9],
        "low": [9.9, 19.5, 10.4],
        "direction": ["buy", "sell", ""],
    })

    out_close = add_position_and_returns_close(df)
    _assert_same_order(df, out_close, "add_position_and_returns_close")

    out_open = add_position_and_returns(df)
    _assert_same_order(df, out_open, "add_position_and_returns")

    print("[OK] segment order preserved")


if __name__ == "__main__":
    main()
