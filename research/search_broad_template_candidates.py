from __future__ import annotations

import csv
import argparse
import os
import pprint
import re
import sys
import textwrap
import time
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("FAST_PIPELINE", "1")
os.environ.setdefault("RUN_QUIET", "1")
os.environ.setdefault("PLOT_NET_VALUE", "0")
os.environ.setdefault("DATA_MANIFEST_WRITE", "0")
os.environ.setdefault("CLEAR_OUTPUTS", "0")
os.environ.setdefault("CLEAR_ALL_TABLES", "0")

from backtest.engine_batch import resolve_backtest_stock_codes
from backtest.portfolio_runner import run_portfolio_backtest_result
from config import get_config
from core.config_validator import validate_config
from core.execution_policy import get_execution_policy
from data import compute_trade_date_offset
from core.market_timing import clear_timing_cache
from core.runtime_cache import clear_runtime_cache, create_runtime_cache
from core.strategy_spec import get_strategy_runtime_specs
from core.shared_price_cache import SharedPriceFrameCache
from core.runtime_layout import get_research_runs_root

TEMPLATE_PATH = ROOT / "strategies" / "templates" / "template.py"
TEMPLATE_SRC = TEMPLATE_PATH.read_text(encoding="utf-8")
OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "broad_template_search"


@dataclass(frozen=True)
class Candidate:
    name: str
    meta_updates: dict[str, Any]
    index_code: str
    timing_filter: str
    indicators: str
    topn_features: str
    conditions: str


def _replace_editable_block(src: str, block_id: str, content: str) -> str:
    pattern = re.compile(
        rf'(^[ \t]*# ?<editable id="{re.escape(block_id)}">\n)(.*?)(^[ \t]*# ?</editable>)',
        re.M | re.S,
    )
    match = pattern.search(src)
    if match is None:
        raise RuntimeError(f"editable block not found: {block_id}")
    indent_match = re.match(r"^([ \t]*)#", match.group(1))
    if indent_match is None:
        raise RuntimeError(f"editable block indent not found: {block_id}")
    indent = indent_match.group(1)
    body = textwrap.indent(textwrap.dedent(content).strip() + "\n", indent)
    return src[: match.start()] + match.group(1) + body + match.group(3) + src[match.end() :]


def _build_candidate_source(candidate: Candidate) -> str:
    src = TEMPLATE_SRC
    src = _replace_editable_block(src, "index_code", f'index_code = "{candidate.index_code}"')
    src = _replace_editable_block(src, "timing_filter", candidate.timing_filter)
    src = _replace_editable_block(src, "indicators", candidate.indicators)
    src = _replace_editable_block(src, "topn_features", candidate.topn_features)
    src = _replace_editable_block(src, "conditions", candidate.conditions)
    return src


def _build_module(candidate: Candidate) -> tuple[types.ModuleType, str]:
    src = _build_candidate_source(candidate)
    module_name = f"codex_search_{candidate.name}"
    module = types.ModuleType(module_name)
    module.__file__ = str(TEMPLATE_PATH)
    module.__package__ = "strategies.templates"
    exec(compile(src, str(TEMPLATE_PATH), "exec"), module.__dict__)
    meta = dict(module.STRATEGY_META)
    risk = dict(meta.get("risk_control", {}))
    risk.update(candidate.meta_updates.get("risk_control", {}))
    meta.update({k: v for k, v in candidate.meta_updates.items() if k != "risk_control"})
    meta["risk_control"] = risk
    module.STRATEGY_META = meta
    final_src = src + "\n\nSTRATEGY_META = " + pprint.pformat(meta, sort_dicts=False) + "\n"
    return module, final_src


def _run_candidate(
    candidate: Candidate,
    *,
    cfg,
    execution_policy,
    stock_code_list: tuple[str, ...],
    price_cache: SharedPriceFrameCache,
    strategy_dir: Path,
) -> dict[str, Any]:
    module, src = _build_module(candidate)
    (strategy_dir / f"{candidate.name}.py").write_text(src, encoding="utf-8")
    spec, risk_cfg = get_strategy_runtime_specs(module=module)
    runtime_cache = create_runtime_cache()
    clear_runtime_cache(runtime_cache=runtime_cache)
    clear_timing_cache()
    started = time.perf_counter()
    result = run_portfolio_backtest_result(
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
    win_rate = float(result.actual_segment_win_rate or 0.0)
    trade_count = int(result.actual_segment_trade_count or 0)
    return {
        "name": candidate.name,
        "duration_sec": round(duration, 3),
        "cum_return": cum_return,
        "max_drawdown": max_drawdown,
        "win_rate": win_rate,
        "trade_count": trade_count,
        "pass_win": int(win_rate > 0.55),
        "pass_drawdown": int(max_drawdown is not None and max_drawdown <= 0.15),
        "pass_return": int(cum_return is not None and cum_return > 1.0),
        "pass_all": int(
            (cum_return is not None and cum_return > 1.0)
            and (max_drawdown is not None and max_drawdown <= 0.15)
            and (win_rate > 0.55)
        ),
    }


COMMON_TIMING_TREND = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["ma120"] = index_df["close"].rolling(120, min_periods=120).mean()
index_df["mom20"] = index_df["close"].pct_change(20)
idx_signal = (
    (index_df["close"] > index_df["ma60"])
    & (index_df["ma20"] > index_df["ma60"])
    & (index_df["ma60"] > index_df["ma120"])
    & (index_df["mom20"] > -0.02)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

COMMON_TIMING_GROWTH = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ma10"] = index_df["close"].rolling(10, min_periods=10).mean()
index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
index_df["mom10"] = index_df["close"].pct_change(10)
index_df["mom30"] = index_df["close"].pct_change(30)
idx_signal = (
    (index_df["ma10"] > index_df["ma20"])
    & (index_df["ma20"] > index_df["ma60"])
    & (index_df["mom10"] > -0.01)
    & (index_df["mom30"] > -0.04)
)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

PULLBACK_INDICATORS = """
df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
df["ma_mid"] = df["close"].rolling(60, min_periods=60).mean()
df["ma_slow"] = df["close"].rolling(120, min_periods=120).mean()
df["ret_1"] = df["close"].pct_change(1)
df["ret_3"] = df["close"].pct_change(3)
df["ret_5"] = df["close"].pct_change(5)
df["ret_20"] = df["close"].pct_change(20)
df["ret_60"] = df["close"].pct_change(60)
df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
df["vol_ratio"] = (df["volume"] / df["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)
df["dev_20"] = df["close"] / df["ma_fast"] - 1.0
df["trend_gap"] = df["ma_fast"] / df["ma_mid"] - 1.0
candle_range = (df["high"] - df["low"]).replace(0, np.nan)
body = (df["close"] - df["open"]).abs()
lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0)
upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0)
df["body_pct"] = body / candle_range
df["lower_shadow_pct"] = lower_shadow / candle_range
df["upper_shadow_pct"] = upper_shadow / candle_range
df["close_pos"] = (df["close"] - df["low"]) / candle_range
"""

PULLBACK_SCORE = """
trend_strength = df["trend_gap"].clip(lower=-0.1, upper=0.3)
mom_60 = df["ret_60"].clip(lower=-0.4, upper=1.2)
pullback = (-df["dev_20"]).clip(lower=0.0, upper=0.12)
close_pos = df["close_pos"].clip(lower=0.0, upper=1.0)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
raw_score = (
    1.2 * mom_60
    + 0.8 * trend_strength
    + 0.8 * pullback
    + 0.3 * close_pos
    + 0.2 * body_score
    - 0.4 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

REVERSAL_INDICATORS = """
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

REVERSAL_SCORE = """
range_score = df["range_pct"].clip(lower=0.0, upper=0.25)
vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
close_pos = df["close_pos"].clip(lower=0.0, upper=1.0)
shadow_penalty = df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.1, upper=0.3)
raw_score = (
    1.4 * range_score
    + 0.8 * vol_score
    + 0.4 * body_score
    + 0.3 * close_pos
    + 0.2 * trend_score
    - 0.9 * shadow_penalty
    - 0.4 * upper_penalty
)
df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
"""

MILD_DD_RISK = {
    "enable_dd": True,
    "enable_nv": False,
    "warn_dd": -0.10,
    "danger_dd": -0.13,
    "lock_dd": -0.15,
    "dd_ratio_normal": 1.0,
    "dd_ratio_warning": 0.85,
    "dd_ratio_danger": 0.65,
    "dd_ratio_lock": 0.45,
}

SOFT_DD_RISK = {
    "enable_dd": True,
    "enable_nv": False,
    "warn_dd": -0.12,
    "danger_dd": -0.16,
    "lock_dd": -0.18,
    "dd_ratio_normal": 1.0,
    "dd_ratio_warning": 0.85,
    "dd_ratio_danger": 0.65,
    "dd_ratio_lock": 0.45,
}

MID_DD_RISK = {
    "enable_dd": True,
    "enable_nv": False,
    "warn_dd": -0.10,
    "danger_dd": -0.14,
    "lock_dd": -0.16,
    "dd_ratio_normal": 1.0,
    "dd_ratio_warning": 0.80,
    "dd_ratio_danger": 0.60,
    "dd_ratio_lock": 0.40,
}

TIGHT_DD_RISK = {
    "enable_dd": True,
    "enable_nv": False,
    "warn_dd": -0.09,
    "danger_dd": -0.12,
    "lock_dd": -0.14,
    "dd_ratio_normal": 1.0,
    "dd_ratio_warning": 0.75,
    "dd_ratio_danger": 0.55,
    "dd_ratio_lock": 0.35,
}

BASELINE_CANDIDATES: list[Candidate] = [
    Candidate(
        name="pullback_broad_t2_fast",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="000300.SH",
        timing_filter=COMMON_TIMING_TREND,
        indicators=PULLBACK_INDICATORS,
        topn_features=PULLBACK_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.10)
pullback_ok = (df["dev_20"] <= -0.02) & (df["dev_20"] >= -0.06)
rebound_ok = (df["ret_1"] >= 0.012) & (df["close_pos"] >= 0.55)
shape_ok = df["upper_shadow_pct"] <= 0.35
buy_cond = trend_ok & pullback_ok & rebound_ok & shape_ok & (df["vol_ratio"] >= 0.9)

time_exit = buy_cond.shift(6)
take_profit = (df["dev_20"] >= 0.04) | (df["ret_5"] >= 0.06)
stop_loss = (df["dev_20"] <= -0.07) | (df["ret_1"] <= -0.06) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="pullback_broad_t3_risk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": MILD_DD_RISK,
        },
        index_code="000300.SH",
        timing_filter=COMMON_TIMING_TREND,
        indicators=PULLBACK_INDICATORS,
        topn_features=PULLBACK_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.12)
pullback_ok = (df["dev_20"] <= -0.025) & (df["dev_20"] >= -0.055)
rebound_ok = (df["ret_1"] >= 0.010) & (df["close_pos"] >= 0.50)
shape_ok = (df["upper_shadow_pct"] <= 0.32) & (df["body_pct"] >= 0.22)
buy_cond = trend_ok & pullback_ok & rebound_ok & shape_ok & (df["vol_ratio"] >= 0.9)

time_exit = buy_cond.shift(7)
take_profit = (df["dev_20"] >= 0.05) | (df["ret_5"] >= 0.07)
stop_loss = (df["dev_20"] <= -0.08) | (df["ret_1"] <= -0.06) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="pullback_growth_t2_tight",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=PULLBACK_INDICATORS,
        topn_features=PULLBACK_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.15)
pullback_ok = (df["dev_20"] <= -0.03) & (df["dev_20"] >= -0.07)
rebound_ok = (df["ret_1"] >= 0.015) & (df["close_pos"] >= 0.60)
shape_ok = (df["upper_shadow_pct"] <= 0.28) & (df["body_pct"] >= 0.25)
buy_cond = trend_ok & pullback_ok & rebound_ok & shape_ok & (df["vol_ratio"] >= 1.0)

time_exit = buy_cond.shift(5)
take_profit = (df["dev_20"] >= 0.035) | (df["ret_3"] >= 0.05)
stop_loss = (df["dev_20"] <= -0.065) | (df["ret_1"] <= -0.05) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_growth_t2_quality",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.08)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.05)
range_ok = df["range_pct"] >= 0.07
shape_ok = (
    (df["body_pct"] >= 0.30)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.30)
    & (df["close_pos"] >= 0.45)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.8)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.015) | (df["ret_3"] >= 0.03)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.06) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_growth_t3_risk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": MILD_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.06)
range_ok = df["range_pct"] >= 0.08
shape_ok = (
    (df["body_pct"] >= 0.22)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6) & (df["ma_fast_slope"] >= 0.0)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.028)
stop_loss = (df["ret_1"] <= -0.04) | (df["ret_3"] <= -0.055) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_growth_t1_compact",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.042)
range_ok = df["range_pct"] >= 0.075
shape_ok = (
    (df["body_pct"] >= 0.40)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 2.0)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.025)
stop_loss = (df["ret_1"] <= -0.04) | (df["ret_3"] <= -0.05) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
]

REVERSAL_EXTENSION_CANDIDATES: list[Candidate] = [
    Candidate(
        name="reversal_growth_t3_no_risk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.06)
range_ok = df["range_pct"] >= 0.08
shape_ok = (
    (df["body_pct"] >= 0.22)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6) & (df["ma_fast_slope"] >= 0.0)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.028)
stop_loss = (df["ret_1"] <= -0.04) | (df["ret_3"] <= -0.055) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_growth_t5_no_risk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.06)
range_ok = df["range_pct"] >= 0.08
shape_ok = (
    (df["body_pct"] >= 0.22)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6) & (df["ma_fast_slope"] >= 0.0)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.028)
stop_loss = (df["ret_1"] <= -0.04) | (df["ret_3"] <= -0.055) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_growth_t3_relaxed",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.03)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.055)
range_ok = df["range_pct"] >= 0.07
shape_ok = (
    (df["body_pct"] >= 0.18)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.30)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.4) & (df["ma_fast_slope"] >= 0.0)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.015) | (df["ret_3"] >= 0.032)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.060) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_growth_t5_relaxed_risk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 1,
            "risk_control": MILD_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.03)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.055)
range_ok = df["range_pct"] >= 0.07
shape_ok = (
    (df["body_pct"] >= 0.18)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.30)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.4) & (df["ma_fast_slope"] >= 0.0)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.015) | (df["ret_3"] >= 0.032)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.060) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_growth_t2_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_growth_t1_compact_hold6",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.042)
range_ok = df["range_pct"] >= 0.075
shape_ok = (
    (df["body_pct"] >= 0.40)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 2.0)

time_exit = buy_cond.shift(6)
take_profit = (df["ret_1"] >= 0.018) | (df["ret_3"] >= 0.040)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.06) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
]

COMPACT_EXTENSION_CANDIDATES: list[Candidate] = [
    Candidate(
        name="reversal_growth_t3_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_growth_t5_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_growth_t3_compact_hold6",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_growth_t5_compact_hold6",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_growth_t3_compact_looser",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.02)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.05)
range_ok = df["range_pct"] >= 0.065
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.26)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.015) | (df["ret_3"] >= 0.032)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.06) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_growth_t5_compact_looser",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.02)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.05)
range_ok = df["range_pct"] >= 0.065
shape_ok = (
    (df["body_pct"] >= 0.28)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.26)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6)

time_exit = buy_cond.shift(5)
take_profit = (df["ret_1"] >= 0.015) | (df["ret_3"] >= 0.032)
stop_loss = (df["ret_1"] <= -0.045) | (df["ret_3"] <= -0.06) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
]

TIMING_EXTENSION_CANDIDATES: list[Candidate] = [
    Candidate(
        name="reversal_notiming_t2_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t3_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t5_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_broad_t3_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="000300.SH",
        timing_filter=COMMON_TIMING_TREND,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_broad_t5_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 5,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="000300.SH",
        timing_filter=COMMON_TIMING_TREND,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t3_compact_hold6",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 3,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
]

FINAL_PUSH_CANDIDATES: list[Candidate] = [
    Candidate(
        name="reversal_notiming_t1_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t1_compact_hold6",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t2_compact_hold6",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t2_compact_tpup",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t2_compact_looser",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.03)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.05)
range_ok = df["range_pct"] >= 0.065
shape_ok = (
    (df["body_pct"] >= 0.30)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.26)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.025)
stop_loss = (df["ret_1"] <= -0.04) | (df["ret_3"] <= -0.05) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_notiming_t1_compact_looser",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.03)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.05)
range_ok = df["range_pct"] >= 0.065
shape_ok = (
    (df["body_pct"] >= 0.30)
    & (df["lower_shadow_pct"] <= 0.18)
    & (df["upper_shadow_pct"] <= 0.26)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.6)

time_exit = buy_cond.shift(4)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.025)
stop_loss = (df["ret_1"] <= -0.04) | (df["ret_3"] <= -0.05) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
]

RISK_EXTENSION_CANDIDATES: list[Candidate] = [
    Candidate(
        name="reversal_notiming_t1_compact_plus_softrisk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": SOFT_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t1_compact_plus_midrisk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": MID_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t1_compact_plus_tightrisk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": TIGHT_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t1_compact_hold6_softrisk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": SOFT_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t1_compact_hold6_midrisk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": MID_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_notiming_t1_compact_hold6_tightrisk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": TIGHT_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
]

STOP_EXTENSION_CANDIDATES: list[Candidate] = [
    Candidate(
        name="reversal_notiming_t1_stop35",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
stop_loss = (df["ret_1"] <= -0.035) | (df["ret_3"] <= -0.045) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_notiming_t1_stop30",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
stop_loss = (df["ret_1"] <= -0.03) | (df["ret_3"] <= -0.04) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_notiming_t1_exit3_stop35",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.045)
range_ok = df["range_pct"] >= 0.07
shape_ok = (
    (df["body_pct"] >= 0.32)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.8)

time_exit = buy_cond.shift(3)
take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.025)
stop_loss = (df["ret_1"] <= -0.035) | (df["ret_3"] <= -0.045) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
    Candidate(
        name="reversal_notiming_t1_exit3_tp10_stop30",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": False,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=COMMON_TIMING_GROWTH,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
trend_ok = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.04)
drop_ok = (df["ret_1"] <= -0.03) & (df["ret_1"] >= -0.045)
range_ok = df["range_pct"] >= 0.07
shape_ok = (
    (df["body_pct"] >= 0.32)
    & (df["lower_shadow_pct"] <= 0.16)
    & (df["upper_shadow_pct"] <= 0.24)
)
buy_cond = trend_ok & drop_ok & range_ok & shape_ok & (df["vol_ratio"] >= 1.8)

time_exit = buy_cond.shift(3)
take_profit = (df["ret_1"] >= 0.01) | (df["ret_3"] >= 0.02)
stop_loss = (df["ret_1"] <= -0.03) | (df["ret_3"] <= -0.04) | (df["close"] < df["ma_fast"])
sell_cond = time_exit | take_profit | stop_loss

buy_cond = buy_cond.fillna(False)
sell_cond = sell_cond.fillna(False)
""",
    ),
]

LOOSE_TIMING_FILTER = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (index_df["ret10"] > -0.05) & (index_df["ret20"] > -0.08)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

TIGHTER_LOOSE_TIMING_FILTER = """
index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
index_df["ret10"] = index_df["close"].pct_change(10)
index_df["ret20"] = index_df["close"].pct_change(20)
idx_signal = (index_df["ret10"] > -0.04) & (index_df["ret20"] > -0.07)
index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
"""

LOOSE_TIMING_CANDIDATES: list[Candidate] = [
    Candidate(
        name="reversal_loosemom_t1_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=LOOSE_TIMING_FILTER,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_loosemom_t1_compact_hold6",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=LOOSE_TIMING_FILTER,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_loosemom_t2_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=LOOSE_TIMING_FILTER,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_loosemom_t2_compact_tpup",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 2,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=LOOSE_TIMING_FILTER,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
]

LAST_MILE_CANDIDATES: list[Candidate] = [
    Candidate(
        name="reversal_loosemom_t1_compact_plus_softrisk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": SOFT_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=LOOSE_TIMING_FILTER,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_loosemom_t1_compact_plus_midrisk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": MID_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=LOOSE_TIMING_FILTER,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_tighter_loosemom_t1_compact_plus",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_dd": False, "enable_nv": False},
        },
        index_code="399006.SZ",
        timing_filter=TIGHTER_LOOSE_TIMING_FILTER,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
    Candidate(
        name="reversal_tighter_loosemom_t1_compact_plus_softrisk",
        meta_updates={
            "sort_spec": ["-score"],
            "use_index_timing": True,
            "use_board_timing": False,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": SOFT_DD_RISK,
        },
        index_code="399006.SZ",
        timing_filter=TIGHTER_LOOSE_TIMING_FILTER,
        indicators=REVERSAL_INDICATORS,
        topn_features=REVERSAL_SCORE,
        conditions="""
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
""",
    ),
]

CANDIDATE_SETS: dict[str, list[Candidate]] = {
    "baseline": BASELINE_CANDIDATES,
    "reversal_extension": REVERSAL_EXTENSION_CANDIDATES,
    "compact_extension": COMPACT_EXTENSION_CANDIDATES,
    "timing_extension": TIMING_EXTENSION_CANDIDATES,
    "final_push": FINAL_PUSH_CANDIDATES,
    "risk_extension": RISK_EXTENSION_CANDIDATES,
    "stop_extension": STOP_EXTENSION_CANDIDATES,
    "loose_timing": LOOSE_TIMING_CANDIDATES,
    "last_mile": LAST_MILE_CANDIDATES,
    "all": BASELINE_CANDIDATES + REVERSAL_EXTENSION_CANDIDATES + COMPACT_EXTENSION_CANDIDATES + TIMING_EXTENSION_CANDIDATES + FINAL_PUSH_CANDIDATES + RISK_EXTENSION_CANDIDATES + STOP_EXTENSION_CANDIDATES + LOOSE_TIMING_CANDIDATES + LAST_MILE_CANDIDATES,
}


def _write_summary(rows: list[dict[str, Any]], output_dir: Path) -> Path:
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
    parser = argparse.ArgumentParser(description="Search broad template candidates")
    parser.add_argument(
        "--set",
        dest="candidate_set",
        choices=sorted(CANDIDATE_SETS),
        default="baseline",
        help="Which candidate set to run",
    )
    args = parser.parse_args()

    cfg = get_config()
    validate_config(cfg)
    execution_policy = get_execution_policy(cfg)
    stock_code_list = tuple(resolve_backtest_stock_codes(cfg=cfg))
    start_time = str(cfg.backtest.start_time)
    end_time = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    start_read, end_read = compute_trade_date_offset(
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

    rows: list[dict[str, Any]] = []
    price_cache = SharedPriceFrameCache.from_mysql(
        stock_code_list,
        start_date=start_read,
        end_date=end_read,
        cfg=cfg,
        allow_missing=True,
        progress_desc="Preload",
        show_progress=False,
    )
    try:
        for candidate in CANDIDATE_SETS[args.candidate_set]:
            row = _run_candidate(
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


