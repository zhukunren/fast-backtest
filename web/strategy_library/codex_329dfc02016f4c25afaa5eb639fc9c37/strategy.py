"""A 股日线趋势动量策略：趋势突破、成交量确认与分级风险控制。"""

from __future__ import annotations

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
    "name": "web_329dfc02016f4c25afaa5eb639fc9c37",
    "hypothesis": "市场趋势广度不弱时，中等强度、量能稳定且近月波动较低的多头趋势股在周末后更可能延续上涨；固定周中离场可限制持有期风险。",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {"source_col": "mf_above_ma_60", "output_col": "market_trend_breadth", "agg": "mean"},
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.24,
        "danger_dd": -0.27,
        "lock_dd": -0.29,
        "dd_ratios": [1.0, 0.80, 0.40, 0.0],
    },
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}

STRATEGY_DESCRIPTION = {
    "entry": "仅在周五且市场广度不低于 25% 时，选择均线多头、动量中等、量能稳定且不过度偏离 MA20 的股票。",
    "exit": "周三收盘统一离场；若周三休市则周四离场，持有期间跌破 MA120 或 20 日动量低于 -10% 时提前退出。",
    "ranking": "以 120 日和 60 日动量排序，并对 20 日波动率施加强惩罚，优先选择平稳延续的趋势。",
    "risk": "组合回撤达到 24%、27%、29% 时，新仓位倍率依次降至 80%、40%、0%。",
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
    """生成周频趋势动量买入意图、固定持有期退出意图和候选优先级。"""
    out = df.copy(deep=False)
    history_ok = out["ma_120"].notna() & out["volatility_20"].notna()
    trend_ok = (
        (out["close"] > out["ma_20"])
        & (out["ma_20"] > out["ma_60"])
        & (out["ma_60"] > out["ma_120"])
        & (out["close"] < out["ma_20"] * 1.08)
    )
    momentum_ok = (
        out["momentum_5"].between(-0.01, 0.07, inclusive="both")
        & out["momentum_20"].between(-0.01, 0.16, inclusive="both")
        & out["momentum_60"].between(0.07, 0.40, inclusive="both")
        & out["momentum_120"].between(0.09, 0.65, inclusive="both")
    )
    volume_ok = out["volume_ratio_5_20"].between(0.65, 1.80, inclusive="both")
    market_ok = out["market_trend_breadth"] >= 0.25
    weekday = out["trade_date"].dt.dayofweek
    scheduled_entry = weekday == 4
    buy_cond = (history_ok & trend_ok & momentum_ok & volume_ok & market_ok & scheduled_entry).fillna(False)

    scheduled_exit = weekday.isin([2, 3])
    structural_failure = (out["close"] < out["ma_120"]) | (out["momentum_20"] < -0.10)
    sell_cond = (scheduled_exit | (history_ok & structural_failure)).fillna(False)
    return buy_cond, sell_cond, out


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """返回相同键行和 metadata 声明的市场特征源。

    输入是完整 panel。输出必须保持全部 trade_date/stock_code 键行及顺序，并包含
    market_rank_specs、market_aggregate_specs 和 passthrough 声明的源列。框架随后按位置计算
    横截面排名或按日聚合。返回全部策略特征及两个键列；派生特征及其顺序与共享 graph 声明一致。
    无需返回 OHLCV；若带回原始输入列，其值必须保持不变。不得修改原始行情。
    """
    grouped = df.groupby("stock_code", sort=False)
    close = pd.to_numeric(df["close"], errors="coerce")

    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["ma_20"] = grouped["close"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["ma_60"] = grouped["close"].transform(lambda values: values.rolling(60, min_periods=60).mean())
    out["ma_120"] = grouped["close"].transform(lambda values: values.rolling(120, min_periods=120).mean())
    out["momentum_5"] = grouped["close"].pct_change(5, fill_method=None)
    out["momentum_20"] = grouped["close"].pct_change(20, fill_method=None)
    out["momentum_60"] = grouped["close"].pct_change(60, fill_method=None)
    out["momentum_120"] = grouped["close"].pct_change(120, fill_method=None)
    out["volatility_20"] = grouped["close"].transform(
        lambda values: values.pct_change(1, fill_method=None).rolling(20, min_periods=20).std()
    )

    volume_ma_5 = grouped["volume"].transform(lambda values: values.rolling(5, min_periods=5).mean())
    volume_ma_20 = grouped["volume"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["volume_ratio_5_20"] = (volume_ma_5 / volume_ma_20).replace(
        [float("inf"), float("-inf")], float("nan")
    )
    out["mf_above_ma_60"] = (close > out["ma_60"]).where(out["ma_60"].notna(), False).astype(float)

    score = (
        0.30 * out["momentum_60"]
        + 0.50 * out["momentum_120"]
        - 5.00 * out["volatility_20"]
    )
    out["candidate_priority"] = score.replace(
        [float("inf"), float("-inf")], float("nan")
    ).fillna(-1e9)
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
    graph_id="web_329dfc02016f4c25afaa5eb639fc9c37_trend_momentum",
    input_names=("open", "high", "low", "close", "volume"),
    output_names=(
        "ma_20",
        "ma_60",
        "ma_120",
        "momentum_5",
        "momentum_20",
        "momentum_60",
        "momentum_120",
        "volatility_20",
        "volume_ratio_5_20",
        "mf_above_ma_60",
        "candidate_priority",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
