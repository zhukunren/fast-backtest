from __future__ import annotations

import csv
import os
import sys
import time
from pathlib import Path

from core.runtime_layout import get_research_runs_root

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research import distinct_style_search_batch2 as b2
from research import distinct_style_search_batch3 as b3
from research import score_close_family_round2 as sc2


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "diverse_lastmile_search_round1_20230101_20251231"


NO_TIMING = """
index_df["time_ok"] = True
"""


SOFT_GROWTH_TIMING = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma10"] = index_df["close"].rolling(10, min_periods=10).mean()
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["ma10"] > index_df["ma20"])
    & (index_df["ma20"] > index_df["ma60"])
    & (index_df["ret10"] > -0.03)
    & (index_df["ret20"] > -0.06)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


SOFT_TREND_TIMING = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["close"] > index_df["ma60"] * 0.985)
    & (index_df["ma20"] > index_df["ma60"])
    & (index_df["ret10"] > -0.025)
    & (index_df["ret20"] > -0.05)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


STACK_INDICATORS = """
df["sma_10"] = df["close"].rolling(10, min_periods=10).mean()
df["sma_20"] = df["close"].rolling(20, min_periods=20).mean()
df["sma_50"] = df["close"].rolling(50, min_periods=50).mean()
df["sma_120"] = df["close"].rolling(120, min_periods=120).mean()
df["stack_gap"] = (df["sma_10"] / df["sma_20"] - 1.0) + (df["sma_20"] / df["sma_50"] - 1.0)
df["distance_10"] = df["close"] / df["sma_10"] - 1.0
df["distance_20"] = df["close"] / df["sma_20"] - 1.0
df["ret_1"] = df["close"].pct_change(1)
df["ret_3"] = df["close"].pct_change(3)
df["ret_5"] = df["close"].pct_change(5)
df["ret_30"] = df["close"].pct_change(30)
df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
df["vol_ratio"] = (df["volume"] / df["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)
candle_range = (df["high"] - df["low"]).replace(0, np.nan)
body = (df["close"] - df["open"]).abs()
upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
df["body_pct"] = body / candle_range
df["upper_shadow_pct"] = upper_shadow / candle_range
df["close_pos"] = (df["close"] - df["low"]) / candle_range
df["range_pct"] = candle_range / df["close"]
"""


STACK_SCORE = """
stack_score = df["stack_gap"].clip(lower=-0.08, upper=0.28)
retest_score = (-df["distance_10"].abs()).clip(lower=-0.05, upper=0.0)
trend_score = df["ret_30"].clip(lower=-0.08, upper=0.40)
support_score = (-df["distance_20"].abs()).clip(lower=-0.05, upper=0.0)
quality_score = (
    0.5 * df["close_pos"].clip(lower=0.0, upper=1.0)
    + 0.3 * df["body_pct"].clip(lower=0.0, upper=1.0)
    - 0.6 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
)
raw_score = 0.9 * stack_score + 0.8 * retest_score + 0.7 * trend_score + 0.5 * support_score + 0.5 * quality_score
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


STACK_COND_BALANCED = """
trend_ok = (
    (df["sma_10"] > df["sma_20"])
    & (df["sma_20"] > df["sma_50"])
    & (df["sma_50"] > df["sma_120"])
    & (df["ret_30"] > 0.12)
    & (df["stack_gap"] > 0.10)
)
retest_ok = (
    (df["distance_10"] >= -0.018)
    & (df["distance_10"] <= 0.004)
    & (df["distance_20"] >= -0.030)
)
quality_ok = (
    (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 1.50)
    & (df["range_pct"] <= 0.080)
    & (df["close_pos"] >= 0.56)
    & (df["body_pct"] >= 0.20)
    & (df["upper_shadow_pct"] <= 0.22)
)
buy_cond = trend_ok & retest_ok & quality_ok

time_exit = buy_cond.shift(5)
take_profit = (df["distance_10"] >= 0.032) | (df["ret_3"] >= 0.080)
stop_loss = (df["close"] < df["sma_20"]) | (df["ret_3"] <= -0.050) | (df["ret_5"] <= -0.060)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


STACK_COND_RETEST = """
trend_ok = (
    (df["sma_10"] > df["sma_20"])
    & (df["sma_20"] > df["sma_50"])
    & (df["ret_30"] > 0.15)
    & (df["stack_gap"] > 0.12)
)
retest_ok = (
    (df["distance_10"] >= -0.030)
    & (df["distance_10"] <= -0.004)
    & (df["distance_20"] >= -0.035)
)
quality_ok = (
    (df["vol_ratio"] >= 1.00)
    & (df["vol_ratio"] <= 1.65)
    & (df["range_pct"] <= 0.085)
    & (df["close_pos"] >= 0.52)
    & (df["body_pct"] >= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & retest_ok & quality_ok

time_exit = buy_cond.shift(8)
take_profit = (df["distance_10"] >= 0.040) | (df["ret_5"] >= 0.100)
stop_loss = (df["close"] < df["sma_20"]) | (df["ret_3"] <= -0.055)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


SCORE_COND_RECOVERY = """
trend_ok = (
    (df["ma_fast"] > df["ma_mid"])
    & (df["ma_mid"] > df["ma_slow"])
    & (df["ret_60"] > 0.08)
    & (df["ma_fast_slope"] > 0)
)
drop_ok = (df["ret_1"] <= -0.022) & (df["ret_1"] >= -0.045)
range_ok = (df["range_pct"] >= 0.045) & (df["range_pct"] <= 0.110)
shape_ok = (
    (df["body_pct"] >= 0.30)
    & (df["close_pos"] >= 0.72)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["lower_shadow_pct"] <= 0.18)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.4) & (df["vol_ratio"] <= 3.0)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.010) | (df["ret_3"] >= 0.022)
stop_loss = (df["ret_1"] <= -0.038) | (df["ret_3"] <= -0.048) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


SCORE_COND_HIGHQUALITY = """
trend_ok = (
    (df["ma_fast"] > df["ma_mid"])
    & (df["ma_mid"] > df["ma_slow"])
    & (df["ret_60"] > 0.10)
    & (df["ma_fast_slope"] > 0)
)
drop_ok = (df["ret_1"] <= -0.020) & (df["ret_1"] >= -0.042)
range_ok = (df["range_pct"] >= 0.040) & (df["range_pct"] <= 0.095)
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["close_pos"] >= 0.78)
    & (df["upper_shadow_pct"] <= 0.14)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["rsi_6"] <= 60)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.2) & (df["vol_ratio"] <= 2.2)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.028)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


OBV_COND_QUALITY = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.10) & (df["ret_60"] > 0.18)
base_ok = (df["range_pct"].rolling(3, min_periods=3).mean().shift(1) <= 0.050)
obv_ok = (df["obv"] > df["obv_ma20"]) & (df["obv"] >= df["obv_high_20_prev"] * 0.995)
break_ok = (
    (df["close"] > df["high_10_prev"] * 1.001)
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.035)
    & (df["close_pos"] >= 0.70)
    & (df["body_pct"] >= 0.30)
    & (df["upper_shadow_pct"] <= 0.12)
    & (df["vol_ratio"] >= 0.95)
    & (df["vol_ratio"] <= 2.20)
)
buy_cond = trend_ok & base_ok.fillna(False) & obv_ok & break_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_3"] >= 0.070) | (df["obv"] < df["obv"].shift(1))
stop_loss = (df["close"] < df["ma20"]) | (df["ret_1"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


OBV_COND_TRENDHOLD = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.18)
base_ok = (df["range_pct"].rolling(3, min_periods=3).mean().shift(1) <= 0.055)
obv_ok = (df["obv"] > df["obv_ma20"]) & (df["obv"] >= df["obv_high_20_prev"] * 0.995)
break_ok = (
    (df["close"] > df["high_10_prev"] * 1.000)
    & (df["ret_1"] >= 0.002)
    & (df["ret_1"] <= 0.040)
    & (df["close_pos"] >= 0.66)
    & (df["upper_shadow_pct"] <= 0.16)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.40)
)
buy_cond = trend_ok & base_ok.fillna(False) & obv_ok & break_ok

time_exit = buy_cond.shift(8)
take_profit = (df["ret_5"] >= 0.100) | (df["obv"] < df["obv_ma20"])
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


PRICE_DENSITY_COND_RELAXED = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.04) & (df["ret_60"] > 0.10)
base_ok = (
    (df["density20"].shift(1) <= 0.032)
    & (df["base_width15"].shift(1) >= 0.020)
    & (df["base_width15"].shift(1) <= 0.18)
)
break_ok = (
    (df["close"] > df["high_15_prev"] * 0.996)
    & (df["ret_1"] >= 0.001)
    & (df["ret_1"] <= 0.065)
    & (df["close_pos"] >= 0.55)
    & (df["upper_shadow_pct"] <= 0.26)
    & (df["vol_ratio"] >= 0.75)
    & (df["vol_ratio"] <= 3.20)
)
buy_cond = trend_ok & base_ok.fillna(False) & break_ok

time_exit = buy_cond.shift(12)
take_profit = (df["ret_5"] >= 0.120) | (df["close"] / df["median20"] - 1.0 >= 0.130)
stop_loss = (df["close"] < df["ma20"]) | (df["density20"] >= 0.060) | (df["ret_3"] <= -0.060)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


PRICE_DENSITY_COND_NOTIMING = """
trend_ok = (df["ma20"] > df["ma60"] * 0.99) & (df["ret_20"] > 0.02) & (df["ret_60"] > 0.06)
base_ok = (
    (df["density20"].shift(1) <= 0.034)
    & (df["base_width15"].shift(1) >= 0.018)
    & (df["base_width15"].shift(1) <= 0.20)
)
break_ok = (
    (df["close"] > df["high_15_prev"] * 0.994)
    & (df["ret_1"] >= 0.000)
    & (df["ret_1"] <= 0.070)
    & (df["close_pos"] >= 0.52)
    & (df["upper_shadow_pct"] <= 0.28)
    & (df["vol_ratio"] >= 0.70)
    & (df["vol_ratio"] <= 3.50)
)
buy_cond = trend_ok & base_ok.fillna(False) & break_ok

time_exit = buy_cond.shift(15)
take_profit = (df["ret_5"] >= 0.140) | (df["close"] / df["median20"] - 1.0 >= 0.150)
stop_loss = (df["close"] < df["ma20"] * 0.985) | (df["ret_3"] <= -0.065)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


STOCH_COND_FOLLOW = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.04) & (df["ret_60"] > 0.08)
setup_ok = (
    (df["dist_ma20"].shift(1) >= -0.050)
    & (df["dist_ma20"].shift(1) <= 0.005)
    & (df["k_val"].shift(1) >= 30)
    & (df["k_val"].shift(1) <= 70)
    & (df["d_val"].shift(1) >= 30)
    & (df["d_val"].shift(1) <= 65)
)
confirm_ok = (
    (df["k_val"] > df["d_val"])
    & (df["j_val"] >= 50)
    & (df["j_val"] <= 115)
    & (df["close"] > df["ma20"] * 0.995)
    & (df["ret_1"] >= 0.002)
    & (df["ret_1"] <= 0.050)
    & (df["close_pos"] >= 0.56)
    & (df["vol_ratio"] >= 0.75)
    & (df["vol_ratio"] <= 2.00)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(8)
take_profit = (df["j_val"] >= 95) | (df["ret_5"] >= 0.100)
stop_loss = (df["close"] < df["ma20"]) | (df["k_val"] < df["d_val"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


WILLIAMS_COND_FOLLOW = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.04) & (df["ret_60"] > 0.08)
setup_ok = (
    (df["dist_ma20"].shift(1) >= -0.060)
    & (df["dist_ma20"].shift(1) <= -0.002)
    & (df["wr14"].shift(1) >= -90)
    & (df["wr14"].shift(1) <= -40)
)
confirm_ok = (
    (df["wr14"] >= -40)
    & (df["wr14"] > df["wr14"].shift(1))
    & (df["close"] > df["ma20"] * 0.995)
    & (df["ret_1"] >= 0.002)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.58)
    & (df["vol_ratio"] >= 0.75)
    & (df["vol_ratio"] <= 2.00)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(8)
take_profit = (df["wr14"] >= -5) | (df["ret_5"] >= 0.100)
stop_loss = (df["close"] < df["ma20"]) | (df["wr14"] < df["wr14"].shift(1) - 20.0) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


ROC_COND_FOLLOW = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_60"] > 0.10)
setup_ok = (
    (df["dist_ma20"].shift(1) >= -0.050)
    & (df["dist_ma20"].shift(1) <= 0.005)
    & (df["roc10"].shift(1) >= 0.02)
    & (df["roc10"].shift(1) <= 0.18)
)
confirm_ok = (
    (df["roc10"] > df["roc10"].shift(1))
    & (df["close"] > df["high_5_prev"] * 0.998)
    & (df["ret_1"] >= 0.002)
    & (df["ret_1"] <= 0.050)
    & (df["close_pos"] >= 0.60)
    & (df["vol_ratio"] >= 0.80)
    & (df["vol_ratio"] <= 2.20)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(8)
take_profit = (df["roc10_delta"] < 0) | (df["ret_5"] >= 0.100)
stop_loss = (df["close"] < df["ma20"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


VWAP_COND_FOLLOW = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.05) & (df["ret_60"] > 0.10)
setup_ok = (
    (df["vwap_dev"].shift(1) >= -0.035)
    & (df["vwap_dev"].shift(1) <= 0.005)
    & (df["vwap20"] > df["vwap20"].shift(3))
)
confirm_ok = (
    (df["close"] > df["vwap20"] * 0.998)
    & (df["close"] > df["ma10"] * 0.995)
    & (df["ret_1"] >= 0.002)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.58)
    & (df["vol_ratio"] >= 0.75)
    & (df["vol_ratio"] <= 1.90)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(8)
take_profit = (df["vwap_dev"] >= 0.080) | (df["ret_5"] >= 0.100)
stop_loss = (df["close"] < df["vwap20"]) | (df["ret_3"] <= -0.045)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


PRICE_ACTION_COND_SWING = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > 0.12) & (df["ma_gap"] > 0.015)
setup_ok = (
    (df["ret_3"].shift(1) >= -0.070)
    & (df["ret_3"].shift(1) <= 0.010)
    & (df["dist_ma10"].shift(1) >= -0.035)
    & (df["dist_ma10"].shift(1) <= 0.010)
)
trigger_ok = (
    (df["close"] > df["high_5_prev"] * 0.999)
    & (df["ret_1"] >= 0.002)
    & (df["ret_1"] <= 0.060)
    & (df["body_pct"] >= 0.35)
    & (df["close_pos"] >= 0.65)
    & (df["upper_shadow_pct"] <= 0.20)
    & (df["vol_ratio"] >= 0.80)
    & (df["vol_ratio"] <= 2.40)
)
buy_cond = trend_ok & setup_ok.fillna(False) & trigger_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_3"] >= 0.090) | (df["close"] >= df["ma10"] * 1.08)
stop_loss = (df["close"] < df["ma20"]) | (df["ret_1"] <= -0.050)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


MFI_COND_FOLLOW = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.05) & (df["ret_60"] > 0.10)
setup_ok = (
    (df["mfi14"].shift(1) >= 46)
    & (df["mfi14"].shift(1) <= 70)
    & (df["mfi14"].shift(1) > df["mfi14"].shift(3))
)
confirm_ok = (
    (df["close"] > df["high_5_prev"] * 0.998)
    & (df["ret_1"] >= 0.002)
    & (df["ret_1"] <= 0.050)
    & (df["close_pos"] >= 0.58)
    & (df["upper_shadow_pct"] <= 0.20)
    & (df["vol_ratio"] >= 0.75)
    & (df["vol_ratio"] <= 2.20)
)
buy_cond = trend_ok & setup_ok.fillna(False) & confirm_ok

time_exit = buy_cond.shift(8)
take_profit = (df["mfi14"] >= 82) | (df["ret_5"] >= 0.090)
stop_loss = (df["close"] < df["ma20"]) | (df["mfi14"] < df["mfi14"].shift(1) - 10.0) | (df["ret_3"] <= -0.045)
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
    use_index_timing: bool = True,
    risk_control: dict | None = None,
) -> b2.broad.Candidate:
    return b2.broad.Candidate(
        name=name,
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": use_index_timing,
            "use_board_timing": False,
            "portfolio_num_j": portfolio_num_j,
            "portfolio_num_i": portfolio_num_i,
            "risk_control": risk_control or {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=timing_filter,
        indicators=indicators,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[b2.broad.Candidate] = [
    _candidate(
        name="score_defensive_recovery_j5_i2",
        timing_filter=SOFT_GROWTH_TIMING,
        indicators=sc2.INDICATORS,
        topn_features=sc2.SCORE_DEFENSIVE,
        conditions=SCORE_COND_RECOVERY,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    _candidate(
        name="score_highquality_reset_j5_i2",
        timing_filter=SOFT_GROWTH_TIMING,
        indicators=sc2.INDICATORS,
        topn_features=sc2.SCORE_HIGHQUALITY,
        conditions=SCORE_COND_HIGHQUALITY,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    _candidate(
        name="obv_shelf_quality_j3_i2",
        timing_filter=SOFT_GROWTH_TIMING,
        indicators=b2.OBV_INDICATORS,
        topn_features=b3.OBV_TIGHT_SCORE,
        conditions=OBV_COND_QUALITY,
        portfolio_num_j=3,
        portfolio_num_i=2,
        risk_control=b3.SOFT_DD_RISK,
    ),
    _candidate(
        name="obv_shelf_trendhold_j3_i2",
        timing_filter=SOFT_GROWTH_TIMING,
        indicators=b2.OBV_INDICATORS,
        topn_features=b3.OBV_TIGHT_SCORE,
        conditions=OBV_COND_TRENDHOLD,
        portfolio_num_j=3,
        portfolio_num_i=2,
        risk_control=b3.SOFT_DD_RISK,
    ),
    _candidate(
        name="stack_resume_balanced_j3_i2",
        timing_filter=SOFT_GROWTH_TIMING,
        indicators=STACK_INDICATORS,
        topn_features=STACK_SCORE,
        conditions=STACK_COND_BALANCED,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="stack_resume_retest_hold_j3_i2",
        timing_filter=SOFT_GROWTH_TIMING,
        indicators=STACK_INDICATORS,
        topn_features=STACK_SCORE,
        conditions=STACK_COND_RETEST,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="price_density_relaxed_hold12_j3_i2",
        timing_filter=SOFT_GROWTH_TIMING,
        indicators=b3.PRICE_DENSITY_INDICATORS,
        topn_features=b3.PRICE_DENSITY_SCORE,
        conditions=PRICE_DENSITY_COND_RELAXED,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="price_density_relaxed_notiming_j3_i2",
        timing_filter=NO_TIMING,
        indicators=b3.PRICE_DENSITY_INDICATORS,
        topn_features=b3.PRICE_DENSITY_SCORE,
        conditions=PRICE_DENSITY_COND_NOTIMING,
        portfolio_num_j=3,
        portfolio_num_i=2,
        use_index_timing=False,
    ),
    _candidate(
        name="stoch_reset_follow_j3_i2",
        timing_filter=SOFT_TREND_TIMING,
        indicators=b3.STOCH_RESET_INDICATORS,
        topn_features=b3.STOCH_RESET_SCORE,
        conditions=STOCH_COND_FOLLOW,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="williams_reset_follow_j3_i2",
        timing_filter=SOFT_TREND_TIMING,
        indicators=b3.WILLIAMS_RESET_INDICATORS,
        topn_features=b3.WILLIAMS_RESET_SCORE,
        conditions=WILLIAMS_COND_FOLLOW,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="roc_reset_follow_j3_i2",
        timing_filter=SOFT_TREND_TIMING,
        indicators=b3.ROC_RESET_INDICATORS,
        topn_features=b3.ROC_RESET_SCORE,
        conditions=ROC_COND_FOLLOW,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="vwap_support_follow_j3_i2",
        timing_filter=SOFT_TREND_TIMING,
        indicators=b2.VWAP_INDICATORS,
        topn_features=b3.VWAP_SUPPORT_PUSH_SCORE,
        conditions=VWAP_COND_FOLLOW,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="price_action_pivot_swing_j3_i2",
        timing_filter=SOFT_TREND_TIMING,
        indicators=b3.PRICE_ACTION_PIVOT_INDICATORS,
        topn_features=b3.PRICE_ACTION_PIVOT_SCORE,
        conditions=PRICE_ACTION_COND_SWING,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="mfi_cool_follow_j3_i2",
        timing_filter=SOFT_TREND_TIMING,
        indicators=b2.MFI_INDICATORS,
        topn_features=b3.MFI_COOL_SCORE,
        conditions=MFI_COND_FOLLOW,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
]


def _run_candidate(
    candidate: b2.broad.Candidate,
    *,
    cfg,
    execution_policy,
    stock_code_list: tuple[str, ...],
    price_cache: b2.broad.SharedPriceFrameCache,
    strategy_dir: Path,
) -> dict[str, object]:
    module, src = b2.broad._build_module(candidate)
    (strategy_dir / f"{candidate.name}.py").write_text(src, encoding="utf-8")
    spec, risk_cfg = b2.broad.get_strategy_runtime_specs(module=module)
    runtime_cache = b2.broad.create_runtime_cache()
    b2.broad.clear_runtime_cache(runtime_cache=runtime_cache)
    b2.broad.clear_timing_cache()
    started = time.perf_counter()
    result = b2.broad.run_portfolio_backtest_result(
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
    win_rate = float(result.actual_segment_win_rate or 0.0)
    trade_count = int(result.actual_segment_trade_count or 0)
    slots = int(candidate.meta_updates["portfolio_num_j"]) * int(candidate.meta_updates["portfolio_num_i"])
    return {
        "name": candidate.name,
        "duration_sec": round(duration, 3),
        "cum_return": cum_return,
        "max_drawdown": max_drawdown,
        "win_rate": win_rate,
        "trade_count": trade_count,
        "slots": slots,
        "pass_win": int(win_rate > 0.55),
        "pass_drawdown": int(max_drawdown is not None and max_drawdown <= 0.20),
        "pass_return": int(cum_return is not None and cum_return > 1.0),
        "pass_all": int(
            (cum_return is not None and cum_return > 1.0)
            and (max_drawdown is not None and max_drawdown <= 0.20)
            and (win_rate > 0.55)
            and (slots >= 6)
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
        "slots",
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
    run_dir = OUTPUT_ROOT
    run_dir.mkdir(parents=True, exist_ok=True)
    env_dirs = {
        "DATA_ROOT": run_dir,
        "SIGNAL_DATA_DIR": run_dir / "signal_data",
        "STOCK_DATA_DIR": run_dir / "stock_data",
        "TRADE_DATA_DIR": run_dir / "trade_data",
        "RETURN_DATE_DIR": run_dir / "return_date",
        "RETURN_DATE_WITH_RETURNS_DIR": run_dir / "return_date_with_returns",
        "NET_VALUE_UNIQUE_DATE_DIR": run_dir / "net_value_unique_date",
    }
    for key, path in env_dirs.items():
        path.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(path)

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
            float(item["max_drawdown"]) if item["max_drawdown"] is not None else 999.0,
            -(float(item["win_rate"]) if item["win_rate"] is not None else -1e9),
        )
    )
    summary_path = _write_summary(rows, run_dir)
    print(f"SUMMARY {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

