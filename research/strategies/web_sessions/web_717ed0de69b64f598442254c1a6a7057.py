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
    apply_guardrails,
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
    "name": "web_717ed0de69b64f598442254c1a6a7057",
    "hypothesis": "中期上升趋势中的缩量回调在价格企稳后具有延续性，修复更强的股票后续表现更好。",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "index_code": "399006.SZ",
    "index_timing_columns": ["trade_date", "open", "high", "low", "close", "volume"],
    "use_index_timing": True,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "source_col": "market_ret20_source",
            "output_col": "market_ret20_mean",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "market_ret60_source",
            "output_col": "market_ret60_mean",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "market_trend_source",
            "output_col": "market_trend_breadth",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
    "holding_period": "medium",
    "primary_signals": ["uptrend", "volume_contraction", "pullback_stabilization", "trend_failure"],
}

STRATEGY_DESCRIPTION = {
    "entry": "在中期均线多头且继续上行时，选择从近期高点适度回撤、回调阶段缩量并于当日出现价格企稳的股票。",
    "exit": "收盘跌破中期均线缓冲区、短中期均线结构转坏，或短线破位时发出趋势失效离场意图。",
    "ranking": "按当日修复力度、K线收盘位置、回撤质量、缩量程度和中期趋势强度综合降序排列。",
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
    """生成缩量回调后的企稳候选、趋势失效退出和修复强度排序。"""
    out = df.copy(deep=False)
    history_ok = out["ma60"].notna() & out["prior_high20"].notna() & out["volume_ratio_5_20"].notna()
    trend_ok = (
        (out["close"] > out["ma60"] * 1.01)
        & (out["trend_gap"] > 0.01)
        & (out["trend_gap"] < 0.18)
        & (out["ma60_slope10"] > 0.002)
    )
    pullback_ok = (
        (out["pullback_depth"] >= -0.11)
        & (out["pullback_depth"] <= -0.018)
        & (out["ret5"] > -0.09)
        & (out["ret5"] < 0.025)
        & (out["volume_ratio_5_20"] < 0.90)
    )
    stabilization_ok = (
        (out["ret1"] > 0.002)
        & (out["ret1"] < 0.065)
        & (out["close"] > out["open"])
        & (out["range_position"] >= 0.58)
        & (out["low"] >= out["prev_low"] * 0.992)
        & (out["close_to_ma20"] >= -0.025)
    )
    market_ok = (
        out["market_ret20_mean"].between(0.01, 0.08)
        & out["market_ret60_mean"].between(0.02, 0.18)
        & out["market_trend_breadth"].between(0.40, 0.75)
    )
    buy_cond = (history_ok & trend_ok & pullback_ok & stabilization_ok & market_ok).fillna(False)

    short_breakdown = (out["close"] < out["ma20"] * 0.965) & (out["ret5"] < -0.035) & (out["ret1"] < 0.0)
    medium_trend_failure = (out["close"] < out["ma60"] * 0.985) | (
        (out["ma20"] < out["ma60"] * 0.995) & (out["ma60_slope10"] <= 0.0)
    )
    sell_cond = (history_ok & (short_breakdown | medium_trend_failure)).fillna(False)

    low_volatility = (1.0 - out["volatility20"] / 0.04).clip(0.0, 1.0)
    medium_momentum = (out["market_ret20_source"] / 0.12).clip(0.0, 1.0)
    rising_average = (out["ma20_slope5"] / 0.03).clip(0.0, 1.0)
    pullback_quality = (1.0 - (out["pullback_depth"] + 0.04).abs() / 0.06).clip(0.0, 1.0)
    score = 0.30 * low_volatility + 0.30 * medium_momentum + 0.20 * rising_average + 0.20 * pullback_quality
    out["candidate_priority"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    out.loc[~buy_cond, "candidate_priority"] = -1e9
    return apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """返回相同键行和 metadata 声明的市场特征源。

    输入是完整 panel。输出必须保持全部 trade_date/stock_code 键行及顺序，并包含
    market_rank_specs、market_aggregate_specs 和 passthrough 声明的源列。框架随后按位置计算
    横截面排名或按日聚合。返回全部策略特征及两个键列；派生特征及其顺序与共享 graph 声明一致。
    无需返回 OHLCV；若带回原始输入列，其值必须保持不变。不得修改原始行情。
    """
    grouped = df.groupby("stock_code", sort=False)
    close = pd.to_numeric(df["close"], errors="coerce")

    ma20 = grouped["close"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    ma60 = grouped["close"].transform(lambda values: values.rolling(60, min_periods=60).mean())
    ma60_lag10 = ma60.groupby(df["stock_code"], sort=False).shift(10)
    prior_high20 = grouped["high"].transform(lambda values: values.shift(1).rolling(20, min_periods=20).max())
    volume_ma5 = grouped["volume"].transform(lambda values: values.rolling(5, min_periods=5).mean())
    volume_ma20 = grouped["volume"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    prev_close = grouped["close"].shift(1)
    prev_low = grouped["low"].shift(1)
    price_range = pd.to_numeric(df["high"], errors="coerce") - pd.to_numeric(df["low"], errors="coerce")

    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma60_slope10"] = (ma60 / ma60_lag10 - 1.0).replace([np.inf, -np.inf], np.nan)
    out["prior_high20"] = prior_high20
    out["pullback_depth"] = (close / prior_high20 - 1.0).replace([np.inf, -np.inf], np.nan)
    out["ret1"] = (close / prev_close - 1.0).replace([np.inf, -np.inf], np.nan)
    out["ret5"] = grouped["close"].pct_change(5).replace([np.inf, -np.inf], np.nan)
    out["volume_ratio_5_20"] = (volume_ma5 / volume_ma20).replace([np.inf, -np.inf], np.nan)
    out["trend_gap"] = (ma20 / ma60 - 1.0).replace([np.inf, -np.inf], np.nan)
    out["close_to_ma20"] = (close / ma20 - 1.0).replace([np.inf, -np.inf], np.nan)
    out["range_position"] = ((close - df["low"]) / price_range).replace([np.inf, -np.inf], np.nan)
    out["prev_low"] = prev_low
    ret20 = grouped["close"].pct_change(20).replace([np.inf, -np.inf], np.nan)
    ret60 = grouped["close"].pct_change(60).replace([np.inf, -np.inf], np.nan)
    out["volatility20"] = (
        out["ret1"]
        .groupby(df["stock_code"], sort=False)
        .transform(lambda values: values.rolling(20, min_periods=20).std(ddof=0))
    )
    out["ma20_slope5"] = (ma20 / ma20.groupby(df["stock_code"], sort=False).shift(5) - 1.0).replace(
        [np.inf, -np.inf], np.nan
    )
    out["market_ret20_source"] = ret20
    out["market_ret60_source"] = ret60
    out["market_trend_source"] = (
        ((close > ma20) & (ma20 > ma60) & (out["ma60_slope10"] > 0.0)).fillna(False).astype(float)
    )
    return out


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    """从按日期升序的指数日线返回对齐 bool Series。

    默认字段为 trade_date/open/high/low/close/volume/amount。仅在 use_index_timing=True 时
    生效；False 只过滤新买入，不直接卖出现有持仓。
    """
    close = pd.to_numeric(index_df["close"], errors="coerce")
    ma20 = close.rolling(20, min_periods=20).mean()
    ma60 = close.rolling(60, min_periods=60).mean()
    ma60_slope = ma60 / ma60.shift(10) - 1.0
    return ((close > ma20) & (ma20 > ma60) & (ma60_slope > 0.0)).fillna(False).astype(bool)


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
    graph_id="pullback_repair_v1",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "ma20",
        "ma60",
        "ma60_slope10",
        "prior_high20",
        "pullback_depth",
        "ret1",
        "ret5",
        "volume_ratio_5_20",
        "trend_gap",
        "close_to_ma20",
        "range_position",
        "prev_low",
        "volatility20",
        "ma20_slope5",
        "market_ret20_source",
        "market_ret60_source",
        "market_trend_source",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
