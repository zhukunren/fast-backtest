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
    "name": "fresh_20261028_board_relative_rotation",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 5,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}

STRATEGY_DESCRIPTION = {
    "family": "listing_board_relative_trend_rotation",
    "hypothesis": "Persistent listing-board leadership can support stock trend continuation after a moderate pause. Enter an independently observed setup episode, then realize when price reaches five percent above the known setup close or after thirty sessions.",
    "information_roles": "Eligible listing-board twenty-session medians and fifty-session participation identify context. Individual strength normalized by past volatility ranks a pause near the ten-session mean. The raw setup is separated from any raw setup in the prior fifteen sessions so repeated daily eligibility does not continually reset its source-owned reference. The setup close and causal event age define price response and timeout; neither uses actual fills, holdings or NAV. The earlier conditional extension and unconditional board/price exits were tested alternatives.",
    "implementation": "Every formula, sample mask, aggregate, indicator and helper is independently implemented here. No other strategy source or computed result is imported or read. No learned predictor, label fitting, fitted score or portfolio-state simulation is used.",
    "iteration": "The conditional-continuation version returned 88.71%, with 18.95% drawdown, 51.85% wins and 216 trades. A read-only path analysis on the exact earlier positive-board benchmark entries found that first close five percent above the known signal close, with a thirty-session timeout, averaged 3.11% and was 73.27% positive across 217 actual executable entries. This is counterfactual diagnostic evidence, not qualification. Restore the benchmark setup and normalized priority, separate setup episodes by fifteen sessions, and test the explicit setup-close response/timeout in the formal runtime. Longer holds, reference resets after separation and the absence of early board-failure exits can increase drawdown or reduce turnover.",
    "measurement": "20240101-20261027, frozen local stock panel through 20261027; original configured universe and costs; next-open entry, signal-close exit, framework T+1, 1x5 slots.",
    "required_targets": "Strict cumulative return >4.0, maximum drawdown <0.30, actual-segment win rate >0.60, actual-segment trade count >150 and slot-dimension product >4.",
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
    g = out.groupby("stock_code", sort=False)
    out["ret1"] = g["close"].pct_change(1, fill_method=None)
    out["ret20"] = g["close"].pct_change(20, fill_method=None)
    out["ret5"] = g["close"].pct_change(5, fill_method=None)
    bar_range = (out["high"] - out["low"]).replace(0, np.nan)
    out["closing_strength"] = (out["close"] - out["low"]) / bar_range
    positive_locked = out["high"].eq(out["low"]) & out["ret1"].gt(0) & out["volume"].gt(0)
    out["closing_strength"] = out["closing_strength"].where(~positive_locked, 1.0)
    for w in (10, 50):
        out[f"ma{w}"] = g["close"].transform(lambda a: a.rolling(w).mean())
    out["sigma20"] = (
        out["ret1"].groupby(out["stock_code"], sort=False).transform(lambda a: a.shift(1).rolling(20).std(ddof=0))
    )
    out["relative_volume"] = out["volume"] / g["volume"].transform(lambda a: a.shift(1).rolling(20).mean()).replace(
        0, np.nan
    )
    code = out["stock_code"].astype(str)
    board = pd.Series(
        np.select([code.str.startswith(("300", "301")), code.str.startswith(("688", "689"))], [0, 1], default=-1),
        index=out.index,
    )
    valid = eligible.reindex(out.index) & board.ge(0) & out["ret20"].notna() & out["ma50"].notna()
    sample = pd.DataFrame(
        {
            "date": out["trade_date"],
            "board": board,
            "return20": out["ret20"].where(valid),
            "above50": out["close"].gt(out["ma50"]).astype(float).where(valid),
        }
    )
    groups = sample.groupby(["date", "board"], sort=True)
    count = groups["return20"].count()
    med = groups["return20"].median().where(count >= 100).unstack("board").reindex(columns=[0, 1])
    share = groups["above50"].mean().where(count >= 100).unstack("board").reindex(columns=[0, 1])
    chi = out["trade_date"].map(med[0])
    star = out["trade_date"].map(med[1])
    out["board_return20"] = pd.Series(np.where(board.eq(0), chi, star), index=out.index).where(board.ge(0))
    out["other_board_return20"] = pd.Series(np.where(board.eq(0), star, chi), index=out.index).where(board.ge(0))
    chi_share = out["trade_date"].map(share[0])
    star_share = out["trade_date"].map(share[1])
    out["board_trend_share50"] = pd.Series(np.where(board.eq(0), chi_share, star_share), index=out.index).where(
        board.ge(0)
    )
    out["price_ratio10"] = out["close"] / out["ma10"]
    out["trend_efficiency"] = out["ret20"] / out["sigma20"].replace(0, np.nan)
    raw_setup = (
        (out["board_return20"] > out["other_board_return20"])
        & (out["board_return20"] > 0)
        & (out["board_trend_share50"] > 0.60)
        & out["ret20"].between(0.10, 0.60)
        & (out["close"] > out["ma50"])
        & out["price_ratio10"].between(0.97, 1.01)
        & out["ret1"].between(-0.04, 0.01)
        & out["relative_volume"].between(0.5, 1.8)
        & (out["sigma20"] > 0)
    ).fillna(False)
    recent_setup = (
        raw_setup.astype("float64")
        .groupby(out["stock_code"], sort=False)
        .transform(lambda values: values.shift(1).rolling(15, min_periods=1).max())
        .fillna(0)
    )
    setup = raw_setup & recent_setup.eq(0)
    setup_number = setup.astype("int64").groupby(out["stock_code"], sort=False).cumsum()
    out["rotation_setup"] = setup
    out["setup_number"] = setup_number
    out["setup_age"] = out.groupby([out["stock_code"], setup_number], sort=False).cumcount()
    out["setup_close"] = out["close"].where(setup).groupby(out["stock_code"], sort=False).ffill()
    return out.reindex(df.index)


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = out["rotation_setup"].copy()
    repaired = out["close"] >= out["setup_close"] * 1.05
    timed_out = (out["setup_number"] > 0) & (out["setup_age"] >= 30)
    sell = (repaired | timed_out).fillna(False)
    buy &= ~sell
    out["candidate_priority"] = out["trend_efficiency"].replace([np.inf, -np.inf], np.nan).fillna(-1e9)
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
