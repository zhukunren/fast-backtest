from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research import search_broad_template_candidates as broad
from core.runtime_layout import get_research_runs_root


PROBE_ROOT = get_research_runs_root(repo_root=ROOT) / "focus_medium_frontier"


@dataclass(frozen=True)
class FrontierSpec:
    name: str
    timing_ret10_min: float
    timing_ret20_min: float
    score_block: str
    ret60_min: float
    ret1_upper: float
    ret1_lower: float
    body_min: float
    upper_shadow_max: float
    close_pos_min: float
    vol_ratio_min: float
    time_exit_days: int
    take_profit_ret1: float
    take_profit_ret3: float
    stop_loss_ret1: float
    stop_loss_ret3: float


QUALITY_SCORE = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
range_score = df["range_pct"].clip(lower=0.0, upper=0.18)
lower_penalty = df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = (
    0.8 * drop_score
    + 0.7 * vol_score
    + 0.8 * trend_score
    + 0.6 * body_score
    + 0.5 * close_score
    + 0.2 * range_score
    - 0.3 * lower_penalty
    - 0.6 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


CLOSEPOS_SCORE = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = (
    0.7 * drop_score
    + 0.6 * vol_score
    + 0.8 * trend_score
    + 0.5 * body_score
    + 1.0 * close_score
    - 0.8 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


TRENDBODY_SCORE = """
drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
range_score = df["range_pct"].clip(lower=0.0, upper=0.18)
lower_penalty = df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = (
    0.7 * drop_score
    + 0.9 * vol_score
    + 1.0 * trend_score
    + 0.8 * body_score
    + 0.4 * close_score
    + 0.1 * range_score
    - 0.2 * lower_penalty
    - 0.6 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""


def _ensure_probe_dirs() -> None:
    PROBE_ROOT.mkdir(parents=True, exist_ok=True)
    for env_name, suffix in {
        "SIGNAL_DATA_DIR": "signal_data",
        "STOCK_DATA_DIR": "stock_data",
        "TRADE_DATA_DIR": "trade_data",
        "RETURN_DATE_DIR": "return_date",
        "RETURN_DATE_WITH_RETURNS_DIR": "return_date_with_returns",
        "NET_VALUE_UNIQUE_DATE_DIR": "net_value_unique_date",
    }.items():
        path = PROBE_ROOT / suffix
        path.mkdir(parents=True, exist_ok=True)
        os.environ[env_name] = str(path)
    os.environ.setdefault("FAST_PIPELINE", "1")
    os.environ.setdefault("RUN_QUIET", "1")
    os.environ.setdefault("PLOT_NET_VALUE", "0")
    os.environ.setdefault("CLEAR_ALL_TABLES", "0")
    os.environ.setdefault("CLEAR_OUTPUTS", "0")


def _build_timing_filter(*, ret10_min: float, ret20_min: float) -> str:
    return f"""
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (index_df["ret10"] > {ret10_min:.4f}) & (index_df["ret20"] > {ret20_min:.4f})
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""


def _build_conditions(spec: FrontierSpec) -> str:
    return f"""
trend_ok = (
    (df["ma_fast"] > df["ma_mid"])
    & (df["ma_mid"] > df["ma_slow"])
    & (df["ret_60"] > {spec.ret60_min:.4f})
)
drop_ok = (df["ret_1"] <= {spec.ret1_upper:.4f}) & (df["ret_1"] >= {spec.ret1_lower:.4f})
range_ok = df["range_pct"] >= 0.06
shape_ok = (
    (df["body_pct"] >= {spec.body_min:.4f})
    & (df["lower_shadow_pct"] <= 0.20)
    & (df["upper_shadow_pct"] <= {spec.upper_shadow_max:.4f})
    & (df["close_pos"] >= {spec.close_pos_min:.4f})
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= {spec.vol_ratio_min:.4f})

time_exit = buy_cond.shift({spec.time_exit_days})
take_profit = (df["ret_1"] >= {spec.take_profit_ret1:.4f}) | (df["ret_3"] >= {spec.take_profit_ret3:.4f})
stop_loss = (df["ret_1"] <= {spec.stop_loss_ret1:.4f}) | (df["ret_3"] <= {spec.stop_loss_ret3:.4f}) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
"""


def _candidate(spec: FrontierSpec) -> broad.Candidate:
    return broad.Candidate(
        name=spec.name,
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=_build_timing_filter(
            ret10_min=spec.timing_ret10_min,
            ret20_min=spec.timing_ret20_min,
        ),
        indicators=broad.REVERSAL_INDICATORS,
        topn_features=spec.score_block,
        conditions=_build_conditions(spec),
    )


SPECS: list[FrontierSpec] = sorted(
    [
        FrontierSpec(
            name="b1_base_med_q_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=QUALITY_SCORE,
            ret60_min=0.04,
            ret1_upper=-0.028,
            ret1_lower=-0.050,
            body_min=0.28,
            upper_shadow_max=0.28,
            close_pos_min=0.00,
            vol_ratio_min=1.60,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b1_base_med_q_base",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=QUALITY_SCORE,
            ret60_min=0.04,
            ret1_upper=-0.028,
            ret1_lower=-0.050,
            body_min=0.28,
            upper_shadow_max=0.28,
            close_pos_min=0.00,
            vol_ratio_min=1.60,
            time_exit_days=5,
            take_profit_ret1=0.014,
            take_profit_ret3=0.030,
            stop_loss_ret1=-0.045,
            stop_loss_ret3=-0.055,
        ),
        FrontierSpec(
            name="b1_base_tight_q_fast",
            timing_ret10_min=-0.06,
            timing_ret20_min=-0.10,
            score_block=QUALITY_SCORE,
            ret60_min=0.04,
            ret1_upper=-0.028,
            ret1_lower=-0.050,
            body_min=0.28,
            upper_shadow_max=0.28,
            close_pos_min=0.00,
            vol_ratio_min=1.60,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b1_base_midsoft_q_fast",
            timing_ret10_min=-0.09,
            timing_ret20_min=-0.135,
            score_block=QUALITY_SCORE,
            ret60_min=0.04,
            ret1_upper=-0.028,
            ret1_lower=-0.050,
            body_min=0.28,
            upper_shadow_max=0.28,
            close_pos_min=0.00,
            vol_ratio_min=1.60,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b1_base_med_close002_q_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=QUALITY_SCORE,
            ret60_min=0.04,
            ret1_upper=-0.028,
            ret1_lower=-0.050,
            body_min=0.28,
            upper_shadow_max=0.28,
            close_pos_min=0.02,
            vol_ratio_min=1.60,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b1_base_med_upper027_q_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=QUALITY_SCORE,
            ret60_min=0.04,
            ret1_upper=-0.028,
            ret1_lower=-0.050,
            body_min=0.28,
            upper_shadow_max=0.27,
            close_pos_min=0.00,
            vol_ratio_min=1.60,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b1_base_med_u027_c002_q_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=QUALITY_SCORE,
            ret60_min=0.04,
            ret1_upper=-0.028,
            ret1_lower=-0.050,
            body_min=0.28,
            upper_shadow_max=0.27,
            close_pos_min=0.02,
            vol_ratio_min=1.60,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b1_base_med_u027_c004_q_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=QUALITY_SCORE,
            ret60_min=0.04,
            ret1_upper=-0.028,
            ret1_lower=-0.050,
            body_min=0.28,
            upper_shadow_max=0.27,
            close_pos_min=0.04,
            vol_ratio_min=1.60,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b2_tr045_v1625_b0285_u027_c002_q_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=QUALITY_SCORE,
            ret60_min=0.045,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.285,
            upper_shadow_max=0.27,
            close_pos_min=0.02,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b2_tr045_v1625_b0285_u027_c004_q_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=QUALITY_SCORE,
            ret60_min=0.045,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.285,
            upper_shadow_max=0.27,
            close_pos_min=0.04,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b2_tr045_v1625_b0285_u027_c002_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.045,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.285,
            upper_shadow_max=0.27,
            close_pos_min=0.02,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b2_tr045_v1625_b0285_u027_c004_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.045,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.285,
            upper_shadow_max=0.27,
            close_pos_min=0.04,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b2_tr045_v1625_b0285_u026_c002_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.045,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.02,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b2_tr045_v1625_b0285_u026_c004_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.045,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.04,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b3_tr05_v1625_b0285_u027_c002_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.285,
            upper_shadow_max=0.27,
            close_pos_min=0.02,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b3_tr05_v1625_b0285_u027_c004_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.285,
            upper_shadow_max=0.27,
            close_pos_min=0.04,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b3_tr05_v1625_b0285_u026_c002_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.02,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b3_tr05_v165_b029_u026_c004_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.290,
            upper_shadow_max=0.26,
            close_pos_min=0.04,
            vol_ratio_min=1.650,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b3_tr05_v165_b029_u026_c008_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.290,
            upper_shadow_max=0.26,
            close_pos_min=0.080,
            vol_ratio_min=1.650,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b3_tr05_v165_b029_u026_c004_tb_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=TRENDBODY_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.048,
            body_min=0.290,
            upper_shadow_max=0.26,
            close_pos_min=0.040,
            vol_ratio_min=1.650,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b4_tr05_v1625_b0285_u026_c002_r046_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.046,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.020,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b4_tr05_v1625_b0285_u026_c002_r044_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.044,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.020,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b4_tr05_v165_b0285_u026_c002_r046_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.046,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.020,
            vol_ratio_min=1.650,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b4_tr05_v165_b0285_u026_c002_r044_cp_fast",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.044,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.020,
            vol_ratio_min=1.650,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b4_tr05_v1625_b0285_u026_c002_r046_cp_base",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.046,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.020,
            vol_ratio_min=1.625,
            time_exit_days=5,
            take_profit_ret1=0.014,
            take_profit_ret3=0.030,
            stop_loss_ret1=-0.045,
            stop_loss_ret3=-0.055,
        ),
        FrontierSpec(
            name="b4_tr05_v165_b0285_u026_c002_r046_cp_base",
            timing_ret10_min=-0.08,
            timing_ret20_min=-0.12,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.046,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.020,
            vol_ratio_min=1.650,
            time_exit_days=5,
            take_profit_ret1=0.014,
            take_profit_ret3=0.030,
            stop_loss_ret1=-0.045,
            stop_loss_ret3=-0.055,
        ),
        FrontierSpec(
            name="b4_tr05_v1625_b0285_u026_c002_r046_tight_cp_fast",
            timing_ret10_min=-0.07,
            timing_ret20_min=-0.11,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.046,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.020,
            vol_ratio_min=1.625,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
        FrontierSpec(
            name="b4_tr05_v165_b0285_u026_c002_r044_tight_cp_fast",
            timing_ret10_min=-0.07,
            timing_ret20_min=-0.11,
            score_block=CLOSEPOS_SCORE,
            ret60_min=0.050,
            ret1_upper=-0.028,
            ret1_lower=-0.044,
            body_min=0.285,
            upper_shadow_max=0.26,
            close_pos_min=0.020,
            vol_ratio_min=1.650,
            time_exit_days=4,
            take_profit_ret1=0.012,
            take_profit_ret3=0.026,
            stop_loss_ret1=-0.043,
            stop_loss_ret3=-0.052,
        ),
    ],
    key=lambda item: item.name.casefold(),
)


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
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--name-pattern",
        default="",
        help="Regex filter for candidate names.",
    )
    args = parser.parse_args()

    pattern = re.compile(args.name_pattern) if args.name_pattern else None
    specs = [spec for spec in SPECS if pattern is None or pattern.search(spec.name)]
    if not specs:
        raise SystemExit("no candidates matched --name-pattern")

    _ensure_probe_dirs()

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

    run_dir = PROBE_ROOT / time.strftime("%Y%m%d_%H%M%S")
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
        for spec in specs:
            row = broad._run_candidate(
                _candidate(spec),
                cfg=cfg,
                execution_policy=execution_policy,
                stock_code_list=stock_code_list,
                price_cache=price_cache,
                strategy_dir=strategy_dir,
            )
            rows.append(row)
            print(
                f"{row['name']}: return={row['cum_return']} dd={row['max_drawdown']} "
                f"win={row['win_rate']} trades={row['trade_count']}"
            )
    finally:
        price_cache.close()

    summary_path = _write_summary(rows, run_dir)
    print(f"summary={summary_path}")
    best_rows = sorted(
        rows,
        key=lambda item: (
            float(item.get("pass_all", 0) or 0),
            float(item.get("pass_win", 0) or 0),
            float(item.get("pass_return", 0) or 0),
            -(float(item.get("max_drawdown") or 9.0)),
            float(item.get("cum_return") or -9.0),
            float(item.get("win_rate") or 0.0),
        ),
        reverse=True,
    )
    print("top:")
    for row in best_rows[:10]:
        print(row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
