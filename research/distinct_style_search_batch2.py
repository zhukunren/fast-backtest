from __future__ import annotations

import csv
import sys
import time
from pathlib import Path

from core.runtime_layout import get_research_runs_root

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research import search_broad_template_candidates as broad


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "distinct_style_batch2_20230101_20251231"


COMMON_TIMING_GROWTH = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma10"] = index_df["close"].rolling(10, min_periods=10).mean()
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["ma10"] > index_df["ma20"])
    & (index_df["ma20"] > index_df["ma60"])
    & (index_df["ret10"] > -0.02)
    & (index_df["ret20"] > -0.05)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


COMMON_TIMING_TREND = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["ma20"] > index_df["ma60"])
    & (index_df["ret10"] > -0.03)
    & (index_df["ret20"] > -0.05)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


COMMON_BASE = """
df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
df["ret_1"] = df["close"].pct_change(1)
df["ret_3"] = df["close"].pct_change(3)
df["ret_5"] = df["close"].pct_change(5)
df["ret_20"] = df["close"].pct_change(20)
df["ret_60"] = df["close"].pct_change(60)
df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
candle_range = (df["high"] - df["low"]).replace(0, np.nan)
body = (df["close"] - df["open"]).abs()
lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
df["body_pct"] = body / candle_range
df["lower_shadow_pct"] = lower_shadow / candle_range
df["upper_shadow_pct"] = upper_shadow / candle_range
df["close_pos"] = (df["close"] - df["low"]) / candle_range
df["range_pct"] = (df["high"] - df["low"]) / df["close"]
"""


EMA_RIBBON_INDICATORS = COMMON_BASE + """
df["ema10"] = df["close"].ewm(span=10, adjust=False).mean()
df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
df["ribbon_gap"] = df["ema10"] / df["ema20"] - 1.0
df["dist_ema20"] = df["close"] / df["ema20"] - 1.0
df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
"""

EMA_RIBBON_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
pivot_score = (-df["dist_ema20"]).clip(lower=0.0, upper=0.08)
break_score = (df["close"] / df["high_5_prev"] - 1.0).clip(lower=-0.04, upper=0.10)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
raw_score = 1.0 * trend_score + 0.8 * pivot_score + 0.8 * break_score + 0.4 * close_score
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

EMA_RIBBON_CONDITIONS = """
trend_ok = (
    (df["ema10"] > df["ema20"])
    & (df["ema20"] > df["ema50"])
    & (df["ema50"] > df["ma120"])
    & (df["ret_60"] > 0.12)
)
setup_ok = (
    (df["dist_ema20"].shift(1) >= -0.045)
    & (df["dist_ema20"].shift(1) <= 0.005)
    & (df["ret_3"].shift(1) >= -0.06)
)
confirm_ok = (
    (df["close"] > df["high_5_prev"] * 1.001)
    & (df["ret_1"] >= 0.008)
    & (df["close_pos"] >= 0.62)
    & (df["vol_ratio"] >= 0.9)
    & (df["vol_ratio"] <= 2.8)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_5"] >= 0.080) | (df["close"] >= df["ema10"] * 1.08)
stop_loss = (df["close"] < df["ema20"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


DONCHIAN_INDICATORS = COMMON_BASE + """
df["high_10_prev"] = df["high"].shift(1).rolling(10, min_periods=10).max()
df["high_20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
df["low_10_prev"] = df["low"].shift(1).rolling(10, min_periods=10).min()
df["base_width_10"] = df["high_10_prev"] / df["low_10_prev"] - 1.0
df["dist_high_20"] = df["close"] / df["high_20_prev"] - 1.0
"""

DONCHIAN_SCORE = """
break_score = (df["close"] / df["high_10_prev"] - 1.0).clip(lower=-0.04, upper=0.12)
compression_score = (0.12 - df["base_width_10"]).clip(lower=0.0, upper=0.12) / 0.12
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
volume_score = (df["vol_ratio"] - 0.8).clip(lower=-0.5, upper=3.0)
raw_score = 1.0 * break_score + 0.9 * compression_score + 0.8 * trend_score + 0.5 * volume_score
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

DONCHIAN_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.18)
base_ok = (
    (df["dist_high_20"] >= -0.07)
    & (df["base_width_10"] >= 0.02)
    & (df["base_width_10"] <= 0.11)
)
breakout_ok = (
    (df["close"] > df["high_10_prev"] * 1.002)
    & (df["ret_1"] >= 0.010)
    & (df["ret_1"] <= 0.075)
    & (df["close_pos"] >= 0.70)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 1.05)
)
buy_cond = trend_ok & base_ok & breakout_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_5"] >= 0.090) | (df["close"] >= df["ma10"] * 1.10)
stop_loss = (df["close"] < df["ma10"]) | (df["ret_1"] <= -0.050)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


KELTNER_INDICATORS = COMMON_BASE + """
df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
tr1 = df["high"] - df["low"]
tr2 = (df["high"] - df["close"].shift(1)).abs()
tr3 = (df["low"] - df["close"].shift(1)).abs()
df["tr"] = np.maximum.reduce([tr1.fillna(0).to_numpy(), tr2.fillna(0).to_numpy(), tr3.fillna(0).to_numpy()])
df["tr"] = pd.Series(df["tr"], index=df.index)
df["atr20"] = df["tr"].rolling(20, min_periods=20).mean()
df["k_upper"] = df["ema20"] + 1.5 * df["atr20"]
df["k_lower"] = df["ema20"] - 1.5 * df["atr20"]
df["dist_mid"] = df["close"] / df["ema20"] - 1.0
"""

KELTNER_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
reset_score = (-df["dist_mid"]).clip(lower=0.0, upper=0.08)
reclaim_score = (df["close"] / df["ema20"] - 1.0).clip(lower=-0.03, upper=0.08)
volume_score = (df["vol_ratio"] - 0.8).clip(lower=-0.5, upper=3.0)
raw_score = 1.0 * trend_score + 0.8 * reset_score + 0.8 * reclaim_score + 0.4 * volume_score
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

KELTNER_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
setup_ok = (
    (df["dist_mid"].shift(1) >= -0.05)
    & (df["dist_mid"].shift(1) <= -0.005)
    & (df["close"].shift(1) >= df["k_lower"].shift(1))
)
confirm_ok = (
    (df["close"] > df["ema20"])
    & (df["ret_1"] >= 0.006)
    & (df["close_pos"] >= 0.58)
    & (df["vol_ratio"] >= 0.9)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.070) | (df["close"] >= df["k_upper"] * 0.995)
stop_loss = (df["close"] < df["ema20"] - 0.8 * df["atr20"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


MACD_INDICATORS = COMMON_BASE + """
df["ema12"] = df["close"].ewm(span=12, adjust=False).mean()
df["ema26"] = df["close"].ewm(span=26, adjust=False).mean()
df["dif"] = df["ema12"] - df["ema26"]
df["dea"] = df["dif"].ewm(span=9, adjust=False).mean()
df["hist"] = df["dif"] - df["dea"]
df["hist_delta"] = df["hist"] - df["hist"].shift(1)
"""

MACD_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
macd_score = df["hist"].clip(lower=-0.03, upper=0.08) + 0.5 * df["hist_delta"].clip(lower=-0.03, upper=0.05)
reclaim_score = (df["dif"] - df["dea"]).clip(lower=-0.03, upper=0.06)
volume_score = (df["vol_ratio"] - 0.8).clip(lower=-0.5, upper=3.0)
raw_score = 0.9 * trend_score + 1.0 * macd_score + 0.7 * reclaim_score + 0.3 * volume_score
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

MACD_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > 0.10)
signal_ok = (
    (df["dif"] > df["dea"])
    & (df["hist"] > 0)
    & (df["hist_delta"] > 0)
    & ((df["dif"].shift(1) <= 0) | (df["dea"].shift(1) <= 0) | (df["hist"].shift(1) <= 0))
)
price_ok = (df["close"] > df["ma20"]) & (df["close_pos"] >= 0.55) & (df["vol_ratio"] >= 0.9)
buy_cond = trend_ok & signal_ok & price_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_5"] >= 0.080) | (df["hist"] < df["hist"].shift(1) * 0.7)
stop_loss = (df["close"] < df["ma20"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


CCI_INDICATORS = COMMON_BASE + """
df["tp"] = (df["high"] + df["low"] + df["close"]) / 3.0
df["tp_ma20"] = df["tp"].rolling(20, min_periods=20).mean()
df["tp_md20"] = (df["tp"] - df["tp_ma20"]).abs().rolling(20, min_periods=20).mean()
df["cci20"] = (df["tp"] - df["tp_ma20"]) / (0.015 * df["tp_md20"])
"""

CCI_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
cci_score = (df["cci20"] / 100.0).clip(lower=-2.0, upper=3.0)
reclaim_score = (df["cci20"] - df["cci20"].shift(1)).clip(lower=-80.0, upper=120.0) / 100.0
raw_score = 0.8 * trend_score + 0.9 * cci_score + 0.7 * reclaim_score + 0.3 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

CCI_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.05) & (df["ret_60"] > 0.10)
reclaim_ok = (
    (df["cci20"] > -100)
    & (df["cci20"].shift(1) <= -100)
    & (df["cci20"] <= 120)
    & (df["close"] > df["ma20"])
)
shape_ok = (df["close_pos"] >= 0.55) & (df["upper_shadow_pct"] <= 0.25) & (df["vol_ratio"] >= 0.8)
buy_cond = trend_ok & reclaim_ok & shape_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.070) | (df["cci20"] >= 180)
stop_loss = (df["close"] < df["ma20"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


MFI_INDICATORS = COMMON_BASE + """
typical = (df["high"] + df["low"] + df["close"]) / 3.0
money_flow = typical * df["volume"]
positive_flow = money_flow.where(typical > typical.shift(1), 0.0)
negative_flow = money_flow.where(typical < typical.shift(1), 0.0)
pmf = positive_flow.rolling(14, min_periods=14).sum()
nmf = negative_flow.rolling(14, min_periods=14).sum()
money_ratio = pmf / nmf.replace(0, np.nan)
df["mfi14"] = 100 - (100 / (1 + money_ratio))
df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
"""

MFI_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
mfi_score = ((df["mfi14"] - 45.0) / 25.0).clip(lower=-1.0, upper=2.0)
pressure_score = (df["mfi14"] - df["mfi14"].shift(3)).clip(lower=-15.0, upper=25.0) / 20.0
raw_score = 0.8 * trend_score + 0.8 * mfi_score + 0.8 * pressure_score + 0.4 * (df["close_pos"].clip(lower=0.0, upper=1.0))
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

MFI_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.07) & (df["ret_60"] > 0.12)
pressure_ok = (
    (df["mfi14"] >= 45)
    & (df["mfi14"] <= 75)
    & (df["mfi14"] > df["mfi14"].shift(3))
)
break_ok = (
    (df["close"] > df["high_5_prev"] * 1.001)
    & (df["ret_1"] >= 0.006)
    & (df["close_pos"] >= 0.60)
    & (df["vol_ratio"] >= 0.9)
)
buy_cond = trend_ok & pressure_ok & break_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.070) | (df["mfi14"] >= 82)
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


OBV_INDICATORS = COMMON_BASE + """
direction = np.sign(df["close"].diff()).fillna(0.0)
df["obv"] = (direction * df["volume"]).fillna(0.0).cumsum()
df["obv_ma20"] = df["obv"].rolling(20, min_periods=20).mean()
df["obv_high_20_prev"] = df["obv"].shift(1).rolling(20, min_periods=20).max()
df["high_10_prev"] = df["high"].shift(1).rolling(10, min_periods=10).max()
"""

OBV_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
obv_score = (df["obv"] / df["obv_high_20_prev"] - 1.0).clip(lower=-0.10, upper=0.20)
break_score = (df["close"] / df["high_10_prev"] - 1.0).clip(lower=-0.04, upper=0.10)
raw_score = 0.8 * trend_score + 1.0 * obv_score + 0.8 * break_score + 0.3 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

OBV_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
obv_ok = (df["obv"] > df["obv_ma20"]) & (df["obv"] >= df["obv_high_20_prev"] * 0.995)
price_ok = (
    (df["close"] > df["high_10_prev"] * 1.001)
    & (df["ret_1"] >= 0.006)
    & (df["close_pos"] >= 0.62)
    & (df["vol_ratio"] >= 0.9)
)
buy_cond = trend_ok & obv_ok & price_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_5"] >= 0.080) | (df["obv"] < df["obv_ma20"])
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


RSI_INDICATORS = COMMON_BASE + """
delta = df["close"].diff()
gain = delta.clip(lower=0).rolling(14, min_periods=14).mean()
loss = (-delta.clip(upper=0)).rolling(14, min_periods=14).mean()
rs = gain / loss.replace(0, np.nan)
df["rsi14"] = 100 - (100 / (1 + rs))
df["dist_ma20"] = df["close"] / df["ma20"] - 1.0
"""

RSI_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
rsi_score = ((df["rsi14"] - 45.0) / 20.0).clip(lower=-1.0, upper=2.0)
pullback_score = (-df["dist_ma20"]).clip(lower=0.0, upper=0.08)
raw_score = 0.8 * trend_score + 0.8 * rsi_score + 0.8 * pullback_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

RSI_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.06) & (df["ret_60"] > 0.12)
setup_ok = (
    (df["dist_ma20"].shift(1) >= -0.05)
    & (df["dist_ma20"].shift(1) <= -0.005)
    & (df["rsi14"].shift(1) >= 45)
    & (df["rsi14"].shift(1) <= 62)
)
confirm_ok = (
    (df["ret_1"] >= 0.004)
    & (df["close"] > df["ma20"])
    & (df["close_pos"] >= 0.58)
    & (df["vol_ratio"] >= 0.8)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.070) | (df["rsi14"] >= 72)
stop_loss = (df["close"] < df["ma20"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


VWAP_INDICATORS = COMMON_BASE + """
turnover = (df["close"] * df["volume"]).rolling(20, min_periods=20).sum()
volume_sum = df["volume"].rolling(20, min_periods=20).sum()
df["vwap20"] = turnover / volume_sum.replace(0, np.nan)
df["vwap_dev"] = df["close"] / df["vwap20"] - 1.0
"""

VWAP_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
reclaim_score = (df["vwap_dev"] - df["vwap_dev"].shift(1)).clip(lower=-0.05, upper=0.10)
pullback_score = (-df["vwap_dev"].shift(1)).clip(lower=0.0, upper=0.08)
raw_score = 0.8 * trend_score + 0.9 * reclaim_score + 0.8 * pullback_score + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

VWAP_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.07) & (df["ret_60"] > 0.12)
setup_ok = (df["vwap_dev"].shift(1) >= -0.05) & (df["vwap_dev"].shift(1) <= -0.003)
confirm_ok = (
    (df["close"] > df["vwap20"])
    & (df["ret_1"] >= 0.005)
    & (df["close_pos"] >= 0.58)
    & (df["vol_ratio"] >= 0.9)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.070) | (df["vwap_dev"] >= 0.06)
stop_loss = (df["close"] < df["vwap20"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


ADX_INDICATORS = COMMON_BASE + """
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
df["high_5_prev"] = df["high"].shift(1).rolling(5, min_periods=5).max()
"""

ADX_SCORE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
adx_score = (df["adx14"] / 25.0).clip(lower=0.0, upper=2.0)
di_score = ((df["plus_di"] - df["minus_di"]) / 20.0).clip(lower=-1.0, upper=3.0)
break_score = (df["close"] / df["high_5_prev"] - 1.0).clip(lower=-0.04, upper=0.10)
raw_score = 0.8 * trend_score + 0.8 * adx_score + 0.8 * di_score + 0.6 * break_score
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

ADX_CONDITIONS = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
adx_ok = (
    (df["adx14"] >= 18)
    & (df["adx14"] <= 40)
    & (df["adx14"] > df["adx14"].shift(3))
    & (df["plus_di"] > df["minus_di"])
)
price_ok = (
    (df["close"] > df["high_5_prev"] * 1.001)
    & (df["ret_1"] >= 0.006)
    & (df["close_pos"] >= 0.58)
    & (df["vol_ratio"] >= 0.9)
)
buy_cond = trend_ok & adx_ok & price_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_5"] >= 0.080) | (df["adx14"] < df["adx14"].shift(1))
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.045)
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
) -> broad.Candidate:
    return broad.Candidate(
        name=name,
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=timing_filter,
        indicators=indicators,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[broad.Candidate] = [
    _candidate(
        name="ema_ribbon_pivot_drive_j3_i2",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=EMA_RIBBON_INDICATORS,
        topn_features=EMA_RIBBON_SCORE,
        conditions=EMA_RIBBON_CONDITIONS,
    ),
    _candidate(
        name="donchian_squeeze_pop_j3_i2",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=DONCHIAN_INDICATORS,
        topn_features=DONCHIAN_SCORE,
        conditions=DONCHIAN_CONDITIONS,
    ),
    _candidate(
        name="keltner_trend_reset_j3_i2",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=KELTNER_INDICATORS,
        topn_features=KELTNER_SCORE,
        conditions=KELTNER_CONDITIONS,
    ),
    _candidate(
        name="macd_zero_reclaim_j3_i2",
        timing_filter=COMMON_TIMING_TREND,
        indicators=MACD_INDICATORS,
        topn_features=MACD_SCORE,
        conditions=MACD_CONDITIONS,
    ),
    _candidate(
        name="cci_swing_reclaim_j3_i2",
        timing_filter=COMMON_TIMING_TREND,
        indicators=CCI_INDICATORS,
        topn_features=CCI_SCORE,
        conditions=CCI_CONDITIONS,
    ),
    _candidate(
        name="mfi_pressure_release_j3_i2",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=MFI_INDICATORS,
        topn_features=MFI_SCORE,
        conditions=MFI_CONDITIONS,
    ),
    _candidate(
        name="obv_shelf_break_j3_i2",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=OBV_INDICATORS,
        topn_features=OBV_SCORE,
        conditions=OBV_CONDITIONS,
    ),
    _candidate(
        name="rsi_bull_retest_j3_i2",
        timing_filter=COMMON_TIMING_TREND,
        indicators=RSI_INDICATORS,
        topn_features=RSI_SCORE,
        conditions=RSI_CONDITIONS,
    ),
    _candidate(
        name="vwap_band_reclaim_j3_i2",
        timing_filter=COMMON_TIMING_TREND,
        indicators=VWAP_INDICATORS,
        topn_features=VWAP_SCORE,
        conditions=VWAP_CONDITIONS,
    ),
    _candidate(
        name="adx_range_expand_j3_i2",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=ADX_INDICATORS,
        topn_features=ADX_SCORE,
        conditions=ADX_CONDITIONS,
    ),
]


def _run_candidate(
    candidate: broad.Candidate,
    *,
    cfg,
    execution_policy,
    stock_code_list: tuple[str, ...],
    price_cache: broad.SharedPriceFrameCache,
    strategy_dir: Path,
) -> dict[str, object]:
    module, src = broad._build_module(candidate)
    (strategy_dir / f"{candidate.name}.py").write_text(src, encoding="utf-8")
    spec, risk_cfg = broad.get_strategy_runtime_specs(module=module)
    runtime_cache = broad.create_runtime_cache()
    broad.clear_runtime_cache(runtime_cache=runtime_cache)
    broad.clear_timing_cache()
    started = time.perf_counter()
    result = broad.run_portfolio_backtest_result(
        str(cfg.backtest.start_time),
        str(cfg.backtest.end_time),
        trade_func=module.trade_function,
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        price_cache=price_cache,
        stock_code_list=stock_code_list,
        strategy=module,
    )
    duration = time.perf_counter() - started
    cum_return = None if result.final_net_value is None else float(result.final_net_value - 1.0)
    max_drawdown = None if result.max_drawdown is None else float(result.max_drawdown)
    trade_count = int(result.actual_segment_trade_count or 0)
    win_rate = float(result.actual_segment_win_rate or 0.0)
    return {
        "name": candidate.name,
        "duration_sec": round(duration, 3),
        "cum_return": cum_return,
        "max_drawdown": max_drawdown,
        "win_rate": win_rate,
        "trade_count": trade_count,
        "pass_win": int(win_rate > 0.55),
        "pass_drawdown": int(max_drawdown is not None and max_drawdown <= 0.20),
        "pass_return": int(cum_return is not None and cum_return > 1.0),
        "pass_all": int(
            (cum_return is not None and cum_return > 1.0)
            and (max_drawdown is not None and max_drawdown <= 0.20)
            and (win_rate > 0.55)
        ),
    }


def _write_summary(rows: list[dict[str, object]], output_dir: Path) -> Path:
    path = output_dir / "summary.csv"
    fieldnames = [
        "name",
        "duration_sec",
        "cum_return",
        "max_drawdown",
        "win_rate",
        "trade_count",
        "pass_win",
        "pass_drawdown",
        "pass_return",
        "pass_all",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})
    return path


def main() -> int:
    cfg = broad.get_config()
    broad.validate_config(cfg)
    execution_policy = broad.get_execution_policy(cfg)
    stock_code_list = tuple(broad.resolve_backtest_stock_codes(cfg=cfg))
    start_time = str(cfg.backtest.start_time)
    end_time = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    start_read, end_read = broad.compute_trade_date_offset(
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

    run_dir = OUTPUT_ROOT
    strategy_dir = run_dir / "strategies"
    strategy_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, object]] = []
    price_cache = broad.SharedPriceFrameCache.from_mysql(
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
            row = _run_candidate(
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
    summary_path = _write_summary(rows, run_dir)
    print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

