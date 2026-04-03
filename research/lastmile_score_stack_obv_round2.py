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
from research import diverse_lastmile_search_round1 as d1
from research import score_close_family_round2 as sc2


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "lastmile_score_stack_obv_round2_20230101_20251231"


SCORE_COND_SHAPECAP = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04) & (df["ma_fast_slope"] > -0.01)
drop_ok = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.050)
range_ok = df["range_pct"] >= 0.06
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["close_pos"] >= 0.58)
    & (df["lower_shadow_pct"] <= 0.20)
    & (df["upper_shadow_pct"] <= 0.22)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6) & (df["vol_ratio"] <= 2.8)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.014) | (df["ret_3"] >= 0.030)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.055) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


SCORE_COND_HIGHQUALITY = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05) & (df["ma_fast_slope"] > 0)
drop_ok = (df["ret_1"] <= -0.026) & (df["ret_1"] >= -0.048)
range_ok = df["range_pct"] >= 0.055
shape_ok = (
    (df["body_pct"] >= 0.26)
    & (df["close_pos"] >= 0.62)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.20)
    & (df["rsi_6"] <= 62)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.4) & (df["vol_ratio"] <= 2.6)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.026)
stop_loss = (df["ret_1"] <= -0.042) | (df["ret_3"] <= -0.052) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


SCORE_COND_QUICK = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.048)
range_ok = df["range_pct"] >= 0.055
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["close_pos"] >= 0.60)
    & (df["lower_shadow_pct"] <= 0.20)
    & (df["upper_shadow_pct"] <= 0.22)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.5) & (df["vol_ratio"] <= 2.8)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.010) | (df["ret_3"] >= 0.022)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


STACK_COND_MILD = """
trend_ok = (
    (df["sma_10"] > df["sma_20"])
    & (df["sma_20"] > df["sma_50"])
    & (df["ret_30"] > 0.10)
    & (df["stack_gap"] > 0.08)
)
retest_ok = (
    (df["distance_10"] >= -0.020)
    & (df["distance_10"] <= 0.010)
    & (df["distance_20"] >= -0.030)
)
quality_ok = (
    (df["vol_ratio"] >= 0.85)
    & (df["vol_ratio"] <= 1.55)
    & (df["range_pct"] <= 0.085)
    & (df["close_pos"] >= 0.52)
    & (df["body_pct"] >= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & retest_ok & quality_ok

time_exit = buy_cond.shift(6)
take_profit = (df["distance_10"] >= 0.028) | (df["ret_3"] >= 0.070)
stop_loss = (df["close"] < df["sma_20"]) | (df["ret_3"] <= -0.045) | (df["ret_5"] <= -0.055)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


STACK_COND_FAST = """
trend_ok = (
    (df["sma_10"] > df["sma_20"])
    & (df["sma_20"] > df["sma_50"])
    & (df["ret_30"] > 0.10)
    & (df["stack_gap"] > 0.08)
)
retest_ok = (
    (df["distance_10"] >= -0.018)
    & (df["distance_10"] <= 0.010)
    & (df["distance_20"] >= -0.028)
)
quality_ok = (
    (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 1.45)
    & (df["range_pct"] <= 0.080)
    & (df["close_pos"] >= 0.54)
    & (df["body_pct"] >= 0.18)
    & (df["upper_shadow_pct"] <= 0.22)
)
buy_cond = trend_ok & retest_ok & quality_ok

time_exit = buy_cond.shift(4)
take_profit = (df["distance_10"] >= 0.024) | (df["ret_3"] >= 0.060)
stop_loss = (df["close"] < df["sma_20"]) | (df["ret_3"] <= -0.042)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


STACK_COND_TRENDHOLD = """
trend_ok = (
    (df["sma_10"] > df["sma_20"])
    & (df["sma_20"] > df["sma_50"])
    & (df["sma_50"] > df["sma_120"])
    & (df["ret_30"] > 0.14)
    & (df["stack_gap"] > 0.10)
)
retest_ok = (
    (df["distance_10"] >= -0.022)
    & (df["distance_10"] <= 0.006)
    & (df["distance_20"] >= -0.030)
)
quality_ok = (
    (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 1.50)
    & (df["range_pct"] <= 0.080)
    & (df["close_pos"] >= 0.55)
    & (df["body_pct"] >= 0.18)
    & (df["upper_shadow_pct"] <= 0.22)
)
buy_cond = trend_ok & retest_ok & quality_ok

time_exit = buy_cond.shift(8)
take_profit = (df["distance_10"] >= 0.038) | (df["ret_5"] >= 0.090)
stop_loss = (df["close"] < df["sma_20"]) | (df["ret_3"] <= -0.050)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


OBV_COND_SHAPECAP = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
obv_ok = (df["obv"] > df["obv_ma20"]) & (df["obv"] >= df["obv_high_20_prev"] * 0.995)
price_ok = (
    (df["close"] > df["high_10_prev"] * 1.001)
    & (df["ret_1"] >= 0.004)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.64)
    & (df["body_pct"] >= 0.25)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.40)
)
buy_cond = trend_ok & obv_ok & price_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.080) | (df["obv"] < df["obv_ma20"])
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


OBV_COND_BASECAP = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
base_ok = (df["range_pct"].rolling(3, min_periods=3).mean().shift(1) <= 0.060)
obv_ok = (df["obv"] > df["obv_ma20"]) & (df["obv"] >= df["obv_high_20_prev"] * 0.995)
price_ok = (
    (df["close"] > df["high_10_prev"] * 1.001)
    & (df["ret_1"] >= 0.004)
    & (df["ret_1"] <= 0.050)
    & (df["close_pos"] >= 0.62)
    & (df["upper_shadow_pct"] <= 0.18)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.60)
)
buy_cond = trend_ok & base_ok.fillna(False) & obv_ok & price_ok

time_exit = buy_cond.shift(5)
take_profit = (df["ret_5"] >= 0.085) | (df["obv"] < df["obv_ma20"])
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


OBV_COND_SOFTRISK = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
base_ok = (df["range_pct"].rolling(3, min_periods=3).mean().shift(1) <= 0.065)
obv_ok = (df["obv"] > df["obv_ma20"]) & (df["obv"] >= df["obv_high_20_prev"] * 0.995)
price_ok = (
    (df["close"] > df["high_10_prev"] * 1.000)
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.045)
    & (df["close_pos"] >= 0.62)
    & (df["upper_shadow_pct"] <= 0.20)
    & (df["vol_ratio"] >= 0.90)
    & (df["vol_ratio"] <= 2.40)
)
buy_cond = trend_ok & base_ok.fillna(False) & obv_ok & price_ok

time_exit = buy_cond.shift(6)
take_profit = (df["ret_5"] >= 0.085) | (df["obv"] < df["obv_ma20"])
stop_loss = (df["close"] < df["ma10"]) | (df["ret_3"] <= -0.040)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


CANDIDATES = [
    d1._candidate(
        name="score_closepos_shapecap_j5_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=sc2.INDICATORS,
        topn_features=sc2.SCORE_CLOSEPOS,
        conditions=SCORE_COND_SHAPECAP,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    d1._candidate(
        name="score_defensive_shapecap_j5_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=sc2.INDICATORS,
        topn_features=sc2.SCORE_DEFENSIVE,
        conditions=SCORE_COND_SHAPECAP,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    d1._candidate(
        name="score_highquality_shapecap_j5_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=sc2.INDICATORS,
        topn_features=sc2.SCORE_HIGHQUALITY,
        conditions=SCORE_COND_HIGHQUALITY,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    d1._candidate(
        name="score_defensive_quick_j5_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=sc2.INDICATORS,
        topn_features=sc2.SCORE_DEFENSIVE,
        conditions=SCORE_COND_QUICK,
        portfolio_num_j=5,
        portfolio_num_i=2,
    ),
    d1._candidate(
        name="stack_resume_mild_j3_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=d1.STACK_INDICATORS,
        topn_features=d1.STACK_SCORE,
        conditions=STACK_COND_MILD,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    d1._candidate(
        name="stack_resume_fast_j3_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=d1.STACK_INDICATORS,
        topn_features=d1.STACK_SCORE,
        conditions=STACK_COND_FAST,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    d1._candidate(
        name="stack_resume_trendhold_j3_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=d1.STACK_INDICATORS,
        topn_features=d1.STACK_SCORE,
        conditions=STACK_COND_TRENDHOLD,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    d1._candidate(
        name="obv_shelf_shapecap_j3_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=b2.OBV_INDICATORS,
        topn_features=b3.OBV_TIGHT_SCORE,
        conditions=OBV_COND_SHAPECAP,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    d1._candidate(
        name="obv_shelf_basecap_j3_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=b2.OBV_INDICATORS,
        topn_features=b3.OBV_TIGHT_SCORE,
        conditions=OBV_COND_BASECAP,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    d1._candidate(
        name="obv_shelf_softrisk_j3_i2",
        timing_filter=d1.SOFT_GROWTH_TIMING,
        indicators=b2.OBV_INDICATORS,
        topn_features=b3.OBV_TIGHT_SCORE,
        conditions=OBV_COND_SOFTRISK,
        portfolio_num_j=3,
        portfolio_num_i=2,
        risk_control=b3.SOFT_DD_RISK,
    ),
]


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

    rows = []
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
            row = d1._run_candidate(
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
    summary_path = d1._write_summary(rows, run_dir)
    print(f"SUMMARY {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

