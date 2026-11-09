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
    "name": "web_7f87d2df3e784780a3b3d1047ce5ce2c",
    "hypothesis": "放量突破且位于中期上升趋势前列的股票，后续更可能延续强势。",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority", "+momentum_rank", "-volume_ratio"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.1,
        "danger_dd": -0.18,
        "lock_dd": -0.26,
        "dd_ratios": [1.0, 0.65, 0.3, 0.0],
    },
    "cross_section_specs": [
        {
            "source_col": "momentum_score",
            "output_col": "momentum_rank",
            "pct_col": "momentum_pct_rank",
            "count_col": "momentum_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "trend_member",
            "output_col": "market_trend_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

STRATEGY_SEMANTICS = {
    "strategy_type": "trend_momentum",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["price_trend", "momentum", "breakout", "volume_confirmation", "market_breadth"],
    "risk_profile": "aggressive_with_drawdown_control",
}

STRATEGY_DESCRIPTION = {
    "entry": "选择中期均线多头、放量突破前高且横截面动量居前的股票。",
    "exit": "趋势跌破、短期急跌、从近期高点明显回撤或市场宽度恶化时发出离场意图。",
    "ranking": "按5日、20日和60日复合动量的同日排名排序，量比用于次级优先级。",
    "risk": "个股价格规则负责离场；引擎按组合净值回撤分级缩放新仓，二者职责分离。",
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
    """组合趋势、放量突破、市场强度与风险离场条件。"""
    out = df.copy(deep=False)
    required = (
        "ret_5",
        "ret_20",
        "ret_60",
        "ma_20",
        "ma_60",
        "prior_high_20",
        "volume_ratio",
        "momentum_score",
        "momentum_rank",
        "momentum_pct_rank",
        "market_trend_ratio",
    )
    missing = sorted(set(required) - set(out.columns), key=str.casefold)
    if missing:
        raise ValueError(f"trend momentum signal stage is missing columns: {missing}")

    history_ok = out["ma_60"].notna() & out["prior_high_20"].notna() & out["volume_ratio"].notna()
    trend_ok = (out["close"] > out["ma_20"]) & (out["ma_20"] > out["ma_60"] * 1.015)
    momentum_ok = (
        out["ret_20"].between(0.08, 0.65, inclusive="both")
        & (out["ret_60"] > 0.12)
        & (out["momentum_pct_rank"] <= 0.10)
    )
    breakout_ok = out["close"] >= out["prior_high_20"] * 0.995
    volume_ok = out["volume_ratio"].between(1.20, 4.50, inclusive="both")
    candle_ok = out["close"] > out["open"]
    market_ok = out["market_trend_ratio"] >= 0.34
    buy_cond = (history_ok & trend_ok & momentum_ok & breakout_ok & volume_ok & candle_ok & market_ok).fillna(False)

    recent_drawdown = (out["close"] / out["prior_high_20"] - 1.0).replace([np.inf, -np.inf], np.nan)
    sell_cond = (
        (out["close"] < out["ma_60"])
        | ((out["close"] < out["ma_20"] * 0.97) & (out["ret_5"] < 0.0))
        | (recent_drawdown <= -0.11)
        | (out["ret_5"] <= -0.12)
        | ((out["ret_20"] < 0.0) & (out["momentum_pct_rank"] > 0.55))
        | (out["market_trend_ratio"] < 0.22)
    ).fillna(False)

    priority = (
        0.78 * (1.0 - out["momentum_pct_rank"])
        + 0.12 * out["ret_20"].clip(0.0, 0.80)
        + 0.07 * (out["volume_ratio"].clip(0.0, 4.0) / 4.0)
        + 0.03 * out["ret_5"].clip(-0.20, 0.30)
    )
    out["candidate_priority"] = priority.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    out.loc[~buy_cond, "candidate_priority"] = -1e9
    return apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """返回相同键行和 metadata 声明的市场特征源。

    输入是完整 panel。输出必须保持全部 trade_date/stock_code 键行及顺序，并包含
    market_rank_specs、market_aggregate_specs 和 passthrough 声明的源列。框架随后按位置计算
    横截面排名或按日聚合。返回全部策略特征及两个键列；派生特征及其顺序与共享 graph 声明一致。
    无需返回 OHLCV；若带回原始输入列，其值必须保持不变。不得修改原始行情。
    """
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)

    out["ret_5"] = grouped["close"].pct_change(5, fill_method=None)
    out["ret_20"] = grouped["close"].pct_change(20, fill_method=None)
    out["ret_60"] = grouped["close"].pct_change(60, fill_method=None)
    out["ma_20"] = grouped["close"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["ma_60"] = grouped["close"].transform(lambda values: values.rolling(60, min_periods=60).mean())
    out["prior_high_20"] = grouped["high"].transform(lambda values: values.shift(1).rolling(20, min_periods=20).max())
    prior_volume_mean = grouped["volume"].transform(lambda values: values.shift(1).rolling(20, min_periods=20).mean())
    out["volume_ratio"] = (df["volume"] / prior_volume_mean).replace([np.inf, -np.inf], np.nan)
    out["momentum_score"] = (0.20 * out["ret_5"] + 0.55 * out["ret_20"] + 0.25 * out["ret_60"]).replace(
        [np.inf, -np.inf], np.nan
    )
    out["trend_member"] = ((df["close"] > out["ma_20"]) & (out["ma_20"] > out["ma_60"])).fillna(False).astype(float)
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
    graph_id="web_7f87d2df3e784780a3b3d1047ce5ce2c_trend_momentum",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "ret_5",
        "ret_20",
        "ret_60",
        "ma_20",
        "ma_60",
        "prior_high_20",
        "volume_ratio",
        "momentum_score",
        "trend_member",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
