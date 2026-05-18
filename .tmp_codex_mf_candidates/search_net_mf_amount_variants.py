from __future__ import annotations

import csv
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("FAST_PIPELINE", "1")
os.environ.setdefault("RUN_QUIET", "1")
os.environ.setdefault("PLOT_NET_VALUE", "0")
os.environ.setdefault("COMPUTE_METRICS", "0")
os.environ.setdefault("BUILD_TOPN_TRADE_SEGMENTS_REPORT", "0")
os.environ.setdefault("DATA_MANIFEST_WRITE", "0")
os.environ.setdefault("CLEAR_OUTPUTS", "0")
os.environ.setdefault("CLEAR_ALL_TABLES", "0")

from research import search_broad_template_candidates as broad


OUTPUT_ROOT = ROOT / ".tmp_codex_mf_candidates" / "runs" / time.strftime("%Y%m%d_%H%M%S")

COMMON_META = {
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}

TIMING_BROAD = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (index_df["ret10"] > -0.08) & (index_df["ret20"] > -0.12)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

TIMING_UPTREND = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma10"] = index_df["close"].rolling(10, min_periods=10).mean()
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ret10"] = index_df["close"].pct_change(10)
idx_signal = (index_df["ma10"] > index_df["ma20"]) & (index_df["close"] > index_df["ma60"] * 0.96) & (index_df["ret10"] > -0.04)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

INDICATORS = """
for col in ("open", "high", "low", "close", "volume", "amount", "net_mf_amount"):
    if col not in df.columns:
        raise ValueError(f"策略缺少必要字段: {col}")
    df[col] = pd.to_numeric(df[col], errors="coerce")

prev_close = pd.to_numeric(df["pre_close"], errors="coerce") if "pre_close" in df.columns else df["close"].shift(1)
if "pct_chg" in df.columns:
    df["pct_chg_used"] = pd.to_numeric(df["pct_chg"], errors="coerce")
else:
    df["pct_chg_used"] = (df["close"] / prev_close - 1.0) * 100.0
df["pct_chg_used"] = df["pct_chg_used"].replace([np.inf, -np.inf], np.nan)

amount_wan = (df["amount"] / 10.0).mask(df["amount"] == 0.0)
df["net_mf_rate"] = (df["net_mf_amount"] / amount_wan * 100.0).replace([np.inf, -np.inf], np.nan)
df["mf_abs_share"] = (df["net_mf_amount"] / amount_wan).replace([np.inf, -np.inf], np.nan)
df["mf_pos"] = (df["net_mf_amount"] > 0.0).astype(float)
df["mf_pos_3"] = df["mf_pos"].rolling(3, min_periods=3).sum()
df["mf_pos_5"] = df["mf_pos"].rolling(5, min_periods=5).sum()
df["mf_ma2"] = df["net_mf_amount"].rolling(2, min_periods=2).mean()
df["mf_ma3"] = df["net_mf_amount"].rolling(3, min_periods=3).mean()
df["mf_ma5"] = df["net_mf_amount"].rolling(5, min_periods=5).mean()
df["mf_ma10"] = df["net_mf_amount"].rolling(10, min_periods=10).mean()
df["rate_ma2"] = df["net_mf_rate"].rolling(2, min_periods=2).mean()
df["rate_ma3"] = df["net_mf_rate"].rolling(3, min_periods=3).mean()
df["rate_ma5"] = df["net_mf_rate"].rolling(5, min_periods=5).mean()
df["rate_ma10"] = df["net_mf_rate"].rolling(10, min_periods=10).mean()
pos_mf = df["net_mf_amount"].where(df["net_mf_amount"] > 0.0)
pos_rate = df["net_mf_rate"].where(df["net_mf_rate"] > 0.0)
df["mf_max20_prev"] = pos_mf.shift(1).rolling(20, min_periods=20).max()
df["rate_max20_prev"] = pos_rate.shift(1).rolling(20, min_periods=20).max()
df["mf_vs20"] = (df["net_mf_amount"] / df["mf_max20_prev"]).replace([np.inf, -np.inf], np.nan)
df["rate_vs20"] = (df["net_mf_rate"] / df["rate_max20_prev"]).replace([np.inf, -np.inf], np.nan)
df["mf_accel"] = df["mf_ma3"] - df["mf_ma10"]
df["mf_surge"] = df["net_mf_rate"] - df["rate_ma5"]

df["ret_1"] = df["close"].pct_change(1)
df["ret_2"] = df["close"].pct_change(2)
df["ret_3"] = df["close"].pct_change(3)
df["ret_5"] = df["close"].pct_change(5)
df["ret_10"] = df["close"].pct_change(10)
df["ret_20"] = df["close"].pct_change(20)
df["ret_60"] = df["close"].pct_change(60)
df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
df["low10_prev"] = df["low"].shift(1).rolling(10, min_periods=10).min()
df["high10_prev"] = df["high"].shift(1).rolling(10, min_periods=10).max()
df["high20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
df["dev20"] = df["close"] / df["ma20"] - 1.0
df["trend_gap"] = df["ma20"] / df["ma60"] - 1.0

df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
df["vol_ma30"] = df["volume"].rolling(30, min_periods=30).mean()
df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
df["vol_ratio30"] = (df["volume"] / df["vol_ma30"]).replace([np.inf, -np.inf], np.nan)
df["amount_ma20"] = df["amount"].rolling(20, min_periods=20).mean()

candle_range = (df["high"] - df["low"]).replace(0, np.nan)
df["range_pct"] = ((df["high"] - df["low"]) / df["close"]).replace([np.inf, -np.inf], np.nan)
df["close_pos"] = ((df["close"] - df["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
df["body_pct"] = ((df["close"] - df["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
df["body_abs"] = ((df["close"] - df["open"]).abs() / candle_range).replace([np.inf, -np.inf], np.nan)
lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
df["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
df["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
"""

SCORE_FLOW = """
flow = (
    0.0014 * df["net_mf_amount"].clip(lower=-5000.0, upper=40000.0)
    + 0.30 * df["net_mf_rate"].clip(lower=-10.0, upper=40.0)
    + 0.55 * df["rate_ma3"].clip(lower=-5.0, upper=25.0)
    + 0.75 * df["mf_vs20"].clip(lower=0.0, upper=3.5)
    + 1.50 * df["mf_abs_share"].clip(lower=-0.08, upper=0.32)
)
trend = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.08, upper=0.22)
shape = (
    0.60 * df["close_pos"].clip(lower=0.0, upper=1.0)
    + 0.25 * df["body_pct"].clip(lower=-1.0, upper=1.0)
    - 0.65 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
)
raw_score = flow + 0.55 * trend + 0.20 * df["ret_5"].clip(lower=-0.12, upper=0.25) + shape
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

SCORE_ACCUM = """
flow = (
    0.0010 * df["mf_ma3"].clip(lower=-4000.0, upper=30000.0)
    + 0.0012 * df["net_mf_amount"].clip(lower=-4000.0, upper=35000.0)
    + 0.45 * df["rate_ma3"].clip(lower=-5.0, upper=25.0)
    + 0.90 * df["mf_accel"].clip(lower=-5000.0, upper=25000.0) / 10000.0
)
pull = (-df["dev20"]).clip(lower=-0.04, upper=0.08)
raw_score = flow + 0.80 * pull + 0.55 * df["close_pos"].clip(lower=0.0, upper=1.0) - 0.35 * df["ret_20"].clip(lower=-0.2, upper=0.5)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


def cond_flow_rotation(hold: int, ret20_hi: float, ret5_hi: float, min_mf: float, min_rate: float, tag: str) -> str:
    return f"""
mid_trend = (df["ma20"] > df["ma60"]) & (df["ret_60"] > -0.05) & (df["ret_20"] < {ret20_hi})
flow_present = (df["net_mf_amount"] > {min_mf}) & (df["net_mf_rate"] > {min_rate}) & (df["mf_abs_share"] > 0.04)
flow_quality = (
    ((df["net_mf_amount"] >= {min_mf * 2.4}) & (df["net_mf_rate"] >= {min_rate * 1.8}))
    | ((df["mf_ma3"] > 1000.0) & (df["rate_ma3"] > 3.0) & (df["mf_surge"] > 1.0))
)
price_quality = (
    (df["close"] > df["ma20"] * 0.98)
    & (df["ret_5"] > -0.08)
    & (df["ret_5"] < {ret5_hi})
    & (df["ret_1"] > -0.012)
    & (df["ret_1"] < 0.070)
    & (df["close_pos"] >= 0.55)
    & (df["body_pct"] > -0.20)
    & (df["upper_shadow_pct"] <= 0.36)
    & (df["vol_ratio"] >= 0.50)
    & (df["vol_ratio"] <= 3.60)
    & (df["amount_ma20"] > 8000.0)
)
buy_cond = mid_trend & flow_present & flow_quality & price_quality
timed_exit = buy_cond.shift({hold})
flow_exit = (df["net_mf_rate"] < -12.0) & (df["rate_ma3"] < -3.0) & (df["close"] < df["ma10"])
price_exit = (
    (df["ret_1"] <= -0.070)
    | (df["ret_5"] <= -0.115)
    | ((df["ret_10"] >= 0.080) & (df["close"] < df["ma10"]))
    | ((df["close"] < df["ma20"] * 0.945) & (df["ret_3"] < -0.035))
)
sell_cond = timed_exit | flow_exit | price_exit
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def cond_absorb_repair(hold: int, min_mf: float, max_ret5: float, tag: str) -> str:
    return f"""
trend_base = (df["ma20"] > df["ma60"] * 0.98) & (df["ret_60"] > -0.08)
pullback = (
    (df["ret_5"] >= -0.10)
    & (df["ret_5"] <= {max_ret5})
    & (df["ret_20"] >= -0.08)
    & (df["ret_20"] <= 0.22)
    & (df["dev20"] >= -0.08)
    & (df["dev20"] <= 0.04)
)
absorb = (
    (df["net_mf_amount"] >= {min_mf})
    & (df["net_mf_rate"] >= 5.0)
    & (df["mf_ma3"] >= 500.0)
    & (df["rate_ma3"] >= 1.5)
    & (df["mf_pos_5"] >= 3.0)
)
repair_bar = (
    (df["ret_1"] >= -0.018)
    & (df["ret_1"] <= 0.055)
    & (df["close"] >= df["ma20"] * 0.96)
    & (df["close_pos"] >= 0.62)
    & (df["lower_shadow_pct"] >= 0.04)
    & (df["upper_shadow_pct"] <= 0.30)
    & (df["vol_ratio"] >= 0.70)
    & (df["vol_ratio"] <= 2.80)
    & (df["amount_ma20"] > 8000.0)
)
buy_cond = trend_base & pullback & absorb & repair_bar
timed_exit = buy_cond.shift({hold})
fail_exit = (df["ret_3"] <= -0.055) | ((df["close"] < df["ma20"] * 0.94) & (df["net_mf_rate"] < 0.0))
take_exit = (df["ret_10"] >= 0.15) | ((df["ret_5"] >= 0.10) & (df["close"] < df["ma5"]))
sell_cond = timed_exit | fail_exit | take_exit
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def cond_accumulation_breakout(hold: int, min_mf3: float, tag: str) -> str:
    return f"""
base = (
    (df["ma20"] > df["ma60"])
    & (df["ret_20"] >= -0.03)
    & (df["ret_20"] <= 0.20)
    & (df["ret_60"] > -0.03)
)
flow = (
    (df["mf_ma3"] >= {min_mf3})
    & (df["rate_ma3"] >= 3.0)
    & (df["mf_pos_5"] >= 4.0)
    & (df["mf_accel"] > 0.0)
    & (df["net_mf_amount"] > 1500.0)
)
reclaim = (
    (df["close"] >= df["high10_prev"] * 0.985)
    & (df["close"] >= df["ma10"])
    & (df["close"] <= df["high20_prev"] * 1.06)
    & (df["ret_1"] >= -0.005)
    & (df["ret_1"] <= 0.075)
    & (df["close_pos"] >= 0.58)
    & (df["upper_shadow_pct"] <= 0.34)
    & (df["vol_ratio30"] >= 0.90)
    & (df["vol_ratio30"] <= 3.10)
    & (df["amount_ma20"] > 8000.0)
)
buy_cond = base & flow & reclaim
timed_exit = buy_cond.shift({hold})
fail_exit = (df["ret_3"] <= -0.050) | ((df["close"] < df["ma20"] * 0.955) & (df["rate_ma3"] < 0.0))
take_exit = (df["ret_10"] >= 0.13) | ((df["ret_5"] >= 0.085) & (df["close"] < df["ma10"]))
sell_cond = timed_exit | fail_exit | take_exit
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def cond_divergence_reversal(hold: int, min_rate: float, tag: str) -> str:
    return f"""
trend_floor = (df["ma20"] > df["ma60"] * 0.95) & (df["ret_60"] > -0.18)
washed = (
    (df["ret_3"] <= 0.015)
    & (df["ret_5"] >= -0.13)
    & (df["ret_5"] <= 0.03)
    & (df["ret_20"] >= -0.18)
    & (df["ret_20"] <= 0.08)
    & (df["close"] <= df["ma20"] * 1.035)
)
flow_diverge = (
    (df["net_mf_amount"] >= 1800.0)
    & (df["net_mf_rate"] >= {min_rate})
    & (df["mf_ma2"] > 0.0)
    & (df["rate_ma2"] > 1.0)
    & (df["mf_abs_share"] > 0.045)
)
turn_bar = (
    (df["ret_1"] >= -0.025)
    & (df["ret_1"] <= 0.055)
    & (df["close_pos"] >= 0.58)
    & (df["lower_shadow_pct"] >= 0.06)
    & (df["upper_shadow_pct"] <= 0.32)
    & (df["vol_ratio"] >= 0.75)
    & (df["vol_ratio"] <= 2.75)
    & (df["amount_ma20"] > 8000.0)
)
buy_cond = trend_floor & washed & flow_diverge & turn_bar
timed_exit = buy_cond.shift({hold})
fail_exit = (df["ret_3"] <= -0.060) | ((df["close"] < df["low10_prev"] * 0.98) & (df["net_mf_rate"] < 0.0))
take_exit = (df["ret_5"] >= 0.095) | ((df["ret_10"] >= 0.10) & (df["close"] < df["ma10"]))
sell_cond = timed_exit | fail_exit | take_exit
buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def make_candidates() -> list[broad.Candidate]:
    out: list[broad.Candidate] = []
    for timing_name, timing in (("broad", TIMING_BROAD), ("up", TIMING_UPTREND)):
        for hold in (10, 12, 15):
            out.append(
                broad.Candidate(
                    name=f"flow_rot_{timing_name}_h{hold}",
                    meta_updates=COMMON_META,
                    index_code="399006.SZ",
                    timing_filter=timing,
                    indicators=INDICATORS,
                    topn_features=SCORE_FLOW,
                    conditions=cond_flow_rotation(hold, 0.25, 0.18, 1500.0, 4.0, "rot"),
                )
            )
        for ret20_hi, ret5_hi, min_mf, min_rate in (
            (0.16, 0.12, 2500.0, 6.0),
            (0.20, 0.10, 3500.0, 7.0),
            (0.14, 0.05, 3000.0, 5.0),
            (0.30, 0.08, 5000.0, 8.0),
        ):
            out.append(
                broad.Candidate(
                    name=f"flow_q_{timing_name}_{ret20_hi:.2f}_{ret5_hi:.2f}_{int(min_mf)}",
                    meta_updates=COMMON_META,
                    index_code="399006.SZ",
                    timing_filter=timing,
                    indicators=INDICATORS,
                    topn_features=SCORE_FLOW,
                    conditions=cond_flow_rotation(12, ret20_hi, ret5_hi, min_mf, min_rate, "q"),
                )
            )
        for hold, min_mf, max_ret5 in (
            (5, 1500.0, 0.02),
            (7, 1800.0, 0.05),
            (10, 2500.0, 0.08),
            (12, 3500.0, 0.08),
        ):
            out.append(
                broad.Candidate(
                    name=f"absorb_{timing_name}_h{hold}_{int(min_mf)}",
                    meta_updates=COMMON_META,
                    index_code="399006.SZ",
                    timing_filter=timing,
                    indicators=INDICATORS,
                    topn_features=SCORE_ACCUM,
                    conditions=cond_absorb_repair(hold, min_mf, max_ret5, "absorb"),
                )
            )
        for hold, min_mf3 in ((7, 1000.0), (10, 1500.0), (12, 2500.0), (15, 3500.0)):
            out.append(
                broad.Candidate(
                    name=f"accum_{timing_name}_h{hold}_{int(min_mf3)}",
                    meta_updates=COMMON_META,
                    index_code="399006.SZ",
                    timing_filter=timing,
                    indicators=INDICATORS,
                    topn_features=SCORE_ACCUM,
                    conditions=cond_accumulation_breakout(hold, min_mf3, "accum"),
                )
            )
        for hold, min_rate in ((4, 5.0), (6, 6.0), (8, 8.0), (10, 10.0)):
            out.append(
                broad.Candidate(
                    name=f"diverge_{timing_name}_h{hold}_{int(min_rate)}",
                    meta_updates=COMMON_META,
                    index_code="399006.SZ",
                    timing_filter=timing,
                    indicators=INDICATORS,
                    topn_features=SCORE_ACCUM,
                    conditions=cond_divergence_reversal(hold, min_rate, "div"),
                )
            )
    return out


def write_summary(rows: list[dict[str, object]]) -> Path:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_ROOT / "summary.csv"
    fields = ["name", "duration_sec", "cum_return", "max_drawdown", "win_rate", "trade_count"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fields})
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

    strategy_dir = OUTPUT_ROOT / "strategies"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    price_cache = broad.SharedPriceFrameCache.from_mysql(
        stock_code_list,
        start_date=start_read,
        end_date=end_read,
        cfg=cfg,
        allow_missing=True,
        progress_desc="Preload",
        show_progress=False,
    )
    rows: list[dict[str, object]] = []
    def run_candidate(candidate: broad.Candidate) -> dict[str, object]:
        module, src = broad._build_module(candidate)
        module.Strategy = module.create_strategy_class(
            trade_function=module.trade_function,
            strategy_meta=module.STRATEGY_META,
            build_time_ok=module.build_time_ok,
            build_board_time_ok=module.build_board_time_ok,
        )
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
        return {
            "name": candidate.name,
            "duration_sec": round(duration, 3),
            "cum_return": cum_return,
            "max_drawdown": max_drawdown,
            "win_rate": float(result.actual_segment_win_rate or 0.0),
            "trade_count": int(result.actual_segment_trade_count or 0),
        }

    try:
        for idx, candidate in enumerate(make_candidates(), 1):
            row = run_candidate(candidate)
            rows.append(row)
            rows.sort(
                key=lambda item: (
                    float(item.get("cum_return") or -999.0),
                    float(item.get("win_rate") or -999.0),
                ),
                reverse=True,
            )
            print(
                f"[{idx:02d}] {row['name']} cum={row['cum_return']} "
                f"win={row['win_rate']} trades={row['trade_count']} dd={row['max_drawdown']}"
            )
            write_summary(rows)
    finally:
        price_cache.cleanup()

    rows.sort(
        key=lambda item: (
            float(item.get("cum_return") or -999.0) > 1.0 and float(item.get("win_rate") or 0.0) > 0.53,
            float(item.get("cum_return") or -999.0),
            float(item.get("win_rate") or -999.0),
        ),
        reverse=True,
    )
    print("SUMMARY", write_summary(rows))
    for row in rows[:12]:
        print(row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
