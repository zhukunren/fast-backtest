"""Codex 单策略迭代的中性可运行接口。

策略只生成因果特征、买卖意图和同日 TopN 候选优先级。Codex 可以自由添加指标、函数、类、
模型和项目公开 API；这里没有 editable zone 或复杂度限制。固定 runtime 负责标准信号、下一根
K 线成交、可交易性、持仓、现金、费用、组合风控和净值。

普通策略修改作者 hooks，并同步声明共享特征图的输入和输出。横截面、择时、额外字段和其他
能力仅在策略确实需要时按需查询 capability 或框架源码，不在默认模板中展开。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_index_time_ok,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import build_board_time_ok as _build_board_time_ok

# 最小 metadata 合同：
# - required_fields 记录全部真实输入依赖；基础 OHLCV 之外的源字段还必须同时写入
#   price_columns，后者才会请求运行时加载该列。
# - sort_spec 只声明同日买入候选优先级。候选行上的每个排序值必须是有限实数；bool、NaN、
#   +inf/-inf 和数字字符串都会使本轮无效。
# - top_n 和组合槽位总数由 portfolio_num_j * portfolio_num_i 推导，不要另写 top_n。
# - 横截面、择时、板块、额外字段、风控或 panel 能力只在策略需要时按需查询：
#   python tools/codex_strategy.py capabilities --runtime v1 --id <capability> --json
#   详细合同见 strategies/API.md 和 strategies/templates/AI_STRATEGY_CONTRACT.md。


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "web_12e8bc2e83eb49999c33ce8d171bb1b7",
    "hypothesis": (
        "Early multi-week momentum near a prior high, confirmed by volume and selected outside a crowded "
        "intermediate market-momentum regime, should persist better than short-lived momentum spikes."
    ),
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "universe_assumption": {
        "source": "runtime",
        "locked": False,
        "notes": "The runtime supplies the configured A-share growth-board universe and applies its exclusions.",
    },
    "validation": {
        "train_period": ["2024-01-01", "2025-12-31"],
        "test_period": ["2026-01-01", "2026-10-13"],
    },
    "expected_market_regimes": ["broad_uptrend", "trend_continuation"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {"source_col": "mf_above_ma20", "output_col": "market_breadth_ma20", "agg": "mean"},
        {"source_col": "momentum_20", "output_col": "market_momentum_20", "agg": "mean"},
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}

STRATEGY_SEMANTICS = {
    "strategy_type": "trend_momentum",
    "market": "A_share",
    "timeframe": "daily",
    "holding_period": "short_to_medium",
    "primary_signals": [
        "price_trend",
        "breakout",
        "volume_confirmation",
        "market_regime",
        "momentum_rank",
    ],
    "risk_profile": "active",
}

STRATEGY_DESCRIPTION = {
    "entry": "在市场宽度健康且全市场平均 20 日动量不处于拥挤过渡区时，选择接近 55 日前高、均线多头排列且由温和量能确认的趋势。",
    "exit": "长趋势转空、60 日动量显著转负、从 55 日高点回撤 20% 或出现极端放量大跌时离场。",
    "ranking": "提高 60 日动量在排序中的权重，优先中期趋势更强而短线不过热的候选，并温和参考长期趋势阶段、流动性与波动率分层。",
    "risk": "不使用可能令槽位长期低暴露的组合回撤缩放；以 55 日高点回撤、趋势失效、动量转负和极端放量下跌控制个股风险。",
    "data_assumptions": "所有信号仅使用当日收盘后已知的本股历史日线，交易由引擎在下一交易日执行。",
}
STRATEGY_LIMITS: dict[str, int] = {}


# 数据合同（完整 panel 公式路径）
#
# 输入 df：
# - sealed panel 的完整日线行情；行已按 stock_code、trade_date 稳定升序排列。
# - 任何 rolling/shift/pct_change 都必须通过 df.groupby("stock_code", sort=False) 计算。
# - index 是无重复的 RangeIndex；不要自行假定其起点，全部返回 Series 必须严格使用实际 df.index。
# - trade_date 是无缺失的 pandas datetime 类型；stock_code 是非空证券代码。
# - open/high/low/close/volume 是无缺失数值列；还可能包含 price_columns 请求的额外行情列。
#
# _compute_panel_signals 返回：
# - buy_cond：bool Series，index 必须完全等于 out.index；True 仅表示进入买入候选。
# - sell_cond：bool Series，index 必须完全等于 out.index；True 仅表示退出意图。
# - out：与输入保持相同行数、trade_date/stock_code 键值、行序和原始 OHLCV，可新增派生列。
# - STRATEGY_META["sort_spec"] 引用的每个列都必须存在且为可排序数值，需显式处理 NaN/inf。
#
# 不要 dropna 删除行情行，不要改写原始 OHLCV，不要直接写标准信号列。公式必须保持完整 panel
# 行数、键和顺序；框架负责最终信号过滤、可成交性和组合执行。
#
# 内存合同：复用框架已排序的只读输入，不再次排序或深拷贝完整 panel。特征只返回键和后续
# 真正消费的派生列；临时 rolling/布尔数组用完即释放，不全部挂到 out 上。信号阶段只新增列，
# 不原地修改共享列或 to_numpy(copy=False) 的视图。保持原有数值精度，不以 float32 降精度过关。


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """生成趋势量价买入候选和不依赖持仓状态的明确离场意图。"""
    out = df.copy(deep=False)
    close = out["close"]
    trend_extension = close / out["ma_20"] - 1.0

    history_ok = out[["momentum_5", "momentum_20", "momentum_60", "ma_60", "prior_high_55"]].notna().all(axis=1)
    trend_ok = (close > out["ma_20"]) & (out["ma_20"] > out["ma_60"])
    momentum_ok = (
        out["momentum_20"].between(0.03, 0.16)
        & out["momentum_60"].between(0.08, 0.32)
        & out["ret_1"].between(0.0, 0.04)
    )
    breakout_ok = (close >= out["prior_high_55"] * 0.975) & out["breakout_strength"].between(-0.025, 0.10)
    volume_ok = out["volume_ratio"].between(0.95, 1.80)
    extension_ok = trend_extension.between(0.0, 0.12)
    breadth_ok = out["market_breadth_ma20"].between(0.65, 0.88)
    market_regime_ok = (out["market_momentum_20"] < 0.03) | (out["market_momentum_20"] > 0.06)
    buy_cond = (
        history_ok
        & trend_ok
        & momentum_ok
        & breakout_ok
        & volume_ok
        & extension_ok
        & breadth_ok
        & market_regime_ok
    ).fillna(False)

    trend_break = (close < out["ma_20"]) & (out["ma_20"] < out["ma_60"])
    momentum_break = out["momentum_60"] < -0.03
    trailing_break = close < out["rolling_high_55"] * 0.80
    volume_reversal = (out["ret_1"] < -0.10) & (out["volume_ratio"] > 3.00)
    sell_cond = (trend_break | momentum_break | trailing_break | volume_reversal).fillna(False)
    return buy_cond, sell_cond, out


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """返回相同键行和 metadata 声明的市场特征源。

    输入是完整 panel。输出必须保持全部 trade_date/stock_code 键行及顺序，并包含
    market_rank_specs、market_aggregate_specs 和 passthrough 声明的源列。框架随后按位置计算
    横截面排名或按日聚合。返回全部策略特征及两个键列；派生特征及其顺序与共享 graph 声明一致。
    无需返回 OHLCV；若带回原始输入列，其值必须保持不变。不得修改原始行情。
    """
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)

    out["ret_1"] = grouped["close"].pct_change()
    out["momentum_5"] = grouped["close"].pct_change(5)
    out["momentum_20"] = grouped["close"].pct_change(20)
    out["momentum_60"] = grouped["close"].pct_change(60)
    out["momentum_120"] = grouped["close"].pct_change(120)
    out["ma_20"] = grouped["close"].transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    out["ma_60"] = grouped["close"].transform(
        lambda values: values.rolling(60, min_periods=60).mean()
    )
    prior_volume_20 = grouped["volume"].transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).mean()
    )
    out["volume_ratio"] = (df["volume"] / prior_volume_20).replace([np.inf, -np.inf], np.nan)
    out["amount_ma_20"] = grouped["amount"].transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).mean()
    )
    out["volatility_20"] = out["ret_1"].groupby(df["stock_code"], sort=False).transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).std()
    )
    out["prior_high_55"] = grouped["high"].transform(
        lambda values: values.shift(1).rolling(55, min_periods=55).max()
    )
    out["rolling_high_55"] = grouped["high"].transform(
        lambda values: values.rolling(55, min_periods=55).max()
    )
    out["breakout_strength"] = (df["close"] / out["prior_high_55"] - 1.0).replace(
        [np.inf, -np.inf], np.nan
    )

    out["mf_above_ma20"] = (df["close"] > out["ma_20"]).fillna(False).astype(float)
    trend_extension = (df["close"] / out["ma_20"] - 1.0).clip(lower=0.0, upper=0.30)
    volume_excess = (out["volume_ratio"] - 1.30).abs().clip(lower=0.0, upper=4.0)
    early_trend_bonus = (out["momentum_120"].notna() & (out["momentum_120"] <= 0.10)).astype(float) * 0.05
    long_term_hot_penalty = ((out["momentum_120"].isna()) | (out["momentum_120"] > 0.40)).astype(float) * 0.05
    liquidity_edge_bonus = (
        (out["amount_ma_20"] < 70_000.0) | (out["amount_ma_20"] > 400_000.0)
    ).fillna(False).astype(float) * 0.20
    volatility_edge_bonus = (
        (out["volatility_20"] < 0.021) | (out["volatility_20"] > 0.033)
    ).fillna(False).astype(float) * 0.10
    priority = (
        5.00 * out["momentum_60"].clip(lower=-0.50, upper=2.00)
        - 3.00 * out["momentum_5"].clip(lower=-0.30, upper=0.50)
        - 3.00 * out["ret_1"].clip(lower=-0.20, upper=0.20)
        - 0.25 * volume_excess
        - 0.75 * trend_extension
        + early_trend_bonus
        - long_term_hot_penalty
        + liquidity_edge_bonus
        + volatility_edge_bonus
    )
    out["candidate_priority"] = priority.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    return out


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    """从按日期升序的指数日线返回对齐 bool Series。

    默认字段为 trade_date/open/high/low/close/volume/amount。仅在 use_index_timing=True 时
    生效；False 只过滤新买入，不直接卖出现有持仓。
    """
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    """从单个板块指数的升序日线返回对齐 bool Series。

    默认字段为 trade_date/open/high/low/close/volume。仅在 use_board_timing=True 时生效；
    False 只过滤该板块的新买入，不直接卖出现有持仓。
    """
    return pd.Series(True, index=board_df.index, dtype=bool)


# 框架装配：回测引擎调用下列入口。修改特征 hook 后还需同步下方 graph 的输入/输出声明；
# 不应在策略逻辑中主动调用、复制或重写这些 wrapper、交易状态机或 guardrail。
def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META, build_board_timing_signal=build_board_timing_signal, board_code=board_code
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)


# 生产 descriptor 必须拥有编译后的共享特征计划。input_names 声明特征公式读取的行情列，
# output_names 必须与 compute_features 返回的列及顺序完全一致；不能使用旧版 FeatureGraph。
# 所有时序特征放在 _compute_panel_features 中，信号 hook 消费已物化的列，不重复计算特征。
FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="web_12e8bc2e83eb49999c33ce8d171bb1b7_trend_momentum",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=(
        "ret_1",
        "momentum_5",
        "momentum_20",
        "momentum_60",
        "momentum_120",
        "ma_20",
        "ma_60",
        "volume_ratio",
        "amount_ma_20",
        "volatility_20",
        "prior_high_55",
        "rolling_high_55",
        "breakout_strength",
        "mf_above_ma20",
        "candidate_priority",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
