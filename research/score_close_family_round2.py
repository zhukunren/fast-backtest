from __future__ import annotations

import os
import sys
from pathlib import Path

from core.runtime_layout import get_research_runs_root

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research import distinct_style_search_batch2 as b2


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "score_close_family_round2_20230101_20251231"


LOOSE_TIMING = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (index_df["ret10"] > -0.08) & (index_df["ret20"] > -0.12)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


INDICATORS = """
df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
df["ma_mid"] = df["close"].rolling(60, min_periods=60).mean()
df["ma_slow"] = df["close"].rolling(120, min_periods=120).mean()
df["ret_1"] = df["close"].pct_change(1)
df["ret_3"] = df["close"].pct_change(3)
df["ret_5"] = df["close"].pct_change(5)
df["ret_20"] = df["close"].pct_change(20)
df["ret_60"] = df["close"].pct_change(60)
df["vol_ma_30"] = df["volume"].rolling(30, min_periods=30).mean()
df["vol_ratio"] = (df["volume"] / df["vol_ma_30"]).replace([np.inf, -np.inf], np.nan)
df["ma_fast_slope"] = df["ma_fast"] - df["ma_fast"].shift(3)
df["range_pct"] = (df["high"] - df["low"]) / df["close"]
candle_range = (df["high"] - df["low"]).replace(0, np.nan)
body = (df["close"] - df["open"]).abs()
lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
df["body_pct"] = body / candle_range
df["lower_shadow_pct"] = lower_shadow / candle_range
df["upper_shadow_pct"] = upper_shadow / candle_range
df["close_pos"] = (df["close"] - df["low"]) / candle_range
delta = df["close"].diff()
gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
rs = gain / loss
df["rsi_6"] = 100 - (100 / (1 + rs))
"""


SCORE_CLOSEPOS = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = 0.7 * drop_score + 0.6 * vol_score + 0.8 * trend_score + 0.5 * body_score + 1.0 * close_score - 0.8 * upper_penalty
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


SCORE_DEFENSIVE = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
range_penalty = df["range_pct"].clip(lower=0.0, upper=0.18)
lower_penalty = df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = 0.8 * drop_score + 0.6 * vol_score + 0.8 * trend_score + 0.4 * body_score + 0.8 * close_score - 0.3 * range_penalty - 0.2 * lower_penalty - 0.7 * upper_penalty
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


SCORE_QUALITY = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
range_score = df["range_pct"].clip(lower=0.0, upper=0.18)
lower_penalty = df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = 0.8 * drop_score + 0.7 * vol_score + 0.8 * trend_score + 0.6 * body_score + 0.5 * close_score + 0.2 * range_score - 0.3 * lower_penalty - 0.6 * upper_penalty
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


SCORE_HIGHQUALITY = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
range_score = df["range_pct"].clip(lower=0.0, upper=0.18)
rsi_reset = ((65.0 - df["rsi_6"]).clip(lower=0.0, upper=30.0)) / 30.0
lower_penalty = df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = (
    0.8 * drop_score
    + 0.6 * vol_score
    + 0.8 * trend_score
    + 0.6 * body_score
    + 0.9 * close_score
    + 0.1 * range_score
    + 0.3 * rsi_reset
    - 0.4 * lower_penalty
    - 1.0 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


COND_BASE = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.050)
range_ok = df["range_pct"] >= 0.06
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.20)
    & (df["upper_shadow_pct"] <= 0.28)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.014) | (df["ret_3"] >= 0.030)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.055) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


COND_QUICKTAKE = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.050)
range_ok = df["range_pct"] >= 0.06
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.20)
    & (df["upper_shadow_pct"] <= 0.28)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.010) | (df["ret_3"] >= 0.022)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


COND_BALANCED_EXIT = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.050)
range_ok = df["range_pct"] >= 0.06
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.20)
    & (df["upper_shadow_pct"] <= 0.28)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.026)
stop_loss = (df["ret_1"] <= -0.042) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def _candidate(
    *,
    name: str,
    topn_features: str,
    conditions: str,
) -> b2.broad.Candidate:
    return b2.broad.Candidate(
        name=name,
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": True,
            "portfolio_num_j": 5,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=LOOSE_TIMING,
        indicators=INDICATORS,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[b2.broad.Candidate] = [
    _candidate(
        name="score_closepos_base_j5_i2",
        topn_features=SCORE_CLOSEPOS,
        conditions=COND_BASE,
    ),
    _candidate(
        name="score_defensive_base_j5_i2",
        topn_features=SCORE_DEFENSIVE,
        conditions=COND_BASE,
    ),
    _candidate(
        name="score_quality_base_j5_i2",
        topn_features=SCORE_QUALITY,
        conditions=COND_BASE,
    ),
    _candidate(
        name="score_highquality_base_j5_i2",
        topn_features=SCORE_HIGHQUALITY,
        conditions=COND_BASE,
    ),
    _candidate(
        name="score_closepos_quicktake_j5_i2",
        topn_features=SCORE_CLOSEPOS,
        conditions=COND_QUICKTAKE,
    ),
    _candidate(
        name="score_quality_quicktake_j5_i2",
        topn_features=SCORE_QUALITY,
        conditions=COND_QUICKTAKE,
    ),
    _candidate(
        name="score_highquality_quicktake_j5_i2",
        topn_features=SCORE_HIGHQUALITY,
        conditions=COND_QUICKTAKE,
    ),
    _candidate(
        name="score_highquality_balanced_j5_i2",
        topn_features=SCORE_HIGHQUALITY,
        conditions=COND_BALANCED_EXIT,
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

