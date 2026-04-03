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


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "portfolio_ge2_search"


ITERATIVE_GROWTH_TIMING_FILTER = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["close"] > index_df["ma60"])
    & (index_df["ma20"] > index_df["ma60"])
    & (index_df["ret10"] > -0.01)
    & (index_df["ret20"] > -0.03)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

ITERATIVE_GROWTH_TIGHT_TIMING_FILTER = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ma120"] = index_df["close"].rolling(120, min_periods=120).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["ma20"] > index_df["ma60"])
    & (index_df["ma60"] > index_df["ma120"])
    & (index_df["ret10"] > 0.0)
    & (index_df["ret20"] > -0.01)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

ITERATIVE_GROWTH_INDICATORS = """
df["ret_1"] = df["close"].pct_change(1)
df["ret_3"] = df["close"].pct_change(3)
df["ret_5"] = df["close"].pct_change(5)
df["ret_10"] = df["close"].pct_change(10)
df["ret_20"] = df["close"].pct_change(20)
df["ret_60"] = df["close"].pct_change(60)
df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
df["ma_mid"] = df["close"].rolling(60, min_periods=60).mean()
df["ma_slow"] = df["close"].rolling(120, min_periods=120).mean()
df["vol_ma_30"] = df["volume"].rolling(30, min_periods=30).mean()
df["vol_ratio"] = (df["volume"] / df["vol_ma_30"]).replace([np.inf, -np.inf], np.nan)
df["trend_gap"] = (df["ma_fast"] / df["ma_mid"] - 1.0).replace([np.inf, -np.inf], np.nan)
candle_range = (df["high"] - df["low"]).replace(0, np.nan)
body = (df["close"] - df["open"]).abs()
df["body_pct"] = body / candle_range
df["close_pos"] = (df["close"] - df["low"]) / candle_range
df["range_pct"] = (df["high"] - df["low"]) / df["close"]
"""

ITERATIVE_GROWTH_SCORE = """
pullback = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = df["trend_gap"].clip(lower=-0.08, upper=0.20)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
range_score = df["range_pct"].clip(lower=0.0, upper=0.15)
raw_score = (
    1.1 * pullback
    + 0.9 * vol_score
    + 0.5 * trend_score
    + 0.3 * body_score
    + 0.2 * close_score
    + 0.2 * range_score
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

REVERSAL_COMPACT_PLUS_CONDITIONS = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.045)
range_ok = df["range_pct"] >= 0.07
shape_ok = (
    (df["body_pct"] >= 0.32)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.8)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.025)
stop_loss = (df["ret_1"] <= -0.04) | (df["ret_3"] <= -0.05) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

REVERSAL_HOLD6_CONDITIONS = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.045)
range_ok = df["range_pct"] >= 0.07
shape_ok = (
    (df["body_pct"] >= 0.32)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.8)

time_exit = buy_cond.shift(6)
take_profit = (df["ret_1"] >= 0.018) | (df["ret_3"] >= 0.040)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.06) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

REVERSAL_TPUP_CONDITIONS = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.045)
range_ok = df["range_pct"] >= 0.07
shape_ok = (
    (df["body_pct"] >= 0.32)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.8)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.016) | (df["ret_3"] >= 0.035)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.055) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

ITERATIVE_BASE_CONDITIONS = """
trend_ok = (
    (df["ma_fast"] > df["ma_mid"])
    & (df["ma_mid"] > df["ma_slow"])
    & (df["ret_20"] > 0.05)
    & (df["ret_60"] > 0.08)
)
pullback_ok = (df["ret_1"] <= -0.02) & (df["ret_1"] >= -0.055)
liquidity_ok = df["vol_ratio"] >= 1.15
shape_ok = (df["body_pct"] >= 0.18) & (df["close_pos"] >= 0.35) & (df["range_pct"] >= 0.03)
buy_cond = trend_ok & pullback_ok & liquidity_ok & shape_ok

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.010) | (df["ret_3"] >= 0.020)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.055) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

ITERATIVE_FASTEXIT_CONDITIONS = """
trend_ok = (
    (df["ma_fast"] > df["ma_mid"])
    & (df["ma_mid"] > df["ma_slow"])
    & (df["ret_20"] > 0.05)
    & (df["ret_60"] > 0.08)
)
pullback_ok = (df["ret_1"] <= -0.018) & (df["ret_1"] >= -0.05)
liquidity_ok = df["vol_ratio"] >= 1.10
shape_ok = (df["body_pct"] >= 0.16) & (df["close_pos"] >= 0.33) & (df["range_pct"] >= 0.025)
buy_cond = trend_ok & pullback_ok & liquidity_ok & shape_ok

time_exit = buy_cond.shift(3)
take_profit = (df["ret_1"] >= 0.008) | (df["ret_3"] >= 0.015)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.05) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

ITERATIVE_CONSERVATIVE_CONDITIONS = """
trend_ok = (
    (df["ma_fast"] > df["ma_mid"])
    & (df["ma_mid"] > df["ma_slow"])
    & (df["ret_20"] > 0.08)
    & (df["ret_60"] > 0.12)
)
pullback_ok = (df["ret_1"] <= -0.018) & (df["ret_1"] >= -0.04)
liquidity_ok = df["vol_ratio"] >= 1.20
shape_ok = (df["body_pct"] >= 0.20) & (df["close_pos"] >= 0.40) & (df["range_pct"] >= 0.03)
buy_cond = trend_ok & pullback_ok & liquidity_ok & shape_ok

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.009) | (df["ret_3"] >= 0.018)
stop_loss = (df["ret_1"] <= -0.038) | (df["ret_3"] <= -0.045) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


CANDIDATES: list[broad.Candidate] = [
    broad.Candidate(
        name="reversal_loosemom_j2_i2_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=broad.LOOSE_TIMING_FILTER,
        indicators=broad.REVERSAL_INDICATORS,
        topn_features=broad.REVERSAL_SCORE,
        conditions=REVERSAL_COMPACT_PLUS_CONDITIONS,
    ),
    broad.Candidate(
        name="reversal_loosemom_j2_i2_compact_hold6",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=broad.LOOSE_TIMING_FILTER,
        indicators=broad.REVERSAL_INDICATORS,
        topn_features=broad.REVERSAL_SCORE,
        conditions=REVERSAL_HOLD6_CONDITIONS,
    ),
    broad.Candidate(
        name="reversal_loosemom_j2_i2_compact_tpup",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=broad.LOOSE_TIMING_FILTER,
        indicators=broad.REVERSAL_INDICATORS,
        topn_features=broad.REVERSAL_SCORE,
        conditions=REVERSAL_TPUP_CONDITIONS,
    ),
    broad.Candidate(
        name="reversal_tighter_loosemom_j2_i2_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=broad.TIGHTER_LOOSE_TIMING_FILTER,
        indicators=broad.REVERSAL_INDICATORS,
        topn_features=broad.REVERSAL_SCORE,
        conditions=REVERSAL_COMPACT_PLUS_CONDITIONS,
    ),
    broad.Candidate(
        name="reversal_notiming_j2_i2_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=broad.LOOSE_TIMING_FILTER,
        indicators=broad.REVERSAL_INDICATORS,
        topn_features=broad.REVERSAL_SCORE,
        conditions=REVERSAL_COMPACT_PLUS_CONDITIONS,
    ),
    broad.Candidate(
        name="iterative_trendpullback_j5_i2_base",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=ITERATIVE_GROWTH_TIMING_FILTER,
        indicators=ITERATIVE_GROWTH_INDICATORS,
        topn_features=ITERATIVE_GROWTH_SCORE,
        conditions=ITERATIVE_BASE_CONDITIONS,
    ),
    broad.Candidate(
        name="iterative_trendpullback_j5_i2_fastexit",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=ITERATIVE_GROWTH_TIMING_FILTER,
        indicators=ITERATIVE_GROWTH_INDICATORS,
        topn_features=ITERATIVE_GROWTH_SCORE,
        conditions=ITERATIVE_FASTEXIT_CONDITIONS,
    ),
    broad.Candidate(
        name="iterative_trendpullback_j5_i2_tighttiming",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=ITERATIVE_GROWTH_TIGHT_TIMING_FILTER,
        indicators=ITERATIVE_GROWTH_INDICATORS,
        topn_features=ITERATIVE_GROWTH_SCORE,
        conditions=ITERATIVE_CONSERVATIVE_CONDITIONS,
    ),
    broad.Candidate(
        name="iterative_trendpullback_j3_i2_fastexit",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=ITERATIVE_GROWTH_TIMING_FILTER,
        indicators=ITERATIVE_GROWTH_INDICATORS,
        topn_features=ITERATIVE_GROWTH_SCORE,
        conditions=ITERATIVE_FASTEXIT_CONDITIONS,
    ),
]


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

    run_dir = OUTPUT_ROOT / time.strftime("%Y%m%d_%H%M%S")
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
            row = broad._run_candidate(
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
