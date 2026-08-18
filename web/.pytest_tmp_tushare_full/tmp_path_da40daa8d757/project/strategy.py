
from helpers import market_ok

PARAMS = {
    "buy_floor": _env_float("BUY_FLOOR", -0.12),
    "cooldown": _env_int("COOLDOWN", 5),
}

def build_signals(df):
    recent_buy = df.groupby("stock_code")["buy_signal"].transform(
        lambda values: values.rolling(PARAMS["cooldown"]).max().shift(1).fillna(0)
    )
    pull_buy = (
        (df["rf"] > 32)
        & (df["ret_5"].between(PARAMS["buy_floor"], 0.08))
    )
    pull_buy = pull_buy & (recent_buy == 0) & market_ok(df)
    buy_cond = pull_buy
    sell_cond = (
        (df["holding_days"] >= 7)
        | (df["rf"] > 62)
        | (df["ret_1"] < -0.05)
    )
    return buy_cond, sell_cond

def build_time_ok(index_df):
    return (index_df["ma7"] >= index_df["ma52"]) & (index_df["close"] > index_df["ma52"])
