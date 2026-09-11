from __future__ import annotations
from strategies.api import build_shared_panel_feature_graph

from strategies.api import resolve_backtest_window
from data.timing_readers import (
    read_index_for_timing,
)

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch

import numpy as np
import pandas as pd
from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_required_columns,
)
from strategies.api import apply_guardrails
from strategies.api import PANEL_SORTED_ATTR

# ==========================================================
# AI 策略元信息（允许 AI 修改）
# 作用：
# - 滚动组合维度：paper_trading_data.py 会生成 df_1_1, df_1_2, df_2_1... 共 num_j * num_i 个仓位
# 约束：
# - sort_spec 必填；必须在 _compute_panel_signals 返回的 panel 中存在
# - 系统会自动使用 stock_code 作为稳定排序的最后一层（无需配置）
# - sort_spec 支持三种写法：
#     1) "-a, b"（逗号分隔字符串）
#     2) ["-a", "b"]（列表）
#     3) [("a", False), ("b", True)]（二元组列表，False=降序）
# ==========================================================
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 1,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
}

# ==========================================================
# AI 修改提示（务必遵守）
# - 择时逻辑通过公共函数 apply_timing_filter 调用 build_time_ok
# - 是否启用择时通过 STRATEGY_META["use_index_timing"] 控制
# - 风控通过 STRATEGY_META["risk_control"] 控制（enable_nv/enable_dd）
# - time_ok: bool，True=允许买入；仅影响 buy_cond
# - score: sort_spec 必填时，必须提供对应字段，必须数值型，NaN 建议填极小值
# - 策略只返回 raw buy/sell；direction、标准 signal 和 next_up_limit_ok 由框架 finalization 写入
# ==========================================================

# ==========================================================
# AI 择时函数（固定名称，AI 决策择时逻辑）
# - 仅修改 build_time_ok中的<editable> 区域
# 约定：返回带 time_ok 列的指数 df
# ==========================================================
def build_time_ok(stock_code: str) -> pd.DataFrame:
    """计算择时信号并返回指数 df（需包含 trade_date/time_ok）。"""
    cfg, start_date, end_date = resolve_backtest_window(stock_code)
    # 约定：time_ok 按 trade_date 对齐，避免未来函数。
    stock_code = str(stock_code or "").strip().upper()
    if not stock_code:
        stock_code = "UNKNOWN"
    #<editable id="index_code">
    index_code = "399006.SZ"
    #</editable>
    index_df = read_index_for_timing(
        index_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    if "trade_date" not in index_df.columns or "close" not in index_df.columns:
        raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    #<editable id="timing_filter">
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    idx_signal = (index_df["ret10"] > -0.0800) & (index_df["ret20"] > -0.1200)
    index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
    #</editable>
    return index_df


_PANEL_ROW_ORDER = "__panel_row_order__"
_PANEL_FEATURE_COLUMNS = (
    "ma_fast",
    "ma_mid",
    "ma_slow",
    "ret_1",
    "ret_3",
    "ret_5",
    "ret_20",
    "ret_60",
    "vol_ma_30",
    "vol_ratio",
    "ma_fast_slope",
    "range_pct",
    "body_pct",
    "lower_shadow_pct",
    "upper_shadow_pct",
    "close_pos",
    "rsi_6",
)


def _prepare_panel_frame(panel: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    source_marked_sorted = panel.attrs.get(PANEL_SORTED_ATTR) is True
    out = normalize_columns(panel.copy())
    out = parse_trade_date(out)
    validate_required_columns(out)
    if _PANEL_ROW_ORDER in out.columns:
        raise ValueError(f"panel column is reserved: {_PANEL_ROW_ORDER}")
    duplicate_mask = out.duplicated(["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        sample = (
            out.loc[duplicate_mask, ["stock_code", "trade_date"]]
            .head(10)
            .to_dict(orient="records")
        )
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")
    out[_PANEL_ROW_ORDER] = np.arange(len(out), dtype="int64")
    out = out.sort_values(
        ["stock_code", "trade_date", _PANEL_ROW_ORDER],
        kind="mergesort",
    ).reset_index(drop=True)
    return out, source_marked_sorted


def _restore_panel_order(out: pd.DataFrame, *, source_marked_sorted: bool) -> pd.DataFrame:
    out = (
        out.sort_values(_PANEL_ROW_ORDER, kind="mergesort")
        .drop(columns=[_PANEL_ROW_ORDER])
        .reset_index(drop=True)
    )
    if source_marked_sorted:
        out.attrs[PANEL_SORTED_ATTR] = True
    else:
        out.attrs.pop(PANEL_SORTED_ATTR, None)
    return out


def _restore_signal_order(
    buy_raw: pd.Series,
    sell_raw: pd.Series,
    out: pd.DataFrame,
    *,
    source_marked_sorted: bool,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    positions = np.argsort(
        out[_PANEL_ROW_ORDER].to_numpy(copy=False),
        kind="stable",
    )
    return (
        buy_raw.iloc[positions].reset_index(drop=True),
        sell_raw.iloc[positions].reset_index(drop=True),
        _restore_panel_order(out, source_marked_sorted=source_marked_sorted),
    )


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return (
        grouped[column]
        .rolling(window, min_periods=window)
        .mean()
        .reset_index(level=0, drop=True)
    )


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    out, source_marked_sorted = _prepare_panel_frame(panel)
    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    out["ma_fast"] = _group_rolling_mean(grouped, "close", 20)
    out["ma_mid"] = _group_rolling_mean(grouped, "close", 60)
    out["ma_slow"] = _group_rolling_mean(grouped, "close", 120)
    for window in (1, 3, 5, 20, 60):
        out[f"ret_{window}"] = close / grouped["close"].shift(window) - 1.0
    out["vol_ma_30"] = _group_rolling_mean(grouped, "volume", 30)
    out["vol_ratio"] = (out["volume"] / out["vol_ma_30"]).replace(
        [np.inf, -np.inf], np.nan
    )
    out["ma_fast_slope"] = out["ma_fast"] - grouped["ma_fast"].shift(3)
    out["range_pct"] = (out["high"] - out["low"]) / out["close"]
    candle_range = (out["high"] - out["low"]).replace(0, np.nan)
    body = (out["close"] - out["open"]).abs()
    lower_shadow = (out[["open", "close"]].min(axis=1) - out["low"]).clip(lower=0)
    upper_shadow = (out["high"] - out[["open", "close"]].max(axis=1)).clip(lower=0)
    out["body_pct"] = body / candle_range
    out["lower_shadow_pct"] = lower_shadow / candle_range
    out["upper_shadow_pct"] = upper_shadow / candle_range
    out["close_pos"] = (out["close"] - out["low"]) / candle_range
    delta = grouped["close"].diff()
    gain = (
        delta.clip(lower=0)
        .groupby(out["stock_code"], sort=False)
        .rolling(6, min_periods=6)
        .mean()
        .reset_index(level=0, drop=True)
    )
    loss = (
        (-delta.clip(upper=0))
        .groupby(out["stock_code"], sort=False)
        .rolling(6, min_periods=6)
        .mean()
        .reset_index(level=0, drop=True)
    )
    rs = gain / loss
    out["rsi_6"] = 100 - (100 / (1 + rs))
    return _restore_panel_order(out, source_marked_sorted=source_marked_sorted)


def _compute_panel_signals(
    panel: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    missing = sorted(set(_PANEL_FEATURE_COLUMNS) - set(panel.columns), key=str.casefold)
    if missing:
        raise ValueError(f"panel signal stage is missing declared feature columns: {missing}")
    out, source_marked_sorted = _prepare_panel_frame(panel)
    codes = out["stock_code"]

    drop_score = (-out["ret_1"]).clip(lower=0.0, upper=0.08)
    vol_score = (out["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
    trend_score = (out["ma_fast"] / out["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
    body_score = out["body_pct"].clip(lower=0.0, upper=1.0)
    close_score = out["close_pos"].clip(lower=0.0, upper=1.0)
    upper_penalty = out["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = (
        0.7 * drop_score
        + 0.6 * vol_score
        + 0.8 * trend_score
        + 0.5 * body_score
        + 1.0 * close_score
        - 0.8 * upper_penalty
    )
    out["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    trend_ok = (
        (out["ma_fast"] > out["ma_mid"])
        & (out["ma_mid"] > out["ma_slow"])
        & (out["ret_60"] > 0.0500)
    )
    drop_ok = (out["ret_1"] <= -0.0280) & (out["ret_1"] >= -0.0460)
    range_ok = out["range_pct"] >= 0.06
    shape_ok = (
        (out["body_pct"] >= 0.2850)
        & (out["lower_shadow_pct"] <= 0.20)
        & (out["upper_shadow_pct"] <= 0.2600)
        & (out["close_pos"] >= 0.0200)
    )
    buy_cond = (
        trend_ok & drop_ok & range_ok & shape_ok & (out["vol_ratio"] >= 1.6250)
    ).fillna(False)
    time_exit = buy_cond.groupby(codes, sort=False).shift(4)
    take_profit = (out["ret_1"] >= 0.0120) | (out["ret_3"] >= 0.0260)
    stop_loss = (
        (out["ret_1"] <= -0.0430)
        | (out["ret_3"] <= -0.0520)
        | (out["close"] < out["ma_fast"])
    )
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)
    buy_raw, sell_raw, out = apply_guardrails(
        out,
        buy_cond,
        sell_cond,
        STRATEGY_META["sort_spec"],
    )
    return _restore_signal_order(
        buy_raw,
        sell_raw,
        out,
        source_marked_sorted=source_marked_sorted,
    )


# ==========================================================
# 主策略函数
# ==========================================================
class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_panel_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
    build_time_ok = staticmethod(build_time_ok)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_chase_momentum_breakout",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=("ma_fast", "ma_mid", "ma_slow", "ret_1", "ret_3", "ret_5", "ret_20", "ret_60", "vol_ma_30", "vol_ratio", "ma_fast_slope", "range_pct", "body_pct", "lower_shadow_pct", "upper_shadow_pct", "close_pos", "rsi_6"),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
