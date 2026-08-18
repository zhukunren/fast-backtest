
def market_ok(df):
    return (df["close"] >= df["ma20"]) & (df["ma20"] > df["ma60"])
