import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "trend_with_stock_drawdown_exit",
    "market": "A-share",
    "frequency": "daily",
    "description": "以均线和前期高点突破确认趋势，并在个股从持仓期高点回撤过大时退出。",
    "required_columns": ["trade_date", "close"],
    "optional_columns": ["stock_code", "code", "symbol", "volume"],
    "parameters": {
        "fast_ma_window": 20,
        "slow_ma_window": 60,
        "breakout_window": 20,
        "max_drawdown": 0.10,
    },
    "signal_definition": {
        "signal": "1=买入，-1=卖出，0=无交易",
        "position": "1=持有，0=空仓",
    },
}


def trade_function(df):
    """Generate long-only daily signals without using future information."""
    required = {"trade_date", "close"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

    result = df.copy()
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="coerce")
    result["close"] = pd.to_numeric(result["close"], errors="coerce")

    code_column = next(
        (name for name in ("stock_code", "code", "symbol") if name in result.columns),
        None,
    )
    sort_columns = ([code_column] if code_column else []) + ["trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort").reset_index(drop=True)

    result["fast_ma"] = np.nan
    result["slow_ma"] = np.nan
    result["previous_high"] = np.nan
    result["holding_high"] = np.nan
    result["drawdown"] = np.nan
    result["signal"] = np.int8(0)
    result["position"] = np.int8(0)
    result["exit_reason"] = ""

    fast_window = int(STRATEGY_META["parameters"]["fast_ma_window"])
    slow_window = int(STRATEGY_META["parameters"]["slow_ma_window"])
    breakout_window = int(STRATEGY_META["parameters"]["breakout_window"])
    max_drawdown = float(STRATEGY_META["parameters"]["max_drawdown"])

    if code_column:
        groups = result.groupby(code_column, sort=True, dropna=False).groups.values()
    else:
        groups = [result.index]

    for indices in groups:
        idx = pd.Index(indices)
        close = result.loc[idx, "close"]
        fast_ma = close.rolling(fast_window, min_periods=fast_window).mean()
        slow_ma = close.rolling(slow_window, min_periods=slow_window).mean()
        previous_high = close.shift(1).rolling(
            breakout_window, min_periods=breakout_window
        ).max()

        result.loc[idx, "fast_ma"] = fast_ma.to_numpy()
        result.loc[idx, "slow_ma"] = slow_ma.to_numpy()
        result.loc[idx, "previous_high"] = previous_high.to_numpy()

        in_position = False
        peak = np.nan

        for row_index in idx:
            price = result.at[row_index, "close"]
            fast = result.at[row_index, "fast_ma"]
            slow = result.at[row_index, "slow_ma"]
            breakout = result.at[row_index, "previous_high"]

            if not np.isfinite(price) or price <= 0:
                if in_position:
                    result.at[row_index, "signal"] = -1
                    result.at[row_index, "exit_reason"] = "invalid_price"
                    in_position = False
                    peak = np.nan
                continue

            if in_position:
                peak = max(peak, price)
                drawdown = price / peak - 1.0
                result.at[row_index, "holding_high"] = peak
                result.at[row_index, "drawdown"] = drawdown

                drawdown_exit = drawdown <= -max_drawdown
                trend_exit = np.isfinite(slow) and price < slow
                if drawdown_exit or trend_exit:
                    result.at[row_index, "signal"] = -1
                    result.at[row_index, "exit_reason"] = (
                        "drawdown" if drawdown_exit else "trend_break"
                    )
                    in_position = False
                    peak = np.nan
                else:
                    result.at[row_index, "position"] = 1
            else:
                entry = (
                    np.isfinite(fast)
                    and np.isfinite(slow)
                    and np.isfinite(breakout)
                    and fast > slow
                    and price > fast
                    and price > breakout
                )
                if entry:
                    in_position = True
                    peak = price
                    result.at[row_index, "signal"] = 1
                    result.at[row_index, "position"] = 1
                    result.at[row_index, "holding_high"] = peak
                    result.at[row_index, "drawdown"] = 0.0

    return result
