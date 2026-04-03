from __future__ import annotations

import os
import sys
from pathlib import Path

from core.runtime_layout import get_research_runs_root

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research import distinct_style_search_batch2 as b2


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "price_density_family_20230101_20251231"


SOFT_TIMING_GROWTH = """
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


MEDIUM_TIMING_GROWTH = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma10"] = index_df["close"].rolling(10, min_periods=10).mean()
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["ma10"] > index_df["ma20"])
    & (index_df["ma20"] > index_df["ma60"])
    & (index_df["ret10"] > -0.01)
    & (index_df["ret20"] > -0.04)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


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


PRICE_DENSITY_INDICATORS = b2.COMMON_BASE + """
df["median20"] = df["close"].rolling(20, min_periods=20).median()
df["mad20"] = (df["close"] - df["median20"]).abs().rolling(20, min_periods=20).mean()
df["density20"] = df["mad20"] / df["median20"]
df["high_15_prev"] = df["high"].shift(1).rolling(15, min_periods=15).max()
df["low_15_prev"] = df["low"].shift(1).rolling(15, min_periods=15).min()
df["base_width15"] = df["high_15_prev"] / df["low_15_prev"] - 1.0
df["dist_high_15"] = df["close"] / df["high_15_prev"] - 1.0
"""


PRICE_DENSITY_SCORE_BASE = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
density_score = (0.032 - df["density20"]).clip(lower=0.0, upper=0.032) / 0.032
break_score = df["dist_high_15"].clip(lower=-0.05, upper=0.15)
raw_score = (
    0.8 * trend_score
    + 0.8 * density_score
    + 1.0 * break_score
    + 0.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


PRICE_DENSITY_SCORE_EXPANSION = """
trend_score = df["ret_60"].clip(lower=-0.10, upper=1.00)
density_score = (0.034 - df["density20"]).clip(lower=0.0, upper=0.034) / 0.034
break_score = df["dist_high_15"].clip(lower=-0.05, upper=0.18)
range_score = df["range_pct"].clip(lower=0.0, upper=0.08)
volume_score = (df["vol_ratio"] - 0.8).clip(lower=-0.4, upper=2.5)
raw_score = (
    0.7 * trend_score
    + 0.7 * density_score
    + 1.1 * break_score
    + 0.4 * range_score
    + 0.4 * volume_score
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


PRICE_DENSITY_CONDITIONS_BASE = """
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


PRICE_DENSITY_CONDITIONS_HOLD8 = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.08) & (df["ret_60"] > 0.15)
base_ok = (
    (df["density20"].shift(1) <= 0.026)
    & (df["base_width15"].shift(1) >= 0.03)
    & (df["base_width15"].shift(1) <= 0.13)
)
break_ok = (
    (df["close"] > df["high_15_prev"] * 1.000)
    & (df["ret_1"] >= 0.003)
    & (df["ret_1"] <= 0.055)
    & (df["close_pos"] >= 0.62)
    & (df["upper_shadow_pct"] <= 0.22)
    & (df["vol_ratio"] >= 0.85)
    & (df["vol_ratio"] <= 2.40)
)
buy_cond = trend_ok & base_ok.fillna(False) & break_ok

time_exit = buy_cond.shift(8)
take_profit = (df["ret_5"] >= 0.095) | (df["close"] / df["median20"] - 1.0 >= 0.100)
stop_loss = (df["close"] < df["ma20"]) | (df["density20"] >= 0.050) | (df["ret_3"] <= -0.050)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


PRICE_DENSITY_CONDITIONS_HOLD10 = """
trend_ok = (df["ma20"] > df["ma60"]) & (df["ret_20"] > 0.06) & (df["ret_60"] > 0.12)
base_ok = (
    (df["density20"].shift(1) <= 0.028)
    & (df["base_width15"].shift(1) >= 0.025)
    & (df["base_width15"].shift(1) <= 0.15)
)
break_ok = (
    (df["close"] > df["high_15_prev"] * 0.998)
    & (df["ret_1"] >= 0.002)
    & (df["ret_1"] <= 0.060)
    & (df["close_pos"] >= 0.58)
    & (df["upper_shadow_pct"] <= 0.24)
    & (df["vol_ratio"] >= 0.80)
    & (df["vol_ratio"] <= 2.80)
)
buy_cond = trend_ok & base_ok.fillna(False) & break_ok

time_exit = buy_cond.shift(10)
take_profit = (df["ret_5"] >= 0.105) | (df["close"] / df["median20"] - 1.0 >= 0.110)
stop_loss = (df["close"] < df["ma20"]) | (df["density20"] >= 0.055) | (df["ret_3"] <= -0.055)
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def _candidate(
    *,
    name: str,
    timing_filter: str,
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
            "use_board_timing": True,
            "portfolio_num_j": portfolio_num_j,
            "portfolio_num_i": portfolio_num_i,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=timing_filter,
        indicators=PRICE_DENSITY_INDICATORS,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[b2.broad.Candidate] = [
    _candidate(
        name="price_density_escape_base_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        topn_features=PRICE_DENSITY_SCORE_BASE,
        conditions=PRICE_DENSITY_CONDITIONS_BASE,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="price_density_escape_hold8_j3_i2",
        timing_filter=STRICT_TIMING_GROWTH,
        topn_features=PRICE_DENSITY_SCORE_BASE,
        conditions=PRICE_DENSITY_CONDITIONS_HOLD8,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="price_density_escape_hold10_j3_i2",
        timing_filter=MEDIUM_TIMING_GROWTH,
        topn_features=PRICE_DENSITY_SCORE_EXPANSION,
        conditions=PRICE_DENSITY_CONDITIONS_HOLD10,
        portfolio_num_j=3,
        portfolio_num_i=2,
    ),
    _candidate(
        name="price_density_escape_hold8_j6_i1",
        timing_filter=STRICT_TIMING_GROWTH,
        topn_features=PRICE_DENSITY_SCORE_BASE,
        conditions=PRICE_DENSITY_CONDITIONS_HOLD8,
        portfolio_num_j=6,
        portfolio_num_i=1,
    ),
    _candidate(
        name="price_density_escape_hold10_j6_i1",
        timing_filter=MEDIUM_TIMING_GROWTH,
        topn_features=PRICE_DENSITY_SCORE_EXPANSION,
        conditions=PRICE_DENSITY_CONDITIONS_HOLD10,
        portfolio_num_j=6,
        portfolio_num_i=1,
    ),
    _candidate(
        name="price_density_escape_soft_j2_i3",
        timing_filter=SOFT_TIMING_GROWTH,
        topn_features=PRICE_DENSITY_SCORE_EXPANSION,
        conditions=PRICE_DENSITY_CONDITIONS_HOLD10,
        portfolio_num_j=2,
        portfolio_num_i=3,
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

