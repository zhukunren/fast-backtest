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


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "score_close_family_timing_round4_20230101_20251231"


TIMING_LOWVOL_399006 = """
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


TIMING_BAND_399006 = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma18"] = index_df["close"].rolling(18, min_periods=18).mean()
index_df["std18"] = index_df["close"].rolling(18, min_periods=18).std()
upper = index_df["ma18"] + 1.5 * index_df["std18"]
idx_signal = (index_df["close"] > index_df["ma18"]) & (index_df["close"] > upper.shift(1))
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


def _candidate(
    *,
    name: str,
    index_code: str,
    timing_filter: str,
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
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code=index_code,
        timing_filter=timing_filter,
        indicators=sc2.INDICATORS,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[b2.broad.Candidate] = [
    _candidate(
        name="score_closepos_growth399006_j3_i2",
        index_code="399006.SZ",
        timing_filter=b2.COMMON_TIMING_GROWTH,
        topn_features=sc2.SCORE_CLOSEPOS,
        conditions=sc2.COND_BASE,
    ),
    _candidate(
        name="score_defensive_growth399006_j3_i2",
        index_code="399006.SZ",
        timing_filter=b2.COMMON_TIMING_GROWTH,
        topn_features=sc2.SCORE_DEFENSIVE,
        conditions=sc2.COND_BASE,
    ),
    _candidate(
        name="score_highquality_growth399006_j3_i2",
        index_code="399006.SZ",
        timing_filter=b3.STRICT_TIMING_GROWTH,
        topn_features=sc2.SCORE_HIGHQUALITY,
        conditions=sc2.COND_BALANCED_EXIT,
    ),
    _candidate(
        name="score_closepos_lowvol399006_j3_i2",
        index_code="399006.SZ",
        timing_filter=TIMING_LOWVOL_399006,
        topn_features=sc2.SCORE_CLOSEPOS,
        conditions=sc2.COND_QUICKTAKE,
    ),
    _candidate(
        name="score_defensive_band399006_j3_i2",
        index_code="399006.SZ",
        timing_filter=TIMING_BAND_399006,
        topn_features=sc2.SCORE_DEFENSIVE,
        conditions=sc2.COND_QUICKTAKE,
    ),
    _candidate(
        name="score_highquality_growth300_j3_i2",
        index_code="000300.SH",
        timing_filter=b2.COMMON_TIMING_GROWTH,
        topn_features=sc2.SCORE_HIGHQUALITY,
        conditions=sc2.COND_BALANCED_EXIT,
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

