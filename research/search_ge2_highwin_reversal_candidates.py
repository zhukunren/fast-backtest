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


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "ge2_highwin_reversal_search"


INDEX_MOMENTUM_TIMING = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
ret_s = index_df["close"].pct_change(10)
ret_l = index_df["close"].pct_change(20)
idx_signal = (ret_s > 0) & (ret_l > 0)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

GROWTH_STRICT_TIMING = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["ma20"] > index_df["ma60"])
    & (index_df["ret10"] > -0.01)
    & (index_df["ret20"] > -0.03)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

REVERSAL_SHAPE_INDICATORS = """
df["ret_1"] = df["close"].pct_change(1)
df["ret_3"] = df["close"].pct_change(3)
df["ret_5"] = df["close"].pct_change(8)
df["vol_ma"] = df["volume"].rolling(30, min_periods=30).mean()
df["vol_ratio"] = (df["volume"] / df["vol_ma"]).replace([np.inf, -np.inf], np.nan)
df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
df["ma_fast_slope"] = df["ma_fast"] - df["ma_fast"].shift(3)
df["range_pct"] = (df["high"] - df["low"]) / df["close"]
delta = df["close"].diff()
gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
rs = gain / loss
df["rsi_6"] = 100 - (100 / (1 + rs))
candle_range = (df["high"] - df["low"]).replace(0, np.nan)
body = (df["close"] - df["open"]).abs()
lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
df["body_pct"] = body / candle_range
df["lower_shadow_pct"] = lower_shadow / candle_range
df["upper_shadow_pct"] = upper_shadow / candle_range
df["close_pos"] = (df["close"] - df["low"]) / candle_range
df["lower_shadow"] = (df[["open", "close"]].min(axis=1) - df["low"]) / df["close"]
"""

VOLATILITY_BASE_SCORE = """
rsi_score = ((60 - df["rsi_6"]) / 60.0).clip(lower=0.0, upper=1.0)
score_raw = (
    (-df["ret_1"])
    + 0.6 * (df["vol_ratio"] - 1.0)
    - 1.8 * df["range_pct"]
    + 0.1 * rsi_score
)
df["score"] = score_raw.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

EXHAUSTION_BASE_SCORE = """
rsi_score = ((60 - df["rsi_6"]) / 60.0).clip(lower=0.0, upper=1.0)
shadow_boost = df["lower_shadow"].clip(lower=0.0, upper=0.08)
score_raw = (
    (-df["ret_1"])
    + 0.6 * (df["vol_ratio"] - 1.0)
    - 1.2 * df["range_pct"]
    + 0.2 * rsi_score
    + 0.4 * shadow_boost
)
df["score"] = score_raw.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

QUALITY_SCORE = """
pullback_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
rsi_score = ((45 - df["rsi_6"]) / 45.0).clip(lower=0.0, upper=1.0)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
lower_score = df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
range_penalty = df["range_pct"].clip(lower=0.0, upper=0.15)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = (
    0.7 * pullback_score
    + 0.8 * rsi_score
    + 0.5 * vol_score
    + 0.6 * close_score
    + 0.4 * lower_score
    + 0.2 * body_score
    - 0.7 * range_penalty
    - 0.4 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

VOLATILITY_BASE_CONDITIONS = """
buy_cond = (
    (df["ret_1"] < -0.03)
    & (df["vol_ratio"] > 1.3)
    & (df["close"] > df["ma_fast"])
    & (df["ma_fast_slope"] > 0)
    & (df["range_pct"] > 0.01)
)
sell_cond = (df["ret_1"] > 0) | (df["ret_5"] > 0.04) | (df["close"] < df["ma_fast"])
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

EXHAUSTION_BASE_CONDITIONS = """
shadow_ok = df["lower_shadow"] > 0.01
rsi_ok = df["rsi_6"] < 55
buy_cond = (
    (df["ret_1"] < -0.03)
    & (df["vol_ratio"] > 1.3)
    & (df["close"] > df["ma_fast"])
    & (df["ma_fast_slope"] > 0)
    & (df["range_pct"] > 0.01)
    & (shadow_ok | rsi_ok)
)
sell_cond = (df["ret_1"] > 0) | (df["ret_5"] > 0.04) | (df["close"] < df["ma_fast"])
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

VOLATILITY_QUALITY_CONDITIONS = """
drop_ok = (df["ret_1"] < -0.025) & (df["ret_1"] > -0.055)
vol_ok = df["vol_ratio"] > 1.35
trend_ok = (df["close"] > df["ma_fast"]) & (df["ma_fast_slope"] > 0)
range_ok = (df["range_pct"] > 0.012) & (df["range_pct"] < 0.08)
rsi_ok = df["rsi_6"] < 48
shape_ok = (
    (df["close_pos"] > 0.45)
    & (df["upper_shadow_pct"] < 0.35)
    & (df["body_pct"] > 0.12)
)
buy_cond = drop_ok & vol_ok & trend_ok & range_ok & rsi_ok & shape_ok

time_exit = buy_cond.shift(3)
take_profit = (df["ret_1"] > 0.008) | (df["ret_3"] > 0.018)
stop_loss = (df["ret_1"] < -0.035) | (df["ret_3"] < -0.045) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

EXHAUSTION_QUALITY_CONDITIONS = """
shadow_ok = df["lower_shadow_pct"] > 0.04
drop_ok = (df["ret_1"] < -0.03) & (df["ret_1"] > -0.06)
vol_ok = df["vol_ratio"] > 1.35
trend_ok = (df["close"] > df["ma_fast"]) & (df["ma_fast_slope"] > 0)
range_ok = (df["range_pct"] > 0.012) & (df["range_pct"] < 0.09)
rsi_ok = df["rsi_6"] < 45
shape_ok = (
    (df["close_pos"] > 0.48)
    & (df["upper_shadow_pct"] < 0.32)
    & (df["body_pct"] < 0.80)
)
buy_cond = drop_ok & vol_ok & trend_ok & range_ok & shape_ok & (shadow_ok | rsi_ok)

time_exit = buy_cond.shift(3)
take_profit = (df["ret_1"] > 0.008) | (df["ret_3"] > 0.018)
stop_loss = (df["ret_1"] < -0.035) | (df["ret_3"] < -0.045) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def _candidate(
    *,
    name: str,
    portfolio_num_j: int,
    portfolio_num_i: int,
    index_code: str,
    timing_filter: str,
    topn_features: str,
    conditions: str,
) -> broad.Candidate:
    return broad.Candidate(
        name=name,
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": True,
            "portfolio_num_j": portfolio_num_j,
            "portfolio_num_i": portfolio_num_i,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code=index_code,
        timing_filter=timing_filter,
        indicators=REVERSAL_SHAPE_INDICATORS,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[broad.Candidate] = [
    _candidate(
        name="volatility_base_j3_i2",
        portfolio_num_j=3,
        portfolio_num_i=2,
        index_code="000001.SH",
        timing_filter=INDEX_MOMENTUM_TIMING,
        topn_features=VOLATILITY_BASE_SCORE,
        conditions=VOLATILITY_BASE_CONDITIONS,
    ),
    _candidate(
        name="volatility_base_j2_i2",
        portfolio_num_j=2,
        portfolio_num_i=2,
        index_code="000001.SH",
        timing_filter=INDEX_MOMENTUM_TIMING,
        topn_features=VOLATILITY_BASE_SCORE,
        conditions=VOLATILITY_BASE_CONDITIONS,
    ),
    _candidate(
        name="exhaustion_base_j3_i2",
        portfolio_num_j=3,
        portfolio_num_i=2,
        index_code="000001.SH",
        timing_filter=INDEX_MOMENTUM_TIMING,
        topn_features=EXHAUSTION_BASE_SCORE,
        conditions=EXHAUSTION_BASE_CONDITIONS,
    ),
    _candidate(
        name="exhaustion_base_j2_i2",
        portfolio_num_j=2,
        portfolio_num_i=2,
        index_code="000001.SH",
        timing_filter=INDEX_MOMENTUM_TIMING,
        topn_features=EXHAUSTION_BASE_SCORE,
        conditions=EXHAUSTION_BASE_CONDITIONS,
    ),
    _candidate(
        name="volatility_quality_j5_i2",
        portfolio_num_j=5,
        portfolio_num_i=2,
        index_code="399006.SZ",
        timing_filter=GROWTH_STRICT_TIMING,
        topn_features=QUALITY_SCORE,
        conditions=VOLATILITY_QUALITY_CONDITIONS,
    ),
    _candidate(
        name="volatility_quality_j3_i2",
        portfolio_num_j=3,
        portfolio_num_i=2,
        index_code="399006.SZ",
        timing_filter=GROWTH_STRICT_TIMING,
        topn_features=QUALITY_SCORE,
        conditions=VOLATILITY_QUALITY_CONDITIONS,
    ),
    _candidate(
        name="volatility_quality_j2_i2",
        portfolio_num_j=2,
        portfolio_num_i=2,
        index_code="399006.SZ",
        timing_filter=GROWTH_STRICT_TIMING,
        topn_features=QUALITY_SCORE,
        conditions=VOLATILITY_QUALITY_CONDITIONS,
    ),
    _candidate(
        name="exhaustion_quality_j5_i2",
        portfolio_num_j=5,
        portfolio_num_i=2,
        index_code="399006.SZ",
        timing_filter=GROWTH_STRICT_TIMING,
        topn_features=QUALITY_SCORE,
        conditions=EXHAUSTION_QUALITY_CONDITIONS,
    ),
    _candidate(
        name="exhaustion_quality_j3_i2",
        portfolio_num_j=3,
        portfolio_num_i=2,
        index_code="399006.SZ",
        timing_filter=GROWTH_STRICT_TIMING,
        topn_features=QUALITY_SCORE,
        conditions=EXHAUSTION_QUALITY_CONDITIONS,
    ),
    _candidate(
        name="exhaustion_quality_j2_i2",
        portfolio_num_j=2,
        portfolio_num_i=2,
        index_code="399006.SZ",
        timing_filter=GROWTH_STRICT_TIMING,
        topn_features=QUALITY_SCORE,
        conditions=EXHAUSTION_QUALITY_CONDITIONS,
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
