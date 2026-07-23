import numpy as np
import pandas as pd


STRATEGY_META = {
    "name": "explainable_trend_momentum_liquidity_volatility",
    "market": "A-share",
    "frequency": "daily",
    "description": "使用趋势、动量、流动性和波动率四个维度构造百分制评分，并为每个维度设置独立退出条件。",
    "required_columns": ["trade_date", "close", "high", "low", "volume"],
    "optional_columns": ["symbol", "code", "ts_code", "amount"],
    "entry_rule": "指标预热完成、四维评分不低于70分、趋势至少20分、动量至少15分、流动性至少10分且波动率至少10分。",
    "exit_rules": {
        "trend_exit": "收盘价跌破20日均线且20日均线不再上升，或20日均线跌破60日均线。",
        "momentum_exit": "20日收益率转负且RSI(14)低于45。",
        "liquidity_exit": "成交额低于其20日中位数的35%，连续3个交易日成立。",
        "volatility_exit": "20日年化波动率高于55%，或真实波幅超过过去20日ATR的2.5倍。",
        "score_exit": "综合评分连续2个交易日低于45分。",
        "risk_exit": "相对入场收盘价亏损达到8%，或从持仓后最高收盘价回撤达到12%。"
    },
    "score_weights": {
        "trend": 30,
        "momentum": 30,
        "liquidity": 20,
        "volatility": 20
    },
    "signal_timing": "所有指标仅使用当日及历史数据；信号在当日收盘后形成。"
}


def _rsi(close, period=14):
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.rolling(period, min_periods=period).mean()
    avg_loss = loss.rolling(period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - 100.0 / (1.0 + rs)
    rsi = rsi.where(avg_loss.ne(0.0), 100.0)
    return rsi.where(avg_gain.ne(0.0) | avg_loss.ne(0.0), 50.0)


def _calculate_group(group):
    group = group.copy()
    close = group["close"].astype(float)
    high = group["high"].astype(float)
    low = group["low"].astype(float)
    volume = group["volume"].astype(float)
    amount = group["amount"].astype(float) if "amount" in group.columns else close * volume

    group["ma_20"] = close.rolling(20, min_periods=20).mean()
    group["ma_60"] = close.rolling(60, min_periods=60).mean()
    group["return_20"] = close.pct_change(20, fill_method=None)
    group["rsi_14"] = _rsi(close, 14)

    daily_return = close.pct_change(fill_method=None)
    group["volatility_20"] = daily_return.rolling(20, min_periods=20).std(ddof=0) * np.sqrt(252.0)

    previous_close = close.shift(1)
    true_range = pd.concat(
        [high - low, (high - previous_close).abs(), (low - previous_close).abs()],
        axis=1
    ).max(axis=1)
    group["true_range"] = true_range
    group["atr_20"] = true_range.rolling(20, min_periods=20).mean()
    group["amount_median_20"] = amount.rolling(20, min_periods=20).median()
    group["amount_ratio_20"] = amount / group["amount_median_20"].replace(0.0, np.nan)

    trend_score = (
        np.where(close > group["ma_20"], 10.0, 0.0)
        + np.where(group["ma_20"] > group["ma_60"], 10.0, 0.0)
        + np.where(group["ma_20"] > group["ma_20"].shift(5), 10.0, 0.0)
    )

    momentum_return_score = ((group["return_20"].clip(-0.05, 0.20) + 0.05) / 0.25 * 20.0).clip(0.0, 20.0)
    momentum_rsi_score = (1.0 - (group["rsi_14"] - 60.0).abs() / 20.0).clip(0.0, 1.0) * 10.0
    momentum_score = momentum_return_score + momentum_rsi_score

    liquidity_score = ((group["amount_ratio_20"] - 0.35) / 0.65 * 20.0).clip(0.0, 20.0)

    volatility_score = pd.Series(
        np.select(
            [
                group["volatility_20"].between(0.15, 0.35, inclusive="both"),
                group["volatility_20"].between(0.10, 0.45, inclusive="both"),
                group["volatility_20"].between(0.05, 0.55, inclusive="both")
            ],
            [20.0, 15.0, 8.0],
            default=0.0
        ),
        index=group.index
    )
    volatility_score = volatility_score.where(true_range <= group["atr_20"] * 2.5, 0.0)

    group["trend_score"] = trend_score
    group["momentum_score"] = momentum_score
    group["liquidity_score"] = liquidity_score
    group["volatility_score"] = volatility_score
    group["composite_score"] = (
        group["trend_score"]
        + group["momentum_score"]
        + group["liquidity_score"]
        + group["volatility_score"]
    ).round(2)

    ready = group[["ma_60", "return_20", "rsi_14", "volatility_20", "atr_20", "amount_median_20"]].notna().all(axis=1)
    group["entry_condition"] = (
        ready
        & (group["composite_score"] >= 70.0)
        & (group["trend_score"] >= 20.0)
        & (group["momentum_score"] >= 15.0)
        & (group["liquidity_score"] >= 10.0)
        & (group["volatility_score"] >= 10.0)
    )

    group["trend_exit"] = (
        ((close < group["ma_20"]) & (group["ma_20"] <= group["ma_20"].shift(1)))
        | (group["ma_20"] < group["ma_60"])
    )
    group["momentum_exit"] = (group["return_20"] < 0.0) & (group["rsi_14"] < 45.0)
    low_liquidity = group["amount_ratio_20"] < 0.35
    group["liquidity_exit"] = low_liquidity.rolling(3, min_periods=3).sum().eq(3.0)
    group["volatility_exit"] = (
        (group["volatility_20"] > 0.55)
        | (true_range > group["atr_20"] * 2.5)
    )
    group["score_exit"] = (group["composite_score"] < 45.0).rolling(2, min_periods=2).sum().eq(2.0)

    group["buy_signal"] = False
    group["sell_signal"] = False
    group["position"] = 0
    group["exit_reason"] = ""

    in_position = False
    entry_price = np.nan
    peak_close = np.nan

    for idx in group.index:
        current_close = close.loc[idx]
        if not np.isfinite(current_close) or current_close <= 0.0:
            group.at[idx, "position"] = int(in_position)
            continue

        if not in_position:
            if bool(group.at[idx, "entry_condition"]):
                in_position = True
                entry_price = current_close
                peak_close = current_close
                group.at[idx, "buy_signal"] = True
                group.at[idx, "position"] = 1
            continue

        peak_close = max(peak_close, current_close)
        stop_loss_exit = current_close <= entry_price * 0.92
        trailing_exit = current_close <= peak_close * 0.88

        reasons = []
        if bool(group.at[idx, "trend_exit"]):
            reasons.append("trend")
        if bool(group.at[idx, "momentum_exit"]):
            reasons.append("momentum")
        if bool(group.at[idx, "liquidity_exit"]):
            reasons.append("liquidity")
        if bool(group.at[idx, "volatility_exit"]):
            reasons.append("volatility")
        if bool(group.at[idx, "score_exit"]):
            reasons.append("score")
        if stop_loss_exit:
            reasons.append("stop_loss")
        if trailing_exit:
            reasons.append("trailing_stop")

        if reasons:
            group.at[idx, "sell_signal"] = True
            group.at[idx, "exit_reason"] = "|".join(reasons)
            group.at[idx, "position"] = 0
            in_position = False
            entry_price = np.nan
            peak_close = np.nan
        else:
            group.at[idx, "position"] = 1

    return group


def trade_function(df):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")

    required = {"trade_date", "close", "high", "low", "volume"}
    missing = sorted(required.difference(df.columns), key=str.casefold)
    if missing:
        raise ValueError("missing required columns: " + ", ".join(missing))

    if df.empty:
        return df.copy()

    result = df.copy()
    result["_original_order"] = np.arange(len(result))
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="raise")

    symbol_column = next((column for column in ("symbol", "code", "ts_code") if column in result.columns), None)
    sort_columns = [symbol_column, "trade_date"] if symbol_column else ["trade_date"]
    result = result.sort_values(sort_columns, kind="mergesort")

    if symbol_column:
        groups = []
        for _, group in result.groupby(symbol_column, sort=False, dropna=False):
            groups.append(_calculate_group(group))
        result = pd.concat(groups, axis=0)
    else:
        result = _calculate_group(result)

    result = result.sort_values("_original_order", kind="mergesort").drop(columns=["_original_order"])
    return result
