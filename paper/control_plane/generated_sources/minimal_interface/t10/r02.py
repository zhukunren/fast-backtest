import numpy as np
import pandas as pd


STRATEGY_META = {
    "strategy_name": "main_fund_flow_intensity_improvement",
    "market": "A-share",
    "frequency": "daily",
    "description": "以主力净流入金额除以成交额衡量资金流强度，连续改善且转正时买入，资金流强度转负时退出。",
    "required_columns": ["trade_date", "main_net_inflow", "turnover"],
    "parameters": {
        "improvement_days": 3,
        "minimum_turnover": 0.0,
    },
    "signal_columns": ["fund_flow_intensity", "buy_signal", "sell_signal", "signal", "position"],
}


def trade_function(df):
    """Generate daily long-only signals using only data available in df."""
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    result = df.copy()
    required = {"trade_date", "main_net_inflow", "turnover"}
    missing = sorted(required.difference(result.columns), key=str.casefold)
    if missing:
        raise ValueError("missing required columns: " + ", ".join(missing))

    improvement_days = int(STRATEGY_META["parameters"]["improvement_days"])
    minimum_turnover = float(STRATEGY_META["parameters"]["minimum_turnover"])
    if improvement_days < 2:
        raise ValueError("improvement_days must be at least 2")

    symbol_candidates = ("stock_code", "ts_code", "symbol", "code")
    symbol_column = next((name for name in symbol_candidates if name in result.columns), None)
    sort_columns = ([symbol_column] if symbol_column else []) + ["trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort").copy()

    net_inflow = pd.to_numeric(result["main_net_inflow"], errors="coerce")
    turnover = pd.to_numeric(result["turnover"], errors="coerce")
    valid_turnover = turnover.where(turnover > minimum_turnover)
    result["fund_flow_intensity"] = (
        net_inflow.div(valid_turnover).replace([np.inf, -np.inf], np.nan)
    )

    def calculate_one_stock(group):
        group = group.copy()
        intensity = group["fund_flow_intensity"]
        daily_improvement = intensity.diff().gt(0)
        continuous_improvement = daily_improvement.rolling(
            window=improvement_days - 1,
            min_periods=improvement_days - 1,
        ).sum().eq(improvement_days - 1)

        raw_buy = continuous_improvement & intensity.gt(0) & intensity.notna()
        raw_exit = intensity.lt(0) & intensity.notna()

        positions = np.zeros(len(group), dtype=np.int8)
        buy_signals = np.zeros(len(group), dtype=np.int8)
        sell_signals = np.zeros(len(group), dtype=np.int8)
        holding = 0

        for index, (should_buy, should_exit) in enumerate(zip(raw_buy, raw_exit)):
            if holding == 0 and bool(should_buy):
                holding = 1
                buy_signals[index] = 1
            elif holding == 1 and bool(should_exit):
                holding = 0
                sell_signals[index] = 1
            positions[index] = holding

        group["buy_signal"] = buy_signals
        group["sell_signal"] = sell_signals
        group["signal"] = buy_signals - sell_signals
        group["position"] = positions
        return group

    if symbol_column:
        result = result.groupby(symbol_column, sort=False, group_keys=False).apply(
            calculate_one_stock,
            include_groups=True,
        )
    else:
        result = calculate_one_stock(result)

    return result.reset_index(drop=True)
