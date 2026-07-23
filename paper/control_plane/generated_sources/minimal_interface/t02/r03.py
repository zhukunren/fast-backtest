import pandas as pd

STRATEGY_META = {
    "name": "price_volume_breakout_20d",
    "market": "A-share",
    "frequency": "daily",
    "description": "Buy when the close breaks above the previous 20-day high with materially higher volume; exit when the close falls back to the breakout level.",
    "parameters": {
        "lookback": 20,
        "volume_multiplier": 1.5,
        "min_periods": 20
    },
    "required_columns": ["trade_date", "close", "volume"],
    "output_columns": ["breakout_level", "volume_baseline", "entry_signal", "exit_signal", "position", "signal"]
}


def trade_function(df):
    required = {"trade_date", "close", "volume"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    result = df.copy()
    result["_original_order"] = range(len(result))
    group_columns = ["stock_code"] if "stock_code" in result.columns else []
    sort_columns = group_columns + ["trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort").reset_index(drop=True)

    def calculate_for_stock(stock_df):
        stock_df = stock_df.copy()
        close = pd.to_numeric(stock_df["close"], errors="coerce")
        volume = pd.to_numeric(stock_df["volume"], errors="coerce")

        stock_df["breakout_level"] = close.shift(1).rolling(
            window=20, min_periods=20
        ).max()
        stock_df["volume_baseline"] = volume.shift(1).rolling(
            window=20, min_periods=20
        ).mean()

        valid = (
            close.notna()
            & volume.notna()
            & stock_df["breakout_level"].notna()
            & stock_df["volume_baseline"].notna()
            & stock_df["volume_baseline"].gt(0)
        )
        breakout = (
            valid
            & close.gt(stock_df["breakout_level"])
            & volume.ge(stock_df["volume_baseline"] * 1.5)
        )

        entry_signal = pd.Series(False, index=stock_df.index)
        exit_signal = pd.Series(False, index=stock_df.index)
        position = pd.Series(0, index=stock_df.index, dtype="int8")
        active = False
        active_breakout_level = None

        for i in stock_df.index:
            current_close = close.loc[i]
            if not active and bool(breakout.loc[i]):
                active = True
                active_breakout_level = stock_df.loc[i, "breakout_level"]
                entry_signal.loc[i] = True
            elif (
                active
                and pd.notna(current_close)
                and pd.notna(active_breakout_level)
                and current_close <= active_breakout_level
            ):
                active = False
                active_breakout_level = None
                exit_signal.loc[i] = True

            position.loc[i] = int(active)

        stock_df["entry_signal"] = entry_signal
        stock_df["exit_signal"] = exit_signal
        stock_df["position"] = position
        stock_df["signal"] = entry_signal.astype("int8") - exit_signal.astype("int8")
        return stock_df

    if group_columns:
        result = (
            result.groupby(group_columns, sort=False, group_keys=False)
            .apply(calculate_for_stock, include_groups=True)
            .reset_index(drop=True)
        )
    else:
        result = calculate_for_stock(result)

    result = result.sort_values("_original_order", kind="mergesort")
    return result.drop(columns=["_original_order"]).reset_index(drop=True)
