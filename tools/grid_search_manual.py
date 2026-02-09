from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]

GRID_SCRATCH = Path("output") / "grid_search" / "scratch"
os.environ.setdefault("FAST_PIPELINE", "1")
os.environ.setdefault("PLOT_NET_VALUE", "0")
os.environ.setdefault("COMPUTE_METRICS", "0")
os.environ.setdefault("PROFILE_TIMING", "0")
os.environ.setdefault("CLEAR_OUTPUTS", "0")
os.environ.setdefault("BUILD_TRADE_SEGMENTS", "0")
os.environ.setdefault("SIGNAL_DATA_DIR", str(GRID_SCRATCH / "signal_data"))
os.environ.setdefault("STOCK_DATA_DIR", str(GRID_SCRATCH / "stock_data"))
os.environ.setdefault("TRADE_DATA_DIR", str(GRID_SCRATCH / "trade_data"))
os.environ.setdefault("RETURN_DATE_DIR", str(GRID_SCRATCH / "return_date"))
os.environ.setdefault("RETURN_DATE_WITH_RETURNS_DIR", str(GRID_SCRATCH / "return_date_with_returns"))
os.environ.setdefault("NET_VALUE_UNIQUE_DATE_DIR", str(GRID_SCRATCH / "net_value_unique_date"))

import pandas as pd

from backtest import run_portfolio_backtest
from core import clear_memory_outputs, create_store, set_strategy_module
from strategies.strategy_loader import load_strategy
from strategies.strategy_utils import clear_timing_cache


TEMPLATE_PATH = Path("strategies") / "templates" / "template.py"
OUTPUT_DIR = Path("output") / "grid_search"
STRATEGY_PATH = Path("strategies") / "custom" / "grid_candidate.py"
BEST_PATH = Path("strategies") / "custom" / "grid_best.py"


@dataclass
class RunResult:
    family: str
    params: Dict[str, float]
    use_index_timing: bool
    num_j: int
    num_i: int
    cum_return: float
    max_drawdown: float
    signal_stocks: int
    signal_days: int
    avg_signals_per_day: float


def _replace_block(code: str, block_id: str, block: str) -> str:
    start_tag = f'# <editable id="{block_id}">'
    end_tag = "# </editable>"
    lines = code.splitlines()
    start_idx = None
    end_idx = None
    for i, line in enumerate(lines):
        if line.strip() in (start_tag, f'#<editable id="{block_id}">'):
            start_idx = i
            continue
        if start_idx is not None and line.strip() in (end_tag, "#</editable>"):
            end_idx = i
            break
    if start_idx is None or end_idx is None:
        raise RuntimeError(f"editable block not found: {block_id}")
    indent = lines[start_idx][: len(lines[start_idx]) - len(lines[start_idx].lstrip())]
    block_lines = []
    block = block.strip("\n")
    if block:
        for raw in block.splitlines():
            block_lines.append(f"{indent}{raw}".rstrip())
    new_lines = lines[: start_idx + 1] + block_lines + lines[end_idx:]
    return "\n".join(new_lines) + "\n"


def _replace_strategy_meta(code: str, *, use_index_timing: bool, num_j: int, num_i: int) -> str:
    lines = code.splitlines()
    start = None
    end = None
    for i, line in enumerate(lines):
        if line.strip().startswith("STRATEGY_META"):
            start = i
            for j in range(i + 1, len(lines)):
                if lines[j].strip() == "}":
                    end = j
                    break
            break
    if start is None or end is None:
        raise RuntimeError("STRATEGY_META block not found")
    indent = lines[start][: len(lines[start]) - len(lines[start].lstrip())]
    meta_lines = [
        f"{indent}STRATEGY_META = {{",
        f'{indent}    "sort_spec": ["-score"],',
        f'{indent}    "use_index_timing": {str(bool(use_index_timing))},',
        f"{indent}    \"portfolio_num_j\": {int(num_j)},",
        f"{indent}    \"portfolio_num_i\": {int(num_i)},",
        f"{indent}}}",
    ]
    merged = lines[:start] + meta_lines + lines[end + 1 :]
    return "\n".join(merged) + "\n"


def _build_common_blocks(use_index_timing: bool) -> Dict[str, str]:
    index_code = 'index_code = "000001.SH"'
    timing_filter = "\n".join(
        [
            "# ======指数择时：中期趋势向上才允许买入======",
            'index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")',
            'index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()',
            'index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()',
            'index_df["mom_60"] = index_df["close"].pct_change(60)',
            "idx_signal = (",
            '    (index_df["close"] > index_df["ma60"])',
            '    & (index_df["ma20"] > index_df["ma60"])',
            '    & (index_df["mom_60"] > -0.03)',
            ")",
            'index_df["time_ok"] = idx_signal.fillna(False).astype(bool)',
        ]
    )
    timing = f'use_index_timing = {str(bool(use_index_timing))}'
    return {
        "index_code": index_code,
        "timing_filter": timing_filter,
        "timing": timing,
    }


def _build_oversold_blocks(params: Dict[str, float]) -> Dict[str, str]:
    indicators = "\n".join(
        [
            "# ======超跌反弹 + 波动（无未来函数）======",
            'df["ma20"] = df["close"].rolling(20, min_periods=20).mean()',
            'df["ma60"] = df["close"].rolling(60, min_periods=60).mean()',
            'df["ret_1"] = df["close"].pct_change(1)',
            'df["ret_5"] = df["close"].pct_change(5)',
            'df["ret_20"] = df["close"].pct_change(20)',
            'df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()',
            'df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()',
            'df["vol_ratio"] = df["volume"] / df["vol_ma_20"]',
            'df["vol_ratio"] = df["vol_ratio"].replace([np.inf, -np.inf], np.nan)',
            'df["dev_20"] = df["close"] / df["ma20"] - 1.0',
        ]
    )
    topn = "\n".join(
        [
            "# ======TopN 评分：超跌深度 + 放量 + 低波动优先 ======",
            'oversold_dev = (-df["dev_20"]).clip(lower=0.0, upper=0.18)',
            'drop_1 = (-df["ret_1"]).clip(lower=0.0, upper=0.25)',
            'drop_5 = (-df["ret_5"]).clip(lower=0.0, upper=0.35)',
            'trend_bias = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.1, upper=0.2)',
            'vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.2, upper=2.5)',
            'vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.12)',
            "raw_score = (",
            "    1.3 * oversold_dev",
            "    + 1.0 * drop_1",
            "    + 0.7 * drop_5",
            "    + 0.4 * trend_bias",
            "    + 0.3 * vol_boost",
            "    - 0.6 * vol_penalty",
            ")",
            'df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)',
        ]
    )
    conditions = "\n".join(
        [
            "# ======入场：前一日暴跌 + 当日止跌（趋势过滤）======",
            f'trend_guard = (df["ma20"] >= df["ma60"]) & (df["ret_20"] > {params["trend_ret20"]:.4f})',
            "crash_y = (",
            f'    (df["ret_1"].shift(1) <= {params["ret1_low"]:.4f})',
            f'    & (df["ret_1"].shift(1) >= {params["ret1_high"]:.4f})',
            f'    & (df["dev_20"].shift(1) <= {params["dev_low"]:.4f})',
            f'    & (df["ret_5"].shift(1) <= {params["ret5_low"]:.4f})',
            ")",
            f'stabilize = df["ret_1"] >= {params["stabilize"]:.4f}',
            f'vol_ok = df["vol_ratio"].shift(1) >= {params["vol_ok"]:.2f}',
            "buy_cond = trend_guard & crash_y & stabilize & vol_ok",
            "",
            "# ======出场：反弹到均线 / 定期退出 / 风险止损======",
            f"time_exit = buy_cond.shift({int(params['time_exit'])})",
            f'mean_revert = df["dev_20"] >= {params["mean_revert"]:.4f}',
            f'stop_loss = (df["dev_20"] <= {params["stop_dev"]:.4f}) | (df["ret_1"] <= {params["stop_ret1"]:.4f})',
            "sell_cond = time_exit | mean_revert | stop_loss",
            "buy_cond = buy_cond.fillna(False)",
            "sell_cond = sell_cond.fillna(False)",
        ]
    )
    return {"indicators": indicators, "topn_features": topn, "conditions": conditions}


def _build_trend_pullback_blocks(params: Dict[str, float]) -> Dict[str, str]:
    indicators = "\n".join(
        [
            "# ======趋势回撤 + 波动（无未来函数）======",
            'df["ma20"] = df["close"].rolling(20, min_periods=20).mean()',
            'df["ma60"] = df["close"].rolling(60, min_periods=60).mean()',
            'df["ma120"] = df["close"].rolling(120, min_periods=120).mean()',
            'df["ret_1"] = df["close"].pct_change(1)',
            'df["ret_5"] = df["close"].pct_change(5)',
            'df["ret_20"] = df["close"].pct_change(20)',
            'df["ret_60"] = df["close"].pct_change(60)',
            'df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()',
            'df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()',
            'df["vol_ratio"] = df["volume"] / df["vol_ma_20"]',
            'df["vol_ratio"] = df["vol_ratio"].replace([np.inf, -np.inf], np.nan)',
            'df["dev_20"] = df["close"] / df["ma20"] - 1.0',
        ]
    )
    topn = "\n".join(
        [
            "# ======TopN 评分：趋势 + 动量 + 回撤 ======",
            'trend_strength = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.1, upper=0.3)',
            'mom_60 = df["ret_60"].clip(lower=-0.4, upper=1.2)',
            'pullback = (-df["dev_20"]).clip(lower=0.0, upper=0.12)',
            'vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.12)',
            "raw_score = (",
            "    1.2 * mom_60",
            "    + 0.8 * trend_strength",
            "    + 0.8 * pullback",
            "    - 0.6 * vol_penalty",
            ")",
            'df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)',
        ]
    )
    conditions = "\n".join(
        [
            "# ======入场：趋势回撤后反弹======",
            f'trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > {params["trend_ret60"]:.4f})',
            f'pullback = (df["dev_20"] <= {params["pullback_high"]:.4f}) & (df["dev_20"] >= {params["pullback_low"]:.4f})',
            f'rebound = df["ret_1"] >= {params["rebound_ret1"]:.4f}',
            f'vol_ok = df["vol_ratio"] >= {params["vol_ok"]:.2f}',
            "buy_cond = trend_ok & pullback & rebound & vol_ok",
            "",
            "# ======出场：趋势破位 / 获利了结 / 定期退出 / 风险止损======",
            f"time_exit = buy_cond.shift({int(params['time_exit'])})",
            f'take_profit = (df["dev_20"] >= {params["take_profit_dev"]:.4f}) | (df["ret_5"] >= {params["take_profit_ret5"]:.4f})',
            f'stop_loss = (df["dev_20"] <= {params["stop_dev"]:.4f}) | (df["ret_1"] <= {params["stop_ret1"]:.4f})',
            "sell_cond = time_exit | take_profit | stop_loss",
            "buy_cond = buy_cond.fillna(False)",
            "sell_cond = sell_cond.fillna(False)",
        ]
    )
    return {"indicators": indicators, "topn_features": topn, "conditions": conditions}


def _build_trend_pullback_guard_blocks(params: Dict[str, float]) -> Dict[str, str]:
    indicators = "\n".join(
        [
            "# ======趋势回撤 + 趋势保护（无未来函数）======",
            'df["ma20"] = df["close"].rolling(20, min_periods=20).mean()',
            'df["ma60"] = df["close"].rolling(60, min_periods=60).mean()',
            'df["ma120"] = df["close"].rolling(120, min_periods=120).mean()',
            'df["ret_1"] = df["close"].pct_change(1)',
            'df["ret_5"] = df["close"].pct_change(5)',
            'df["ret_20"] = df["close"].pct_change(20)',
            'df["ret_60"] = df["close"].pct_change(60)',
            'df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()',
            'df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()',
            'df["vol_ratio"] = df["volume"] / df["vol_ma_20"]',
            'df["vol_ratio"] = df["vol_ratio"].replace([np.inf, -np.inf], np.nan)',
            'df["dev_20"] = df["close"] / df["ma20"] - 1.0',
        ]
    )
    topn = "\n".join(
        [
            "# ======TopN 评分：趋势 + 动量 + 回撤 ======",
            'trend_strength = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.1, upper=0.3)',
            'mom_60 = df["ret_60"].clip(lower=-0.4, upper=1.2)',
            'mom_20 = df["ret_20"].clip(lower=-0.3, upper=0.8)',
            'pullback = (-df["dev_20"]).clip(lower=0.0, upper=0.12)',
            'vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.12)',
            "raw_score = (",
            "    1.1 * mom_60",
            "    + 0.6 * mom_20",
            "    + 0.7 * trend_strength",
            "    + 0.7 * pullback",
            "    - 0.6 * vol_penalty",
            ")",
            'df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)',
        ]
    )
    conditions = "\n".join(
        [
            "# ======入场：强趋势回撤 + 反弹======",
            f'trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > {params["trend_ret60"]:.4f}) & (df["ret_20"] > {params["ret20_min"]:.4f})',
            f'pullback = (df["dev_20"] <= {params["pullback_high"]:.4f}) & (df["dev_20"] >= {params["pullback_low"]:.4f})',
            f'rebound = df["ret_1"] >= {params["rebound_ret1"]:.4f}',
            f'vol_ok = df["vol_ratio"] >= {params["vol_ok"]:.2f}',
            "buy_cond = trend_ok & pullback & rebound & vol_ok",
            "",
            "# ======出场：趋势破位 / 获利了结 / 定期退出 / 风险止损======",
            f"time_exit = buy_cond.shift({int(params['time_exit'])})",
            f'take_profit = (df["dev_20"] >= {params["take_profit_dev"]:.4f}) | (df["ret_5"] >= {params["take_profit_ret5"]:.4f})',
            f'stop_loss = (df["dev_20"] <= {params["stop_dev"]:.4f}) | (df["ret_1"] <= {params["stop_ret1"]:.4f})',
            f'trend_break = (df["ma20"] < df["ma60"]) | (df["ret_20"] <= {params["ret20_break"]:.4f})',
            "sell_cond = time_exit | take_profit | stop_loss | trend_break",
            "buy_cond = buy_cond.fillna(False)",
            "sell_cond = sell_cond.fillna(False)",
        ]
    )
    return {"indicators": indicators, "topn_features": topn, "conditions": conditions}


def _build_breakout_blocks(params: Dict[str, float]) -> Dict[str, str]:
    lookback = int(params["breakout_lb"])
    exit_lb = int(params["exit_lb"])
    indicators = "\n".join(
        [
            "# ======趋势突破 + 动量 + 波动（无未来函数）======",
            'df["ma20"] = df["close"].rolling(20, min_periods=20).mean()',
            'df["ma60"] = df["close"].rolling(60, min_periods=60).mean()',
            'df["ma120"] = df["close"].rolling(120, min_periods=120).mean()',
            'df["ret_1"] = df["close"].pct_change(1)',
            'df["ret_5"] = df["close"].pct_change(5)',
            'df["ret_20"] = df["close"].pct_change(20)',
            'df["ret_60"] = df["close"].pct_change(60)',
            'df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()',
            'df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()',
            'df["vol_ratio"] = df["volume"] / df["vol_ma_20"]',
            'df["vol_ratio"] = df["vol_ratio"].replace([np.inf, -np.inf], np.nan)',
            f'df["high_lb"] = df["high"].rolling({lookback}, min_periods={lookback}).max()',
            f'df["low_lb"] = df["low"].rolling({exit_lb}, min_periods={exit_lb}).min()',
            'df["dev_20"] = df["close"] / df["ma20"] - 1.0',
        ]
    )
    topn = "\n".join(
        [
            "# ======TopN 评分：趋势 + 动量 + 突破确认 ======",
            'trend_strength = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.1, upper=0.3)',
            'mom_60 = df["ret_60"].clip(lower=-0.4, upper=1.2)',
            'breakout_strength = (df["close"] / df["high_lb"].shift(1) - 1.0).clip(lower=-0.1, upper=0.4)',
            'vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.2, upper=2.5)',
            'vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.12)',
            "raw_score = (",
            "    1.1 * mom_60",
            "    + 0.9 * trend_strength",
            "    + 0.8 * breakout_strength",
            "    + 0.2 * vol_boost",
            "    - 0.6 * vol_penalty",
            ")",
            'df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)',
        ]
    )
    conditions = "\n".join(
        [
            "# ======入场：趋势向上 + 向上突破======",
            f'trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > {params["trend_ret60"]:.4f})',
            f'breakout = df["close"] >= df["high_lb"].shift(1) * (1.0 - {params["breakout_buffer"]:.4f})',
            f'vol_ok = df["vol_ratio"] >= {params["vol_ok"]:.2f}',
            f'dev_ok = df["dev_20"] <= {params["max_dev"]:.4f}',
            "buy_cond = trend_ok & breakout & vol_ok & dev_ok",
            "",
            "# ======出场：跌破通道 / 止盈 / 定期退出======",
            f"time_exit = buy_cond.shift({int(params['time_exit'])})",
            f'take_profit = df["ret_20"] >= {params["take_profit_ret20"]:.4f}',
            f'stop_loss = (df["close"] <= df["low_lb"].shift(1)) | (df["ret_5"] <= {params["stop_ret5"]:.4f})',
            "sell_cond = time_exit | take_profit | stop_loss",
            "buy_cond = buy_cond.fillna(False)",
            "sell_cond = sell_cond.fillna(False)",
        ]
    )
    return {"indicators": indicators, "topn_features": topn, "conditions": conditions}


def _build_breakout_guard_blocks(params: Dict[str, float]) -> Dict[str, str]:
    lookback = int(params["breakout_lb"])
    exit_lb = int(params["exit_lb"])
    indicators = "\n".join(
        [
            "# ======趋势突破 + 趋势保护（无未来函数）======",
            'df["ma20"] = df["close"].rolling(20, min_periods=20).mean()',
            'df["ma60"] = df["close"].rolling(60, min_periods=60).mean()',
            'df["ma120"] = df["close"].rolling(120, min_periods=120).mean()',
            'df["ret_1"] = df["close"].pct_change(1)',
            'df["ret_5"] = df["close"].pct_change(5)',
            'df["ret_20"] = df["close"].pct_change(20)',
            'df["ret_60"] = df["close"].pct_change(60)',
            'df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()',
            'df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()',
            'df["vol_ratio"] = df["volume"] / df["vol_ma_20"]',
            'df["vol_ratio"] = df["vol_ratio"].replace([np.inf, -np.inf], np.nan)',
            f'df["high_lb"] = df["high"].rolling({lookback}, min_periods={lookback}).max()',
            f'df["low_lb"] = df["low"].rolling({exit_lb}, min_periods={exit_lb}).min()',
            'df["dev_20"] = df["close"] / df["ma20"] - 1.0',
        ]
    )
    topn = "\n".join(
        [
            "# ======TopN 评分：趋势 + 动量 + 突破确认 ======",
            'trend_strength = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.1, upper=0.3)',
            'mom_60 = df["ret_60"].clip(lower=-0.4, upper=1.2)',
            'breakout_strength = (df["close"] / df["high_lb"].shift(1) - 1.0).clip(lower=-0.1, upper=0.4)',
            'vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.2, upper=2.5)',
            'vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.12)',
            "raw_score = (",
            "    1.1 * mom_60",
            "    + 0.9 * trend_strength",
            "    + 0.8 * breakout_strength",
            "    + 0.2 * vol_boost",
            "    - 0.6 * vol_penalty",
            ")",
            'df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)',
        ]
    )
    conditions = "\n".join(
        [
            "# ======入场：趋势向上 + 向上突破======",
            f'trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > {params["trend_ret60"]:.4f})',
            f'breakout = df["close"] >= df["high_lb"].shift(1) * (1.0 - {params["breakout_buffer"]:.4f})',
            f'vol_ok = df["vol_ratio"] >= {params["vol_ok"]:.2f}',
            f'dev_ok = df["dev_20"] <= {params["max_dev"]:.4f}',
            "buy_cond = trend_ok & breakout & vol_ok & dev_ok",
            "",
            "# ======出场：趋势破位 / 跌破通道 / 止盈 / 定期退出======",
            f"time_exit = buy_cond.shift({int(params['time_exit'])})",
            f'take_profit = df["ret_20"] >= {params["take_profit_ret20"]:.4f}',
            f'stop_loss = (df["close"] <= df["low_lb"].shift(1)) | (df["ret_5"] <= {params["stop_ret5"]:.4f})',
            'trend_break = (df["ma20"] < df["ma60"]) | (df["ret_20"] < 0.0)',
            "sell_cond = time_exit | take_profit | stop_loss | trend_break",
            "buy_cond = buy_cond.fillna(False)",
            "sell_cond = sell_cond.fillna(False)",
        ]
    )
    return {"indicators": indicators, "topn_features": topn, "conditions": conditions}


def _build_momentum_lowvol_blocks(params: Dict[str, float]) -> Dict[str, str]:
    indicators = "\n".join(
        [
            "# ======低波动动量（无未来函数）======",
            'df["ma20"] = df["close"].rolling(20, min_periods=20).mean()',
            'df["ma60"] = df["close"].rolling(60, min_periods=60).mean()',
            'df["ma120"] = df["close"].rolling(120, min_periods=120).mean()',
            'df["ret_1"] = df["close"].pct_change(1)',
            'df["ret_20"] = df["close"].pct_change(20)',
            'df["ret_60"] = df["close"].pct_change(60)',
            'df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()',
            'df["dev_20"] = df["close"] / df["ma20"] - 1.0',
        ]
    )
    topn = "\n".join(
        [
            "# ======TopN 评分：动量 + 趋势 - 波动 ======",
            'trend_strength = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.1, upper=0.3)',
            'mom_60 = df["ret_60"].clip(lower=-0.4, upper=1.2)',
            'mom_20 = df["ret_20"].clip(lower=-0.3, upper=0.8)',
            'vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.12)',
            "raw_score = (",
            "    1.1 * mom_60",
            "    + 0.6 * mom_20",
            "    + 0.6 * trend_strength",
            "    - 0.8 * vol_penalty",
            ")",
            'df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)',
        ]
    )
    conditions = "\n".join(
        [
            "# ======入场：强趋势 + 低波动 + 动量为正======",
            f'trend_ok = (df["ma20"] > df["ma60"]) & (df["ma60"] > df["ma120"]) & (df["ret_60"] > {params["ret60_min"]:.4f}) & (df["ret_20"] > {params["ret20_min"]:.4f})',
            f'vol_ok = df["vol_20"] <= {params["vol_max"]:.4f}',
            f'dev_ok = df["dev_20"] <= {params["max_dev"]:.4f}',
            "buy_cond = trend_ok & vol_ok & dev_ok",
            "",
            "# ======出场：趋势破位 / 定期退出 / 风险止损======",
            f"time_exit = buy_cond.shift({int(params['time_exit'])})",
            f'trend_break = (df["ma20"] < df["ma60"]) | (df["ret_20"] <= {params["ret20_break"]:.4f})',
            f'stop_loss = (df["ret_1"] <= {params["stop_ret1"]:.4f}) | (df["dev_20"] <= {params["stop_dev"]:.4f})',
            "sell_cond = time_exit | trend_break | stop_loss",
            "buy_cond = buy_cond.fillna(False)",
            "sell_cond = sell_cond.fillna(False)",
        ]
    )
    return {"indicators": indicators, "topn_features": topn, "conditions": conditions}


def _build_strategy_code(
    family: str,
    params: Dict[str, float],
    *,
    use_index_timing: bool,
    num_j: int,
    num_i: int,
) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    template = _replace_strategy_meta(template, use_index_timing=use_index_timing, num_j=num_j, num_i=num_i)
    blocks = _build_common_blocks(use_index_timing)
    if family == "oversold":
        blocks.update(_build_oversold_blocks(params))
    elif family == "trend_pullback":
        blocks.update(_build_trend_pullback_blocks(params))
    elif family == "trend_pullback_guard":
        blocks.update(_build_trend_pullback_guard_blocks(params))
    elif family == "breakout":
        blocks.update(_build_breakout_blocks(params))
    elif family == "breakout_guard":
        blocks.update(_build_breakout_guard_blocks(params))
    elif family == "momentum_lowvol":
        blocks.update(_build_momentum_lowvol_blocks(params))
    else:
        raise ValueError(f"unknown family: {family}")

    code = template
    for block_id, block in blocks.items():
        code = _replace_block(code, block_id, block)
    return code


def _calc_metrics(merged_df: pd.DataFrame) -> Tuple[float, float]:
    series = merged_df["sum_net_value"].astype(float)
    cum_return = float(series.iloc[-1] / series.iloc[0] - 1.0)
    drawdown = (series / series.cummax() - 1.0).min()
    max_drawdown = float(abs(drawdown))
    return cum_return, max_drawdown


def _run_one(
    family: str,
    params: Dict[str, float],
    *,
    use_index_timing: bool,
    num_j: int,
    num_i: int,
) -> RunResult:
    code = _build_strategy_code(
        family,
        params,
        use_index_timing=use_index_timing,
        num_j=num_j,
        num_i=num_i,
    )
    STRATEGY_PATH.write_text(code, encoding="utf-8")

    sys.modules.pop("strategy_module", None)
    clear_timing_cache()
    strategy = load_strategy(str(STRATEGY_PATH))
    set_strategy_module(strategy)

    store = create_store()
    clear_memory_outputs(store=store)

    merged_df = run_portfolio_backtest(
        start_time="20240101",
        end_time="20251231",
        trade_func=strategy.trade_function,
        fast_pipeline=True,
        store=store,
    )
    if merged_df is None or merged_df.empty:
        return RunResult(
            family=family,
            params=params,
            use_index_timing=use_index_timing,
            num_j=num_j,
            num_i=num_i,
            cum_return=-1.0,
            max_drawdown=1.0,
            signal_stocks=0,
            signal_days=0,
            avg_signals_per_day=0.0,
        )

    cum_return, max_drawdown = _calc_metrics(merged_df)
    signal_stocks = int(len(store.backtest_summary_df)) if store.backtest_summary_df is not None else 0
    if store.signal_daily_summary_df is not None and (not store.signal_daily_summary_df.empty):
        signal_days = int(len(store.signal_daily_summary_df))
        avg_signals = float(store.signal_daily_summary_df["signal_cnt"].mean())
    else:
        signal_days = 0
        avg_signals = 0.0

    return RunResult(
        family=family,
        params=params,
        use_index_timing=use_index_timing,
        num_j=num_j,
        num_i=num_i,
        cum_return=cum_return,
        max_drawdown=max_drawdown,
        signal_stocks=signal_stocks,
        signal_days=signal_days,
        avg_signals_per_day=avg_signals,
    )


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    candidates: List[Tuple[str, Dict[str, float], bool, int, int]] = []

    # ====== Family A: oversold rebound ======
    oversold_candidates = [
        dict(ret1_low=-0.12, ret1_high=-0.25, dev_low=-0.08, ret5_low=-0.08, stabilize=-0.02, vol_ok=1.0, time_exit=5, mean_revert=-0.01, stop_dev=-0.15, stop_ret1=-0.10, trend_ret20=-0.05),
        dict(ret1_low=-0.12, ret1_high=-0.25, dev_low=-0.08, ret5_low=-0.08, stabilize=0.0, vol_ok=1.0, time_exit=5, mean_revert=-0.005, stop_dev=-0.12, stop_ret1=-0.08, trend_ret20=0.0),
        dict(ret1_low=-0.12, ret1_high=-0.25, dev_low=-0.10, ret5_low=-0.10, stabilize=0.01, vol_ok=1.1, time_exit=6, mean_revert=0.0, stop_dev=-0.12, stop_ret1=-0.08, trend_ret20=0.02),
        dict(ret1_low=-0.10, ret1_high=-0.22, dev_low=-0.06, ret5_low=-0.06, stabilize=0.0, vol_ok=0.9, time_exit=4, mean_revert=-0.005, stop_dev=-0.10, stop_ret1=-0.06, trend_ret20=0.0),
        dict(ret1_low=-0.10, ret1_high=-0.22, dev_low=-0.08, ret5_low=-0.08, stabilize=0.0, vol_ok=1.0, time_exit=4, mean_revert=-0.005, stop_dev=-0.10, stop_ret1=-0.06, trend_ret20=0.02),
        dict(ret1_low=-0.14, ret1_high=-0.28, dev_low=-0.10, ret5_low=-0.10, stabilize=0.01, vol_ok=1.2, time_exit=6, mean_revert=-0.005, stop_dev=-0.15, stop_ret1=-0.10, trend_ret20=0.0),
        dict(ret1_low=-0.12, ret1_high=-0.22, dev_low=-0.06, ret5_low=-0.08, stabilize=-0.01, vol_ok=1.0, time_exit=4, mean_revert=-0.005, stop_dev=-0.10, stop_ret1=-0.07, trend_ret20=0.0),
        dict(ret1_low=-0.08, ret1_high=-0.20, dev_low=-0.05, ret5_low=-0.05, stabilize=0.0, vol_ok=0.9, time_exit=4, mean_revert=-0.005, stop_dev=-0.10, stop_ret1=-0.06, trend_ret20=0.02),
    ]
    for params in oversold_candidates:
        candidates.append(("oversold", params, False, 1, 1))

    oversold_timing = [
        oversold_candidates[1],
        oversold_candidates[2],
        oversold_candidates[4],
    ]
    for params in oversold_timing:
        candidates.append(("oversold", params, True, 1, 1))

    oversold_diversify = [
        oversold_candidates[0],
        oversold_candidates[1],
    ]
    for params in oversold_diversify:
        candidates.append(("oversold", params, False, 2, 1))
        candidates.append(("oversold", params, False, 3, 1))

    # ====== Family B: trend pullback ======
    pullback_candidates = [
        dict(trend_ret60=0.10, pullback_high=-0.04, pullback_low=-0.10, rebound_ret1=0.0, vol_ok=0.8, time_exit=12, take_profit_dev=0.06, take_profit_ret5=0.08, stop_dev=-0.10, stop_ret1=-0.08),
        dict(trend_ret60=0.15, pullback_high=-0.05, pullback_low=-0.12, rebound_ret1=0.0, vol_ok=1.0, time_exit=12, take_profit_dev=0.08, take_profit_ret5=0.10, stop_dev=-0.12, stop_ret1=-0.08),
        dict(trend_ret60=0.20, pullback_high=-0.04, pullback_low=-0.10, rebound_ret1=0.01, vol_ok=1.0, time_exit=15, take_profit_dev=0.10, take_profit_ret5=0.12, stop_dev=-0.12, stop_ret1=-0.10),
        dict(trend_ret60=0.12, pullback_high=-0.03, pullback_low=-0.08, rebound_ret1=0.01, vol_ok=0.9, time_exit=10, take_profit_dev=0.06, take_profit_ret5=0.08, stop_dev=-0.10, stop_ret1=-0.08),
        dict(trend_ret60=0.12, pullback_high=-0.02, pullback_low=-0.06, rebound_ret1=0.01, vol_ok=1.0, time_exit=8, take_profit_dev=0.06, take_profit_ret5=0.08, stop_dev=-0.08, stop_ret1=-0.06),
        dict(trend_ret60=0.18, pullback_high=-0.03, pullback_low=-0.08, rebound_ret1=0.01, vol_ok=1.0, time_exit=10, take_profit_dev=0.08, take_profit_ret5=0.10, stop_dev=-0.10, stop_ret1=-0.08),
    ]
    for params in pullback_candidates:
        candidates.append(("trend_pullback", params, False, 1, 1))

    pullback_timing = [
        pullback_candidates[1],
        pullback_candidates[2],
        pullback_candidates[3],
    ]
    for params in pullback_timing:
        candidates.append(("trend_pullback", params, True, 1, 1))

    # ====== Family B2: trend pullback guard ======
    guard_candidates = [
        dict(trend_ret60=0.12, pullback_high=-0.03, pullback_low=-0.08, rebound_ret1=0.01, vol_ok=0.9, time_exit=10, take_profit_dev=0.06, take_profit_ret5=0.08, stop_dev=-0.10, stop_ret1=-0.08, ret20_min=0.02, ret20_break=-0.03),
        dict(trend_ret60=0.15, pullback_high=-0.04, pullback_low=-0.10, rebound_ret1=0.01, vol_ok=1.0, time_exit=12, take_profit_dev=0.08, take_profit_ret5=0.10, stop_dev=-0.10, stop_ret1=-0.08, ret20_min=0.03, ret20_break=-0.04),
        dict(trend_ret60=0.20, pullback_high=-0.03, pullback_low=-0.08, rebound_ret1=0.01, vol_ok=1.0, time_exit=12, take_profit_dev=0.08, take_profit_ret5=0.10, stop_dev=-0.08, stop_ret1=-0.06, ret20_min=0.05, ret20_break=-0.05),
        dict(trend_ret60=0.10, pullback_high=-0.05, pullback_low=-0.12, rebound_ret1=0.0, vol_ok=0.8, time_exit=12, take_profit_dev=0.06, take_profit_ret5=0.08, stop_dev=-0.10, stop_ret1=-0.08, ret20_min=0.01, ret20_break=-0.03),
    ]
    for params in guard_candidates:
        candidates.append(("trend_pullback_guard", params, False, 1, 1))

    guard_timing = [
        guard_candidates[1],
        guard_candidates[2],
    ]
    for params in guard_timing:
        candidates.append(("trend_pullback_guard", params, True, 1, 1))

    # ====== Family B3: momentum low volatility ======
    momentum_candidates = [
        dict(ret60_min=0.20, ret20_min=0.05, vol_max=0.060, max_dev=0.12, time_exit=20, stop_ret1=-0.08, stop_dev=-0.12, ret20_break=-0.02),
        dict(ret60_min=0.15, ret20_min=0.03, vol_max=0.070, max_dev=0.10, time_exit=15, stop_ret1=-0.06, stop_dev=-0.10, ret20_break=-0.03),
        dict(ret60_min=0.10, ret20_min=0.02, vol_max=0.080, max_dev=0.15, time_exit=15, stop_ret1=-0.08, stop_dev=-0.12, ret20_break=-0.03),
        dict(ret60_min=0.25, ret20_min=0.08, vol_max=0.050, max_dev=0.10, time_exit=20, stop_ret1=-0.06, stop_dev=-0.10, ret20_break=-0.02),
    ]
    for params in momentum_candidates:
        candidates.append(("momentum_lowvol", params, False, 1, 1))

    momentum_timing = [
        momentum_candidates[0],
        momentum_candidates[3],
    ]
    for params in momentum_timing:
        candidates.append(("momentum_lowvol", params, True, 1, 1))

    # ====== Family C: trend breakout ======
    breakout_candidates = [
        dict(trend_ret60=0.10, breakout_lb=20, exit_lb=10, breakout_buffer=0.0, vol_ok=1.0, max_dev=0.12, time_exit=20, take_profit_ret20=0.25, stop_ret5=-0.06),
        dict(trend_ret60=0.15, breakout_lb=20, exit_lb=10, breakout_buffer=0.005, vol_ok=0.9, max_dev=0.15, time_exit=25, take_profit_ret20=0.30, stop_ret5=-0.06),
        dict(trend_ret60=0.20, breakout_lb=55, exit_lb=20, breakout_buffer=0.0, vol_ok=1.0, max_dev=0.18, time_exit=30, take_profit_ret20=0.35, stop_ret5=-0.08),
        dict(trend_ret60=0.08, breakout_lb=20, exit_lb=10, breakout_buffer=0.01, vol_ok=0.8, max_dev=0.10, time_exit=15, take_profit_ret20=0.20, stop_ret5=-0.05),
        dict(trend_ret60=0.12, breakout_lb=30, exit_lb=15, breakout_buffer=0.0, vol_ok=1.1, max_dev=0.12, time_exit=20, take_profit_ret20=0.25, stop_ret5=-0.06),
        dict(trend_ret60=0.18, breakout_lb=55, exit_lb=20, breakout_buffer=0.005, vol_ok=1.0, max_dev=0.15, time_exit=25, take_profit_ret20=0.30, stop_ret5=-0.07),
    ]
    for params in breakout_candidates:
        candidates.append(("breakout", params, False, 1, 1))

    breakout_timing = [
        breakout_candidates[1],
        breakout_candidates[2],
    ]
    for params in breakout_timing:
        candidates.append(("breakout", params, True, 1, 1))

    breakout_diversify = [
        breakout_candidates[0],
    ]
    for params in breakout_diversify:
        candidates.append(("breakout", params, False, 3, 1))
        candidates.append(("breakout", params, False, 5, 2))

    family_filter = os.environ.get("GRID_FAMILY", "").strip().lower()
    if family_filter:
        candidates = [c for c in candidates if c[0] == family_filter]

    results: List[RunResult] = []
    t0 = time.time()
    total = len(candidates)
    for idx, (family, params, use_index_timing, num_j, num_i) in enumerate(candidates, start=1):
        print(
            f"\n[GRID] {idx}/{total} family={family} timing={use_index_timing} portfolio={num_j}x{num_i}"
        )
        print(json.dumps(params, ensure_ascii=False))
        try:
            res = _run_one(family, params, use_index_timing=use_index_timing, num_j=num_j, num_i=num_i)
            results.append(res)
            print(f"[GRID] return={res.cum_return:.4f} dd={res.max_drawdown:.4f} stocks={res.signal_stocks}")
        except Exception as e:
            print(f"[GRID] failed: {e}")

    if not results:
        print("no results")
        return 1

    df = pd.DataFrame([r.__dict__ for r in results])
    df_sorted = df.sort_values(["cum_return", "max_drawdown"], ascending=[False, True])
    qualified = df_sorted[(df_sorted["cum_return"] >= 1.0) & (df_sorted["max_drawdown"] <= 0.15)]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUTPUT_DIR / "grid_results.csv"
    df_sorted.to_csv(out_path, index=False, encoding="utf-8-sig")

    best_tag = "overall"
    if not qualified.empty:
        best = qualified.iloc[0].to_dict()
        best_tag = "qualified"
    else:
        best = df_sorted.iloc[0].to_dict()

    best_code = _build_strategy_code(
        best["family"],
        best["params"],
        use_index_timing=bool(best["use_index_timing"]),
        num_j=int(best["num_j"]),
        num_i=int(best["num_i"]),
    )
    BEST_PATH.write_text(best_code, encoding="utf-8")

    elapsed = time.time() - t0
    print(f"\n[GRID] done in {elapsed:.1f}s, results saved to {out_path}")
    print(f"[GRID] best ({best_tag}):")
    print(json.dumps(best, ensure_ascii=False, indent=2))
    print(f"[GRID] best strategy saved to {BEST_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
