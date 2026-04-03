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


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "gen1005_return_extension"


TIMING_POS_000001 = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
ret_s = index_df["close"].pct_change(10)
ret_l = index_df["close"].pct_change(20)
idx_signal = (ret_s > 0) & (ret_l > 0)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

TIMING_LOOSE_000001 = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
ret_s = index_df["close"].pct_change(10)
ret_l = index_df["close"].pct_change(20)
idx_signal = (ret_s > -0.02) & (ret_l > -0.04)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

TIMING_LOOSE_399006 = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
ret_s = index_df["close"].pct_change(10)
ret_l = index_df["close"].pct_change(20)
idx_signal = (ret_s > -0.03) & (ret_l > -0.06)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

GEN1005_INDICATORS = """
df["ret_1"] = df["close"].pct_change(1)
df["ret_3"] = df["close"].pct_change(3)
df["ret_5"] = df["close"].pct_change(5)
df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
df["std_20"] = df["close"].rolling(20, min_periods=20).std()
df["upper"] = df["ma20"] + 2.0 * df["std_20"]
df["lower"] = df["ma20"] - 2.0 * df["std_20"]
df["zscore"] = (df["close"] - df["ma20"]) / df["std_20"]
delta = df["close"].diff()
gain = delta.clip(lower=0).rolling(14, min_periods=14).mean()
loss = (-delta.clip(upper=0)).rolling(14, min_periods=14).mean()
rs = gain / loss
df["rsi_14"] = 100 - (100 / (1 + rs))
df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
price_range = (df["high"] - df["low"]).replace(0, np.nan)
df["range_pct"] = (df["high"] - df["low"]) / df["close"]
df["close_pos"] = (df["close"] - df["low"]) / price_range
prev_close = df["close"].shift(1)
df["gap"] = df["open"] / prev_close - 1.0
"""

BASE_SCORE = """
z_score = (-df["zscore"]).clip(lower=0.0, upper=4.0)
rsi_score = ((40 - df["rsi_14"]) / 40.0).clip(lower=0.0, upper=1.0)
vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.0)
close_strength = df["close_pos"].clip(lower=0.0, upper=1.0)
range_penalty = df["range_pct"].clip(lower=0.0, upper=0.20)
raw_score = (
    1.20 * z_score
    + 0.80 * rsi_score
    + 0.50 * vol_boost
    + 0.30 * close_strength
    - 0.90 * range_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

AGGRESSIVE_SCORE = """
z_score = (-df["zscore"]).clip(lower=0.0, upper=3.0)
rsi_score = ((45 - df["rsi_14"]) / 45.0).clip(lower=0.0, upper=1.0)
vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
close_strength = df["close_pos"].clip(lower=0.0, upper=1.0)
range_penalty = df["range_pct"].clip(lower=0.0, upper=0.22)
raw_score = (
    0.90 * z_score
    + 0.55 * rsi_score
    + 0.85 * vol_boost
    + 0.45 * close_strength
    - 0.45 * range_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

BASE_CONDITIONS = """
oversold = (df["close"] < df["lower"]) | (df["zscore"] < -1.2)
rsi_ok = df["rsi_14"] < 35
volume_ok = df["vol_ratio"] > 1.2
rebound_ok = df["close_pos"] > 0.6
drop_ok = (df["gap"] < -0.01) | (df["ret_1"] < -0.03)
risk_ok = df["range_pct"] < 0.12
buy_cond = oversold & rsi_ok & volume_ok & rebound_ok & drop_ok & risk_ok

take_profit = (df["close"] >= df["ma20"]) | (df["rsi_14"] > 55) | (df["ret_3"] > 0.06)
stop_loss = (df["close"] < df["lower"] * 0.97) | (df["ret_1"] < -0.07)
sell_cond = take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

LOOSE1_CURRENT_EXIT = """
oversold = (df["close"] < df["lower"] * 1.01) | (df["zscore"] < -1.0)
rsi_ok = df["rsi_14"] < 40
volume_ok = df["vol_ratio"] > 1.0
rebound_ok = df["close_pos"] > 0.55
drop_ok = (df["gap"] < -0.005) | (df["ret_1"] < -0.02)
risk_ok = df["range_pct"] < 0.15
buy_cond = oversold & rsi_ok & volume_ok & rebound_ok & drop_ok & risk_ok

take_profit = (df["close"] >= df["ma20"]) | (df["rsi_14"] > 55) | (df["ret_3"] > 0.06)
stop_loss = (df["close"] < df["lower"] * 0.97) | (df["ret_1"] < -0.07)
sell_cond = take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

LOOSE1_RELAXED_EXIT = """
oversold = (df["close"] < df["lower"] * 1.01) | (df["zscore"] < -1.0)
rsi_ok = df["rsi_14"] < 40
volume_ok = df["vol_ratio"] > 1.0
rebound_ok = df["close_pos"] > 0.55
drop_ok = (df["gap"] < -0.005) | (df["ret_1"] < -0.02)
risk_ok = df["range_pct"] < 0.15
buy_cond = oversold & rsi_ok & volume_ok & rebound_ok & drop_ok & risk_ok

time_exit = buy_cond.shift(6)
take_profit = (df["close"] >= df["ma20"] * 1.03) | (df["rsi_14"] > 60) | (df["ret_5"] > 0.08)
stop_loss = (df["close"] < df["lower"] * 0.96) | (df["ret_1"] < -0.08) | (df["ret_3"] < -0.10)
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

LOOSE2_RELAXED_EXIT = """
oversold = (df["close"] < df["lower"] * 1.02) | (df["zscore"] < -0.8)
rsi_ok = df["rsi_14"] < 45
volume_ok = df["vol_ratio"] > 0.95
rebound_ok = df["close_pos"] > 0.50
drop_ok = (df["gap"] < 0.0) | (df["ret_1"] < -0.015)
risk_ok = df["range_pct"] < 0.18
buy_cond = oversold & rsi_ok & volume_ok & rebound_ok & drop_ok & risk_ok

time_exit = buy_cond.shift(6)
take_profit = (df["close"] >= df["ma20"] * 1.03) | (df["rsi_14"] > 60) | (df["ret_5"] > 0.08)
stop_loss = (df["close"] < df["lower"] * 0.96) | (df["ret_1"] < -0.08) | (df["ret_3"] < -0.10)
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""

LOOSE2_HOLD8 = """
oversold = (df["close"] < df["lower"] * 1.02) | (df["zscore"] < -0.8)
rsi_ok = df["rsi_14"] < 45
volume_ok = df["vol_ratio"] > 0.95
rebound_ok = df["close_pos"] > 0.50
drop_ok = (df["gap"] < 0.0) | (df["ret_1"] < -0.015)
risk_ok = df["range_pct"] < 0.18
buy_cond = oversold & rsi_ok & volume_ok & rebound_ok & drop_ok & risk_ok

time_exit = buy_cond.shift(8)
take_profit = (df["close"] >= df["ma20"] * 1.05) | (df["rsi_14"] > 62) | (df["ret_5"] > 0.10)
stop_loss = (df["close"] < df["lower"] * 0.95) | (df["ret_1"] < -0.08) | (df["ret_3"] < -0.11)
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def _candidate(
    *,
    name: str,
    use_index_timing: bool,
    index_code: str,
    timing_filter: str,
    topn_features: str,
    conditions: str,
) -> broad.Candidate:
    return broad.Candidate(
        name=name,
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": use_index_timing,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code=index_code,
        timing_filter=timing_filter,
        indicators=GEN1005_INDICATORS,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[broad.Candidate] = [
    _candidate(
        name="gen1005_base_current",
        use_index_timing=True,
        index_code="000001.SH",
        timing_filter=TIMING_POS_000001,
        topn_features=BASE_SCORE,
        conditions=BASE_CONDITIONS,
    ),
    _candidate(
        name="gen1005_loose1_current_exit",
        use_index_timing=True,
        index_code="000001.SH",
        timing_filter=TIMING_POS_000001,
        topn_features=BASE_SCORE,
        conditions=LOOSE1_CURRENT_EXIT,
    ),
    _candidate(
        name="gen1005_loose1_relaxed_exit",
        use_index_timing=True,
        index_code="000001.SH",
        timing_filter=TIMING_POS_000001,
        topn_features=BASE_SCORE,
        conditions=LOOSE1_RELAXED_EXIT,
    ),
    _candidate(
        name="gen1005_loose2_relaxed_exit",
        use_index_timing=True,
        index_code="000001.SH",
        timing_filter=TIMING_POS_000001,
        topn_features=BASE_SCORE,
        conditions=LOOSE2_RELAXED_EXIT,
    ),
    _candidate(
        name="gen1005_loose2_hold8",
        use_index_timing=True,
        index_code="000001.SH",
        timing_filter=TIMING_POS_000001,
        topn_features=AGGRESSIVE_SCORE,
        conditions=LOOSE2_HOLD8,
    ),
    _candidate(
        name="gen1005_no_timing_loose1_relaxed_exit",
        use_index_timing=False,
        index_code="000001.SH",
        timing_filter=TIMING_POS_000001,
        topn_features=BASE_SCORE,
        conditions=LOOSE1_RELAXED_EXIT,
    ),
    _candidate(
        name="gen1005_no_timing_loose2_hold8",
        use_index_timing=False,
        index_code="000001.SH",
        timing_filter=TIMING_POS_000001,
        topn_features=AGGRESSIVE_SCORE,
        conditions=LOOSE2_HOLD8,
    ),
    _candidate(
        name="gen1005_loose000001_loose1_relaxed_exit",
        use_index_timing=True,
        index_code="000001.SH",
        timing_filter=TIMING_LOOSE_000001,
        topn_features=AGGRESSIVE_SCORE,
        conditions=LOOSE1_RELAXED_EXIT,
    ),
    _candidate(
        name="gen1005_loose399006_loose1_relaxed_exit",
        use_index_timing=True,
        index_code="399006.SZ",
        timing_filter=TIMING_LOOSE_399006,
        topn_features=AGGRESSIVE_SCORE,
        conditions=LOOSE1_RELAXED_EXIT,
    ),
    _candidate(
        name="gen1005_loose399006_loose2_hold8",
        use_index_timing=True,
        index_code="399006.SZ",
        timing_filter=TIMING_LOOSE_399006,
        topn_features=AGGRESSIVE_SCORE,
        conditions=LOOSE2_HOLD8,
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
