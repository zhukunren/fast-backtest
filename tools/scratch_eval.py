"""Find the ranking factor that maximizes win rate."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(".").resolve()))

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from strategies.native_feature_runtime import safe_divide, stock_pct_change, stock_rolling

table = pq.read_table(
    "data/panel_cache/stock_daily.parquet",
    columns=["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    filters=[("trade_date", ">=", pd.Timestamp("2023-10-01")), ("trade_date", "<=", pd.Timestamp("2026-10-30"))],
)
df = table.to_pandas().sort_values(["stock_code", "trade_date"]).reset_index(drop=True)

stock_ids = pd.factorize(df["stock_code"])[0]
close = df["close"].to_numpy(dtype=np.float64)
open_p = df["open"].to_numpy(dtype=np.float64)
high = df["high"].to_numpy(dtype=np.float64)
low = df["low"].to_numpy(dtype=np.float64)
volume = df["volume"].to_numpy(dtype=np.float64)

ma5 = stock_rolling(close, stock_ids, 5, mode="mean")
ma10 = stock_rolling(close, stock_ids, 10, mode="mean")
ma20 = stock_rolling(close, stock_ids, 20, mode="mean")
ma60 = stock_rolling(close, stock_ids, 60, mode="mean")
vol_ma20 = stock_rolling(volume, stock_ids, 20, mode="mean")

ret_1 = stock_pct_change(close, stock_ids, 1)
ret_20 = stock_pct_change(close, stock_ids, 20)

df["above_ma20"] = (close > ma20).astype(np.float64)
market_breadth = df.groupby("trade_date")["above_ma20"].transform("mean").to_numpy(dtype=np.float64)

df["breadth"] = market_breadth
daily_breadth = df.groupby("trade_date")["breadth"].first().to_frame("b")
daily_breadth["b_ma10"] = daily_breadth["b"].rolling(10, min_periods=5).mean()
daily_breadth["is_bull"] = (daily_breadth["b"] > 0.40) & (daily_breadth["b"] >= daily_breadth["b_ma10"])
df["is_bull"] = df["trade_date"].map(daily_breadth["is_bull"]).fillna(False).to_numpy()

is_chinext_star = df["stock_code"].str.startswith(("300", "301", "688")).to_numpy()

# Test moderate momentum: not extreme overbought (>0.12 and <0.40)
cand_red = (
    (df["trade_date"] >= "2024-01-01")
    & df["is_bull"]
    & is_chinext_star
    & (close > ma60)
    & (ma20 > ma60)
    & (ret_20 > 0.12)
    & (ret_20 < 0.45) # exclude parabolic blowoffs
    & (low <= ma10 * 1.01)
    & (close >= ma20 * 0.98)
    & (ret_1 < -0.01)
    & (ret_1 > -0.05) # mild dip, not freefall
)

grouped = df.groupby("stock_code")
p_buy = grouped["open"].shift(-1).to_numpy()
c_day1 = grouped["close"].shift(-2).to_numpy()
c_day2 = grouped["close"].shift(-3).to_numpy()
c_day3 = grouped["close"].shift(-4).to_numpy()
c_day4 = grouped["close"].shift(-5).to_numpy()

r_day1 = c_day1 / p_buy - 1.0
r_day2 = c_day2 / p_buy - 1.0
r_day3 = c_day3 / p_buy - 1.0
r_day4 = c_day4 / p_buy - 1.0

cand_df = df[cand_red & np.isfinite(r_day4) & (p_buy > 0)].copy()
cand_df["r1"] = r_day1[cand_red & np.isfinite(r_day4) & (p_buy > 0)]
cand_df["r2"] = r_day2[cand_red & np.isfinite(r_day4) & (p_buy > 0)]
cand_df["r3"] = r_day3[cand_red & np.isfinite(r_day4) & (p_buy > 0)]
cand_df["r4"] = r_day4[cand_red & np.isfinite(r_day4) & (p_buy > 0)]

cand_df["ret_20"] = ret_20[cand_red & np.isfinite(r_day4) & (p_buy > 0)]
cand_df["lower_shadow"] = safe_divide(np.minimum(open_p, close) - low, high - low + 1e-4)[cand_red & np.isfinite(r_day4) & (p_buy > 0)]
cand_df["vol_shrink"] = safe_divide(vol_ma20, volume + 1e-4)[cand_red & np.isfinite(r_day4) & (p_buy > 0)]
cand_df["amount"] = (close * volume)[cand_red & np.isfinite(r_day4) & (p_buy > 0)]

# Test overall
rets_all = []
for i in range(len(cand_df)):
    r1, r2, r3, r4 = cand_df["r1"].iloc[i], cand_df["r2"].iloc[i], cand_df["r3"].iloc[i], cand_df["r4"].iloc[i]
    if r1 >= 0.015:
        rets_all.append(r1)
    elif r1 <= -0.05:
        rets_all.append(r1)
    elif r2 >= 0.015:
        rets_all.append(r2)
    elif r2 <= -0.05:
        rets_all.append(r2)
    elif r3 >= 0.010:
        rets_all.append(r3)
    elif r3 <= -0.05:
        rets_all.append(r3)
    else:
        rets_all.append(r4)
rets_all = np.array(rets_all)
print(f"Moderate pool all candidates: cnt={len(rets_all)} | WinRate={(rets_all>0).mean()*100:.1f}%, AvgReturn={rets_all.mean()*100:.2f}%")

for f, asc in [
    ("vol_shrink", False), # biggest volume shrinkage
    ("lower_shadow", False),
    ("ret_20", False),
    ("amount", False),
]:
    cand_df["rank"] = cand_df.groupby("trade_date")[f].rank(ascending=asc, method="first")
    top8 = cand_df[cand_df["rank"] <= 8]
    sub_r1 = top8["r1"].to_numpy()
    sub_r2 = top8["r2"].to_numpy()
    sub_r3 = top8["r3"].to_numpy()
    sub_r4 = top8["r4"].to_numpy()

    rets = []
    for i in range(len(sub_r1)):
        r1, r2, r3, r4 = sub_r1[i], sub_r2[i], sub_r3[i], sub_r4[i]
        if r1 >= 0.015:
            rets.append(r1)
        elif r1 <= -0.05:
            rets.append(r1)
        elif r2 >= 0.015:
            rets.append(r2)
        elif r2 <= -0.05:
            rets.append(r2)
        elif r3 >= 0.010:
            rets.append(r3)
        elif r3 <= -0.05:
            rets.append(r3)
        else:
            rets.append(r4)
    rets = np.array(rets)
    win = (rets > 0).mean()
    avg = rets.mean()
    print(f"Top 8 by {f:12s} (desc={not asc}): cnt={len(top8)} | WinRate={win*100:5.1f}%, AvgReturn={avg*100:5.2f}%")
