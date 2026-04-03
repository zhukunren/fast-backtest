from __future__ import annotations

import os
import sys
from pathlib import Path

from core.runtime_layout import get_research_runs_root

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research import distinct_style_search_batch2 as b2


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "distinct_style_batch3_20230101_20251231"


STRICT_TIMING_GROWTH = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma10"] = index_df["close"].rolling(10, min_periods=10).mean()
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["ma10"] > index_df["ma20"])
    & (index_df["ma20"] > index_df["ma60"])
    & (index_df["ret10"] > 0.00)
    & (index_df["ret20"] > -0.03)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


STRICT_TIMING_TREND = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
vol20 = index_df["close"].pct_change().rolling(20, min_periods=20).std()
idx_signal = (
    (index_df["close"] > index_df["ma60"])
    & (index_df["ma20"] > index_df["ma60"])
    & (index_df["ret10"] > -0.01)
    & (index_df["ret20"] > -0.04)
    & (vol20 < 0.055)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


SOFT_DD_RISK = {
    "enable_dd": True,
    "enable_nv": False,
    "warn_dd": -0.12,
    "danger_dd": -0.16,
    "lock_dd": -0.18,
    "dd_ratio_normal": 1.0,
    "dd_ratio_warning": 0.85,
    "dd_ratio_danger": 0.65,
    "dd_ratio_lock": 0.45,
}


BOLLINGER_WALK_INDICATORS = b2.COMMON_BASE + """
df["mid20"] = df["close"].rolling(20, min_periods=20).mean()
df["std20"] = df["close"].rolling(20, min_periods=20).std()
df["upper20"] = df["mid20"] + 2.0 * df["std20"]
df["lower20"] = df["mid20"] - 2.0 * df["std20"]
df["band_width"] = (df["upper20"] - df["lower20"]) / df["mid20"]
df["zscore20"] = (df["close"] - df["mid20"]) / df["std20"].replace(0, np.nan)
"""


BOLLINGER_WALK_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
walk_score = df["zscore20"].clip(lower=-1.0, upper=2.0) / 2.0
width_score = (0.18 - df["band_width"]).clip(lower=0.0, upper=0.12) / 0.12
raw_score = 0.8 * trend_score + 0.7 * walk_score + 0.7 * width_score + 0.5 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


BOLLINGER_WALK_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
setup_ok = (
    (df["zscore20"].shift(1) >= 0.10)
    & (df["zscore20"].shift(1) <= 1.10)
    & (df["band_width"].shift(1) >= 0.06)
    & (df["band_width"].shift(1) <= 0.20)
)
confirm_ok = (
    (df["close"] >= df["upper20"].shift(1) * 0.995)
    & (df["ret_1"] >= 0.002)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.65)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.00)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.070) | (df["zscore20"] >= 1.65)
stop_loss = (df["close"] < df["ma10"]) | (df["close"] < df["mid20"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


STOCH_RESET_INDICATORS = b2.COMMON_BASE + """
low9 = df["low"].rolling(9, min_periods=9).min()
high9 = df["high"].rolling(9, min_periods=9).max()
rsv = ((df["close"] - low9) / (high9 - low9).replace(0, np.nan) * 100).fillna(50.0)
df["k_val"] = rsv.ewm(alpha=1.0 / 3.0, adjust=False).mean()
df["d_val"] = df["k_val"].ewm(alpha=1.0 / 3.0, adjust=False).mean()
df["j_val"] = 3.0 * df["k_val"] - 2.0 * df["d_val"]
df["dist_ma20"] = df["close"] / df["ma20"] - 1.0
"""


STOCH_RESET_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
stoch_score = ((df["k_val"] - df["d_val"]) / 12.0).clip(lower=-1.0, upper=2.0)
reset_score = (-df["dist_ma20"]).clip(lower=0.0, upper=0.06)
raw_score = 0.8 * trend_score + 0.8 * stoch_score + 0.8 * reset_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


STOCH_RESET_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.06) & (df["ret_60"] > 0.12)
setup_ok = (
    (df["dist_ma20"].shift(1) >= -0.045)
    & (df["dist_ma20"].shift(1) <= 0.000)
    & (df["k_val"].shift(1) >= 35)
    & (df["k_val"].shift(1) <= 65)
    & (df["d_val"].shift(1) >= 35)
    & (df["d_val"].shift(1) <= 60)
)
confirm_ok = (
    (df["k_val"] > df["d_val"])
    & (df["j_val"] >= 55)
    & (df["j_val"] <= 110)
    & (df["close"] > df["ma20"])
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.040)
    & (df["close_pos"] >= 0.60)
    & (df["vol_ratio"] >= 0.80)
    & (df["vol_ratio"] <= 1.80)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["j_val"] >= 92) | (df["ret_5"] >= 0.070)
stop_loss = (df["close"] < df["ma20"]) | (df["k_val"] < df["d_val"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


ATR_THRUST_INDICATORS = b2.COMMON_BASE + """
tr1 = df["high"] - df["low"]
tr2 = (df["high"] - df["close"].shift(1)).abs()
tr3 = (df["low"] - df["close"].shift(1)).abs()
df["tr"] = pd.Series(np.maximum.reduce([tr1.fillna(0).to_numpy(), tr2.fillna(0).to_numpy(), tr3.fillna(0).to_numpy()]), index=df.index)
df["atr14"] = df["tr"].rolling(14, min_periods=14).mean()
df["atr_norm"] = df["atr14"] / df["close"]
df["atr_norm_ma20"] = df["atr_norm"].rolling(20, min_periods=20).mean()
df["atr_ratio"] = df["atr_norm"] / df["atr_norm_ma20"]
df["high_10_prev"] = df["high"].shift(1).rolling(10, min_periods=10).max()
"""


ATR_THRUST_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
compress_score = (1.00 - df["atr_ratio"]).clip(lower=-0.50, upper=0.60)
launch_score = (df["tr"] / df["atr14"] - 1.0).clip(lower=-0.40, upper=1.20)
raw_score = 0.8 * trend_score + 0.8 * compress_score + 0.8 * launch_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


ATR_THRUST_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.10) & (df["ret_60"] > 0.18)
compress_ok = (
    (df["atr_ratio"].shift(1) >= 0.70)
    & (df["atr_ratio"].shift(1) <= 0.98)
    & (df["range_pct"].shift(1) <= 0.050)
)
launch_ok = (
    (df["close"] > df["high_10_prev"] * 1.001)
    & (df["tr"] / df["atr14"] >= 1.00)
    & (df["tr"] / df["atr14"] <= 2.50)
    & (df["ret_1"] >= 0.006)
    & (df["ret_1"] <= 0.050)
    & (df["close_pos"] >= 0.64)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.50)
)
buy_cond = trend_ok & compress_ok.fillna(False) & launch_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.080) | (df["close"] >= df["high_10_prev"] * 1.05)
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


PRICE_DENSITY_INDICATORS = b2.COMMON_BASE + """
df["median20"] = df["close"].rolling(20, min_periods=20).median()
df["mad20"] = (df["close"] - df["median20"]).abs().rolling(20, min_periods=20).mean()
df["density20"] = df["mad20"] / df["median20"]
df["high_15_prev"] = df["high"].shift(1).rolling(15, min_periods=15).max()
df["low_15_prev"] = df["low"].shift(1).rolling(15, min_periods=15).min()
df["base_width15"] = df["high_15_prev"] / df["low_15_prev"] - 1.0
"""


PRICE_DENSITY_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
density_score = (0.030 - df["density20"]).clip(lower=0.0, upper=0.030) / 0.030
break_score = (df["close"] / df["high_15_prev"] - 1.0).clip(lower=-0.05, upper=0.12)
raw_score = 0.8 * trend_score + 0.8 * density_score + 0.9 * break_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


PRICE_DENSITY_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
base_ok = (
    (df["density20"].shift(1) <= 0.025)
    & (df["base_width15"].shift(1) >= 0.03)
    & (df["base_width15"].shift(1) <= 0.12)
)
break_ok = (
    (df["close"] > df["high_15_prev"] * 1.001)
    & (df["ret_1"] >= 0.005)
    & (df["ret_1"] <= 0.050)
    & (df["close_pos"] >= 0.65)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.20)
)
buy_cond = trend_ok & base_ok.fillna(False) & break_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_5"] >= 0.080) | (df["close"] / df["median20"] - 1.0 >= 0.080)
stop_loss = (df["close"] < df["ma10"]) | (df["density20"] >= 0.045) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


WILLIAMS_RESET_INDICATORS = b2.COMMON_BASE + """
df["hh14"] = df["high"].rolling(14, min_periods=14).max()
df["ll14"] = df["low"].rolling(14, min_periods=14).min()
df["wr14"] = -100.0 * ((df["hh14"] - df["close"]) / (df["hh14"] - df["ll14"]).replace(0, np.nan))
df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
df["dist_ma20"] = df["close"] / df["ma20"] - 1.0
"""


WILLIAMS_RESET_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
wr_score = ((df["wr14"] + 60.0) / 25.0).clip(lower=-1.0, upper=2.0)
reset_score = (-df["dist_ma20"]).clip(lower=0.0, upper=0.06)
raw_score = 0.8 * trend_score + 0.8 * wr_score + 0.8 * reset_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


WILLIAMS_RESET_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.06) & (df["ret_60"] > 0.12)
setup_ok = (
    (df["dist_ma20"].shift(1) >= -0.050)
    & (df["dist_ma20"].shift(1) <= -0.003)
    & (df["wr14"].shift(1) >= -85)
    & (df["wr14"].shift(1) <= -45)
)
confirm_ok = (
    (df["wr14"] >= -35)
    & (df["wr14"] > df["wr14"].shift(1))
    & (df["close"] > df["ma20"])
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.040)
    & (df["close_pos"] >= 0.60)
    & (df["vol_ratio"] >= 0.80)
    & (df["vol_ratio"] <= 1.90)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["wr14"] >= -10) | (df["ret_5"] >= 0.070)
stop_loss = (df["close"] < df["ma20"]) | (df["wr14"] < df["wr14"].shift(1) - 20.0) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


OBV_TIGHT_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
obv_score = (df["obv"] / df["obv_high_20_prev"] - 1.0).clip(lower=-0.08, upper=0.15)
break_score = (df["close"] / df["high_10_prev"] - 1.0).clip(lower=-0.04, upper=0.08)
raw_score = 0.8 * trend_score + 0.9 * obv_score + 0.9 * break_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


OBV_TIGHT_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
base_ok = (df["range_pct"].rolling(3, min_periods=3).mean().shift(1) <= 0.045)
obv_ok = (df["obv"] > df["obv_ma20"]) & (df["obv"] >= df["obv_high_20_prev"] * 0.998)
break_ok = (
    (df["close"] > df["high_10_prev"] * 1.001)
    & (df["ret_1"] >= 0.004)
    & (df["ret_1"] <= 0.040)
    & (df["close_pos"] >= 0.68)
    & (df["upper_shadow_pct"] <= 0.15)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.00)
)
buy_cond = trend_ok & base_ok.fillna(False) & obv_ok & break_ok

time_exit = buy_cond.shift(4)
take_profit = (df["ret_3"] >= 0.060) | (df["obv"] < df["obv"].shift(1))
stop_loss = (df["close"] < df["ma10"]) | (df["ret_1"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


ADX_COMPRESSION_INDICATORS = b2.ADX_INDICATORS + """
df["range_mean5"] = df["range_pct"].rolling(5, min_periods=5).mean()
"""


ADX_COMPRESSION_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
adx_score = (df["adx14"] / 22.0).clip(lower=0.0, upper=2.0)
compression_score = (0.050 - df["range_mean5"]).clip(lower=0.0, upper=0.030) / 0.030
raw_score = 0.8 * trend_score + 0.8 * adx_score + 0.8 * compression_score + 0.5 * ((df["plus_di"] - df["minus_di"]) / 20.0).clip(lower=-1.0, upper=3.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


ADX_COMPRESSION_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
adx_ok = (
    (df["adx14"].shift(1) >= 15)
    & (df["adx14"].shift(1) <= 24)
    & (df["adx14"] > df["adx14"].shift(1))
    & (df["plus_di"] > df["minus_di"])
)
compress_ok = df["range_mean5"].shift(1) <= 0.045
launch_ok = (
    (df["close"] > df["high_5_prev"] * 1.001)
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.65)
    & (df["upper_shadow_pct"] <= 0.15)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.20)
)
buy_cond = trend_ok & adx_ok.fillna(False) & compress_ok.fillna(False) & launch_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.080) | (df["adx14"] < df["adx14"].shift(1))
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


MFI_COOL_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
mfi_score = ((df["mfi14"] - 50.0) / 18.0).clip(lower=-1.0, upper=2.0)
lift_score = (df["mfi14"] - df["mfi14"].shift(2)).clip(lower=-10.0, upper=18.0) / 15.0
raw_score = 0.8 * trend_score + 0.8 * mfi_score + 0.8 * lift_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


MFI_COOL_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.07) & (df["ret_60"] > 0.12)
setup_ok = (
    (df["mfi14"].shift(1) >= 48)
    & (df["mfi14"].shift(1) <= 68)
    & (df["mfi14"].shift(1) > df["mfi14"].shift(3))
)
confirm_ok = (
    (df["close"] > df["high_5_prev"] * 1.001)
    & (df["ret_1"] >= 0.004)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.63)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.85)
    & (df["vol_ratio"] <= 1.80)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["mfi14"] >= 80) | (df["ret_5"] >= 0.070)
stop_loss = (df["close"] < df["ma10"]) | (df["mfi14"] < df["mfi14"].shift(1) - 8.0) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


MACD_SIGNAL_PIVOT_INDICATORS = b2.MACD_INDICATORS + """
df["dist_ma20"] = df["close"] / df["ma20"] - 1.0
"""


MACD_SIGNAL_PIVOT_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
hook_score = (df["hist"] - df["hist"].shift(1)).clip(lower=-0.03, upper=0.06)
reset_score = (-df["dist_ma20"]).clip(lower=0.0, upper=0.06)
raw_score = 0.8 * trend_score + 0.9 * hook_score + 0.8 * reset_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


MACD_SIGNAL_PIVOT_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > 0.12)
setup_ok = (
    (df["dif"].shift(1) > 0)
    & (df["dist_ma20"].shift(1) >= -0.040)
    & (df["dist_ma20"].shift(1) <= 0.020)
)
confirm_ok = (
    (df["dif"] > df["dea"])
    & (df["hist"] > 0)
    & (df["hist"] > df["hist"].shift(1))
    & (df["close"] > df["ma20"])
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.040)
    & (df["close_pos"] >= 0.60)
    & (df["vol_ratio"] >= 0.80)
    & (df["vol_ratio"] <= 2.00)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.070) | (df["hist"] < df["hist"].shift(1) * 0.80)
stop_loss = (df["close"] < df["ma20"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


PRICE_ACTION_PIVOT_INDICATORS = b2.COMMON_BASE + """
df["ma_gap"] = df["ma20"] / df["ma60"] - 1.0
df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
df["dist_ma10"] = df["close"] / df["ma10"] - 1.0
"""


PRICE_ACTION_PIVOT_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
pullback_score = (-df["dist_ma10"]).clip(lower=0.0, upper=0.05)
shape_score = df["close_pos"].clip(lower=0.0, upper=1.0) + 0.5 * df["body_pct"].clip(lower=0.0, upper=1.0) - 0.6 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = 0.8 * trend_score + 0.8 * pullback_score + 0.7 * shape_score + 0.5 * df["ma_gap"].clip(lower=-0.05, upper=0.18)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


PRICE_ACTION_PIVOT_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > 0.15) & (df["ma_gap"] > 0.02)
setup_ok = (
    (df["ret_3"].shift(1) >= -0.060)
    & (df["ret_3"].shift(1) <= 0.020)
    & (df["dist_ma10"].shift(1) >= -0.030)
    & (df["dist_ma10"].shift(1) <= 0.005)
)
trigger_ok = (
    (df["close"] > df["high_5_prev"] * 1.001)
    & (df["ret_1"] >= 0.004)
    & (df["ret_1"] <= 0.050)
    & (df["body_pct"] >= 0.45)
    & (df["close_pos"] >= 0.72)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.20)
)
buy_cond = trend_ok & setup_ok.fillna(False) & trigger_ok

time_exit = buy_cond.shift(4)
take_profit = (df["ret_3"] >= 0.080) | (df["close"] >= df["ma10"] * 1.06)
stop_loss = (df["close"] < df["ma20"]) | (df["ret_1"] <= -0.050)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


DONCHIAN_FLATBASE_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
compression_score = (0.10 - df["base_width_10"]).clip(lower=0.0, upper=0.08) / 0.08
break_score = (df["close"] / df["high_10_prev"] - 1.0).clip(lower=-0.04, upper=0.10)
raw_score = 0.8 * trend_score + 0.9 * compression_score + 0.8 * break_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


DONCHIAN_FLATBASE_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.18)
base_ok = (
    (df["dist_high_20"] >= -0.05)
    & (df["dist_high_20"] <= 0.015)
    & (df["base_width_10"] >= 0.025)
    & (df["base_width_10"] <= 0.09)
    & (df["vol_ratio"].shift(1) >= 0.60)
    & (df["vol_ratio"].shift(1) <= 1.40)
)
break_ok = (
    (df["close"] > df["high_10_prev"] * 1.002)
    & (df["ret_1"] >= 0.007)
    & (df["ret_1"] <= 0.050)
    & (df["close_pos"] >= 0.70)
    & (df["upper_shadow_pct"] <= 0.15)
    & (df["vol_ratio"] >= 1.00)
    & (df["vol_ratio"] <= 2.20)
)
buy_cond = trend_ok & base_ok.fillna(False) & break_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_5"] >= 0.080) | (df["close"] >= df["ma10"] * 1.08)
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


VWAP_SUPPORT_PUSH_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
support_score = (-df["vwap_dev"].shift(1)).clip(lower=0.0, upper=0.05)
reclaim_score = (df["vwap_dev"] - df["vwap_dev"].shift(1)).clip(lower=-0.04, upper=0.08)
raw_score = 0.8 * trend_score + 0.8 * support_score + 0.8 * reclaim_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


VWAP_SUPPORT_PUSH_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.07) & (df["ret_60"] > 0.12)
setup_ok = (
    (df["vwap_dev"].shift(1) >= -0.030)
    & (df["vwap_dev"].shift(1) <= 0.000)
    & (df["vwap20"] > df["vwap20"].shift(3))
)
confirm_ok = (
    (df["close"] > df["vwap20"])
    & (df["close"] > df["ma10"])
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.040)
    & (df["close_pos"] >= 0.60)
    & (df["vol_ratio"] >= 0.80)
    & (df["vol_ratio"] <= 1.80)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["vwap_dev"] >= 0.050) | (df["ret_5"] >= 0.070)
stop_loss = (df["close"] < df["vwap20"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


ROC_RESET_INDICATORS = b2.COMMON_BASE + """
df["roc10"] = df["close"].pct_change(10)
df["roc10_delta"] = df["roc10"] - df["roc10"].shift(3)
df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
df["dist_ma20"] = df["close"] / df["ma20"] - 1.0
"""


ROC_RESET_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
momentum_score = (df["roc10"] / 0.18).clip(lower=-1.0, upper=2.0)
accel_score = (df["roc10_delta"] / 0.10).clip(lower=-1.0, upper=2.0)
raw_score = 0.8 * trend_score + 0.8 * momentum_score + 0.8 * accel_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


ROC_RESET_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_60"] > 0.14)
setup_ok = (
    (df["dist_ma20"].shift(1) >= -0.040)
    & (df["dist_ma20"].shift(1) <= 0.000)
    & (df["roc10"].shift(1) >= 0.03)
    & (df["roc10"].shift(1) <= 0.20)
)
confirm_ok = (
    (df["roc10"] > df["roc10"].shift(1))
    & (df["close"] > df["high_5_prev"] * 1.001)
    & (df["ret_1"] >= 0.004)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.64)
    & (df["vol_ratio"] >= 0.85)
    & (df["vol_ratio"] <= 2.00)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["roc10_delta"] < 0) | (df["ret_5"] >= 0.080)
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def _candidate(
    *,
    name: str,
    timing_filter: str,
    indicators: str,
    topn_features: str,
    conditions: str,
) -> b2.broad.Candidate:
    return b2.broad.Candidate(
        name=name,
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 2,
            "risk_control": SOFT_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=timing_filter,
        indicators=indicators,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[b2.broad.Candidate] = [
    _candidate(
        name="bollinger_walk_pivot_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        indicators=BOLLINGER_WALK_INDICATORS,
        topn_features=BOLLINGER_WALK_SCORE,
        conditions=BOLLINGER_WALK_CONDITIONS,
    ),
    _candidate(
        name="stoch_reset_drive_j3_i2",
        timing_filter=STRICT_TIMING_TREND,
        indicators=STOCH_RESET_INDICATORS,
        topn_features=STOCH_RESET_SCORE,
        conditions=STOCH_RESET_CONDITIONS,
    ),
    _candidate(
        name="atr_percentile_thrust_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        indicators=ATR_THRUST_INDICATORS,
        topn_features=ATR_THRUST_SCORE,
        conditions=ATR_THRUST_CONDITIONS,
    ),
    _candidate(
        name="price_density_escape_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        indicators=PRICE_DENSITY_INDICATORS,
        topn_features=PRICE_DENSITY_SCORE,
        conditions=PRICE_DENSITY_CONDITIONS,
    ),
    _candidate(
        name="williams_reset_break_j3_i2",
        timing_filter=STRICT_TIMING_TREND,
        indicators=WILLIAMS_RESET_INDICATORS,
        topn_features=WILLIAMS_RESET_SCORE,
        conditions=WILLIAMS_RESET_CONDITIONS,
    ),
    _candidate(
        name="obv_tight_release_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        indicators=b2.OBV_INDICATORS,
        topn_features=OBV_TIGHT_SCORE,
        conditions=OBV_TIGHT_CONDITIONS,
    ),
    _candidate(
        name="adx_compression_launch_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        indicators=ADX_COMPRESSION_INDICATORS,
        topn_features=ADX_COMPRESSION_SCORE,
        conditions=ADX_COMPRESSION_CONDITIONS,
    ),
    _candidate(
        name="mfi_cool_reclaim_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        indicators=b2.MFI_INDICATORS,
        topn_features=MFI_COOL_SCORE,
        conditions=MFI_COOL_CONDITIONS,
    ),
    _candidate(
        name="macd_signal_pivot_j3_i2",
        timing_filter=STRICT_TIMING_TREND,
        indicators=MACD_SIGNAL_PIVOT_INDICATORS,
        topn_features=MACD_SIGNAL_PIVOT_SCORE,
        conditions=MACD_SIGNAL_PIVOT_CONDITIONS,
    ),
    _candidate(
        name="price_action_pivot_guard_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        indicators=PRICE_ACTION_PIVOT_INDICATORS,
        topn_features=PRICE_ACTION_PIVOT_SCORE,
        conditions=PRICE_ACTION_PIVOT_CONDITIONS,
    ),
    _candidate(
        name="donchian_flatbase_break_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        indicators=b2.DONCHIAN_INDICATORS,
        topn_features=DONCHIAN_FLATBASE_SCORE,
        conditions=DONCHIAN_FLATBASE_CONDITIONS,
    ),
    _candidate(
        name="vwap_support_push_j3_i2",
        timing_filter=STRICT_TIMING_TREND,
        indicators=b2.VWAP_INDICATORS,
        topn_features=VWAP_SUPPORT_PUSH_SCORE,
        conditions=VWAP_SUPPORT_PUSH_CONDITIONS,
    ),
    _candidate(
        name="roc_reset_pivot_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        indicators=ROC_RESET_INDICATORS,
        topn_features=ROC_RESET_SCORE,
        conditions=ROC_RESET_CONDITIONS,
    ),
]


def main() -> int:
    run_dir = OUTPUT_ROOT
    os.environ["SIGNAL_DATA_DIR"] = str(run_dir / "signal_data")
    os.environ["STOCK_DATA_DIR"] = str(run_dir / "stock_data")
    os.environ["TRADE_DATA_DIR"] = str(run_dir / "trade_data")
    os.environ["RETURN_DATE_DIR"] = str(run_dir / "return_date")
    os.environ["RETURN_DATE_WITH_RETURNS_DIR"] = str(run_dir / "return_date_with_returns")
    os.environ["NET_VALUE_UNIQUE_DATE_DIR"] = str(run_dir / "net_value_unique_date")

    cfg = b2.broad.get_config()
    b2.broad.validate_config(cfg)
    execution_policy = b2.broad.get_execution_policy(cfg)
    stock_code_list = tuple(b2.broad.resolve_backtest_stock_codes(cfg=cfg))
    start_time = str(cfg.backtest.start_time)
    end_time = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    start_read, end_read = b2.broad.compute_trade_date_offset(
        start_time,
        end_time,
        offset_days,
        cfg=cfg,
        exchange=cfg.tushare.exchange,
        cal_start=cfg.tushare.trade_cal_start,
        cal_end=cfg.tushare.trade_cal_end,
        allow_clamp=True,
        stock_code="ALL",
        offset_clamp_log=False,
    )

    strategy_dir = run_dir / "strategies"
    strategy_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, object]] = []
    price_cache = b2.broad.SharedPriceFrameCache.from_mysql(
        stock_code_list,
        start_date=start_read,
        end_date=end_read,
        cfg=cfg,
        allow_missing=True,
        progress_desc="Preload",
        show_progress=False,
    )
    try:
        for candidate in CANDIDATES:
            row = b2._run_candidate(
                candidate,
                cfg=cfg,
                execution_policy=execution_policy,
                stock_code_list=stock_code_list,
                price_cache=price_cache,
                strategy_dir=strategy_dir,
            )
            rows.append(row)
            print(row)
    finally:
        price_cache.cleanup()

    rows.sort(
        key=lambda item: (
            -int(item["pass_all"]),
            -(float(item["cum_return"]) if item["cum_return"] is not None else -1e9),
            float(item["max_drawdown"]) if item["max_drawdown"] is not None else 1e9,
            -(float(item["win_rate"]) if item["win_rate"] is not None else -1e9),
        )
    )
    summary_path = b2._write_summary(rows, run_dir)
    print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

