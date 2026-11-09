"""确定性日线规则策略的中性起点。

流程和工具调用见 README.md，接口与行为规则见 CONTRACT.md，能力索引见 CAPABILITIES.md。
按需查阅 reference/；公式和辅助函数保留在本策略模块中。

feature hook 生成因果特征，signal hook 消费已有特征并返回买卖意图与同日候选优先级。
普通 hooks 由加载器自动编译，无需手写 FEATURE_GRAPH。框架负责交易执行和账户状态。
默认空信号及关闭的开关是占位；指标、横截面和市场信息的用途由策略假设决定。
"""

from __future__ import annotations

import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

# 元数据字段、额外输入声明和模式约束统一见 CONTRACT.md。
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "codex_iterative_strategy",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}

STRATEGY_DESCRIPTION: dict[str, str] = {}


# hook 输入已按 stock_code、trade_date 排序。股票内 rolling/shift/pct_change 按股票分组。
# 返回值保留全部原键行及位置，条件 Series 使用实际 df.index；完整数据合同见 CONTRACT.md。


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """生成自有特征及 cross_section_specs 所需源列。

    特征本身读取其他股票时声明 feature_scope="cross_section"，计算方式见 reference/cross_section.md。
    新增列会直接供后续信号消费；无特征时只返回键列。
    """
    return df.loc[:, ["trade_date", "stock_code"]].copy()


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """生成对齐的买入候选、退出意图和候选优先级；当前中性实现不产生任何信号。"""
    out = df.copy(deep=False)
    buy_cond = pd.Series(False, index=out.index, dtype=bool)
    sell_cond = pd.Series(False, index=out.index, dtype=bool)
    out["candidate_priority"] = 0.0
    return buy_cond, sell_cond, out


# 框架装配：回测引擎调用下列入口。普通策略只修改上方作者 hooks，不应在策略逻辑中主动调用、
# 复制或重写这些 wrapper、交易状态机或 guardrail。


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
