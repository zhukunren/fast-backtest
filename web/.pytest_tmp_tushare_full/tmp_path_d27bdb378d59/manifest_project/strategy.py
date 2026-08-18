
def build_signals(df):
    buy_cond = df["close"] > df["ma20"]
    sell_cond = df["close"] < df["ma20"]
    return buy_cond, sell_cond

# source changed
