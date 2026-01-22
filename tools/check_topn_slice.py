from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


def main() -> int:
    parser = argparse.ArgumentParser(description="Check TopN slice by trade_date.")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--top", type=int, default=10, help="Rows to display")
    parser.add_argument(
        "--path",
        default="output/signal_data/merged_signals.csv",
        help="Path to merged_signals.csv",
    )
    args = parser.parse_args()

    path = Path(args.path)
    if not path.exists():
        raise FileNotFoundError(f"missing file: {path}")

    df = pd.read_csv(path)
    if "trade_date" not in df.columns or "stock_code" not in df.columns:
        raise KeyError("merged_signals.csv missing trade_date/stock_code columns")

    df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.strftime("%Y-%m-%d")
    slice_df = df[df["trade_date"] == args.date]
    if slice_df.empty:
        print(f"No rows found for {args.date}")
        return 1

    cols = ["trade_date", "stock_code"]
    if "score" in slice_df.columns and "score" not in cols:
        cols.append("score")
    print(slice_df.loc[:, cols].head(args.top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
