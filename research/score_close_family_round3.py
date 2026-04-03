from __future__ import annotations

import os
import sys
from pathlib import Path

from core.runtime_layout import get_research_runs_root

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research import distinct_style_search_batch2 as b2
from research import score_close_family_round2 as sc2


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "score_close_family_round3_20230101_20251231"


COND_FAST3 = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.050)
range_ok = df["range_pct"] >= 0.06
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.20)
    & (df["upper_shadow_pct"] <= 0.28)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6)

time_exit = buy_cond.shift(3)
take_profit = (df["ret_1"] >= 0.008) | (df["ret_3"] >= 0.018)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.048) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


COND_FAST3_MILD = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.050)
range_ok = df["range_pct"] >= 0.06
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.20)
    & (df["upper_shadow_pct"] <= 0.28)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6)

time_exit = buy_cond.shift(3)
take_profit = (df["ret_1"] >= 0.009) | (df["ret_3"] >= 0.020)
stop_loss = (df["ret_1"] <= -0.041) | (df["ret_3"] <= -0.049) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


COND_FAST4_BALANCED = """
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
take_profit = (df["ret_1"] >= 0.0095) | (df["ret_3"] >= 0.021)
stop_loss = (df["ret_1"] <= -0.041) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


COND_FAST4_SHAPE = """
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.028) & (df["ret_1"] >= -0.050)
range_ok = df["range_pct"] >= 0.06
shape_ok = (
    (df["body_pct"] >= 0.30)
    & (df["close_pos"] >= 0.45)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.55)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.009) | (df["ret_3"] >= 0.020)
stop_loss = (df["ret_1"] <= -0.040) | (df["ret_3"] <= -0.049) | (df["close"] < df["ma_fast"])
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
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=sc2.LOOSE_TIMING,
        indicators=sc2.INDICATORS,
        topn_features=topn_features,
        conditions=conditions,
    )


CANDIDATES: list[b2.broad.Candidate] = [
    _candidate(
        name="score_closepos_fast3_j3_i2",
        topn_features=sc2.SCORE_CLOSEPOS,
        conditions=COND_FAST3,
    ),
    _candidate(
        name="score_closepos_fast3shape_j3_i2",
        topn_features=sc2.SCORE_CLOSEPOS,
        conditions=COND_FAST3_MILD,
    ),
    _candidate(
        name="score_closepos_fast4shape_j3_i2",
        topn_features=sc2.SCORE_CLOSEPOS,
        conditions=COND_FAST4_SHAPE,
    ),
    _candidate(
        name="score_defensive_fast3_j3_i2",
        topn_features=sc2.SCORE_DEFENSIVE,
        conditions=COND_FAST3,
    ),
    _candidate(
        name="score_defensive_fast3shape_j3_i2",
        topn_features=sc2.SCORE_DEFENSIVE,
        conditions=COND_FAST3_MILD,
    ),
    _candidate(
        name="score_defensive_fast4balanced_j3_i2",
        topn_features=sc2.SCORE_DEFENSIVE,
        conditions=COND_FAST4_BALANCED,
    ),
    _candidate(
        name="score_highquality_fast3shape_j3_i2",
        topn_features=sc2.SCORE_HIGHQUALITY,
        conditions=COND_FAST4_SHAPE,
    ),
    _candidate(
        name="score_highquality_fast4balanced_j3_i2",
        topn_features=sc2.SCORE_HIGHQUALITY,
        conditions=COND_FAST4_BALANCED,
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

