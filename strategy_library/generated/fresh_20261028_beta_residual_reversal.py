"""Codex 单策略迭代的中性可运行接口。

策略只生成因果特征、买卖意图和同日 TopN 候选优先级。Codex 可以自由添加确定性指标、公式、
函数、类和项目公开 API；这里没有 editable zone 或复杂度限制。固定 runtime 负责标准信号、下一根
K 线成交、可交易性、持仓、现金、费用、组合风控和净值。

项目仅生产规则类策略，不训练或运行机器学习预测器、分类器、拟合评分器或 fit/predict 流程。
即使训练早于回测期，或将学习得到的树与权重写成源码常量，也不属于合格规则策略。

普通策略只需修改作者 hooks。横截面、择时、额外字段和其他能力仅在策略确实需要时按需查询
capability 或框架源码，不在默认模板中展开。

先按假设和实际输入选择指标、横截面处理、市场状态与择时；能力没有推荐组合或搜索顺序。
空信号和关闭的开关是接口占位，不推荐采用或省略某类方法。市场状态不必转成统一买入开关。
完整能力见 FRAMEWORK_CAPABILITIES.md；按需接线见 CAPABILITY_WIRING.md，不预读完整公式示例。

自定义横截面不受内置横截面操作限制：将 feature_scope 改为 cross_section，在
_compute_panel_features(df) 中新增自有对齐列，或直接实现 compute_features(PanelView)。无需为了
接入自定义计算声明虚假内置操作；默认空信号保持不变。

加载器会把本模块的 compute_features 编译为策略自有的执行计划，无需补写 FEATURE_GRAPH。
指标、公式和辅助函数全部在本模块定义；不导入其他策略或公共策略公式包。
普通 hook 的特征结果每次独立计算。显式图的缓存也只允许相同策略、源码和合同复用。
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
    "feature_scope": "cross_section",
    "name": "fresh_20261028_beta_residual_reversal",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority", "-ret20"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 15,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}

STRATEGY_DESCRIPTION = {
    "family": "systematic_beta_pullback_repair",
    "hypothesis": "A negative price move broadly consistent with historical common-market exposure may be a systematic pullback rather than exceptional stock-specific weakness. In an adequate medium-term participation state, responsive stocks near their recent mean may repair that move.",
    "information_roles": "Eligible twenty/sixty-session market participation describes the unhedged background. Strictly prior covariance/variance describes beta; the current stock return minus beta times the observed common return measures component consistency, bounded within two points. A 1-6% discount to the ten-session mean defines a pullback, while medium-term price levels constrain damage. Priority combines observed discount and exposure. It does not prove absence of adverse news or predict a future return, and every calculation remains local.",
    "implementation": "Every indicator, aggregate, formula and helper remains in this module. Beta is descriptive historical exposure, not a fitted future-return predictor. No learned weights, external strategy import/result, direct portfolio-state calculation or altered fills/costs. The standard framework owns cash, fifteen distinct slots, actual holdings, T+1 and NAV.",
    "iteration": "The healthier-context pullback rule returned 11.89%, with 21.11% drawdown, 56.63% wins and 392 trades. It still did not capture sufficient response. Test conditional profit continuation only when short participation exceeds 70%, improves over five observed sessions and medium participation exceeds 60%. The existing repaired-price profit intent is deferred in that observed broadening state; all stock/market failure exits remain active. Entries, current-component consistency, ranking and every user threshold stay fixed. The hypothesis is that a common high-beta repair can become a larger common demand leg; saturation or reversal of breadth may instead give back gains or reduce new trade frequency. No portfolio profit/cost state or future value enters this condition.",
    "measurement": "20240101-20261027; identical frozen local stock data, original configured universe, legacy engine, enabled costs, next-open entry and signal-close/T+1 execution; 1x15 slots.",
    "required_targets": "Strict cumulative return >4.0, maximum drawdown <0.30, actual-segment win rate >0.60, actual-segment trade count >150 and slot product >4.",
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
# 自定义横截面在 feature 阶段按同日完整截面计算；历史窗口仅使用截至该日可知数据。明确股票池、
# 有效样本和缺失/并列/分母口径，计算子样本后回填原行，不能因过滤样本删除行情行。
# 需要资格掩码时从 compute_features 的 panel.universe_eligible 显式传入公式；不假定 df 有普通资格列，
# 输入若已有框架资格列，它仍是受保护的只读输入。
# 自有输出不要与内置 specs 声明的输出重名；signal 只消费已有列，不重算 feature。


def _compute_panel_features(df: pd.DataFrame, universe_eligible=None) -> pd.DataFrame:
    eligible = pd.Series(
        True if universe_eligible is None else np.asarray(universe_eligible, dtype=bool), index=df.index
    )
    out = df.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    stock = out["stock_code"]
    g = out.groupby("stock_code", sort=False)
    out["ret1"] = g["close"].pct_change(1, fill_method=None)
    out["ret20"] = g["close"].pct_change(20, fill_method=None)
    for w in (10, 20, 60):
        out[f"ma{w}"] = g["close"].transform(lambda a: a.rolling(w).mean())
    valid20 = eligible.reindex(out.index) & out["ret1"].notna() & out["ma20"].notna()
    count20 = valid20.astype(int).groupby(out["trade_date"], sort=True).sum()
    market = out["ret1"].where(valid20).groupby(out["trade_date"], sort=True).mean().where(count20 >= 500).sort_index()
    part20 = (
        out["close"]
        .gt(out["ma20"])
        .astype(float)
        .where(valid20)
        .groupby(out["trade_date"], sort=True)
        .mean()
        .where(count20 >= 500)
    )
    valid60 = eligible.reindex(out.index) & out["ret1"].notna() & out["ma60"].notna()
    count60 = valid60.astype(int).groupby(out["trade_date"], sort=True).sum()
    part60 = (
        out["close"]
        .gt(out["ma60"])
        .astype(float)
        .where(valid60)
        .groupby(out["trade_date"], sort=True)
        .mean()
        .where(count60 >= 500)
    )
    out["participation20"] = out["trade_date"].map(part20)
    out["participation20_change5"] = out["trade_date"].map(part20.diff(5))
    out["participation60"] = out["trade_date"].map(part60)
    out["common_return"] = out["trade_date"].map(market)
    x = out["trade_date"].map(market)
    y = out["ret1"]

    def prior_mean(values):
        return values.groupby(stock, sort=False).transform(lambda a: a.shift(1).rolling(60).mean())

    mx = prior_mean(x)
    my = prior_mean(y)
    covariance = prior_mean(x * y) - mx * my
    variance = (prior_mean(x * x) - mx * mx).clip(lower=0)
    out["descriptive_beta"] = (covariance / variance.replace(0, np.nan)).clip(0, 3)
    out["component_residual"] = y - out["descriptive_beta"] * x
    out["sigma20"] = y.groupby(stock, sort=False).transform(lambda a: a.shift(1).rolling(20).std(ddof=0))
    spread = (out["high"] - out["low"]).replace(0, np.nan)
    out["closing_strength"] = (out["close"] - out["low"]) / spread
    positive_lock = out["high"].eq(out["low"]) & out["ret1"].gt(0) & out["volume"].gt(0)
    out["closing_strength"] = out["closing_strength"].where(~positive_lock, 1.0)
    return out.reindex(df.index)


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    c = out["close"]
    buy = (
        (out["participation20"] > 0.50)
        & (out["participation60"] > 0.60)
        & (out["descriptive_beta"] > 0.80)
        & (out["component_residual"].abs() < 0.02)
        & (c > out["ma60"])
        & (c > out["ma20"] * 0.95)
        & (c >= out["ma10"] * 0.94)
        & (c <= out["ma10"] * 0.99)
        & out["ret20"].between(0, 0.60)
        & out["ret1"].between(-0.08, -0.005)
        & out["sigma20"].between(0.015, 0.08)
    ).fillna(False)
    broadening = (
        (out["participation20"] > 0.70) & (out["participation20_change5"] > 0) & (out["participation60"] > 0.60)
    ).fillna(False)
    repaired = (out["ret1"] > 0.04) | (c > out["ma10"] * 1.03)
    sell = (
        (repaired & ~broadening)
        | (out["participation20"] < 0.30)
        | (out["participation60"] < 0.30)
        | (c < out["ma10"] * 0.90)
        | (c < out["ma20"] * 0.90)
        | (out["ret1"] < -0.08)
    ).fillna(False)
    buy &= ~sell
    score = (out["ma10"] / c - 1).clip(lower=0) * out["descriptive_beta"]
    out["candidate_priority"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1e9)
    return buy, sell, out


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


# 框架装配：回测引擎调用下列入口。普通策略只修改上方作者 hooks，不应在策略逻辑中主动调用、
# 复制或重写这些 wrapper、交易状态机或 guardrail。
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
        eligible = panel.universe_eligible

        def build(frame):
            return _compute_panel_features(frame, eligible)

        return compute_feature_batch(panel, build, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)
