from __future__ import annotations

import os
import sys
from pathlib import Path

from core.runtime_layout import get_research_runs_root

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research import distinct_style_search_batch2 as b2
from research import distinct_style_search_batch3 as b3
from research import score_close_family_round2 as sc2


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "diverse_redesign_batch4_20230101_20251231"


PULLBACK_TIMING = sc2.LOOSE_TIMING
GROWTH_TIMING = b2.COMMON_TIMING_GROWTH
TREND_TIMING = b2.COMMON_TIMING_TREND


SCORE_OBV_INDICATORS = sc2.INDICATORS + """
direction = np.sign(df["close"].diff()).fillna(0.0)
df["obv"] = (direction * df["volume"]).fillna(0.0).cumsum()
df["obv_ma20"] = df["obv"].rolling(20, min_periods=20).mean()
df["obv_high_20_prev"] = df["obv"].shift(1).rolling(20, min_periods=20).max()
"""


SCORE_MACD_INDICATORS = sc2.INDICATORS + """
df["ema12"] = df["close"].ewm(span=12, adjust=False).mean()
df["ema26"] = df["close"].ewm(span=26, adjust=False).mean()
df["dif"] = df["ema12"] - df["ema26"]
df["dea"] = df["dif"].ewm(span=9, adjust=False).mean()
df["hist"] = df["dif"] - df["dea"]
"""


SCORE_ADX_INDICATORS = sc2.INDICATORS + """
up_move = df["high"].diff()
down_move = -df["low"].diff()
plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
tr1 = df["high"] - df["low"]
tr2 = (df["high"] - df["close"].shift(1)).abs()
tr3 = (df["low"] - df["close"].shift(1)).abs()
tr = np.maximum.reduce([tr1.fillna(0).to_numpy(), tr2.fillna(0).to_numpy(), tr3.fillna(0).to_numpy()])
df["tr14"] = pd.Series(tr, index=df.index).rolling(14, min_periods=14).sum()
df["plus_di"] = 100 * plus_dm.rolling(14, min_periods=14).sum() / df["tr14"].replace(0, np.nan)
df["minus_di"] = 100 * minus_dm.rolling(14, min_periods=14).sum() / df["tr14"].replace(0, np.nan)
dx = (df["plus_di"] - df["minus_di"]).abs() / (df["plus_di"] + df["minus_di"]).replace(0, np.nan)
df["adx14"] = (100 * dx).rolling(14, min_periods=14).mean()
"""


SCORE_DENSITY_INDICATORS = sc2.INDICATORS + """
df["median20"] = df["close"].rolling(20, min_periods=20).median()
df["mad20"] = (df["close"] - df["median20"]).abs().rolling(20, min_periods=20).mean()
df["density20"] = df["mad20"] / df["median20"]
df["high_15_prev"] = df["high"].shift(1).rolling(15, min_periods=15).max()
df["low_15_prev"] = df["low"].shift(1).rolling(15, min_periods=15).min()
df["base_width15"] = df["high_15_prev"] / df["low_15_prev"] - 1.0
"""


SCORE_VWAP_INDICATORS = sc2.INDICATORS + """
turnover = (df["close"] * df["volume"]).rolling(20, min_periods=20).sum()
volume_sum = df["volume"].rolling(20, min_periods=20).sum()
df["vwap20"] = turnover / volume_sum.replace(0, np.nan)
df["vwap_dev"] = df["close"] / df["vwap20"] - 1.0
"""


SCORE_OBV_TOPN = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
obv_score = (df["obv"] / df["obv_high_20_prev"] - 1.0).clip(lower=-0.10, upper=0.20)
raw_score = (
    0.7 * drop_score
    + 0.6 * vol_score
    + 0.8 * trend_score
    + 0.5 * body_score
    + 1.0 * close_score
    + 0.8 * obv_score
    - 0.8 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


SCORE_MACD_TOPN = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
macd_score = (df["hist"] - df["hist"].shift(1)).clip(lower=-0.02, upper=0.05)
raw_score = (
    0.8 * drop_score
    + 0.6 * vol_score
    + 0.8 * trend_score
    + 0.5 * body_score
    + 1.0 * close_score
    + 6.0 * macd_score
    - 0.8 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


SCORE_ADX_TOPN = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
adx_score = (df["adx14"] / 25.0).clip(lower=0.0, upper=2.0)
di_score = ((df["plus_di"] - df["minus_di"]) / 20.0).clip(lower=-1.0, upper=3.0)
raw_score = (
    0.8 * drop_score
    + 0.5 * vol_score
    + 0.8 * trend_score
    + 0.4 * body_score
    + 0.8 * close_score
    + 0.4 * adx_score
    + 0.4 * di_score
    - 0.7 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


SCORE_DENSITY_TOPN = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
density_score = (0.032 - df["density20"]).clip(lower=0.0, upper=0.032) / 0.032
raw_score = (
    0.8 * drop_score
    + 0.5 * vol_score
    + 0.8 * trend_score
    + 0.5 * body_score
    + 0.9 * close_score
    + 0.5 * density_score
    - 0.8 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


SCORE_VWAP_TOPN = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
vwap_score = (df["vwap_dev"] - df["vwap_dev"].shift(1)).clip(lower=-0.04, upper=0.06)
raw_score = (
    0.8 * drop_score
    + 0.6 * vol_score
    + 0.8 * trend_score
    + 0.5 * body_score
    + 0.9 * close_score
    + 4.0 * vwap_score
    - 0.8 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


SCORE_OBV_CONDITIONS = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.026) & (df["ret_1"] >= -0.050)
range_ok = df["range_pct"] >= 0.055
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.24)
    & (df["close_pos"] >= 0.40)
)
obv_ok = (df["obv"] > df["obv_ma20"]) & (df["obv"] >= df["obv_high_20_prev"] * 0.990)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.40) & obv_ok

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.011) | (df["ret_3"] >= 0.024)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


SCORE_MACD_CONDITIONS = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.026) & (df["ret_1"] >= -0.048)
range_ok = df["range_pct"] >= 0.055
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.24)
    & (df["close_pos"] >= 0.42)
)
macd_ok = (df["dif"] > df["dea"]) & (df["hist"] > df["hist"].shift(1)) & (df["hist"] > -0.003)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.35) & macd_ok.fillna(False)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.011) | (df["ret_3"] >= 0.024)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


SCORE_ADX_CONDITIONS = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.050)
range_ok = df["range_pct"] >= 0.055
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.24)
    & (df["close_pos"] >= 0.40)
)
adx_ok = (
    (df["adx14"] >= 18)
    & (df["adx14"] <= 38)
    & (df["adx14"] > df["adx14"].shift(2))
    & (df["plus_di"] > df["minus_di"])
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.35) & adx_ok.fillna(False)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.011) | (df["ret_3"] >= 0.024)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


SCORE_DENSITY_CONDITIONS = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.026) & (df["ret_1"] >= -0.048)
range_ok = df["range_pct"] >= 0.055
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.24)
    & (df["close_pos"] >= 0.40)
)
density_ok = (
    (df["density20"].shift(1) <= 0.032)
    & (df["base_width15"].shift(1) >= 0.025)
    & (df["base_width15"].shift(1) <= 0.12)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.35) & density_ok.fillna(False)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.011) | (df["ret_3"] >= 0.024)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


SCORE_VWAP_CONDITIONS = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.026) & (df["ret_1"] >= -0.048)
range_ok = df["range_pct"] >= 0.055
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.24)
    & (df["close_pos"] >= 0.40)
)
vwap_ok = (df["vwap20"] > df["vwap20"].shift(3)) & (df["vwap_dev"] >= -0.015)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.35) & vwap_ok.fillna(False)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.011) | (df["ret_3"] >= 0.024)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


OBV_SHELF_QUALITY_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
obv_score = (df["obv"] / df["obv_high_20_prev"] - 1.0).clip(lower=-0.10, upper=0.20)
break_score = (df["close"] / df["high_10_prev"] - 1.0).clip(lower=-0.04, upper=0.10)
shape_score = df["close_pos"].clip(lower=0.0, upper=1.0) + 0.5 * df["body_pct"].clip(lower=0.0, upper=1.0) - 0.8 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = 0.7 * trend_score + 0.9 * obv_score + 0.8 * break_score + 0.5 * shape_score
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


OBV_SHELF_QUALITY_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.16)
base_ok = df["range_pct"].rolling(3, min_periods=3).mean().shift(1) <= 0.055
obv_ok = (df["obv"] > df["obv_ma20"]) & (df["obv"] >= df["obv_high_20_prev"] * 0.997)
price_ok = (
    (df["close"] > df["high_10_prev"] * 1.001)
    & (df["ret_1"] >= 0.004)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.66)
    & (df["upper_shadow_pct"] <= 0.16)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.10)
)
buy_cond = trend_ok & base_ok.fillna(False) & obv_ok & price_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_3"] >= 0.070) | (df["obv"] < df["obv"].shift(1))
stop_loss = (df["close"] < df["ma10"]) | (df["ret_1"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


ADX_RANGE_QUALITY_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
adx_score = (df["adx14"] / 24.0).clip(lower=0.0, upper=2.0)
di_score = ((df["plus_di"] - df["minus_di"]) / 20.0).clip(lower=-1.0, upper=3.0)
break_score = (df["close"] / df["high_5_prev"] - 1.0).clip(lower=-0.04, upper=0.10)
shape_score = df["close_pos"].clip(lower=0.0, upper=1.0) - 0.6 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = 0.7 * trend_score + 0.8 * adx_score + 0.8 * di_score + 0.6 * break_score + 0.4 * shape_score
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


ADX_RANGE_QUALITY_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.10) & (df["ret_60"] > 0.18)
adx_ok = (
    (df["adx14"] >= 20)
    & (df["adx14"] <= 36)
    & (df["adx14"] > df["adx14"].shift(2))
    & (df["plus_di"] > df["minus_di"])
)
price_ok = (
    (df["close"] > df["high_5_prev"] * 1.002)
    & (df["ret_1"] >= 0.004)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.64)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.20)
)
buy_cond = trend_ok & adx_ok & price_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.085) | (df["adx14"] < df["adx14"].shift(1))
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


PRICE_ACTION_PIVOT_SOFT_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
pullback_score = (-df["dist_ma10"]).clip(lower=0.0, upper=0.05)
shape_score = df["close_pos"].clip(lower=0.0, upper=1.0) + 0.5 * df["body_pct"].clip(lower=0.0, upper=1.0) - 0.6 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = 0.8 * trend_score + 0.8 * pullback_score + 0.7 * shape_score + 0.5 * df["ma_gap"].clip(lower=-0.05, upper=0.18)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


PRICE_ACTION_PIVOT_SOFT_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > 0.12) & (df["ma_gap"] > 0.015)
setup_ok = (
    (df["ret_3"].shift(1) >= -0.050)
    & (df["ret_3"].shift(1) <= 0.020)
    & (df["dist_ma10"].shift(1) >= -0.028)
    & (df["dist_ma10"].shift(1) <= 0.003)
)
trigger_ok = (
    (df["close"] > df["high_5_prev"] * 1.001)
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.045)
    & (df["body_pct"] >= 0.40)
    & (df["close_pos"] >= 0.68)
    & (df["upper_shadow_pct"] <= 0.20)
    & (df["vol_ratio"] >= 0.85)
    & (df["vol_ratio"] <= 2.10)
)
buy_cond = trend_ok & setup_ok.fillna(False) & trigger_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_3"] >= 0.075) | (df["close"] >= df["ma10"] * 1.055)
stop_loss = (df["close"] < df["ma20"]) | (df["ret_1"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


DONCHIAN_FLATBASE_SOFT_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.07) & (df["ret_60"] > 0.15)
base_ok = (
    (df["dist_high_20"] >= -0.055)
    & (df["dist_high_20"] <= 0.015)
    & (df["base_width_10"] >= 0.025)
    & (df["base_width_10"] <= 0.10)
    & (df["vol_ratio"].shift(1) >= 0.65)
    & (df["vol_ratio"].shift(1) <= 1.50)
)
break_ok = (
    (df["close"] > df["high_10_prev"] * 1.001)
    & (df["ret_1"] >= 0.004)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.66)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.20)
)
buy_cond = trend_ok & base_ok.fillna(False) & break_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_5"] >= 0.085) | (df["close"] >= df["ma10"] * 1.07)
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


ROC_RESET_SOFT_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_60"] > 0.12)
setup_ok = (
    (df["dist_ma20"].shift(1) >= -0.035)
    & (df["dist_ma20"].shift(1) <= 0.000)
    & (df["roc10"].shift(1) >= 0.025)
    & (df["roc10"].shift(1) <= 0.18)
)
confirm_ok = (
    (df["roc10"] > df["roc10"].shift(1))
    & (df["close"] > df["high_5_prev"] * 1.001)
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.040)
    & (df["close_pos"] >= 0.62)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.80)
    & (df["vol_ratio"] <= 2.00)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(6)
take_profit = (df["roc10_delta"] < 0) | (df["ret_5"] >= 0.085)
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
    portfolio_num_j: int,
    portfolio_num_i: int,
) -> b2.broad.Candidate:
    return b2.broad.Candidate(
        name=name,
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": portfolio_num_j,
            "portfolio_num_i": portfolio_num_i,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=timing_filter,
        indicators=indicators,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[b2.broad.Candidate] = [
    _candidate(
        name="score_obv_reclaim_j5_i2",
        timing_filter=PULLBACK_TIMING,
        indicators=SCORE_OBV_INDICATORS,
        topn_features=SCORE_OBV_TOPN,
        conditions=SCORE_OBV_CONDITIONS,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    _candidate(
        name="score_macd_reclaim_j5_i2",
        timing_filter=PULLBACK_TIMING,
        indicators=SCORE_MACD_INDICATORS,
        topn_features=SCORE_MACD_TOPN,
        conditions=SCORE_MACD_CONDITIONS,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    _candidate(
        name="score_adx_reclaim_j5_i2",
        timing_filter=PULLBACK_TIMING,
        indicators=SCORE_ADX_INDICATORS,
        topn_features=SCORE_ADX_TOPN,
        conditions=SCORE_ADX_CONDITIONS,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    _candidate(
        name="score_density_reclaim_j5_i2",
        timing_filter=PULLBACK_TIMING,
        indicators=SCORE_DENSITY_INDICATORS,
        topn_features=SCORE_DENSITY_TOPN,
        conditions=SCORE_DENSITY_CONDITIONS,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    _candidate(
        name="score_vwap_reclaim_j5_i2",
        timing_filter=PULLBACK_TIMING,
        indicators=SCORE_VWAP_INDICATORS,
        topn_features=SCORE_VWAP_TOPN,
        conditions=SCORE_VWAP_CONDITIONS,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    _candidate(
        name="obv_shelf_quality_j3_i2",
        timing_filter=GROWTH_TIMING,
        indicators=b2.OBV_INDICATORS,
        topn_features=OBV_SHELF_QUALITY_SCORE,
        conditions=OBV_SHELF_QUALITY_CONDITIONS,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="adx_range_quality_j3_i2",
        timing_filter=GROWTH_TIMING,
        indicators=b2.ADX_INDICATORS,
        topn_features=ADX_RANGE_QUALITY_SCORE,
        conditions=ADX_RANGE_QUALITY_CONDITIONS,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="price_action_pivot_soft_j3_i2",
        timing_filter=GROWTH_TIMING,
        indicators=b3.PRICE_ACTION_PIVOT_INDICATORS,
        topn_features=PRICE_ACTION_PIVOT_SOFT_SCORE,
        conditions=PRICE_ACTION_PIVOT_SOFT_CONDITIONS,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="donchian_flatbase_soft_j3_i2",
        timing_filter=GROWTH_TIMING,
        indicators=b2.DONCHIAN_INDICATORS,
        topn_features=b3.DONCHIAN_FLATBASE_SCORE,
        conditions=DONCHIAN_FLATBASE_SOFT_CONDITIONS,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="roc_reset_soft_j3_i2",
        timing_filter=TREND_TIMING,
        indicators=b3.ROC_RESET_INDICATORS,
        topn_features=b3.ROC_RESET_SCORE,
        conditions=ROC_RESET_SOFT_CONDITIONS,
        portfolio_num_j=3,
        portfolio_num_i=2,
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

